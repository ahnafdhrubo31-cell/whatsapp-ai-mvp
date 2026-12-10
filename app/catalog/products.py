"""নমুনা ক্যাটালগ — বাংলাদেশি অনলাইন শপের ৫টি প্রোডাক্ট (ট্রায়ালের জন্য)।"""
import math
import re

from app.config import settings

SAMPLE_PRODUCTS = [
    {"sku": "PNJ-001", "name": "Cotton Panjabi - White", "name_bn": "সুতি পাঞ্জাবি - সাদা",
     "price": 1250, "stock": 24, "variants": "M,L,XL | সাদা,নীল"},
    {"sku": "SHR-002", "name": "Premium T-Shirt", "name_bn": "প্রিমিয়াম টি-শার্ট",
     "price": 650, "stock": 40, "variants": "M,L,XL | কালো,সাদা,লাল"},
    {"sku": "SHOE-003", "name": "Casual Sneakers", "name_bn": "ক্যাজুয়াল স্নিকার্স",
     "price": 1850, "stock": 12, "variants": "40,41,42,43 | সাদা,কালো"},
    {"sku": "BG-004", "name": "Leather Handbag", "name_bn": "লেদার হ্যান্ডব্যাগ",
     "price": 1450, "stock": 8, "variants": "বাদামি,কালো"},
    {"sku": "WCH-005", "name": "Analog Watch", "name_bn": "অ্যানালগ ঘড়ি",
     "price": 2200, "stock": 15, "variants": "সিলভার,গোল্ড"},
]

def delivery_charge(address: str) -> int:
    """ঢাকার ভেতরে ৬০, বাইরে ১২০ — ঠিকানায় 'ঢাকা' থাকলে ভেতরে ধরা হয়।"""
    addr = (address or "").lower()
    if "dhaka" in addr or "ঢাকা" in addr:
        return settings.DELIVERY_DHAKA
    return settings.DELIVERY_OUTSIDE_DHAKA

# দাম/স্টক/অর্ডারের প্রশ্নে প্রোডাক্টের নাম ছাড়া বাকি শব্দ —
# খোঁজার শব্দ বের করার সময় এগুলো বাদ যায় (website.py-ও এটাই ব্যবহার করে)
QUERY_STOP_WORDS = frozenset({
    "দাম", "কত", "price", "dam", "koto", "প্রাইস",
    "স্টক", "stock", "আছে", "ase", "available",
    "অর্ডার", "order", "করতে", "চাই", "কিনতে", "নিতে", "kinte", "chai",
    "কি", "কী", "আপনাদের", "কাছে", "তোমাদের", "আমাদের", "দেন", "দেখাও",
    "এর", "এটা", "ওটা", "কোন", "কোনো", "টা", "টি",
})

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_WORD_SPLIT = re.compile(r"[^\w\u0980-\u09FF]+")


def extract_query_words(text: str) -> list:
    """মেসেজ থেকে খোঁজার শব্দ — ছোট/অপ্রাসঙ্গিক শব্দ বাদ, ক্রম ঠিক থাকে।"""
    words = _WORD_SPLIT.split((text or "").translate(_BN_DIGITS).lower())
    out = []
    for w in words:
        if len(w) < 3 or w in QUERY_STOP_WORDS or w in out:
            continue
        out.append(w)
    return out


def _product_text(product) -> str:
    """মেলানোর জন্য প্রোডাক্টের সব নাম — ছোট হাতের, একটাই স্ট্রিং।"""
    parts = [product.get("sku") or "", product.get("name") or "",
             product.get("name_bn") or "", product.get("brand") or "",
             product.get("category") or ""]
    return " ".join(p for p in parts if p).lower()


def _product_tokens(product_text: str) -> list:
    return [w for w in _WORD_SPLIT.split(product_text) if len(w) >= 3]


def _word_matches(query_word: str, product_text: str, product_tokens) -> bool:
    """একটা খোঁজার শব্দ প্রোডাক্টের সঙ্গে মেলে কি না।

    মেলে যদি: শব্দটা (বা তার স্টেম, যেমন 'মধুর'->'মধু') প্রোডাক্টের
    নামে থাকে; অথবা প্রোডাক্টের নামের একটা শব্দ খোঁজার শব্দের ভেতরে
    থাকে (নামের 'multi' খোঁজার 'multinational'-এর ভেতরে)।
    """
    if query_word in product_text:
        return True
    if len(query_word) >= 4 and query_word[:-1] in product_text:
        return True
    return any(tok in query_word for tok in product_tokens)


def _ranked_with_scores(text: str, products):
    """মেলা প্রোডাক্ট স্কোরসহ, সেরা মিল আগে।

    স্কোর (কয়টা শব্দ মিলেছে, মিলে যাওয়া শব্দগুলোর বিরলতা):
    বেশি শব্দ মিললে আগে; সমান হলে বিরল/নির্দিষ্ট শব্দে
    (যেমন 'grinder', 'cooker') মিললে আগে — 'prestige'/'electric'-এর
    মতো সাধারণ শব্দ অনেক প্রোডাক্টেই থাকে, তাই ওগুলোর ওজন কম।
    সমান স্কোরে ক্যাটালগের ক্রমই থাকে। একটাও শব্দ না মিললে বাদ।
    """
    query_words = extract_query_words(text)
    if not query_words or not products:
        return []
    prepared = []
    seen_skus = set()
    for p in products:
        # একই প্রোডাক্ট দুবার এলে (ওয়েবসাইট সার্চ + ক্যাশ) একবারই ধরা হয়
        if p.get("sku") in seen_skus:
            continue
        seen_skus.add(p.get("sku"))
        t = _product_text(p)
        prepared.append((p, t, _product_tokens(t)))
    matched = []
    for p, t, toks in prepared:
        hits = [w for w in query_words if _word_matches(w, t, toks)]
        if hits:
            matched.append((p, hits))
    if not matched:
        return []
    n = len(matched)
    idf = {}
    for w in query_words:
        df = sum(1 for _, hits in matched if w in hits)
        idf[w] = math.log(n / df) if df else 0.0
    scored = []
    for p, hits in matched:
        score = (len(hits), round(sum(idf[w] for w in hits), 6))
        scored.append((score, p))
    scored.sort(key=lambda s: s[0], reverse=True)
    return scored


def rank_products_by_text(text: str, products):
    """নাম/SKU দিয়ে মেলা সব প্রোডাক্ট — সেরা মিল আগে।"""
    return [p for _, p in _ranked_with_scores(text, products)]


def top_products_by_text(text: str, products):
    """সেরা স্কোরের প্রোডাক্টগুলোই — একই স্কোরে সবাই, বাকিরা বাদ।

    যেমন 'Prestige multinational mini cooker'-তে শুধু কুকারগুলোই
    সেরা স্কোর পায় — 'Prestige' মিললেও স্লাইসার বাদ যায়।
    """
    ranked = _ranked_with_scores(text, products)
    if not ranked:
        return []
    best = ranked[0][0]
    return [p for s, p in ranked if s == best]


def find_products_by_text(text: str, products):
    """নাম/SKU দিয়ে মেলা সব প্রোডাক্ট — সেরা মিল আগে।

    আগের নিয়মে যেকোনো একটা শব্দ মিললেই হতো আর ক্যাটালগের প্রথম
    মিলটাই আসত (তাই 'Prestige' মিলিয়ে স্লাইসার আসত কুকারের বদলে)।
    এখন র‍্যাংক অনুযায়ী সাজানো থাকে।
    """
    return rank_products_by_text(text, products)


def find_product_by_text(text: str, products):
    """নাম/SKU দিয়ে প্রোডাক্ট খোঁজা — বাংলা, ইংরেজি, বাংলিশ সবই চলে.

    সেরা মিলটাই ফেরত যায় (অর্ডার/একক উত্তরে সেটাই লাগে)।
    """
    ranked = rank_products_by_text(text, products)
    return ranked[0] if ranked else None
