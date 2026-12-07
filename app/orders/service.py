"""অর্ডার স্টেট মেশিন — ধাপে ধাপে তথ্য সংগ্রহ, কনফার্মের আগে যাচাই।

DRAFT -> COLLECTING(name->phone->address->quantity->variant)
     -> CONFIRM_PENDING -> CONFIRMED -> SHIPPED -> DELIVERED
     (যেকোনো ধাপে CANCELLED হতে পারে)
মোট টাকার হিসাব AI-এর অনুমান থেকে নয়, এই মডিউলের নিয়ম থেকে আসে।
"""
import re
from datetime import datetime

from app.ai.reply_engine import extract_phone
from app.catalog.products import delivery_charge

STEPS = ["name", "phone", "address", "quantity", "variant"]

QUESTIONS = {
    "name": "আপনার নামটি লিখুন।",
    "phone": "আপনার মোবাইল নম্বরটি দিন (যেমন 01XXXXXXXXX)।",
    "address": "সম্পূর্ণ ডেলিভারি ঠিকানাটি লিখুন (বাসা/রোড, এলাকা, থানা, জেলা)।",
    "quantity": "কয়টি নিতে চান? সংখ্যায় লিখুন।",
    "variant": "কোন সাইজ/কালারটি নেবেন? (না থাকলে 'যেকোনো' লিখুন)",
}

class OrderDraft:
    """একটা কথোপকথনে চলমান অর্ডারের খসড়া (DB-র Order রো-এর সঙ্গে মিলিয়ে চলে)।"""
    def __init__(self, product: dict):
        self.product = product
        self.data = {"product_sku": product["sku"], "product_name": product["name_bn"]}
        self.step_idx = 0
        self.status = "COLLECTING"

    @property
    def current_step(self):
        return STEPS[self.step_idx] if self.step_idx < len(STEPS) else None

    def next_question(self) -> str:
        step = self.current_step
        return QUESTIONS[step] if step else "সব তথ্য পাওয়া গেছে।"

    def feed(self, text: str) -> tuple[str, str]:
        """ইউজারের উত্তর নিয়ে পরের ধাপে যাওয়া।
        রিটার্ন: (reply_text, state) — state: collecting / confirm_pending / error"""
        step = self.current_step
        t = (text or "").strip()
        if step == "phone":
            phone = extract_phone(t)
            if not phone:
                return ("মোবাইল নম্বরটি ঠিক মনে হচ্ছে না। ১১ ডিজিটের নম্বর দিন, যেমন 01712345678।", "collecting")
            self.data["phone"] = phone
        elif step == "quantity":
            m = re.search(r"\d+", t)
            qty = int(m.group(0)) if m else 0
            if qty < 1 or qty > 20:
                return ("পরিমাণটি ১ থেকে ২০-এর মধ্যে সংখ্যায় লিখুন।", "collecting")
            if qty > self.product["stock"]:
                return (f"দুঃখিত, স্টকে {self.product['stock']}টি আছে। এর মধ্যে পরিমাণ লিখুন।", "collecting")
            self.data["quantity"] = qty
        elif step == "address":
            if len(t) < 8:
                return ("ঠিকানাটি একটু বিস্তারিত লিখুন — এলাকা, থানা ও জেলা সহ।", "collecting")
            self.data["address"] = t
        elif step == "name":
            if len(t) < 2:
                return ("নামটি ঠিকভাবে লিখুন।", "collecting")
            self.data["name"] = t
        elif step == "variant":
            self.data["variant"] = t
        self.step_idx += 1
        if self.current_step is None:
            self.status = "CONFIRM_PENDING"
            return (self.confirmation_text(), "confirm_pending")
        return (self.next_question(), "collecting")

    def totals(self):
        qty = self.data.get("quantity", 1)
        unit = self.product["price"]
        dc = delivery_charge(self.data.get("address", ""))
        return {"unit_price": unit, "quantity": qty, "delivery_charge": dc,
                "total": unit * qty + dc}

    def confirmation_text(self) -> str:
        tot = self.totals()
        d = self.data
        return (
            f"অর্ডারটি মিলিয়ে নিন:\n"
            f"প্রোডাক্ট: {d['product_name']} ({d.get('variant','')})\n"
            f"পরিমাণ: {tot['quantity']} × {tot['unit_price']:.0f} = {tot['unit_price']*tot['quantity']:.0f} টাকা\n"
            f"ডেলিভারি চার্জ: {tot['delivery_charge']:.0f} টাকা\n"
            f"মোট: {tot['total']:.0f} টাকা (ক্যাশ অন ডেলিভারি)\n"
            f"নাম: {d.get('name','')} | ফোন: {d.get('phone','')}\n"
            f"ঠিকানা: {d.get('address','')}\n"
            f"সব ঠিক থাকলে 'কনফার্ম' লিখুন, বদলাতে চাইলে কী বদলাবেন লিখুন।"
        )

def is_confirm(text: str) -> bool:
    t = (text or "").lower().strip()
    return t in ("কনফার্ম", "confirm", "হ্যাঁ", "ঠিক আছে", "yes", "ok", "কনফার্ম করুন", "confirm korlam")

def is_cancel(text: str) -> bool:
    t = (text or "").lower().strip()
    return t in ("বাতিল", "cancel", "লাগবে না", "বাতিল করুন")
