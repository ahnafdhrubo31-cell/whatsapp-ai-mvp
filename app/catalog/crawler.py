"""URL-only ক্যাটালগ সিঙ্ক — ক্লায়েন্টের সাইটে কোনো কোড বসাতে হয় না।

শুধু ওয়েবসাইটের URL দিলেই পণ্য আবিষ্কার করা হয়, এই ক্রমে:
1. WooCommerce Store API (/wp-json/wc/store/products) — WordPress দোকান হলে
2. sitemap.xml-এর প্রোডাক্ট URL -> প্রোডাক্ট পেজ (JSON-LD Product আগে)
3. সাধারণ listing পেজ (/, /shop, /products ...) + pagination (?page=N)
   HTML কার্ড থেকে নাম/দাম/ছবি/লিংক পড়া হয় (JSON-LD থাকলে সেটাই আগে)

ভদ্র ক্রল: পেজের মাঝে বিরতি, সর্বোচ্চ পেজ সীমা (CATALOGUE_MAX_PAGES),
ক্যাশে কয়েক ঘণ্টা (CATALOGUE_CACHE_HOURS) — প্রতিটা মেসেজে ক্রল হয় না।
কোনো পথেই পণ্য না পেলে খালি তালিকা; তখন /wa-products API fallback চলে
(website.py দেখুন)।
"""
import hashlib
import html as html_lib
import json
import re
import threading
import time
from urllib.parse import quote_plus, urljoin, urlparse

import httpx

from app.config import settings

# পরীক্ষায় বদলানো যায় — আসল কোডে httpx.get-ই চলে
http_get = httpx.get

USER_AGENT = "KopotakkhoBot/1.0 (+catalogue sync; polite crawler)"
REQUEST_TIMEOUT = 12.0
POLITE_DELAY_SECONDS = 0.4

_cache: dict[str, tuple[float, list]] = {}
# URL বদলালে পুরনো background ক্রল যেন ক্যাশ আবার না ভরে — generation মিললেই লেখা হয়
_cache_generations: dict[str, int] = {}


def normalize_base_url(url: str | None) -> str:
    """ক্যাটালগ URL-এর একক রূপ — ক্যাশের চাবি হিসেবেও এটাই চলে।

    "kopotakkhomart.com/", "https://KopotakkhoMart.com" — দুটোই একই
    চাবি পাবে, তাই একই সাইটের ক্যাশ দুই জায়গায় ভাগ হয় না।
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if not host:
        return ""
    scheme = (parsed.scheme or "https").lower()
    port = parsed.port
    if port and not ((scheme == "https" and port == 443)
                     or (scheme == "http" and port == 80)):
        host = f"{host}:{port}"
    path = (parsed.path or "").rstrip("/")
    return f"{scheme}://{host}{path}"

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_PRICE_RE = re.compile(r"(?:৳|Tk\.?|BDT|টাকা)\s*([\d,]+(?:\.\d{1,2})?)", re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_PRODUCT_HREF_RE = re.compile(
    r'href=["\']([^"\']*/(?:product|products|item|medicine)/[^"\']+)["\']', re.I)
_ANCHOR_RE = re.compile(
    r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.I | re.S)
_IMG_RE = re.compile(r'<img\b[^>]*(?:data-src|data-lazy-src|src)=["\']([^"\']+)["\']', re.I)
_SRCSET_RE = re.compile(r'<img\b[^>]*srcset=["\']([^"\']+)["\']', re.I)
_JSONLD_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.I | re.S)
_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)
_PAGE_RE = re.compile(r"[?&]page=(\d+)")


def _clean_text(raw: str) -> str:
    text = _TAG_RE.sub(" ", raw or "")
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def _price_value(raw) -> float | None:
    if raw is None:
        return None
    text = str(raw).translate(_BN_DIGITS).replace(",", "").strip()
    m = re.search(r"\d+(?:\.\d{1,2})?", text)
    if not m:
        return None
    try:
        value = float(m.group(0))
    except ValueError:
        return None
    return value if value > 0 else None


def _sku_for(url: str, name: str) -> str:
    tail = urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]
    m = re.search(r"(\d{2,})$", tail)
    if m:
        return f"WEB-{m.group(1)}"
    digest = hashlib.md5((url or name).encode("utf-8")).hexdigest()[:8]
    return f"WEB-{digest}"


def _make_product(name, price, url="", image="", mrp=None, stock=None,
                  category="", brand="") -> dict | None:
    name = _clean_text(str(name or ""))
    price = _price_value(price)
    if not name or price is None:
        return None
    mrp_value = _price_value(mrp)
    return {
        "sku": _sku_for(url, name),
        "name": name,
        "name_bn": name,
        "price": price,
        # ক্রল করা পণ্যে স্টক সাধারণত অজানা (None) — 'স্টক শেষ' বলা যাবে না
        "stock": int(stock) if stock is not None else None,
        "stock_known": stock is not None,
        "variants": "",
        "mrp": mrp_value if mrp_value and mrp_value > price else None,
        "category": category or "",
        "brand": brand or "",
        "url": url or "",
        "image": image or "",
    }


def _fetch(url: str, params=None):
    """একটা GET — ব্যর্থ হলে None, কখনো এক্সেপশন নয়।"""
    try:
        resp = http_get(url, params=params, timeout=REQUEST_TIMEOUT,
                        follow_redirects=True,
                        headers={"User-Agent": USER_AGENT, "X-Requested-With": "XMLHttpRequest", "Accept": "application/json, text/html"})
        if getattr(resp, "status_code", 200) >= 400:
            return None
        return resp
    except Exception:
        return None


def _fetch_text(url: str) -> str:
    resp = _fetch(url)
    return resp.text if resp is not None else ""


# ---------------------------------------------------------------- WooCommerce
def _map_woo_product(item: dict, base: str) -> dict | None:
    if not isinstance(item, dict):
        return None
    prices = item.get("prices") or {}
    # Woo Store API দাম minor unit-এ (পয়সা) দেয়, currency_minor_unit অনুযায়ী
    minor = prices.get("currency_minor_unit", 2)
    try:
        divisor = 10 ** int(minor)
    except (TypeError, ValueError):
        divisor = 100
    raw_price = prices.get("price")
    price = None
    if raw_price is not None:
        try:
            price = float(raw_price) / divisor
        except (TypeError, ValueError):
            price = None
    raw_regular = prices.get("regular_price")
    mrp = None
    if raw_regular is not None:
        try:
            mrp = float(raw_regular) / divisor
        except (TypeError, ValueError):
            mrp = None
    images = item.get("images") or []
    image = images[0].get("src", "") if images and isinstance(images[0], dict) else ""
    categories = item.get("categories") or []
    category = categories[0].get("name", "") if categories and isinstance(categories[0], dict) else ""
    # Woo is_in_stock জানা তথ্য: True=আছে (সংখ্যা অজানা, 1 ধরা), False=শেষ
    stock = 1 if item.get("is_in_stock") else 0
    product = _make_product(item.get("name"), price,
                            url=item.get("permalink") or "",
                            image=image, mrp=mrp, stock=stock,
                            category=_clean_text(category))
    if product and item.get("id") is not None:
        product["sku"] = f"WEB-{item['id']}"
    return product


def fetch_woo_products(base: str, max_pages: int) -> list:
    """WooCommerce Store API — না থাকলে খালি তালিকা।"""
    out = []
    for page in range(1, max_pages + 1):
        resp = _fetch(f"{base}/wp-json/wc/store/products",
                      params={"per_page": 100, "page": page})
        if resp is None:
            break
        try:
            data = resp.json()
        except Exception:
            break
        if not isinstance(data, list) or not data:
            break
        out.extend(p for p in (_map_woo_product(x, base) for x in data) if p)
        if len(data) < 100:
            break
        time.sleep(POLITE_DELAY_SECONDS)
    return out


# ------------------------------------------------------------------ JSON-LD
def _jsonld_products(node, page_url: str, out: list) -> None:
    if isinstance(node, list):
        for child in node:
            _jsonld_products(child, page_url, out)
        return
    if not isinstance(node, dict):
        return
    if "@graph" in node:
        _jsonld_products(node["@graph"], page_url, out)
    node_type = node.get("@type")
    types = node_type if isinstance(node_type, list) else [node_type]
    if "Product" in types:
        offers = node.get("offers") or {}
        if isinstance(offers, list):
            offers = offers[0] if offers else {}
        price = None
        if isinstance(offers, dict):
            price = offers.get("price") or offers.get("lowPrice")
        image = node.get("image") or ""
        if isinstance(image, list):
            image = image[0] if image else ""
        if isinstance(image, dict):
            image = image.get("url", "")
        brand = node.get("brand") or ""
        if isinstance(brand, dict):
            brand = brand.get("name", "")
        availability = str(offers.get("availability") or "") if isinstance(offers, dict) else ""
        stock = 1 if "InStock" in availability else (0 if "OutOfStock" in availability else None)
        product = _make_product(node.get("name"), price,
                                url=node.get("url") or page_url,
                                image=image, brand=_clean_text(str(brand)), stock=stock)
        if product:
            out.append(product)
    for value in node.values():
        if isinstance(value, (dict, list)):
            _jsonld_products(value, page_url, out)


def parse_jsonld_products(page_html: str, page_url: str = "") -> list:
    out: list = []
    for block in _JSONLD_RE.findall(page_html or ""):
        try:
            data = json.loads(html_lib.unescape(block.strip()))
        except Exception:
            continue
        _jsonld_products(data, page_url, out)
    return out


# --------------------------------------------------------------- HTML কার্ড
def parse_html_products(page_html: str, page_url: str = "") -> list:
    """listing/প্রোডাক্ট পেজের HTML থেকে পণ্য — JSON-LD আগে, তারপর কার্ড।

    কার্ডের ধরন (Laravel দোকানে সাধারণ): প্রোডাক্ট লিংকের anchor-এ নাম,
    তার পরের অংশে দাম — <del>৳ পুরনো</del> ৳ নতুন, অথবা পুরনো দাম আগে,
    নতুন দাম পরে। একই লিংক বারবার এলে (ছবি+নাম) একটাই ধরা হয়।
    """
    if not page_html:
        return []
    products = parse_jsonld_products(page_html, page_url)
    seen_urls = {p["url"] for p in products if p.get("url")}

    anchors = []
    for m in _ANCHOR_RE.finditer(page_html):
        href, inner = m.group(1), m.group(2)
        if not _PRODUCT_HREF_RE.search(f'href="{href}"'):
            continue
        name = _clean_text(inner)
        anchors.append((m.start(), m.end(), href, name))

    for i, (start, end, href, name) in enumerate(anchors):
        url = urljoin(page_url, html_lib.unescape(href))
        if url in seen_urls or len(name) < 2:
            continue
        # এই কার্ডের অংশ: anchor-এর পর থেকে পরের প্রোডাক্ট anchor পর্যন্ত
        seg_end = anchors[i + 1][0] if i + 1 < len(anchors) else min(len(page_html), end + 2000)
        segment = page_html[end:seg_end]
        prices = [(_price_value(p)) for p in _PRICE_RE.findall(
            segment.translate(_BN_DIGITS))]
        prices = [p for p in prices if p]
        if not prices:
            continue
        # পুরনো দাম আগে, নতুন দাম পরে — শেষ দামটাই বিক্রির দাম
        price = prices[-1]
        mrp = max(prices) if len(prices) > 1 and max(prices) > price else None
        # ছবি: কার্ডের আশেপাশের প্রথম img
        window = page_html[max(0, start - 800):seg_end]
        img = _IMG_RE.search(window)
        image = urljoin(page_url, html_lib.unescape(img.group(1))) if img else ""
        if not image or 'placeholder' in image or 'original.png' in image:
            ss = _SRCSET_RE.search(window)
            if ss:
                first = ss.group(1).split(',')[0].strip().split(' ')[0]
                if first:
                    image = urljoin(page_url, html_lib.unescape(first))
        product = _make_product(name, price, url=url, image=image, mrp=mrp)
        if product:
            seen_urls.add(url)
            products.append(product)
    return products


def _dedupe(products: list) -> list:
    out, seen = [], set()
    for p in products:
        key = p.get("url") or p.get("sku")
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


# ------------------------------------------------------------------ sitemap
def fetch_sitemap_product_urls(base: str) -> list:
    """sitemap.xml থেকে প্রোডাক্ট URL — sitemap index হলে ভেতরেরগুলোও।"""
    urls: list[str] = []
    queue = [f"{base}/sitemap.xml"]
    visited = set()
    while queue and len(visited) < 5:
        sitemap_url = queue.pop(0)
        if sitemap_url in visited:
            continue
        visited.add(sitemap_url)
        text = _fetch_text(sitemap_url)
        for loc in _LOC_RE.findall(text):
            loc = html_lib.unescape(loc)
            if loc.endswith(".xml"):
                queue.append(loc)
            elif re.search(r"/(product|products|item|medicine)/", loc):
                urls.append(loc)
        time.sleep(POLITE_DELAY_SECONDS)
    return urls


# ------------------------------------------------------------------ listing
_LISTING_PATHS = ("/shop", "/products", "/product", "/all-products", "/")


def _listing_urls(base: str, max_pages: int) -> list:
    """listing পেজ + pagination — সবচেয়ে বেশি পণ্য পাওয়া পেজটাই মূল।"""
    best_url, best_score, best_html = "", (0, 0), ""
    for path in _LISTING_PATHS:
        url = base + path
        page_html = _fetch_text(url)
        if not page_html:
            continue
        count = len(parse_html_products(page_html, url))
        # pagination থাকা listing-ই মূল — হোমপেজে পণ্য বেশি হলেও পরের পেজ নেই
        has_pages = 1 if _PAGE_RE.search(page_html) else 0
        score = (has_pages, count)
        if count and score > best_score:
            best_url, best_score, best_html = url, score, page_html
        time.sleep(POLITE_DELAY_SECONDS)
    if not best_url:
        return []
    pages = [(best_url, best_html)]
    page_numbers = [int(n) for n in _PAGE_RE.findall(best_html)]
    last_page = max(page_numbers) if page_numbers else 1
    sep = "&" if "?" in best_url else "?"
    for n in range(2, min(last_page, max_pages) + 1):
        url = f"{best_url}{sep}page={n}"
        page_html = _fetch_text(url)
        if page_html:
            pages.append((url, page_html))
        time.sleep(POLITE_DELAY_SECONDS)
    return pages


def crawl_catalogue(base_url: str, max_pages: int | None = None) -> list:
    """ওয়েবসাইট URL থেকে পুরো ক্যাটালগ (সীমার মধ্যে) — ব্যর্থ হলে খালি।"""
    base = normalize_base_url(base_url)
    if not base:
        return []
    if max_pages is None:
        max_pages = settings.CATALOGUE_MAX_PAGES

    # ১) WooCommerce Store API
    products = fetch_woo_products(base, max_pages)
    if products:
        return _dedupe(products)

    # ২) listing পেজ + pagination (এক পেজে অনেক পণ্য — সবচেয়ে কার্যকর)
    products = []
    for url, page_html in _listing_urls(base, max_pages):
        products.extend(parse_html_products(page_html, url))
    products = _dedupe(products)
    if len(products) >= 20:
        return products

    # ৩) sitemap-এর প্রোডাক্ট পেজ একে একে (সীমিত সংখ্যা)
    seen = {p.get("url") for p in products}
    for url in fetch_sitemap_product_urls(base)[:max_pages * 10]:
        if url in seen:
            continue
        page_html = _fetch_text(url)
        if page_html:
            products.extend(parse_html_products(page_html, url))
        time.sleep(POLITE_DELAY_SECONDS)
    return _dedupe(products)


_refreshing: set[str] = set()
_refresh_lock = threading.Lock()


def _refresh_catalogue(base: str, generation: int = 0) -> None:
    try:
        products = crawl_catalogue(base)
        if products and _cache_generations.get(base, 0) == generation:
            _cache[base] = (time.monotonic(), products)
    finally:
        with _refresh_lock:
            _refreshing.discard(base)


def get_catalogue(base_url: str | None = None, force: bool = False) -> list:
    """ক্যাশসহ ক্যাটালগ — ক্রল পেছনে চলে, প্রথম উত্তর আটকায় না।

    ক্যাশ না থাকলে/পুরনো হলে background thread-এ ক্রল শুরু হয়; ততক্ষণ
    পুরনো ক্যাশ (বা খালি) ফেরত যায় — live search তখন কাজ করে।
    force=True হলে আগের মতো সামনে ক্রল (পরীক্ষা/ম্যানুয়াল refresh)।
    """
    base = normalize_base_url(base_url or settings.CATALOGUE_URL)
    if not base:
        return []
    ttl = settings.CATALOGUE_CACHE_HOURS * 3600
    now = time.monotonic()
    hit = _cache.get(base)
    if hit and not force and now - hit[0] < ttl:
        return list(hit[1])
    if force:
        products = crawl_catalogue(base)
        if products:
            _cache[base] = (now, products)
            return list(products)
        return list(hit[1]) if hit else []
    with _refresh_lock:
        if base not in _refreshing:
            _refreshing.add(base)
            threading.Thread(
                target=_refresh_catalogue,
                args=(base, _cache_generations.get(base, 0)),
                daemon=True).start()
    return list(hit[1]) if hit else []


def peek_catalogue(base_url: str | None = None) -> tuple[list, float | None]:
    """ক্যাশে থাকা ক্যাটালগ শুধু দেখা — ক্রল শুরু হয় না (ড্যাশবোর্ডের
    অবস্থা পেজের জন্য)। ফেরত: (পণ্যের তালিকা, ক্যাশের বয়স সেকেন্ডে/None)।"""
    base = normalize_base_url(base_url or settings.CATALOGUE_URL)
    if not base:
        return [], None
    hit = _cache.get(base)
    if not hit:
        return [], None
    return list(hit[1]), max(0.0, time.monotonic() - hit[0])


# ------------------------------------------------------------- live search
# JSON autocomplete endpoint — অনেক Laravel দোকানে /livesearch?keyword=
# ({"html": "...ls-card..."}) বা /api/search?q= ধরনের থাকে
_JSON_SEARCH_PATTERNS = (
    "/livesearch?keyword={q}", "/live-search?keyword={q}",
    "/api/search?q={q}", "/api/products/search?q={q}",
    "/search/suggestions?q={q}", "/search/autocomplete?q={q}",
    "/autocomplete?q={q}",
)
_SEARCH_PATTERNS = (
    "/search?q={q}", "/shop?search={q}", "/products?search={q}",
    "/search?query={q}", "/?s={q}&post_type=product",
)
_LS_NAME_RE = re.compile(r'class="ls-name"[^>]*>(.*?)</', re.I | re.S)
_LS_PRICE_RE = re.compile(r'class="ls-new"[^>]*>(.*?)</', re.I | re.S)
_LS_OLD_RE = re.compile(r'class="ls-old"[^>]*>(.*?)</', re.I | re.S)


def _parse_search_html(page_html: str, page_url: str) -> list:
    """autocomplete HTML কার্ড (ls-name/ls-new) + সাধারণ কার্ড।"""
    products = parse_html_products(page_html, page_url)
    names = [_clean_text(n) for n in _LS_NAME_RE.findall(page_html or "")]
    prices = _LS_PRICE_RE.findall(page_html or "")
    olds = _LS_OLD_RE.findall(page_html or "")
    hrefs = re.findall(r'href=["\']([^"\']+)["\'][^>]*class="ls-main"'
                       r'|class="ls-main"[^>]*href=["\']([^"\']+)["\']',
                       page_html or "", re.I)
    for i, name in enumerate(names):
        if i >= len(prices):
            break
        href = ""
        if i < len(hrefs):
            href = hrefs[i][0] or hrefs[i][1]
        product = _make_product(
            name, _clean_text(prices[i]),
            url=urljoin(page_url, html_lib.unescape(href)) if href else "",
            mrp=_clean_text(olds[i]) if i < len(olds) else None)
        if product:
            products.append(product)
    return _dedupe(products)


def _json_products(node, base: str, out: list) -> None:
    if isinstance(node, list):
        for child in node:
            _json_products(child, base, out)
        return
    if not isinstance(node, dict):
        return
    if isinstance(node.get("html"), str):
        out.extend(_parse_search_html(node["html"], base))
    name = node.get("name") or node.get("title") or node.get("product_name")
    price = node.get("price") or node.get("sale_price") or node.get("selling_price")
    if name and price is not None:
        url = node.get("url") or node.get("link") or node.get("permalink") or ""
        product = _make_product(name, price, url=urljoin(base, str(url)),
                                image=node.get("image") or node.get("thumbnail") or "",
                                mrp=node.get("mrp") or node.get("regular_price"))
        if product:
            out.append(product)
    for value in node.values():
        if isinstance(value, (dict, list)):
            _json_products(value, base, out)


def search_live(base_url: str, query: str) -> list:
    """সাইটের নিজের সার্চ দিয়ে খোঁজা — JSON autocomplete আগে, তারপর পেজ।"""
    base = normalize_base_url(base_url)
    if not base or not query:
        return []
    q = query.lower()
    for pattern in _JSON_SEARCH_PATTERNS:
        url = base + pattern.format(q=quote_plus(query))
        resp = _fetch(url)
        if resp is None:
            continue
        products: list = []
        try:
            _json_products(resp.json(), base, products)
        except Exception:
            products = _parse_search_html(resp.text, url)
        # সার্চ অনেক সময় অপ্রাসঙ্গিক ফল দেয় — নামে শব্দ মিললেই নেওয়া হয়
        products = [p for p in _dedupe(products) if q in p["name"].lower()]
        if products:
            return products
    for pattern in _SEARCH_PATTERNS:
        url = base + pattern.format(q=quote_plus(query))
        page_html = _fetch_text(url)
        if page_html:
            products = _parse_search_html(page_html, url)
            products = [p for p in products if q in p["name"].lower()]
            if products:
                return _dedupe(products)
        time.sleep(POLITE_DELAY_SECONDS)
    return []


def clear_catalogue_cache(base_url: str | None = None) -> None:
    """ক্যাশ খালি করা — URL দিলে শুধু ওই সাইটেরটাই, না দিলে সব।

    ড্যাশবোর্ডে ওয়েবসাইট URL বদলালে পুরনো+নতুন দুটোই খালি করা হয়,
    যাতে পরের মেসেজেই নতুন সাইট থেকে ক্রল শুরু হয়।
    """
    if base_url is None:
        for key in list(_cache):
            _cache_generations[key] = _cache_generations.get(key, 0) + 1
        _cache.clear()
        return
    base = normalize_base_url(base_url)
    if base:
        _cache_generations[base] = _cache_generations.get(base, 0) + 1
        _cache.pop(base, None)
