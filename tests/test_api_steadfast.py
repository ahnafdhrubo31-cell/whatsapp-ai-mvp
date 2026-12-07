"""Steadfast mock + ড্যাশবোর্ড API টেস্ট (TestClient)।"""
from fastapi.testclient import TestClient

from app.main import app
from app.steadfast.client import SteadfastClient

client = TestClient(app)

def test_health_and_root():
    assert client.get("/health").json()["ok"] is True
    assert client.get("/").json()["mock_mode"] is True

def test_webhook_verify():
    r = client.get("/webhook/whatsapp", params={
        "hub.mode": "subscribe", "hub.challenge": "abc123",
        "hub.verify_token": "dhruba-verify-123"})
    assert r.status_code == 200 and r.text == "abc123"
    r2 = client.get("/webhook/whatsapp", params={
        "hub.mode": "subscribe", "hub.challenge": "abc123",
        "hub.verify_token": "wrong"})
    assert r2.status_code == 403

def test_webhook_text_message_mock_send():
    payload = {"entry": [{"changes": [{"value": {"messages": [
        {"from": "8801712345678", "type": "text", "text": {"body": "পাঞ্জাবির দাম কত?"}}]}}]}]}
    r = client.post("/webhook/whatsapp", json=payload)
    assert r.json() == {"ok": True}
    outbox = client.get("/debug/outbox").json()["outbox"]
    assert outbox and "1250" in outbox[-1]["body"]

def test_steadfast_mock_consignment():
    c = SteadfastClient(mock=True)
    res = c.create_consignment({"order_no": "DH-1001", "customer_name": "রহিম",
                                "phone": "01712345678", "address": "ঢাকা", "total": 1310})
    assert res.ok and res.tracking_id == "SF1001" and res.mode == "api"

def test_steadfast_manual_fallback():
    res = SteadfastClient.manual_entry("SF9999")
    assert res.ok and res.mode == "manual"
    assert SteadfastClient.manual_entry("").ok is False

def test_dashboard_products_and_orders_endpoints():
    assert len(client.get("/api/products").json()["products"]) == 5
    # ডেমো/আগের রানের অর্ডার DB-তে থাকতে পারে — তাই খালি হওয়া ধরা হয় না,
    # শুধু তালিকা আসে কিনা আর নেই এমন অর্ডারে 404 আসে কিনা দেখা হয়
    assert isinstance(client.get("/api/orders").json(), list)
    assert client.get("/api/orders/DH-9999").status_code == 404
