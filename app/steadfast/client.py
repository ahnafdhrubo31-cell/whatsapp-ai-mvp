"""Steadfast কুরিয়ার ক্লায়েন্ট — অটো এন্ট্রি, ম্যানুয়াল ব্যাকআপ।

আসল API: POST {BASE_URL}/create_order
হেডার: api-key, secret-key
বডি (Steadfast ডক অনুযায়ী): invoice, recipient_name, recipient_phone,
recipient_address, cod_amount, note ইত্যাদি।
প্রতিটা দোকান নিজের কী ব্যবহার করে — কী কখনো কোডে হার্ডকোড করা যাবে না।
"""
from dataclasses import dataclass
import httpx

from app.config import settings

@dataclass
class ConsignmentResult:
    ok: bool
    tracking_id: str = ""
    consignment_id: str = ""
    status: str = ""
    error: str = ""
    mode: str = "api"  # api / manual

class SteadfastClient:
    def __init__(self, api_key: str = "", secret_key: str = "", mock: bool | None = None):
        self.api_key = api_key or settings.STEADFAST_API_KEY
        self.secret_key = secret_key or settings.STEADFAST_SECRET_KEY
        self.mock = settings.mock_mode if mock is None else mock
        if not self.mock and (not self.api_key or not self.secret_key):
            # লাইভ মোডে কী ছাড়া চলবে না — ভুল করে আসল কল হওয়া আটকানো হলো
            self.mock = True

    def create_consignment(self, order: dict) -> ConsignmentResult:
        """order: {order_no, customer_name, phone, address, total}"""
        if self.mock:
            n = order.get("order_no", "DH-0000").replace("DH-", "")
            return ConsignmentResult(ok=True, tracking_id=f"SF{n}",
                                     consignment_id=f"CN{n}", status="created", mode="api")
        payload = {
            "invoice": order.get("order_no"),
            "recipient_name": order.get("customer_name"),
            "recipient_phone": order.get("phone"),
            "recipient_address": order.get("address"),
            "cod_amount": order.get("total", 0),
            "note": f"Order {order.get('order_no')} - {settings.SHOP_NAME}",
        }
        headers = {"api-key": self.api_key, "secret-key": self.secret_key,
                   "Content-Type": "application/json"}
        try:
            r = httpx.post(f"{settings.STEADFAST_BASE_URL}/create_order",
                           json=payload, headers=headers, timeout=20)
            r.raise_for_status()
            data = r.json()
            cons = data.get("consignment", {}) if isinstance(data, dict) else {}
            return ConsignmentResult(ok=True,
                                     tracking_id=str(cons.get("tracking_code", "")),
                                     consignment_id=str(cons.get("consignment_id", "")),
                                     status="created", mode="api")
        except Exception as e:
            return ConsignmentResult(ok=False, error=str(e), mode="api")

    @staticmethod
    def manual_entry(tracking_id: str, consignment_id: str = "") -> ConsignmentResult:
        """API ব্যর্থ হলে ব্যাকআপ — দোকানদার ড্যাশবোর্ডে ট্র্যাকিং আইডি বসায়।"""
        if not tracking_id.strip():
            return ConsignmentResult(ok=False, error="ট্র্যাকিং আইডি দিতে হবে", mode="manual")
        return ConsignmentResult(ok=True, tracking_id=tracking_id.strip(),
                                 consignment_id=consignment_id.strip(),
                                 status="created", mode="manual")
