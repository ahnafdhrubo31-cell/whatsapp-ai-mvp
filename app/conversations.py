"""কথোপকথন পরিচালনা — Webhook থেকে আসা মেসেজকে এক জায়গায় রাউট করা।

ফ্লো: টেক্সট -> অর্ডার চলছে? -> রিপ্লাই ইঞ্জিন
      ছবি -> Vision -> ক্যাটালগ মেলানো
      ভয়েস -> STT -> টেক্সট হিসেবে প্রসেস -> উত্তর টেক্সটে
কাস্টমার উত্তর দিলেই ফলোআপ বন্ধ হয় (স্টপ-নিয়ম)।
"""
from datetime import datetime
import re
import secrets

from app import models
from app.ai.reply_engine import (detect_intent, extract_phone, generate_reply,
                                 is_opt_out, normalize_bengali_digits,
                                 product_from_history, stock_label)
from app.ai.speech import get_stt_provider
from app.ai.vision import get_vision_provider, reply_for_image
from app.catalog import website as website_catalog
from app.catalog.products import SAMPLE_PRODUCTS, find_product_by_text
from app.config import settings
from app.database import SessionLocal
from app.orders.service import OrderDraft, is_cancel, is_confirm, parse_details
from app.shop_context import get_bot_shop_context
from app.whatsapp.client import WhatsAppClient

# চলমান অর্ডারের খসড়া — MVP-তে ইন-মেমরি (পরে DB/Redis-এ নেওয়া যাবে)।
# চাবি দোকানভিত্তিক: একই কাস্টমার দুই দোকানে অর্ডার করলে খসড়া মিশবে না।
# default shop-এর চাবি শুধু wa_id (আগের আচরণ), routed দোকানের "shop:wa"।
ACTIVE_DRAFTS: dict[str, OrderDraft] = {}
# অর্ডার করতে চায় কিন্তু প্রোডাক্টের নাম এখনো বলেনি — পরের মেসেজে নাম এলেই অর্ডার শুরু
AWAITING_PRODUCT: set[str] = set()


def _draft_key(wa_id: str, shop_ctx) -> str:
    if shop_ctx is not None and getattr(shop_ctx, "routed_by_phone_id", False):
        return f"{shop_ctx.shop_id}:{wa_id}"
    return wa_id

def _normalize_query_with_gemini(text: str) -> str:
    """Gemini থাকলে নাম+শক্তি বের করা; না থাকলে/ব্যর্থ হলে খালি।"""
    if not settings.GEMINI_API_KEY:
        return ""
    try:
        from app.ai.gemini_client import GeminiClient
        return GeminiClient(api_key=settings.GEMINI_API_KEY,
                            model=settings.GEMINI_MODEL).normalize_query(text)
    except Exception:
        return ""


# ------------------------------------------------- কথোপকথনের স্মৃতি (DB)
HISTORY_LIMIT = 10


def get_history(wa_id: str, limit: int = HISTORY_LIMIT,
                shop_id: int = 1) -> list[dict]:
    """DB থেকে এই কাস্টমারের শেষ ~১০ মেসেজ — Gemini প্রসঙ্গ মনে রাখতে।

    বর্তমান মেসেজ এখনো DB-তে ওঠেনি (webhook উত্তর পাঠানোর পর সেভ করে),
    তাই ইতিহাসে শুধু আগের কথাই থাকে। DB ব্যর্থ হলে খালি তালিকা —
    উত্তর কখনো আটকাবে না।
    """
    db = SessionLocal()
    try:
        conv = (db.query(models.Conversation)
                .filter(models.Conversation.shop_id == (shop_id or 1),
                        models.Conversation.customer_wa_id == wa_id,
                        models.Conversation.status != "closed")
                .order_by(models.Conversation.id.desc()).first())
        if not conv:
            return []
        rows = (db.query(models.Message)
                .filter(models.Message.conversation_id == conv.id)
                .order_by(models.Message.id.desc()).limit(limit).all())
        history = []
        for row in reversed(rows):
            body = (row.body or "").strip()
            if not body:
                continue
            role = "assistant" if row.direction == "out" else "user"
            history.append({"role": role, "content": body})
        return history
    except Exception:
        return []
    finally:
        db.close()


# --------------------------------------- অর্ডারের মাঝপথে পার্শ্ব-প্রশ্ন চেনা
_IMAGE_WORDS = ("ছবি", "ফটো", "photo", "picture", "image", "pic ")
_PRICE_Q = ("দাম কত", "দামটা কত", "কত টাকা", "কত পড়বে", "কত পরবে",
            "মোট কত", "price", "dam koto", "koto taka")
_DELIVERY_Q = ("ডেলিভারি চার্জ", "ডেলিভারি কত", "ডেলিভারি খরচ", "কতদিন",
               "কত দিন", "কবে পাব", "ক্যাশ অন", "cod", "পেমেন্ট",
               "delivery charge", "delivery koto")
_STOCK_Q = ("স্টক", "পাওয়া যাবে", "আছে কি", "আছে কিনা", "available")
_GENERAL_Q = ("জানতে চাই", "ওয়ারেন্টি", "রিটার্ন", "বদলানো যাবে",
              "খাঁটি তো", "খাটি তো", "মেয়াদ", "কীভাবে", "কিভাবে",
              "কেন ", "কখন", "কোথায়", "বলুন তো", "জানাবেন")


def _is_image_request(text: str) -> bool:
    t = (text or "").lower()
    return any(w in t for w in _IMAGE_WORDS)


def _side_question_kind(text: str) -> str:
    """অর্ডারের ধাপের উত্তর নয়, আলাদা প্রশ্ন হলে তার ধরন; না হলে ""।

    নাম/ঠিকানা/পরিমাণের সাধারণ উত্তরে এই শব্দগুলো থাকে না, তাই
    ভুল করে ধরা পড়ার ঝুঁকি কম। লেবেলসহ তথ্য (নাম:/ঠিকানা:) থাকলে
    সেটা অর্ডারের উত্তরই — প্রশ্ন নয়।
    """
    t = (text or "").lower().strip()
    if not t or is_confirm(t) or is_cancel(t):
        return ""
    if re.search(r"(নাম|মোবাইল|ফোন|ঠিকানা|name|phone|address)\s*[:\-]", t):
        return ""
    if _is_image_request(t):
        return "image"
    if any(w in t for w in _DELIVERY_Q):
        return "delivery"
    if any(w in t for w in _PRICE_Q) or (("দাম" in t or "dam" in t) and "?" in t):
        return "price"
    if any(w in t for w in _STOCK_Q):
        return "stock"
    if detect_intent(t) == "human":
        return "human"
    if any(w in t for w in _GENERAL_Q):
        return "general"
    if t.endswith(("?", "？")) and not extract_phone(t):
        # প্রশ্নবোধক চিহ্নসহ বাক্য — ঠিকানা/নাম এভাবে লেখা হয় না
        return "general"
    return ""


def _send_product_image(wa_id: str, product: dict, wa_client) -> str:
    """প্রোডাক্টের ছবি পাঠিয়ে উত্তরের লেখা; ছবি না থাকলে লিংক/দুঃখিত।"""
    name = product.get("name_bn") or product.get("name") or "প্রোডাক্টটি"
    if not (product.get("image") or product.get("image_url")):
        try:
            website_catalog.enrich_product_image(product)
        except Exception:
            pass
    image_url = (product.get("image_url") or product.get("image") or "").strip()
    if image_url:
        try:
            wa_client.send_image(
                wa_id, image_url,
                caption=f"{name} — {product.get('price', 0):.0f} টাকা")
            return f"{name}-এর ছবিটি পাঠালাম।"
        except Exception:
            pass  # ছবি না গেলে লিংক দিয়ে চেষ্টা
    link = (product.get("url") or "").strip()
    if link:
        return f"দুঃখিত, ছবিটি সরাসরি পাঠাতে পারলাম না। এখানে দেখতে পারবেন: {link}"
    return f"দুঃখিত, {name}-এর ছবি এই মুহূর্তে আমার কাছে নেই।"


def _answer_side_question(kind: str, text: str, draft, wa_id: str,
                          wa_client, products, shop_ctx, shop_name,
                          history) -> str:
    """পার্শ্ব-প্রশ্নের উত্তর + অর্ডারের বাকি ধাপে ফেরা।"""
    product = draft.product
    name = product.get("name_bn") or product.get("name") or ""
    if kind == "image":
        answer = _send_product_image(wa_id, product, wa_client)
    elif kind == "price":
        qty = draft.data.get("quantity")
        answer = f"{name} — দাম {product.get('price', 0):.0f} টাকা।"
        if qty:
            answer += (f" {qty}টির দাম "
                       f"{product.get('price', 0) * qty:.0f} টাকা (ডেলিভারি চার্জ ছাড়া)।")
    elif kind == "delivery":
        inside = shop_ctx.delivery_inside_dhaka
        outside = shop_ctx.delivery_outside_dhaka
        inside = inside if inside is not None else settings.DELIVERY_DHAKA
        outside = outside if outside is not None else settings.DELIVERY_OUTSIDE_DHAKA
        answer = (f"ডেলিভারি চার্জ ঢাকার ভেতরে {inside:.0f} টাকা, ঢাকার বাইরে "
                  f"{outside:.0f} টাকা। ক্যাশ অন ডেলিভারি (COD) আছে। "
                  f"ঢাকার ভেতরে ১-২ দিন, বাইরে ২-৩ দিন লাগে।")
    elif kind == "stock":
        answer = f"{name} — {stock_label(product, single=True)}"
    elif kind == "human":
        answer = ("অবশ্যই, আমাদের একজন এজেন্টের সঙ্গে যুক্ত করে দিচ্ছি। "
                  "আপনার অর্ডারটি রাখা আছে, হারাবে না।")
        return answer
    else:
        result = generate_reply(
            text, products, shop_name,
            knowledge_text=shop_ctx.knowledge_text,
            delivery_inside_dhaka=shop_ctx.delivery_inside_dhaka,
            delivery_outside_dhaka=shop_ctx.delivery_outside_dhaka,
            history=history,
            context_note=(f"কাস্টমার {name} ({product.get('price', 0):.0f} টাকা) "
                          f"অর্ডার করছেন, মাঝপথে এই প্রশ্ন করেছেন। শুধু প্রশ্নের "
                          f"উত্তর দাও, নাম/ঠিকানা আবার চেয়ো না — সেটা পরে চাওয়া হবে।"))
        answer = result["reply"]
    return answer + "\n\n" + draft.resume_question()


def handle_text(wa_id: str, text: str, wa_client: WhatsAppClient | None = None,
                shop_ctx=None) -> str:
    wa_client = wa_client or WhatsAppClient()
    # ড্যাশবোর্ডের সেটিংস: admin shop-এর ওয়েবসাইট URL থাকলে ক্যাটালগ
    # সেখান থেকেই (env CATALOGUE_URL তখন চলবে না), নলেজ বেসও সেখান থেকে
    # webhook phone id দিয়ে দোকান মিললে সেই context-ই আসে; না হলে default
    shop_ctx = shop_ctx or get_bot_shop_context()
    decision, outside_message = shop_ctx.gate_decision("whatsapp")
    if decision == "silent":
        return ""  # hold/pause/চ্যানেল বন্ধ — বট চুপ, উত্তর পাঠানো হবে না
    if decision == "outside_hours":
        return outside_message
    catalogue_url = shop_ctx.catalogue_url
    shop_name = shop_ctx.shop_name or settings.SHOP_NAME
    # আসল প্রোডাক্ট ওয়েবসাইট থেকে (URL-ভিত্তিক ক্যাশ) — সাইট ডাউন থাকলে নমুনা
    products = website_catalog.get_products(catalogue_url)
    # বাংলা সংখ্যা (০-৯) আগেই ইংরেজিতে বদলে নেওয়া — ফোন, পরিমাণ, সব যাচাইয়ে কাজ করে
    text = normalize_bengali_digits(text or "")
    # আগের ~১০ মেসেজ — প্রসঙ্গ মনে রেখে উত্তর দিতে (Gemini-তেও যায়)
    history = get_history(wa_id, shop_id=shop_ctx.shop_id or 1)

    key = _draft_key(wa_id, shop_ctx)
    if is_opt_out(text):
        AWAITING_PRODUCT.discard(key)
        return "ঠিক আছে, আর ফলোআপ মেসেজ পাঠাব না। প্রয়োজনে আপনি যেকোনো সময় লিখতে পারেন।"

    draft = ACTIVE_DRAFTS.get(key)
    if draft:
        if is_cancel(text):
            del ACTIVE_DRAFTS[key]
            AWAITING_PRODUCT.discard(key)
            return "অর্ডারটি বাতিল করা হয়েছে। অন্য কিছু লাগলে জানাবেন।"
        if draft.status == "CONFIRM_PENDING":
            if is_confirm(text):
                tot = draft.totals()
                d = draft.data
                # মিনিট-ভিত্তিক নম্বরে একই মিনিটে দুটো অর্ডার এলে ডুপ্লিকেট হতো — সেকেন্ড + র‍্যান্ডম যোগ করা হলো
                order_no = f"DH-{datetime.now().strftime('%m%d%H%M%S')}-{secrets.token_hex(2).upper()}"
                # অর্ডার DB-তে সেভ করা — না হলে ড্যাশবোর্ডে দেখা যাবে না, কুরিয়ার এন্ট্রিও হবে না
                db = SessionLocal()
                try:
                    db.add(models.Order(
                        order_no=order_no, shop_id=shop_ctx.shop_id or 1,
                        customer_wa_id=wa_id,
                        customer_name=d.get("name", ""), phone=d.get("phone", ""),
                        address=d.get("address", ""), product_sku=d.get("product_sku", ""),
                        product_name=d.get("product_name", ""), variant=d.get("variant", ""),
                        quantity=tot["quantity"], unit_price=tot["unit_price"],
                        delivery_charge=tot["delivery_charge"], total=tot["total"],
                        status="CONFIRMED", payment_method="COD",
                        confirmed_at=datetime.utcnow()))
                    # অর্ডার করলে ওই কাস্টমারের ফলোআপ বন্ধ
                    db.query(models.FollowUp).filter(
                        models.FollowUp.shop_id == (shop_ctx.shop_id or 1),
                        models.FollowUp.customer_wa_id == wa_id,
                        models.FollowUp.status == "scheduled").update(
                        {"status": "stopped", "stop_reason": "ordered"})
                    db.commit()
                except Exception:
                    db.rollback()
                finally:
                    db.close()
                del ACTIVE_DRAFTS[key]
                return (f"অর্ডার কনফার্ম হয়েছে! অর্ডার নম্বর: {order_no}\n"
                        f"মোট {tot['total']:.0f} টাকা (ক্যাশ অন ডেলিভারি)। "
                        f"Steadfast-এ পাঠানোর পর ট্র্যাকিং জানিয়ে দেওয়া হবে। ধন্যবাদ!")
            # কনফার্মের আগে প্রশ্ন থাকলে (ছবি/দাম/ডেলিভারি) উত্তর দিয়ে ফেরা
            kind = _side_question_kind(text)
            if kind:
                return _answer_side_question(
                    kind, text, draft, wa_id, wa_client, products,
                    shop_ctx, shop_name, history)
            # কনফার্ম না হলে আবার কনফার্মেশন দেখানো
            return draft.confirmation_text() + "\n\nকনফার্ম করতে 'কনফার্ম' লিখুন।"
        # অর্ডারের মাঝপথে পার্শ্ব-প্রশ্ন (ছবি পাঠান/দাম কত/ডেলিভারি চার্জ) —
        # সেটাকে নাম/ঠিকানা/পরিমাণ ধরা যাবে না; উত্তর দিয়ে আগের ধাপে ফেরা
        kind = _side_question_kind(text)
        if kind:
            # একই মেসেজে অর্ডারের তথ্যও থাকলে (যেমন ফোন নম্বর + "দাম কত?")
            # তথ্যটা আগে নিয়ে তারপর প্রশ্নের উত্তর
            if draft.current_step == "details" and extract_phone(text):
                parsed = parse_details(text)
                # প্রশ্নের অংশ নাম/ঠিকানা হিসেবে ঢুকতে দেওয়া যাবে না —
                # শুধু ফোনটাই নেওয়া হয়, বাকিটা প্রশ্ন হিসেবে সামলানো হয়
                if parsed.get("phone") and not draft.data.get("phone"):
                    draft.data["phone"] = parsed["phone"]
                    draft.missing = draft.missing_details()
            elif draft.current_step == "quantity":
                m = re.match(r"^\s*(\d{1,2})\s*(টা|টি|পিস)?\b", text)
                if m and 1 <= int(m.group(1)) <= 20:
                    draft.feed(m.group(1))
            return _answer_side_question(
                kind, text, draft, wa_id, wa_client, products,
                shop_ctx, shop_name, history)
        reply, _state = draft.feed(text)
        return reply

    if key in AWAITING_PRODUCT and _side_question_kind(text):
        # প্রোডাক্ট বাছাইয়ের অপেক্ষায় প্রশ্ন — উত্তর দিয়ে আবার নাম চাওয়া,
        # অর্ডারের ইচ্ছাটা হারিয়ে যাবে না
        kind = _side_question_kind(text)
        if kind == "image":
            product = (find_product_by_text(text, products)
                       or product_from_history(history, products))
            answer = (_send_product_image(wa_id, product, wa_client) if product
                      else "কোন প্রোডাক্টের ছবি দেখতে চান, নামটি লিখুন।")
        else:
            answer = generate_reply(
                text, products, shop_name,
                knowledge_text=shop_ctx.knowledge_text,
                delivery_inside_dhaka=shop_ctx.delivery_inside_dhaka,
                delivery_outside_dhaka=shop_ctx.delivery_outside_dhaka,
                history=history)["reply"]
        return answer + "\n\nকোন প্রোডাক্টটি অর্ডার করতে চান, নামটি লিখুন।"

    if key in AWAITING_PRODUCT:
        # অর্ডারের জন্য প্রোডাক্ট বাছাইয়ের উত্তর — নাম দিলেই চলবে (যেমন "টি-শার্ট")
        if detect_intent(text) in ("unknown", "order"):
            product = find_product_by_text(text, products)
            if not product:
                # তালিকার নাম ক্যাশের প্রথম ১০টায় না থাকলেও ওয়েবসাইটে খুঁজে অর্ডার শুরু
                searched = website_catalog.search_website_products(text, catalogue_url)
                if searched:
                    product = find_product_by_text(text, searched) or searched[0]
            if product:
                AWAITING_PRODUCT.discard(key)
                ACTIVE_DRAFTS[key] = OrderDraft(product)
                return f"অবশ্যই! {product['name_bn']}-এর অর্ডার নিচ্ছি। " + ACTIVE_DRAFTS[key].next_question()
        AWAITING_PRODUCT.discard(key)
        # অন্য কিছু জানতে চাইলে (দাম/ডেলিভারি/...) — সাধারণভাবে উত্তর দেওয়া হবে

    # ছবি চাইলে — নামে বা আগের কথায় প্রোডাক্ট থাকলে ছবিটাই পাঠানো হয়
    if _is_image_request(text):
        product = (find_product_by_text(text, products)
                   or product_from_history(history, products))
        if not product:
            searched = website_catalog.search_website_products(text, catalogue_url)
            if searched:
                product = find_product_by_text(text, searched) or searched[0]
        if product:
            return (_send_product_image(wa_id, product, wa_client)
                    + f" {product['name_bn']} — দাম {product['price']:.0f} টাকা।"
                    + " অর্ডার করতে চাইলে 'অর্ডার করতে চাই' লিখুন।")

    result = generate_reply(text, products, shop_name,
                            knowledge_text=shop_ctx.knowledge_text,
                            delivery_inside_dhaka=shop_ctx.delivery_inside_dhaka,
                            delivery_outside_dhaka=shop_ctx.delivery_outside_dhaka,
                            history=history)
    _has_bengali = any("\u0980" <= ch <= "\u09ff" for ch in text)
    if result["intent"] in ("price", "stock", "order") and (_has_bengali or not result["product"]):
        # বানান/ভাষার কারণে মিল না পেলে Gemini দিয়ে নাম+শক্তি বের করে আবার খোঁজা
        normalized = _normalize_query_with_gemini(text)
        if normalized and normalized.lower() not in text.lower():
            searched = website_catalog.search_website_products(normalized, catalogue_url)
            combined = searched + [p for p in products
                                   if p.get("sku") not in {x.get("sku") for x in searched}]
            retry = generate_reply(normalized + " আছে?", combined, shop_name,
                                   knowledge_text=shop_ctx.knowledge_text,
                                   delivery_inside_dhaka=shop_ctx.delivery_inside_dhaka,
                                   delivery_outside_dhaka=shop_ctx.delivery_outside_dhaka,
                                   history=history)
            if retry["product"] and not result["product"]:
                result = retry
    if result["intent"] in ("price", "stock", "order"):
        # ক্যাশের প্রথম ১০টায় দুর্বল মিল থাকলেও সাইটে আরও ভালো মিল থাকতে পারে
        # (যেমন ক্যাশের "Electric Grinder" বনাম সাইটের "Prestige Electric Grinder",
        # বা "mini" মিলিয়ে "Digital Mini Weighing Scale") — ওয়েবসাইটে আরও
        # শব্দ দিয়ে খুঁজে একসঙ্গে র‍্যাংক করা হয়, তাই সঠিক প্রোডাক্টটাই আসে
        searched = website_catalog.search_website_products(text, catalogue_url)
        if searched:
            seen = set()
            combined = []
            for p in searched + products:
                if p.get("sku") not in seen:
                    seen.add(p.get("sku"))
                    combined.append(p)
            result = generate_reply(text, combined, shop_name,
                                    knowledge_text=shop_ctx.knowledge_text,
                                    delivery_inside_dhaka=shop_ctx.delivery_inside_dhaka,
                                    delivery_outside_dhaka=shop_ctx.delivery_outside_dhaka,
                                    history=history)
    if result["intent"] == "order" and result["product"]:
        ACTIVE_DRAFTS[key] = OrderDraft(result["product"])
        return result["reply"] + " " + ACTIVE_DRAFTS[key].next_question()
    if result["intent"] == "order" and not result["product"]:
        # প্রোডাক্টের নাম জানা নেই — পরের মেসেজে নাম এলেই অর্ডার শুরু হবে
        AWAITING_PRODUCT.add(key)
    return result["reply"]

def handle_image(wa_id: str, image_bytes: bytes, filename: str = "",
                 wa_client: WhatsAppClient | None = None) -> str:
    # কী থাকলে আসল Vision, না থাকলে Mock (ফাইলের নামে মেলায়)
    provider = get_vision_provider(api_key=settings.OPENAI_API_KEY,
                                   model=settings.VISION_MODEL,
                                   gemini_key=settings.GEMINI_API_KEY,
                                   gemini_model=settings.GEMINI_MODEL)
    result = provider.match(image_bytes, filename)
    return reply_for_image(result, SAMPLE_PRODUCTS)

def handle_voice(wa_id: str, audio_bytes: bytes, filename: str = "",
                 preset_text: str = "", wa_client: WhatsAppClient | None = None,
                 shop_ctx=None) -> str:
    """ভয়েস শুনে টেক্সটে উত্তর — ভয়েস রিপ্লাই পাঠানো হয় না।"""
    # কী থাকলে আসল Whisper, না থাকলে Mock (preset_text থাকলে সেটাই)
    provider = get_stt_provider(api_key=settings.OPENAI_API_KEY,
                                preset_text=preset_text,
                                model=settings.STT_MODEL,
                                gemini_key=settings.GEMINI_API_KEY,
                                gemini_model=settings.GEMINI_MODEL)
    transcript = provider.transcribe(audio_bytes, filename)
    if not transcript.ok or not transcript.text.strip():
        return ("আপনার ভয়েসটি স্পষ্ট শোনা যায়নি। অনুগ্রহ করে আবার বলবেন, "
                "অথবা টাইপ করে লিখবেন।")
    return handle_text(wa_id, transcript.text, wa_client, shop_ctx=shop_ctx)

def handle_incoming(wa_id: str, msg_type: str, body: str = "",
                    media_bytes: bytes = b"", filename: str = "",
                    preset_voice_text: str = "",
                    wa_client: WhatsAppClient | None = None,
                    shop_ctx=None) -> str:
    """Webhook হ্যান্ডলারের মূল এন্ট্রি — টেক্সট উত্তর ফেরত দেয়।

    দোকান hold/inactive হলে খালি "" — webhook তখন কোনো উত্তর পাঠায় না।
    wa_client দিলে প্রোডাক্টের ছবি সরাসরি WhatsApp-এ পাঠানো যায়।
    """
    shop_ctx = shop_ctx or get_bot_shop_context()
    # Hold / Pause Bot / WhatsApp সুইচ বন্ধ = চুপ; ব্যবসার সময়ের
    # বাইরে = সেট করা বার্তা (AI উত্তর নয়)
    decision, outside_message = shop_ctx.gate_decision("whatsapp")
    if decision == "silent":
        return ""
    if decision == "outside_hours":
        return outside_message
    if msg_type == "image":
        return handle_image(wa_id, media_bytes, filename, wa_client)
    if msg_type in ("audio", "voice"):
        return handle_voice(wa_id, media_bytes, filename,
                            preset_text=preset_voice_text, wa_client=wa_client,
                            shop_ctx=shop_ctx)
    return handle_text(wa_id, body or "", wa_client, shop_ctx=shop_ctx)
