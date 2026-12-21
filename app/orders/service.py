"""অর্ডার স্টেট মেশিন — ধাপে ধাপে তথ্য সংগ্রহ, কনফার্মের আগে যাচাই।

DRAFT -> COLLECTING(details->quantity->variant)
     -> CONFIRM_PENDING -> CONFIRMED -> SHIPPED -> DELIVERED
     (যেকোনো ধাপে CANCELLED হতে পারে)
মোট টাকার হিসাব AI-এর অনুমান থেকে নয়, এই মডিউলের নিয়ম থেকে আসে।

নাম/ফোন/ঠিকানা — তিনটাই এক মেসেজে নেওয়া হয় (গ্রাহক একবারে লিখে দেন)।
কোনো একটা বাদ পড়লে শুধু সেটাই আবার চাওয়া হয়, সবটা নয়।
"""
import re
from datetime import datetime

from app.ai.reply_engine import extract_phone, normalize_bengali_digits
from app.catalog.products import delivery_charge

STEPS = ["details", "quantity", "variant"]

DETAILS_QUESTION = (
    "আপনার নাম, মোবাইল নম্বর এবং ডেলিভারি ঠিকানা একসাথে লিখুন।\n"
    "যেমন:\n"
    "নাম: রহিম উদ্দিন\n"
    "মোবাইল: 01712345678\n"
    "ঠিকানা: বাসা ৫, রোড ৩, ধানমন্ডি, ঢাকা"
)

QUESTIONS = {
    "details": DETAILS_QUESTION,
    "quantity": "কয়টি নিতে চান? সংখ্যায় লিখুন।",
    "variant": "কোন সাইজ/কালারটি নেবেন? (না থাকলে 'যেকোনো' লিখুন)",
}

# একটা বাদ পড়লে শুধু সেটাই চাওয়া হয় — সবটা আবার নয়
MISSING_QUESTIONS = {
    "name": "আপনার নামটি লিখুন।",
    "phone": "আপনার মোবাইল নম্বরটি দিন (যেমন 01712345678)।",
    "address": "সম্পূর্ণ ডেলিভারি ঠিকানাটি লিখুন (বাসা/রোড, এলাকা, থানা, জেলা)।",
}

DETAIL_FIELDS = ("name", "phone", "address")

_LABEL_RE = re.compile(
    r"^(নাম|মোবাইল(?: নম্বর)?|ফোন(?: নম্বর)?|ঠিকানা|name|phone(?: number)?|mobile|address)\s*[:\-–]?\s*(.*)$",
    re.IGNORECASE,
)
_LABEL_TO_FIELD = {
    "নাম": "name", "name": "name",
    "মোবাইল": "phone", "মোবাইল নম্বর": "phone",
    "ফোন": "phone", "ফোন নম্বর": "phone",
    "phone": "phone", "phone number": "phone", "mobile": "phone",
    "ঠিকানা": "address", "address": "address",
}

# ঠিকানা চেনার শব্দ — এক লাইনে লেখা মেসেজে নাম আর ঠিকানা ভাগ করতে লাগে
_ADDRESS_WORDS = ("বাসা", "বাড়ি", "ফ্ল্যাট", "হোল্ডিং", "রোড", "রাস্তা",
                  "লেন", "সেক্টর", "ব্লক", "এলাকা", "থানা", "জেলা", "গ্রাম",
                  "পোস্ট", "ঢাকা", "চট্টগ্রাম", "খুলনা", "সিলেট", "রাজশাহী",
                  "বরিশাল", "ময়মনসিংহ", "রংপুর", "কুমিল্লা", "নারায়ণগঞ্জ",
                  "গাজীপুর", "মিরপুর", "ধানমন্ডি", "উত্তরা", "মোহাম্মদপুর")

def _remove_phone(text: str, phone: str) -> str:
    """টেক্সট থেকে ফোন নম্বরটা বাদ দেওয়া (ফাঁকা/ড্যাশ থাকলেও চলে)।"""
    if not phone:
        return text
    tokens = text.split(" ")
    out: list[str] = []
    buf: list[str] = []
    def flush():
        joined = "".join(re.sub(r"\D", "", b) for b in buf)
        if len(joined) >= 9 and phone in joined:
            return  # ফোনের অংশ — বাদ
        out.extend(buf)
    for tok in tokens:
        if re.search(r"\d", tok):
            buf.append(tok)
        else:
            flush()
            buf = []
            out.append(tok)
    flush()
    return " ".join(out)

def _split_name_address(rest: str) -> tuple[str, str]:
    """এক লাইনের বাকি অংশ থেকে নাম আর ঠিকানা আলাদা করা।"""
    words = rest.split()
    cut = len(words)
    for i, w in enumerate(words):
        if any(w.startswith(a) for a in _ADDRESS_WORDS):
            cut = i
            break
    if cut == 0:
        return "", " ".join(words)
    if cut == len(words):
        return " ".join(words), ""
    return " ".join(words[:cut]), " ".join(words[cut:])

def parse_details(text: str) -> dict:
    """এক মেসেজ থেকে নাম + মোবাইল + ঠিকানা বের করা।
    চলে: লেবেলসহ (নাম:/মোবাইল:/ঠিকানা:), লাইন ভাগ, কমা ভাগ, এক লাইনে।
    রিটার্ন: {"name": .., "phone": .., "address": ..} — যা পাওয়া গেছে শুধু তাই।"""
    t = normalize_bengali_digits(text or "").strip()
    out: dict[str, str] = {}
    if not t:
        return out
    phone = extract_phone(t)
    if phone:
        out["phone"] = phone
    segs = [s.strip(" ,।") for s in re.split(r"[\n,]+", t) if s.strip(" ,।")]
    if len(segs) == 1:
        seg = segs[0]
        m = _LABEL_RE.match(seg)
        if m:
            field = _LABEL_TO_FIELD.get(m.group(1).lower())
            value = m.group(2).strip()
            if field == "phone":
                ph = extract_phone(value)
                if ph:
                    out["phone"] = ph
            elif field and value:
                out[field] = value
            return out
        if phone:
            rest = _remove_phone(seg, phone).strip(" ,")
            if rest:
                name, addr = _split_name_address(rest)
                if name:
                    out["name"] = name
                if addr:
                    out["address"] = addr
            return out
        out["name"] = seg
        return out
    # একাধিক টুকরো: লেবেল থাকলে লেবেল মানে, না থাকলে প্রথমটা নাম, বাকিটা ঠিকানা
    name_parts: list[str] = []
    addr_parts: list[str] = []
    last_field = None
    for seg in segs:
        m = _LABEL_RE.match(seg)
        if m:
            field = _LABEL_TO_FIELD.get(m.group(1).lower())
            value = m.group(2).strip()
            if field == "phone":
                ph = extract_phone(value)
                if ph:
                    out["phone"] = ph
                last_field = "phone"
                continue
            if field and value:
                (name_parts if field == "name" else addr_parts).append(value)
                last_field = field
            continue
        digits = re.sub(r"\D", "", seg)
        if len(digits) >= 9 and extract_phone(seg):
            out["phone"] = extract_phone(seg)
            last_field = "phone"
            continue
        if last_field == "address":
            addr_parts.append(seg)
        elif last_field == "name":
            name_parts.append(seg)
        elif not name_parts:
            name_parts.append(seg)
        else:
            addr_parts.append(seg)
    if name_parts:
        out["name"] = " ".join(name_parts).strip()
    if addr_parts:
        out["address"] = ", ".join(addr_parts).strip()
    return out

class OrderDraft:
    """একটা কথোপকথনে চলমান অর্ডারের খসড়া (DB-র Order রো-এর সঙ্গে মিলিয়ে চলে)।"""
    def __init__(self, product: dict):
        self.product = product
        self.data = {"product_sku": product["sku"], "product_name": product["name_bn"]}
        self.step_idx = 0
        self.status = "COLLECTING"
        self.missing: list[str] = []  # details ধাপে কোনগুলো এখনো বাকি

    @property
    def current_step(self):
        return STEPS[self.step_idx] if self.step_idx < len(STEPS) else None

    def next_question(self) -> str:
        step = self.current_step
        if step is None:
            return "সব তথ্য পাওয়া গেছে।"
        if step == "details" and self.missing:
            return MISSING_QUESTIONS[self.missing[0]]
        return QUESTIONS[step]

    def missing_details(self) -> list[str]:
        return [f for f in DETAIL_FIELDS if not self.data.get(f)]

    def resume_question(self) -> str:
        """মাঝপথে প্রশ্নের উত্তর দেওয়ার পর অর্ডারে ফেরার ছোট প্রশ্ন।"""
        if self.status == "CONFIRM_PENDING":
            return "সব ঠিক থাকলে 'কনফার্ম' লিখুন।"
        step = self.current_step
        if step == "details":
            missing = self.missing_details()
            if len(missing) >= 3:
                return "অর্ডারটি শেষ করতে আপনার নাম, মোবাইল নম্বর ও ডেলিভারি ঠিকানা একসাথে লিখুন।"
            if missing:
                return MISSING_QUESTIONS[missing[0]]
        return self.next_question()

    def _feed_details(self, t: str) -> tuple[str, str]:
        """নাম+ফোন+ঠিকানা একসাথে নেওয়া; বাদ পড়লে শুধু সেটাই আবার চাওয়া।"""
        missing = self.missing_details()
        if len(missing) == 1:
            # শুধু একটাই বাকি — পুরো মেসেজটাই সেটা ধরা হয়
            field = missing[0]
            if field == "phone":
                ph = extract_phone(t)
                if not ph:
                    return (MISSING_QUESTIONS["phone"], "collecting")
                self.data["phone"] = ph
            else:
                value = t
                m = _LABEL_RE.match(t)
                if m and m.group(2).strip():
                    value = m.group(2).strip()
                # ফোন আবার লিখে দিলে নাম/ঠিকানা থেকে সেটা বাদ দেওয়া
                value = _remove_phone(value, self.data.get("phone", "")).strip(" ,")
                if field == "name":
                    if len(value) < 2:
                        return (MISSING_QUESTIONS["name"], "collecting")
                else:
                    if len(value) < 8:
                        return (MISSING_QUESTIONS["address"], "collecting")
                self.data[field] = value
        else:
            parsed = parse_details(t)
            for f in missing:
                if parsed.get(f):
                    self.data[f] = parsed[f]
            # খুব ছোট নাম/ঠিকানা গোনায় ধরা হয় না — আবার চাইতে হবে
            if self.data.get("address") and len(self.data["address"]) < 8:
                del self.data["address"]
            if self.data.get("name") and len(self.data["name"]) < 2:
                del self.data["name"]
        still_missing = self.missing_details()
        if still_missing:
            self.missing = still_missing
            return (MISSING_QUESTIONS[still_missing[0]], "collecting")
        self.missing = []
        self.step_idx += 1
        return (self.next_question(), "collecting")

    def feed(self, text: str) -> tuple[str, str]:
        """ইউজারের উত্তর নিয়ে পরের ধাপে যাওয়া।
        রিটার্ন: (reply_text, state) — state: collecting / confirm_pending / error"""
        step = self.current_step
        t = normalize_bengali_digits(text or "").strip()
        if step == "details":
            return self._feed_details(t)
        elif step == "quantity":
            m = re.search(r"\d+", t)
            qty = int(m.group(0)) if m else 0
            if qty < 1 or qty > 20:
                return ("পরিমাণটি ১ থেকে ২০-এর মধ্যে সংখ্যায় লিখুন।", "collecting")
            stock = self.product.get("stock")
            if stock is not None and qty > stock:
                return (f"দুঃখিত, স্টকে {self.product['stock']}টি আছে। এর মধ্যে পরিমাণ লিখুন।", "collecting")
            self.data["quantity"] = qty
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
