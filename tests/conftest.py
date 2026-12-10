"""সব টেস্টে ওয়েবসাইটের আসল HTTP কল বন্ধ — নমুনা প্রোডাক্টই ডিফল্ট।

ওয়েবসাইটের টেস্টগুলো (test_website_products.py) নিজেরাই http_get-কে
fake দিয়ে বদলে নেয়; বাকি সব টেস্টে সাইট ডাউন ধরা হয়, তাই get_products()
নমুনা ক্যাটালগে ফিরে যায় — কোনো টেস্টে আসল নেটওয়ার্ক লাগে না।
"""
import httpx
import pytest

from app.catalog import website as website_catalog


@pytest.fixture(autouse=True)
def _no_live_website_calls():
    website_catalog.clear_website_cache()
    orig = website_catalog.http_get

    def _fail(*args, **kwargs):
        raise httpx.ConnectError("website disabled in tests")

    website_catalog.http_get = _fail
    try:
        yield
    finally:
        website_catalog.http_get = orig
        website_catalog.clear_website_cache()
