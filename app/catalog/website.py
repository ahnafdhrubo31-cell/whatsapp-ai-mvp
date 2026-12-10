"""ওয়েবসাইটের আসল প্রোডাক্ট — Kopotakkho Mart (kopotakkhomart.com)।

লাইভ এন্ডপয়েন্ট: GET /wa-products?q=<খোঁজ> — JSON অ্যারে, সর্বোচ্চ ১০টি,
নাম অনুযায়ী সাজানো। /api/* পথগুলো এই সাইটে 404 দেয়, তাই শুধু /wa-products
ব্যবহার করা হয়। সাইট ডাউন থাকলে, খালি উত্তর এলে বা ভুল ডেটা এলে নমুনা
ক্যাটালগ (SAMPLE_PRODUCTS) ব্যবহৃত হয় — বট কখনো চুপ করে যাবে না।
তালিকা ~৫ মিনিট ক্যাশে থাকে, তাই প্রতিটা মেসেজে সাইটে কল যায় না।
"""
import re
import time

import httpx

from app.catalog.products import QUERY_STOP_WORDS, SAMPLE_PRODUCTS
from app.config import settings

CACHE_TTL_SECONDS = 300  # ৫ মিনিট

# পরীক্ষায় বদলানো যায় — আসল কোডে httpx.get-ই চলে
http_get = httpx.get

_cache: dict[str, tuple[float, list]] = {}

# দাম/স্টক/অর্ডারের প্রশ্নে প্রোডাক্টের নাম ছাড়া বাকি শব্দ —
# ওয়েবসাইটে খোঁজার সময় এগুলো বাদ যায় (products.py-এর QUERY_STOP_WORDS)
_STOP_WORDS = QUERY_STOP_WORDS


def map_website_product(item: dict) -> dict | None:
    """ওয়েবসাইটের JSON আইটেম -> অ্যাপের প্রোডাক্ট আকার।

    ওয়েবসাইটের আইটেম: {"id", "name", "brand" (null হতে পারে), "category",
    "price" (আসল দাম), "mrp" (পুরনো দাম), "stock", "in_stock"}।
    অ্যাপের আকার: {"sku", "name", "name_bn", "price", "stock", "variants"}।
    নাম বা দাম না থাকলে None (ওই আইটেম বাদ যাবে)।
    """
    if not isinstance(item, dict):
        return None
    name = (item.get("name") or "").strip()
    if not name:
        return None
    try:
        price = float(item.get("price"))
    except (TypeError, ValueError):
        return None
    try:
        stock = int(item.get("stock") or 0)
    except (TypeError, ValueError):
        stock = 0
    brand = item.get("brand")
    brand = brand.strip() if isinstance(brand, str) else ""
    category = item.get("category")
    category = category.strip() if isinstance(category, str) else ""
    # name-এ ক্যাটাগরি/ব্র্যান্ড থাকে — উত্তরে "নাম (ক্যাটাগরি)" দেখায়,
    # আর ইংরেজি খোঁজেও (যেমন "honey") মেলে
    display = " / ".join(p for p in (brand, category) if p) or "Kopotakkho Mart"
    try:
        mrp = float(item["mrp"]) if item.get("mrp") is not None else None
    except (TypeError, ValueError):
        mrp = None
    return {
        "sku": f"WEB-{item['id']}" if item.get("id") is not None else "WEB-?",
        "name": display,
        "name_bn": name,
        "price": price,
        "stock": stock,
        "variants": "",
        "mrp": mrp,
        "category": category,
        "brand": brand,
    }


def fetch_website_products(query: str | None = None) -> list:
    """ওয়েবসাইট থেকে প্রোডাক্ট আনা — ব্যর্থ হলে খালি তালিকা, কখনো এক্সেপশন নয়।

    ব্যর্থ মানে: সাইট ডাউন, টাইমআউট, HTTP এরর, JSON নয়, বা অ্যারে নয়।
    """
    params = {"q": query} if query else None
    try:
        resp = http_get(settings.WEBSITE_PRODUCTS_URL, params=params, timeout=5.0)
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [p for p in (map_website_product(x) for x in data) if p is not None]


def get_products() -> list:
    """সক্রিয় প্রোডাক্ট তালিকা — ওয়েবসাইট থেকে (৫ মিনিট ক্যাশে)।

    ওয়েবসাইট না পেলে বা খালি উত্তর এলে নমুনা ক্যাটালগ ফেরত যায়।
    """
    now = time.monotonic()
    hit = _cache.get("")
    if hit and now - hit[0] < CACHE_TTL_SECONDS:
        return list(hit[1])
    items = fetch_website_products()
    if items:
        _cache[""] = (now, items)
        return list(items)
    return list(SAMPLE_PRODUCTS)


def _search_queries(text: str) -> tuple:
    """মেসেজ থেকে খোঁজার শব্দ — মূল শব্দ আগে, তারপর স্টেম।

    মূল শব্দগুলো আগে চেষ্টা করা হয় (সবগুলো দিয়ে খুঁজে ফল এক করা হয়);
    মূল শব্দে কিছু না পেলে স্টেম দিয়ে (যেমন 'মধুর' -> 'মধু') চেষ্টা
    করা হয়। আগে স্টেমও একই তালিকায় থাকায় আসল শব্দের জায়গা খেয়ে
    ফেলত ('Prestige multinational mini cooker'-তে 'mini'/'cooker'
    কখনো চেষ্টাই হতো না) — এখন আর তা হয় না।
    """
    words = re.split(r"[^\w\u0980-\u09FF]+", text or "")
    base: list[str] = []
    stems: list[str] = []
    for w in words:
        if len(w) < 3 or w.lower() in _STOP_WORDS or w in base:
            continue
        base.append(w)
        if len(w) >= 4:
            stem = w[:-1]
            if len(stem) >= 3 and stem not in base and stem not in stems:
                stems.append(stem)
    return base[:4], stems[:4]


def search_website_products(text: str) -> list:
    """ক্যাশের প্রথম ১০টার বাইরের প্রোডাক্ট খোঁজা — মেসেজের কয়েকটি শব্দ দিয়ে q সার্চ।

    একটাই শব্দে ভরসা করা যায় না (?q=cooker খালি আসে, যদিও কুকার আছে) —
    তাই মূল শব্দগুলো দিয়ে একে একে খুঁজে সব ফল একসঙ্গে করে ডুপ্লিকেট
    (একই SKU) বাদ দেওয়া হয়। মূল শব্দে কিছু না পেলে স্টেম দিয়ে চেষ্টা
    করা হয়। কিছু না পেলে খালি তালিকা। q-এর উত্তরও ৫ মিনিট ক্যাশে থাকে।
    """
    words, stems = _search_queries(text)
    found = _search_with_words(words)
    if not found:
        found = _search_with_words(stems)
    return found


def _search_with_words(queries) -> list:
    """কয়েকটি q শব্দ দিয়ে খুঁজে সব ফল এক করা — ডুপ্লিকেট বাদ।"""
    out: list = []
    seen: set = set()
    for q in queries:
        key = f"q:{q}"
        now = time.monotonic()
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_TTL_SECONDS:
            items = hit[1]
        else:
            items = fetch_website_products(q)
            _cache[key] = (now, items)
        for p in items:
            if p.get("sku") not in seen:
                seen.add(p.get("sku"))
                out.append(p)
    return out


def clear_website_cache() -> None:
    """ক্যাশ খালি করা — পরীক্ষার জন্য।"""
    _cache.clear()
