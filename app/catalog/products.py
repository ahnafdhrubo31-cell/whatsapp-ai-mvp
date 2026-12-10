"""নমুনা ক্যাটালগ — বাংলাদেশি অনলাইন শপের ৫টি প্রোডাক্ট (ট্রায়ালের জন্য)।"""
from app.config import settings

SAMPLE_PRODUCTS = [
    {"sku": "PNJ-001", "name": "Cotton Panjabi - White", "name_bn": "সুতি পাঞ্জাবি - সাদা",
     "price": 1250, "stock": 24, "variants": "M,L,XL | সাদা,নীল"},
    {"sku": "SHR-002", "name": "Premium T-Shirt", "name_bn": "প্রিমিয়াম টি-শার্ট",
     "price": 650, "stock": 40, "variants": "M,L,XL | কালো,সাদা,লাল"},
    {"sku": "SHOE-003", "name": "Casual Sneakers", "name_bn": "ক্যাজুয়াল স্নিকার্স",
     "price": 1850, "stock": 12, "variants": "40,41,42,43 | সাদা,কালো"},
    {"sku": "BG-004", "name": "Leather Handbag", "name_bn": "লেদার হ্যান্ডব্যাগ",
     "price": 1450, "stock": 8, "variants": "বাদামি,কালো"},
    {"sku": "WCH-005", "name": "Analog Watch", "name_bn": "অ্যানালগ ঘড়ি",
     "price": 2200, "stock": 15, "variants": "সিলভার,গোল্ড"},
]

def delivery_charge(address: str) -> int:
    """ঢাকার ভেতরে ৬০, বাইরে ১২০ — ঠিকানায় 'ঢাকা' থাকলে ভেতরে ধরা হয়।"""
    addr = (address or "").lower()
    if "dhaka" in addr or "ঢাকা" in addr:
        return settings.DELIVERY_DHAKA
    return settings.DELIVERY_OUTSIDE_DHAKA

def find_products_by_text(text: str, products):
    """নাম/SKU দিয়ে মেলা সব প্রোডাক্ট — একক খোঁজার মতোই শব্দ-মেলানো নিয়ম।

    SKU দিয়ে ডুপ্লিকেট বাদ (ওয়েবসাইট সার্চ + ক্যাশ একসঙ্গে এলে একই
    প্রোডাক্ট দুবার আসতে পারে)। ক্রম ক্যাটালগের ক্রমেই থাকে।
    """
    t = (text or "").lower()
    out = []
    seen = set()
    for p in products:
        if p.get("sku") in seen:
            continue
        if p["sku"].lower() in t:
            out.append(p)
            seen.add(p.get("sku"))
            continue
        for key in (p["name"].lower(), p["name_bn"]):
            hit = False
            for word in key.replace("-", " ").split():
                if len(word) >= 3 and word in t:
                    hit = True
                    break
            if hit:
                out.append(p)
                seen.add(p.get("sku"))
                break
    return out


def find_product_by_text(text: str, products):
    """নাম/SKU দিয়ে প্রোডাক্ট খোঁজা — বাংলা, ইংরেজি, বাংলিশ সবই চলে.

    প্রথম মিলটাই ফেরত যায় (অর্ডার/একক উত্তরে সেটাই লাগে)।
    """
    matches = find_products_by_text(text, products)
    return matches[0] if matches else None
