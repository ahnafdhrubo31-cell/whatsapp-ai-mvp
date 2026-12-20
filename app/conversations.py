"""কথোপকথন পরিচালনা — Webhook থেকে আসা মেসেজকে এক জায়গায় রাউট করা।

ফ্লো: টেক্সট -> অর্ডার চলছে? -> রিপ্লাই ইঞ্জিন
      ছবি -> Vision -> ক্যাটালগ মেলানো
      ভয়েস -> STT -> টেক্সট হিসেবে প্রসেস -> উত্তর টেক্সটে
কাস্টমার উত্তর দিলেই ফলোআপ বন্ধ হয় (স্টপ-নিয়ম)।
"""
from datetime import datetime
import secrets

from app import models
from app.ai.reply_engine import detect_intent, generate_reply, is_opt_out, normalize_bengali_digits
from app.ai.speech import get_stt_provider
from app.ai.vision import get_vision_provider, reply_for_image
from app.catalog import website as website_catalog
from app.catalog.products import SAMPLE_PRODUCTS, find_product_by_text
from app.config import settings
from app.database import SessionLocal
from app.orders.service import OrderDraft, is_cancel, is_confirm
from app.shop_context import get_bot_shop_context
from app.whatsapp.client import WhatsAppClient

# চলমান অর্ডারের খসড়া — MVP-তে ইন-মেমরি (পরে DB/Redis-এ নেওয়া যাবে)
ACTIVE_DRAFTS: dict[str, OrderDraft] = {}
# অর্ডার করতে চায় কিন্তু প্রোডাক্টের নাম এখনো বলেনি — পরের মেসেজে নাম এলেই অর্ডার শুরু
AWAITING_PRODUCT: set[str] = set()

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


def handle_text(wa_id: str, text: str, wa_client: WhatsAppClient | None = None) -> str:
    wa_client = wa_client or WhatsAppClient()
    # ড্যাশবোর্ডের সেটিংস: admin shop-এর ওয়েবসাইট URL থাকলে ক্যাটালগ
    # সেখান থেকেই (env CATALOGUE_URL তখন চলবে না), নলেজ বেসও সেখান থেকে
    shop_ctx = get_bot_shop_context()
    if not shop_ctx.is_active:
        return ""  # দোকান hold/inactive — বট চুপ থাকবে, উত্তর পাঠানো হবে না
    catalogue_url = shop_ctx.catalogue_url
    shop_name = shop_ctx.shop_name or settings.SHOP_NAME
    # আসল প্রোডাক্ট ওয়েবসাইট থেকে (URL-ভিত্তিক ক্যাশ) — সাইট ডাউন থাকলে নমুনা
    products = website_catalog.get_products(catalogue_url)
    # বাংলা সংখ্যা (০-৯) আগেই ইংরেজিতে বদলে নেওয়া — ফোন, পরিমাণ, সব যাচাইয়ে কাজ করে
    text = normalize_bengali_digits(text or "")

    if is_opt_out(text):
        AWAITING_PRODUCT.discard(wa_id)
        return "ঠিক আছে, আর ফলোআপ মেসেজ পাঠাব না। প্রয়োজনে আপনি যেকোনো সময় লিখতে পারেন।"

    draft = ACTIVE_DRAFTS.get(wa_id)
    if draft:
        if is_cancel(text):
            del ACTIVE_DRAFTS[wa_id]
            AWAITING_PRODUCT.discard(wa_id)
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
                        order_no=order_no, customer_wa_id=wa_id,
                        customer_name=d.get("name", ""), phone=d.get("phone", ""),
                        address=d.get("address", ""), product_sku=d.get("product_sku", ""),
                        product_name=d.get("product_name", ""), variant=d.get("variant", ""),
                        quantity=tot["quantity"], unit_price=tot["unit_price"],
                        delivery_charge=tot["delivery_charge"], total=tot["total"],
                        status="CONFIRMED", payment_method="COD",
                        confirmed_at=datetime.utcnow()))
                    # অর্ডার করলে ওই কাস্টমারের ফলোআপ বন্ধ
                    db.query(models.FollowUp).filter(
                        models.FollowUp.customer_wa_id == wa_id,
                        models.FollowUp.status == "scheduled").update(
                        {"status": "stopped", "stop_reason": "ordered"})
                    db.commit()
                except Exception:
                    db.rollback()
                finally:
                    db.close()
                del ACTIVE_DRAFTS[wa_id]
                return (f"অর্ডার কনফার্ম হয়েছে! অর্ডার নম্বর: {order_no}\n"
                        f"মোট {tot['total']:.0f} টাকা (ক্যাশ অন ডেলিভারি)। "
                        f"Steadfast-এ পাঠানোর পর ট্র্যাকিং জানিয়ে দেওয়া হবে। ধন্যবাদ!")
            # কনফার্ম না হলে আবার কনফার্মেশন দেখানো
            return draft.confirmation_text() + "\n\nকনফার্ম করতে 'কনফার্ম' লিখুন।"
        reply, _state = draft.feed(text)
        return reply

    if wa_id in AWAITING_PRODUCT:
        # অর্ডারের জন্য প্রোডাক্ট বাছাইয়ের উত্তর — নাম দিলেই চলবে (যেমন "টি-শার্ট")
        if detect_intent(text) in ("unknown", "order"):
            product = find_product_by_text(text, products)
            if not product:
                # তালিকার নাম ক্যাশের প্রথম ১০টায় না থাকলেও ওয়েবসাইটে খুঁজে অর্ডার শুরু
                searched = website_catalog.search_website_products(text, catalogue_url)
                if searched:
                    product = find_product_by_text(text, searched) or searched[0]
            if product:
                AWAITING_PRODUCT.discard(wa_id)
                ACTIVE_DRAFTS[wa_id] = OrderDraft(product)
                return f"অবশ্যই! {product['name_bn']}-এর অর্ডার নিচ্ছি। " + ACTIVE_DRAFTS[wa_id].next_question()
        AWAITING_PRODUCT.discard(wa_id)
        # অন্য কিছু জানতে চাইলে (দাম/ডেলিভারি/...) — সাধারণভাবে উত্তর দেওয়া হবে

    result = generate_reply(text, products, shop_name,
                            knowledge_text=shop_ctx.knowledge_text,
                            delivery_inside_dhaka=shop_ctx.delivery_inside_dhaka,
                            delivery_outside_dhaka=shop_ctx.delivery_outside_dhaka)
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
                                   delivery_outside_dhaka=shop_ctx.delivery_outside_dhaka)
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
                                    delivery_outside_dhaka=shop_ctx.delivery_outside_dhaka)
    if result["intent"] == "order" and result["product"]:
        ACTIVE_DRAFTS[wa_id] = OrderDraft(result["product"])
        return result["reply"] + " " + ACTIVE_DRAFTS[wa_id].next_question()
    if result["intent"] == "order" and not result["product"]:
        # প্রোডাক্টের নাম জানা নেই — পরের মেসেজে নাম এলেই অর্ডার শুরু হবে
        AWAITING_PRODUCT.add(wa_id)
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
                 preset_text: str = "", wa_client: WhatsAppClient | None = None) -> str:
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
    return handle_text(wa_id, transcript.text, wa_client)

def handle_incoming(wa_id: str, msg_type: str, body: str = "",
                    media_bytes: bytes = b"", filename: str = "",
                    preset_voice_text: str = "") -> str:
    """Webhook হ্যান্ডলারের মূল এন্ট্রি — টেক্সট উত্তর ফেরত দেয়।

    দোকান hold/inactive হলে খালি "" — webhook তখন কোনো উত্তর পাঠায় না।
    """
    if not get_bot_shop_context().is_active:
        return ""
    if msg_type == "image":
        return handle_image(wa_id, media_bytes, filename)
    if msg_type in ("audio", "voice"):
        return handle_voice(wa_id, media_bytes, filename, preset_text=preset_voice_text)
    return handle_text(wa_id, body or "")
