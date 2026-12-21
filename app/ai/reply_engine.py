"""AI রিপ্লাই ইঞ্জিন — কী না থাকলে অনুমান করে বলবে না, হ্যান্ডওভার করবে (প্ল্যান §৮)।

নিয়ম: দাম/স্টক/ডেলিভারি/অর্ডার/মানুষ — এগুলো রুল ইঞ্জিনই ঠিক করে
(দাম-মোট কখনো LLM-এর হাতে যায় না)। শুধু অজানা / খোলা প্রশ্নে,
OPENAI_API_KEY থাকলে, ক্যাটালগ কনটেক্সটসহ LLM ব্যবহার করা হয়;
LLM ব্যর্থ হলে রুল ইঞ্জিনের হ্যান্ডওভার উত্তর দেওয়া হয়।
"""
import re
from app.catalog.products import (_match_quality, _product_text,
                                  _product_tokens, _query_concepts,
                                  find_product_by_text,
                                  partial_products_by_text)
from app.config import settings

# দাম/স্টকের প্রশ্নে একসঙ্গে সর্বোচ্চ কয়টা মিল দেখানো হবে
MAX_MATCHES_LISTED = 8

# বাংলা সংখ্যা -> ইংরেজি সংখ্যা (গ্রাহক ফোন/পরিমাণ বাংলায় লিখলেও চলবে)
BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

def normalize_bengali_digits(text: str) -> str:
    """বাংলা সংখ্যা (০-৯) ইংরেজি সংখ্যায় (0-9) বদলে দেওয়া।"""
    return (text or "").translate(BN_DIGITS)

GREETINGS = ("hi", "hello", "hey", "সালাম", "আসসালামু", "হ্যালো", "হাই")
ORDER_WORDS = ("অর্ডার", "order", "কিনতে চাই", "নিতে চাই", "kinte chai", "nite chai")
PRICE_WORDS = ("দাম", "price", "কত", "koto", "dam", "প্রাইস")
STOCK_WORDS = ("স্টক", "stock", "আছে", "ase", "available")
# সব প্রোডাক্টের তালিকা চাওয়া — দাম/স্টক যাচাইয়ের আগেই ধরা হয়,
# কারণ "কি কি প্রোডাক্ট আছে?"-তে "আছে" থাকলেও সেটা তালিকার প্রশ্ন
LIST_WORDS = ("কি কি প্রোডাক্ট আছে", "কি কি প্রোডাক্ট", "কি কি আছে",
              "সব প্রোডাক্ট", "প্রোডাক্ট লিস্ট", "প্রোডাক্টগুলো", "প্রোডাক্ট গুলো",
              "ক্যাটালগ", "কি কি পাওয়া যায়", "আপনাদের কাছে কি", "তোমাদের কাছে কি",
              "সবগুলো প্রোডাক্ট", "product list", "what products",
              "show all products", "catalogue", "catalog")
DELIVERY_WORDS = ("ডেলিভারি", "delivery", "পাঠাতে", "কুরিয়ার", "courier", "cod", "ক্যাশ অন")
STATUS_WORDS = ("অর্ডার কোথায়", "order status", "ট্র্যাক", "track", "পার্সেল", "parcel")
HUMAN_WORDS = ("মানুষ", "human", "agent", "এজেন্ট", "কল", "ফোনে কথা")
NO_WORDS = ("লাগবে না", "না", "no", "lagbe na", "আর মেসেজ", "stop")

def detect_intent(text: str) -> str:
    t = (text or "").lower().strip()
    if any(w in t for w in HUMAN_WORDS):
        return "human"
    if any(w in t for w in LIST_WORDS):
        return "list"
    if any(w in t for w in STATUS_WORDS):
        return "order_status"
    if any(w in t for w in DELIVERY_WORDS):
        return "delivery"
    if any(w in t for w in ORDER_WORDS):
        return "order"
    if any(w in t for w in PRICE_WORDS):
        return "price"
    if any(w in t for w in STOCK_WORDS):
        return "stock"
    if any(w in t for w in GREETINGS):
        return "greeting"
    return "unknown"

def is_opt_out(text: str) -> bool:
    t = (text or "").lower()
    return ("আর মেসেজ" in t or "stop" in t or "লাগবে না" in t
            or "মেসেজ দেবেন না" in t or "unsubscribe" in t)

_BN_NUMERALS = "০১২৩৪৫৬৭৮৯"

def _bn_num(n: int) -> str:
    """তালিকার নম্বর বাংলায় (১, ২, ৩...)।"""
    return "".join(_BN_NUMERALS[int(d)] for d in str(n))

def _real_example_names(products, count: int = 3) -> list:
    """আসল ক্যাটালগের (ওয়েবসাইটের) প্রোডাক্টের নাম — নমুনা কখনো নয়।

    সাইট ডাউন থাকলে products নমুনা ক্যাটালগ হয় — তখন উদাহরণ দেওয়া
    হয় না, যাতে নমুনার নাম (পাঞ্জাবি/টি-শার্ট/ঘড়ি) গ্রাহকের কাছে না যায়।
    """
    return [p["name_bn"] for p in products
            if str(p.get("sku", "")).startswith("WEB-")][:count]


def _ask_product_name(products, base: str) -> str:
    """প্রোডাক্ট না পেলে নাম জিজ্ঞেস — আসল ক্যাটালগের উদাহরণসহ (যদি থাকে)।"""
    examples = _real_example_names(products)
    if examples:
        return base + f" যেমন: {', '.join(examples)}।"
    return base


def stock_label(product, single: bool = False) -> str:
    """স্টকের লেখা — অজানা (ক্রল করা) হলে তালিকায় কিছুই নয়,
    একক উত্তরে 'যাচাই করে জানাচ্ছি'; জানা 0 হলেই শুধু 'স্টক শেষ'।"""
    stock = product.get("stock")
    if stock is None or not product.get("stock_known", True):
        return "স্টক যাচাই করে জানাচ্ছি।" if single else ""
    if stock > 0:
        return f"স্টকে আছে ({stock}টি)।" if single else f"স্টকে {stock}টি"
    return "এই মুহূর্তে স্টক শেষ।" if single else "স্টক শেষ"


def format_product_list(products) -> str:
    """ক্যাটালগের সব প্রোডাক্ট নাম + আসল দামসহ তালিকা।

    products প্যারামিটার থেকেই বানানো হয় (আলাদা তালিকা হার্ডকোড করা হয় না),
    তাই ওয়েবসাইটের প্রোডাক্ট যুক্ত হলে তালিকাও নিজে নিজে সেখান থেকেই আসবে।
    দামের ফরম্যাট দামের উত্তরের মতোই (যেমন: 1250 টাকা) — অনুমান নয়, ক্যাটালগের দাম।
    """
    if not products:
        return "এই মুহূর্তে প্রোডাক্টের তালিকা পাওয়া যাচ্ছে না। কিছুক্ষণ পর আবার জানাবেন।"
    lines = ["আমাদের কাছে এই প্রোডাক্টগুলো আছে:"]
    for i, p in enumerate(products, 1):
        lines.append(f"{_bn_num(i)}. {p['name_bn']} — {p['price']:.0f} টাকা")
    lines.append("কোনোটার দাম বা বিস্তারিত জানতে চাইলে নামটা লিখুন।")
    return "\n".join(lines)

def format_matches_list(matches) -> str:
    """দাম/স্টকের প্রশ্নে মিলে যাওয়া প্রোডাক্টগুলোর ছোট তালিকা।

    প্রতিটা লাইনে নাম — দাম — স্টক। ৮টার বেশি মিললে প্রথম ৮টা দেখিয়ে
    বাকিগুলোর জন্য সাইজ/ধরন জানতে বলা হয়, যাতে গ্রাহক বেছে নিতে পারে।
    """
    shown = matches[:MAX_MATCHES_LISTED]
    lines = ["এই প্রোডাক্টগুলো আছে:"]
    for i, p in enumerate(shown, 1):
        stock_txt = stock_label(p)
        suffix = f" ({stock_txt})" if stock_txt else ""
        lines.append(f"{_bn_num(i)}. {p['name_bn']} — {p['price']:.0f} টাকা{suffix}")
    if len(matches) > MAX_MATCHES_LISTED:
        lines.append(
            f"আরও {_bn_num(len(matches) - MAX_MATCHES_LISTED)}টি আছে। "
            "সাইজ বা ধরনটা জানালে (যেমন ১কেজি, ৫০০গ্রাম) সেগুলোর দামও জানিয়ে দেবো।")
    lines.append("কোনটা চান, নামটা লিখুন।")
    return "\n".join(lines)

def product_from_history(history, products):
    """আগের কথোপকথনে কোন প্রোডাক্ট নিয়ে কথা হচ্ছিল — শেষ উল্লেখটাই।

    "এটার দাম কত?" জাতীয় প্রশ্নে প্রোডাক্টের নাম থাকে না; তখন শেষ
    কাস্টমার/বট মেসেজে উল্লেখ করা প্রোডাক্টটাই ধরা হয়।
    """
    for msg in reversed(history or []):
        found = find_product_by_text(str(msg.get("content") or ""), products)
        if found:
            return found
    return None


def generate_reply(text: str, products, shop_name: str = "ধ্রুব শপ",
                   knowledge_text: str = "",
                   delivery_inside_dhaka=None,
                   delivery_outside_dhaka=None,
                   history=None, context_note: str = "") -> dict:
    """রিটার্ন: {"reply": str, "intent": str, "product": dict|None, "handoff": bool}

    history: শেষ ~১০ মেসেজ [{"role": "user"/"assistant", "content": ...}] —
    LLM উত্তরে প্রসঙ্গ মনে রাখতে, আর "এটার দাম কত?"-তে প্রোডাক্ট চিনতে।
    """
    intent = detect_intent(text)
    if intent == "unknown":
        # শুধু পণ্যের শব্দ বললেও ("চপার", "মিনি চপার") তালিকা দেখানো হয় —
        # তবে সব শব্দই কোনো না কোনো পণ্যে মিলতে হবে, নাহলে এটা খোলা প্রশ্ন
        concepts = [c for c in _query_concepts(text) if not c[1]]
        if 1 <= len(concepts) <= 4 and partial_products_by_text(text, products):
            all_tokens = [_product_tokens(_product_text(p))
                          for p in partial_products_by_text(text, products)]
            if all(any(_match_quality(f, toks) > 0
                       for f in forms for toks in all_tokens)
                   for forms, _ in concepts):
                intent = "stock"
    product = find_product_by_text(text, products)
    if not product and intent in ("price", "stock", "order"):
        product = product_from_history(history, products)

    if intent == "list":
        # নির্দিষ্ট প্রোডাক্টের দাম/স্টক জানতে চাইলে (যেমন "আপনাদের কাছে কি পাঞ্জাবি আছে?")
        # সেটার উত্তর দেওয়া — পুরো তালিকা নয়
        if product and any(w in (text or "").lower() for w in PRICE_WORDS + STOCK_WORDS):
            intent = "stock"
        else:
            return {"reply": format_product_list(products),
                    "intent": "list", "product": None, "handoff": False}
    if intent == "human":
        return {"reply": "অবশ্যই, আমাদের একজন এজেন্টের সঙ্গে যুক্ত করে দিচ্ছি। কিছুক্ষণের মধ্যে তিনি উত্তর দেবেন।",
                "intent": intent, "product": None, "handoff": True}
    if intent == "order_status":
        return {"reply": "আপনার অর্ডার নম্বরটি জানালে আমি সর্বশেষ অবস্থা ও ট্র্যাকিং জানিয়ে দিচ্ছি।",
                "intent": intent, "product": None, "handoff": False}
    if intent == "greeting":
        examples = _real_example_names(products, 1)
        example_txt = f" যেমন: {examples[0]} এর দাম কত?" if examples else ""
        return {"reply": f"আসসালামু আলাইকুম! {shop_name}-এ স্বাগতম। দাম, স্টক বা অর্ডার — যেকোনো বিষয়ে জিজ্ঞেস করুন।{example_txt}",
                "intent": intent, "product": None, "handoff": False}
    if intent in ("price", "stock"):
        # আংশিক শব্দেও তালিকা — 'চপার'/'মিনি' এক শব্দেই ওই শব্দের সব
        # পণ্য (বেশি শব্দ মেলা আগে, সর্বোচ্চ ৮টা দেখানো হয়); নির্দিষ্ট
        # পুরো নামে শুধু পুরো মেলা পণ্য, 'Prestige' মিললেই স্লাইসার নয়
        matches = partial_products_by_text(text, products)
        if not matches and product:
            matches = [product]  # "এটার দাম কত?" — আগের কথার প্রোডাক্ট
        if len(matches) > 1:
            # একই নামে অনেক প্রোডাক্ট (যেমন অনেক রকম মধু) — সবগুলোর তালিকা,
            # শুধু প্রথমটা বললে গ্রাহক বাকিগুলো জানতেই পারে না
            return {"reply": format_matches_list(matches),
                    "intent": intent, "product": matches[0], "handoff": False}
        if matches:
            product = matches[0]
            stock_txt = stock_label(product, single=True)
            # ওয়েবসাইটের প্রোডাক্টে সাইজ/কালার থাকে না — খালি থাকলে লাইনটাই বাদ
            variants_txt = f" সাইজ/কালার: {product['variants']}।" if product.get("variants") else ""
            return {"reply": f"{product['name_bn']} ({product['name']}) — দাম {product['price']:.0f} টাকা। {stock_txt}{variants_txt} অর্ডার করতে চাইলে 'অর্ডার করতে চাই' লিখুন।",
                    "intent": intent, "product": product, "handoff": False}
        # ভালো মিল নেই — ভুল পণ্য দেখানোর চেয়ে না পাওয়া বলা + বানান/মানুষ
        return {"reply": "দুঃখিত, এই নামে কোনো পণ্য খুঁজে পাইনি। নামের বানানটা যাচাই করে আবার লিখবেন? তবু না পেলে আমাদের এজেন্ট যাচাই করে জানাচ্ছেন।",
                "intent": intent, "product": None, "handoff": True}
    if intent == "delivery":
        inside = delivery_inside_dhaka if delivery_inside_dhaka is not None else settings.DELIVERY_DHAKA
        outside = delivery_outside_dhaka if delivery_outside_dhaka is not None else settings.DELIVERY_OUTSIDE_DHAKA
        return {"reply": f"ডেলিভারি চার্জ ঢাকার ভেতরে {inside:.0f} টাকা, ঢাকার বাইরে {outside:.0f} টাকা। ক্যাশ অন ডেলিভারি (COD) আছে। ঢাকার ভেতরে ১-২ দিন, বাইরে ২-৩ দিন লাগে।",
                "intent": intent, "product": None, "handoff": False}
    if intent == "order" and product:
        matches = partial_products_by_text(text, products)
        concepts = [c for c in _query_concepts(text) if not c[1]]
        if len(matches) > 1 and len(concepts) <= 2:
            # শুধু 'চপার নিতে চাই' — কোনটা, তালিকা দেখিয়ে জিজ্ঞেস করা হয়,
            # অনুমান করে একটার অর্ডার শুরু করা হয় না
            return {"reply": format_matches_list(matches),
                    "intent": intent, "product": None, "handoff": False}
        return {"reply": f"অবশ্যই! {product['name_bn']}-এর অর্ডার নিচ্ছি।",
                "intent": intent, "product": product, "handoff": False}
    if intent == "order":
        return {"reply": _ask_product_name(
                    products, "কোন প্রোডাক্টটি অর্ডার করতে চান, নামটি লিখুন।"),
                "intent": intent, "product": None, "handoff": False}
    # অজানা / খোলা প্রশ্ন: কী থাকলে LLM, না থাকলে বা ব্যর্থ হলে হ্যান্ডওভার
    if settings.has_llm:
        try:
            llm_reply = generate_with_llm(
                text, context="", products=products, shop_name=shop_name,
                knowledge_text=knowledge_text,
                delivery_inside_dhaka=delivery_inside_dhaka,
                delivery_outside_dhaka=delivery_outside_dhaka,
                history=history, context_note=context_note)
            return {"reply": llm_reply, "intent": "unknown",
                    "product": None, "handoff": False}
        except Exception:
            pass  # নিচে হ্যান্ডওভার উত্তরে পড়বে
    # অজানা প্রশ্নে অনুমান নয় — হ্যান্ডওভার
    return {"reply": "আপনার প্রশ্নটি আমি ঠিক বুঝতে পারিনি। আমাদের এজেন্ট যাচাই করে জানাচ্ছেন — কিছুক্ষণ অপেক্ষা করুন।",
            "intent": "unknown", "product": None, "handoff": True}

def generate_with_llm(text: str, context: str = "", products=None,
                      shop_name: str = "ধ্রুব শপ", knowledge_text: str = "",
                      delivery_inside_dhaka=None,
                      delivery_outside_dhaka=None,
                      history=None, context_note: str = "") -> str:
    """আসল LLM কল — ক্যাটালগ কনটেক্সটসহ। কী না থাকলে LLMError ওঠে।

    context দেওয়া থাকলে সেটাই ব্যবহৃত হয়, না থাকলে products থেকে
    ক্যাটালগ কনটেক্সট বানানো হয়। দাম/মোটের হিসাব এখানে করা হয় না —
    সেটা রুল ইঞ্জিনের কাজ, LLM শুধু খোলা প্রশ্নের উত্তর দেয়।
    """
    from app.ai.llm_client import (LLMClient, LLMError, build_catalog_context,
                                   knowledge_section)

    inside = delivery_inside_dhaka if delivery_inside_dhaka is not None else settings.DELIVERY_DHAKA
    outside = delivery_outside_dhaka if delivery_outside_dhaka is not None else settings.DELIVERY_OUTSIDE_DHAKA
    catalog = context or build_catalog_context(
        products or [], shop_name, delivery_dhaka=inside,
        delivery_outside=outside, knowledge_text=knowledge_text)
    if context_note:
        catalog = catalog + "\n\nবর্তমান অবস্থা: " + context_note
    if settings.GEMINI_API_KEY:
        from app.ai.gemini_client import GeminiClient
        return GeminiClient(api_key=settings.GEMINI_API_KEY,
                            model=settings.GEMINI_MODEL).chat_reply(
                                text, shop_name=shop_name, catalog_context=catalog,
                                knowledge_text=knowledge_text if context else "",
                                history=history)
    if not settings.OPENAI_API_KEY:
        raise LLMError(
            "GEMINI_API_KEY/OPENAI_API_KEY কোনোটাই সেট করা নেই — Render-এর "
            "Environment-এ বসান। কী কখনো চ্যাটে বা কোডে পাঠাবেন না।")
    if context and knowledge_text:
        section = knowledge_section(knowledge_text)
        if section.strip() not in catalog:
            catalog = catalog + section
    client = LLMClient(api_key=settings.OPENAI_API_KEY,
                       model=settings.LLM_MODEL)
    messages = [{"role": "system",
                 "content": _llm_system_prompt(shop_name) + "\n\n" + catalog}]
    for msg in (history or []):
        content = str(msg.get("content") or "").strip()
        if content:
            role = "assistant" if msg.get("role") == "assistant" else "user"
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": text})
    return client.chat(messages)


def _llm_system_prompt(shop_name: str) -> str:
    from app.ai.llm_client import SYSTEM_PROMPT_TEMPLATE
    return SYSTEM_PROMPT_TEMPLATE.format(shop=shop_name)

def extract_phone(text: str):
    """বাংলাদেশি মোবাইল: 01XXXXXXXXX (১১ ডিজিট)। বাংলা সংখ্যাতেও চলে।"""
    t = normalize_bengali_digits(text or "").replace(" ", "").replace("-", "")
    m = re.search(r"(?:\+?88)?01[3-9]\d{8}", t)
    return m.group(0)[-11:] if m else None
