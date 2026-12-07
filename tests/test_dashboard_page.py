"""ড্যাশবোর্ড পেজের টেস্ট — /dashboard বাংলা HTML দেয়।"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_dashboard_page_returns_html():
    r = client.get("/dashboard")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "ধ্রুব শপ" in r.text
    assert "ড্যাশবোর্ড" in r.text
    assert "/api/stats" in r.text
    assert "/api/orders" in r.text
    assert "/api/products" in r.text
