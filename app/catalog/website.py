"""ওয়েবসাইটের আসল প্রোডাক্ট — URL-only সিঙ্ক আগে, API fallback পরে।

প্রথম পথ: ড্যাশবোর্ডে admin-এর বসানো ওয়েবসাইট URL থেকে ক্রলার পণ্য
পড়ে (crawler.py); ড্যাশবোর্ডে URL না থাকলে CATALOGUE_URL env
(ডিফল্ট kopotakkhopharma.com) চলে — ক্লায়েন্টের সাইটে কোড বসাতে হয় না।
ক্রলে পণ্য না পেলে দ্বিতীয় পথ: CATALOGUE_API_URL / WEBSITE_PRODUCTS_URL
(/wa-products JSON, ?q=<খোঁজ>, সর্বোচ্চ ১০টি)। তাও না পেলে নমুনা
ক্যাটালগ (SAMPLE_PRODUCTS) — বট কখনো চুপ করে যাবে না।
API তালিকা ~৫ মিনিট ক্যাশে, ক্রল করা ক্যাটালগ কয়েক ঘণ্টা ক্যাশে থাকে।
"""
import re
import time

import httpx

from app.catalog import crawler
from app.catalog.products import (QUERY_STOP_WORDS, SAMPLE_PRODUCTS,
                                  bengali_to_latin, rank_products_by_text)
from app.config import settings
from app.shop_context import effective_catalogue_url
from urllib.parse import urlparse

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
    # API স্টক জানালে তবেই known; না জানালে অজানা (None) — শেষ বলা যাবে না
    if item.get("stock") is not None:
        try:
            stock = int(item["stock"])
        except (TypeError, ValueError):
            stock = None
    elif item.get("in_stock") is not None:
        stock = 1 if item["in_stock"] else 0
    else:
        stock = None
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
        "stock_known": stock is not None,
        "variants": "",
        "mrp": mrp,
        "category": category,
        "brand": brand,
        "image": item.get("image") or item.get("image_url") or item.get("thumbnail") or "",
        "url": item.get("url") or item.get("link") or "",
    }


def fetch_website_products(query: str | None = None) -> list:
    """ওয়েবসাইট থেকে প্রোডাক্ট আনা — ব্যর্থ হলে খালি তালিকা, কখনো এক্সেপশন নয়।

    ব্যর্থ মানে: সাইট ডাউন, টাইমআউট, HTTP এরর, JSON নয়, বা অ্যারে নয়।
    """
    params = {"q": query} if query else None
    api_url = settings.CATALOGUE_API_URL or settings.WEBSITE_PRODUCTS_URL
    try:
        resp = http_get(api_url, params=params, timeout=5.0)
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [p for p in (map_website_product(x) for x in data) if p is not None]


def _api_fallback_allowed(catalogue_url: str) -> bool:
    """API fallback অন্য দোকানের পণ্য এনে দেবে না।

    ড্যাশবোর্ডের URL env থেকে আলাদা হলে /wa-products fallback শুধু
    তখনই চলবে যখন API-টা ওই একই সাইটের (যেমন Mart URL বসালে
    Mart-এরই /wa-products) অথবা CATALOGUE_API_URL স্পষ্টভাবে বসানো।
    """
    if settings.CATALOGUE_API_URL:
        return True
    env_url = effective_catalogue_url(settings.CATALOGUE_URL)
    if catalogue_url == env_url:
        return True
    api_host = urlparse(settings.WEBSITE_PRODUCTS_URL).hostname or ""
    return bool(api_host) and api_host == (urlparse(catalogue_url).hostname or "")


def get_products(catalogue_url: str | None = None) -> list:
    """সক্রিয় প্রোডাক্ট তালিকা — URL ক্রল আগে, API fallback, তারপর নমুনা।

    catalogue_url না দিলে ড্যাশবোর্ডের URL (admin shop) আগে, না
    থাকলে CATALOGUE_URL env — অর্থাৎ ড্যাশবোর্ডে Mart বসালে বট
    Mart থেকেই উত্তর দেবে, Pharma থেকে নয়।
    """
    url = effective_catalogue_url(catalogue_url)
    # ১) URL-only ক্রল (নিজের ঘণ্টা-ভিত্তিক, URL-ভিত্তিক ক্যাশ আছে)
    if url:
        items = crawler.get_catalogue(url)
        if items:
            return items
    if not _api_fallback_allowed(url):
        return list(SAMPLE_PRODUCTS)
    # ২) /wa-products API (৫ মিনিট ক্যাশে, চাবিতে URL — সাইট বদলালে পুরনো আসবে না)
    now = time.monotonic()
    key = f"{url}|api"
    hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_TTL_SECONDS:
        return list(hit[1])
    items = fetch_website_products()
    if items:
        _cache[key] = (now, items)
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
        latin = bengali_to_latin(w)
        if latin and latin != w.lower() and latin not in base:
            base.append(latin)  # চপার -> chopper, সাইটে ইংরেজি নামে খোঁজ আগে
        base.append(w)
        if len(w) >= 4:
            stem = w[:-1]
            if len(stem) >= 3 and stem not in base and stem not in stems:
                stems.append(stem)
    return base[:6], stems[:4]


def search_website_products(text: str, catalogue_url: str | None = None) -> list:
    """ক্যাশের প্রথম ১০টার বাইরের প্রোডাক্ট খোঁজা — মেসেজের কয়েকটি শব্দ দিয়ে q সার্চ।

    একটাই শব্দে ভরসা করা যায় না (?q=cooker খালি আসে, যদিও কুকার আছে) —
    তাই মূল শব্দগুলো দিয়ে একে একে খুঁজে সব ফল একসঙ্গে করে ডুপ্লিকেট
    (একই SKU) বাদ দেওয়া হয়। মূল শব্দে কিছু না পেলে স্টেম দিয়ে চেষ্টা
    করা হয়। কিছু না পেলে খালি তালিকা। q-এর উত্তরও ৫ মিনিট ক্যাশে থাকে।
    """
    url = effective_catalogue_url(catalogue_url)
    # ১) ক্রল করা ক্যাটালগে স্থানীয় খোঁজ (সাইটে কল ছাড়াই)
    if url:
        catalogue = crawler.get_catalogue(url)
        if catalogue:
            found = rank_products_by_text(text, catalogue)
            if found:
                return found[:20]
        # ২) ক্যাশে নেই (বা ক্রল এখনো চলছে) — সাইটের নিজের live search।
        # প্রতিটা শব্দের ফল এক করা হয় ('মিনি চপার'-এ মিনির পণ্যও আসবে,
        # চপারের পণ্যও — প্রথম শব্দের ফলেই থেমে যাওয়া হয় না)
        words, _stems = _search_queries(text)
        live_all, seen_skus = [], set()
        for word in words[:6]:
            for p in crawler.search_live(url, word):
                if p.get("sku") not in seen_skus:
                    seen_skus.add(p.get("sku"))
                    live_all.append(p)
        if live_all:
            ranked = rank_products_by_text(text, live_all)
            return (ranked or live_all)[:20]
    # ৩) /wa-products API q-সার্চ (fallback — অন্য দোকানেরটা নয়)
    if not _api_fallback_allowed(url):
        return []
    words, stems = _search_queries(text)
    found = _search_with_words(words, url)
    if not found:
        found = _search_with_words(stems, url)
    return found


def _search_with_words(queries, catalogue_url: str = "") -> list:
    """কয়েকটি q শব্দ দিয়ে খুঁজে সব ফল এক করা — ডুপ্লিকেট বাদ।"""
    out: list = []
    seen: set = set()
    for q in queries:
        key = f"{catalogue_url}|q:{q}"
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


def clear_website_cache(catalogue_url: str | None = None) -> None:
    """ক্যাশ খালি করা — URL দিলে শুধু ওই সাইটের, না দিলে সব।

    ড্যাশবোর্ডে ওয়েবসাইট URL বদলালে settings সেভের সময় পুরনো ও
    নতুন URL-এর ক্যাশ খালি হয়, তাই পরের মেসেজেই নতুন সাইটের পণ্য আসে।
    """
    if catalogue_url is None:
        _cache.clear()
        crawler.clear_catalogue_cache()
        return
    url = effective_catalogue_url(catalogue_url)
    for key in [k for k in _cache if k.startswith(f"{url}|")]:
        _cache.pop(key, None)
    crawler.clear_catalogue_cache(url)


def enrich_product_image(product: dict, catalogue_url: str | None = None) -> dict:
    """ছবি না থাকলে প্রোডাক্ট পেজ থেকে og:image/প্রথম পণ্য-ছবি আনা।

    /wa-products API-তে ছবি থাকে না — তখন sku-র id দিয়ে slug বানিয়ে
    (name-id) প্রোডাক্ট পেজ খোলা হয়; url থাকলে সরাসরি সেটাই।
    """
    if product.get("image") or product.get("image_url"):
        return product
    base = effective_catalogue_url(catalogue_url)
    candidates = []
    if product.get("url"):
        candidates.append(product["url"])
    sku = str(product.get("sku") or "")
    m = re.search(r"(\d+)$", sku)
    if base and m:
        name = product.get("name_bn") or product.get("name") or ""
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if slug:
            candidates.append(f"{base}/product/{slug}-{m.group(1)}")
    for url in candidates:
        html = crawler._fetch_text(url)
        if not html:
            continue
        og = re.search(r'property=["\']og:image["\'][^>]*content=["\']([^"\']+)', html, re.I) or \
            re.search(r'content=["\']([^"\']+)["\'][^>]*property=["\']og:image', html, re.I)
        img = og.group(1) if og else ""
        if not img:
            found = re.findall(r'(?:src|data-src|data-lazy-src)=["\']([^"\']*(?:uploads/product|/product/)[^"\']+)["\']', html, re.I)
            img = found[0] if found else ""
        if img:
            from urllib.parse import urljoin
            product["image"] = urljoin(url, img)
            product.setdefault("url", url)
            break
    return product
