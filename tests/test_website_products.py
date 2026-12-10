"""ওয়েবসাইট প্রোডাক্ট (Kopotakkho Mart /wa-products) টেস্ট।

আসল HTTP কল হয় না — website.http_get-কে fake দিয়ে বদলে পরীক্ষা করা হয়।
"""
import httpx
import pytest

from app.catalog import website as website_catalog
from app.catalog.products import SAMPLE_PRODUCTS
from app.catalog.website import (
    fetch_website_products,
    get_products,
    map_website_product,
)
from app.config import settings
from app.conversations import ACTIVE_DRAFTS, AWAITING_PRODUCT, handle_text

HONEY_JSON = [
    {"id": 253, "name": "খাঁটি সুন্দরবনের মধু- ১কেজি", "brand": None,
     "category": "Original Organic Honey", "price": 1650, "mrp": 2000,
     "stock": 998, "in_stock": True},
    {"id": 254, "name": "খাঁটি লিচু ফুলের মধু-১কেজি", "brand": None,
     "category": "Original Organic Honey", "price": 750, "mrp": 1050,
     "stock": 997, "in_stock": True},
]

AIRPODS_JSON = [
    {"id": 1, "name": "A9 pro Airpods", "brand": None, "category": "Earphone",
     "price": 899, "mrp": 1200, "stock": 50, "in_stock": True},
]


class _FakeResponse:
    """httpx.Response-এর ছোট নকল — status_code / json / raise_for_status।"""

    def __init__(self, payload=None, status=200, bad_json=False):
        self.payload = payload
        self.status_code = status
        self._bad_json = bad_json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        if self._bad_json:
            raise ValueError("not json")
        return self.payload


def _fake_get(payload=None, status=200, bad_json=False):
    calls = []

    def _get(url, params=None, timeout=None):
        calls.append((url, params))
        return _FakeResponse(payload, status=status, bad_json=bad_json)

    _get.calls = calls
    return _get


def _honey_get(url, params=None, timeout=None):
    """q-তে 'মধু' থাকলে মধু, না থাকলে এয়ারপডস — আসল সাইটের মতো আচরণ।"""
    q = (params or {}).get("q") or ""
    if "মধু" in q:
        return _FakeResponse(HONEY_JSON)
    return _FakeResponse(AIRPODS_JSON)


@pytest.fixture
def _clean_conversation():
    wa = "8801799999999"
    ACTIVE_DRAFTS.pop(wa, None)
    AWAITING_PRODUCT.discard(wa)
    yield wa
    ACTIVE_DRAFTS.pop(wa, None)
    AWAITING_PRODUCT.discard(wa)


def test_map_website_product_honey():
    # brand null হলেও চলে — খালি স্ট্রিং হয়, ক্র্যাশ নয়
    p = map_website_product(HONEY_JSON[0])
    assert p is not None
    assert p["sku"] == "WEB-253"
    assert p["name_bn"] == "খাঁটি সুন্দরবনের মধু- ১কেজি"
    assert p["price"] == 1650
    assert p["stock"] == 998
    assert p["brand"] == ""
    assert p["mrp"] == 2000
    assert "Honey" in p["name"]  # ক্যাটাগরি name-এ — ইংরেজি খোঁজেও মেলে


def test_map_website_product_invalid_rows_skipped():
    assert map_website_product({}) is None
    assert map_website_product({"name": "  ", "price": 100}) is None
    assert map_website_product({"name": "চা", "price": None}) is None
    assert map_website_product("not-a-dict") is None
    # দাম স্ট্রিং হলেও চলে, স্টক না থাকলে ০
    p = map_website_product({"id": 7, "name": "চা", "price": "120"})
    assert p is not None and p["price"] == 120 and p["stock"] == 0


def test_fetch_maps_json(monkeypatch):
    monkeypatch.setattr(website_catalog, "http_get", _fake_get(HONEY_JSON))
    items = fetch_website_products()
    assert len(items) == 2
    assert items[0]["price"] == 1650 and items[1]["price"] == 750


def test_fetch_sends_search_query(monkeypatch):
    fake = _fake_get(HONEY_JSON)
    monkeypatch.setattr(website_catalog, "http_get", fake)
    fetch_website_products("honey")
    assert fake.calls[0][1] == {"q": "honey"}
    assert fake.calls[0][0] == settings.WEBSITE_PRODUCTS_URL


def test_honey_price_question_returns_1650(monkeypatch, _clean_conversation):
    monkeypatch.setattr(website_catalog, "http_get", _fake_get(HONEY_JSON))
    reply = handle_text(_clean_conversation, "মধুর দাম কত?")
    assert "1650" in reply
    assert "খাঁটি সুন্দরবনের মধু" in reply


def test_list_reply_uses_website_products(monkeypatch, _clean_conversation):
    monkeypatch.setattr(website_catalog, "http_get", _fake_get(HONEY_JSON))
    reply = handle_text(_clean_conversation, "আপনার কাছে কি কি প্রোডাক্ট আছে?")
    assert "খাঁটি সুন্দরবনের মধু" in reply and "1650" in reply
    assert "খাঁটি লিচু ফুলের মধু" in reply and "750" in reply
    assert "সুতি পাঞ্জাবি" not in reply  # নমুনা নয়, ওয়েবসাইটের তালিকা


def test_search_finds_product_outside_cached_list(monkeypatch, _clean_conversation):
    # ক্যাশের প্রথম ১০টায় মধু নেই — শুধু এয়ারপডস; q সার্চে মধু মেলে
    monkeypatch.setattr(website_catalog, "http_get", _honey_get)
    reply = handle_text(_clean_conversation, "মধুর দাম কত?")
    assert "1650" in reply


def test_fallback_on_request_failure(monkeypatch):
    def _boom(*args, **kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(website_catalog, "http_get", _boom)
    assert get_products() == SAMPLE_PRODUCTS


def test_fallback_on_timeout(monkeypatch):
    def _slow(*args, **kwargs):
        raise httpx.TimeoutException("slow")

    monkeypatch.setattr(website_catalog, "http_get", _slow)
    assert get_products() == SAMPLE_PRODUCTS


def test_fallback_on_empty_list(monkeypatch):
    monkeypatch.setattr(website_catalog, "http_get", _fake_get([]))
    assert get_products() == SAMPLE_PRODUCTS


def test_fallback_on_http_error(monkeypatch):
    monkeypatch.setattr(website_catalog, "http_get", _fake_get(None, status=500))
    assert get_products() == SAMPLE_PRODUCTS


def test_fallback_on_non_json(monkeypatch):
    monkeypatch.setattr(website_catalog, "http_get", _fake_get(bad_json=True))
    assert get_products() == SAMPLE_PRODUCTS


def test_fallback_on_non_list_json(monkeypatch):
    monkeypatch.setattr(website_catalog, "http_get", _fake_get({"error": "x"}))
    assert get_products() == SAMPLE_PRODUCTS


def test_products_cached_for_five_minutes(monkeypatch):
    fake = _fake_get(HONEY_JSON)
    monkeypatch.setattr(website_catalog, "http_get", fake)
    first = get_products()
    second = get_products()
    assert first == second
    assert len(fake.calls) == 1  # দ্বিতীয়বার সাইটে কল যায়নি
    website_catalog.clear_website_cache()
    get_products()
    assert len(fake.calls) == 2  # ক্যাশ খালি হলে আবার কল যায়


def test_website_url_configurable(monkeypatch):
    fake = _fake_get(HONEY_JSON)
    monkeypatch.setattr(website_catalog, "http_get", fake)
    monkeypatch.setattr(settings, "WEBSITE_PRODUCTS_URL",
                        "https://example.test/wa-products")
    fetch_website_products()
    assert fake.calls[0][0] == "https://example.test/wa-products"


def test_default_website_url():
    assert settings.WEBSITE_PRODUCTS_URL == "https://kopotakkhomart.com/wa-products"


def test_website_product_without_variants_reply_is_clean(monkeypatch, _clean_conversation):
    monkeypatch.setattr(website_catalog, "http_get", _fake_get(HONEY_JSON))
    reply = handle_text(_clean_conversation, "মধুর দাম কত?")
    assert "সাইজ/কালার" not in reply  # ভ্যারিয়েন্ট নেই — খালি লাইন দেখাবে না
    assert "1650" in reply


HONEY3_JSON = HONEY_JSON + [
    {"id": 255, "name": "খাঁটি সরিষা ফুলের মধু- ৫০০গ্রাম", "brand": None,
     "category": "Original Organic Honey", "price": 450, "mrp": 600,
     "stock": 500, "in_stock": True},
]

_BN_NUMS = ["১", "২", "৩", "৪", "৫", "৬", "৭", "৮", "৯", "১০"]


def _many_honeys(n):
    return [
        {"id": 300 + i, "name": f"খাঁটি ফুলের মধু {_BN_NUMS[i]} নম্বর",
         "brand": None, "category": "Original Organic Honey",
         "price": 100 * (i + 1), "mrp": 100 * (i + 1) + 50,
         "stock": 10 * (i + 1), "in_stock": True}
        for i in range(n)
    ]


def test_price_question_lists_all_matching_honeys(monkeypatch, _clean_conversation):
    # লাইভ বাগ: "মধুর দাম কত?"-তে শুধু প্রথম মধুটার উত্তর আসত, বাকিগুলো নয়
    monkeypatch.setattr(website_catalog, "http_get", _fake_get(HONEY3_JSON))
    reply = handle_text(_clean_conversation, "মধুর দাম কত?")
    for name, price in [("খাঁটি সুন্দরবনের মধু", "1650"),
                        ("খাঁটি লিচু ফুলের মধু", "750"),
                        ("খাঁটি সরিষা ফুলের মধু", "450")]:
        assert name in reply and price in reply
    assert "কোনটা চান" in reply


def test_single_match_price_reply_unchanged(monkeypatch, _clean_conversation):
    # একটাই মিল — আগের একক উত্তরই থাকবে, তালিকা নয়
    monkeypatch.setattr(website_catalog, "http_get", _fake_get(HONEY_JSON[:1]))
    reply = handle_text(_clean_conversation, "মধুর দাম কত?")
    assert "খাঁটি সুন্দরবনের মধু" in reply and "1650" in reply
    assert "অর্ডার করতে চাইলে" in reply
    assert "কোনটা চান" not in reply


def test_more_than_eight_matches_caps_at_eight(monkeypatch, _clean_conversation):
    monkeypatch.setattr(website_catalog, "http_get", _fake_get(_many_honeys(10)))
    reply = handle_text(_clean_conversation, "মধুর দাম কত?")
    for i in range(8):
        assert f"খাঁটি ফুলের মধু {_BN_NUMS[i]} নম্বর" in reply
    assert "খাঁটি ফুলের মধু ৯ নম্বর" not in reply
    assert "খাঁটি ফুলের মধু ১০ নম্বর" not in reply
    assert "আরও" in reply  # বাকি আছে — সাইজ/ধরন জানতে বলা হয়
    assert "১কেজি" in reply


def test_stock_question_lists_all_matches(monkeypatch, _clean_conversation):
    monkeypatch.setattr(website_catalog, "http_get", _fake_get(HONEY3_JSON))
    reply = handle_text(_clean_conversation, "মধু আছে?")
    assert "খাঁটি সুন্দরবনের মধু" in reply
    assert "খাঁটি লিচু ফুলের মধু" in reply
    assert "খাঁটি সরিষা ফুলের মধু" in reply
    assert "স্টকে" in reply
    assert "কোনটা চান" in reply
