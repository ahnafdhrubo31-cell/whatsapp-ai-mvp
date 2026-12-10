"""অর্ডার ফ্লো টেস্ট — এক মেসেজে নাম/ফোন/ঠিকানা -> পরিমাণ/ভ্যারিয়েন্ট -> কনফার্ম -> মোট হিসাব।"""
from app.ai.reply_engine import extract_phone, normalize_bengali_digits
from app.catalog.products import SAMPLE_PRODUCTS, delivery_charge
from app.conversations import ACTIVE_DRAFTS, AWAITING_PRODUCT, handle_text
from app.orders.service import OrderDraft, is_cancel, is_confirm, parse_details

PRODUCT = SAMPLE_PRODUCTS[0]  # পাঞ্জাবি, ১২৫০ টাকা

def test_delivery_charge():
    assert delivery_charge("বাসা ১২, ঢাকা") == 60
    assert delivery_charge("চট্টগ্রাম") == 120

def test_order_draft_full_flow():
    d = OrderDraft(PRODUCT)
    assert d.current_step == "details"
    # এক মেসেজে নাম+ফোন+ঠিকানা
    r, s = d.feed("নাম: রহিম উদ্দিন\nমোবাইল: 01712345678\nঠিকানা: বাসা ৫, রোড ৩, ধানমন্ডি, ঢাকা")
    assert s == "collecting" and d.current_step == "quantity"
    assert d.data["name"] == "রহিম উদ্দিন"
    assert d.data["phone"] == "01712345678"
    assert "ধানমন্ডি" in d.data["address"]
    r, s = d.feed("2")
    assert d.data["quantity"] == 2
    r, s = d.feed("L, নীল")
    assert s == "confirm_pending"
    tot = d.totals()
    assert tot["total"] == 1250 * 2 + 60  # ঢাকা ডেলিভারি ৬০
    assert "কনফার্ম" in r

def test_order_draft_one_field_at_a_time_still_works():
    # একটা একটা করে দিলেও চলে — বাদ পড়াটাই শুধু আবার চাওয়া হয়
    d = OrderDraft(PRODUCT)
    r, s = d.feed("রহিম উদ্দিন")
    assert s == "collecting" and d.current_step == "details"
    assert "মোবাইল" in r  # শুধু ফোন চাওয়া হয়
    r, s = d.feed("ভুল নম্বর")
    assert s == "collecting"  # ভুল ফোনে এগোয় না
    r, s = d.feed("01712345678")
    assert d.data["phone"] == "01712345678"
    assert "ঠিকানা" in r
    r, s = d.feed("বাসা ৫, রোড ৩, ধানমন্ডি, ঢাকা")
    assert d.current_step == "quantity"

def test_bengali_digits_normalized():
    assert normalize_bengali_digits("০১৭১২৩৪৫৬৭৮") == "01712345678"
    assert normalize_bengali_digits("২টি পাঞ্জাবি, ১২৫০ টাকা") == "2টি পাঞ্জাবি, 1250 টাকা"
    assert extract_phone("০১৭১২৩৪৫৬৭৮") == "01712345678"
    assert extract_phone("আমার নম্বর ০১৯১২৩৪৫৬৭৮") == "01912345678"
    assert extract_phone("01712345678") == "01712345678"  # ইংরেজিও আগের মতো চলে

def test_parse_details_labeled_and_comma():
    p = parse_details("নাম: রহিম উদ্দিন\nমোবাইল: 01712345678\nঠিকানা: বাসা ৫, রোড ৩, ধানমন্ডি, ঢাকা")
    assert p["name"] == "রহিম উদ্দিন" and p["phone"] == "01712345678"
    assert "ধানমন্ডি" in p["address"]
    p = parse_details("রহিম উদ্দিন, ০১৭১২৩৪৫৬৭৮, বাসা ৫, রোড ৩, ধানমন্ডি, ঢাকা")
    assert p["name"] == "রহিম উদ্দিন" and p["phone"] == "01712345678"
    assert "ধানমন্ডি" in p["address"]

def test_parse_details_single_line():
    p = parse_details("রহিম উদ্দিন 01712345678 বাসা ৫ রোড ৩ ধানমন্ডি ঢাকা")
    assert p["name"] == "রহিম উদ্দিন" and p["phone"] == "01712345678"
    assert "ধানমন্ডি" in p["address"]

def test_order_details_missing_phone_asked_only():
    d = OrderDraft(PRODUCT)
    r, s = d.feed("নাম: রহিম উদ্দিন\nঠিকানা: বাসা ৫, রোড ৩, ধানমন্ডি, ঢাকা")
    assert s == "collecting" and d.current_step == "details"
    assert "মোবাইল" in r
    assert "ঠিকানা" not in r  # ঠিকানা আবার চাওয়া হয় না
    r, s = d.feed("০১৭১২৩৪৫৬৭৮")  # বাংলা সংখ্যায় ফোন
    assert d.data["phone"] == "01712345678"
    assert d.current_step == "quantity"

def test_order_details_missing_address_asked_only():
    d = OrderDraft(PRODUCT)
    r, s = d.feed("রহিম উদ্দিন\n01712345678")
    assert "ঠিকানা" in r
    r, s = d.feed("বাসা ৫, রোড ৩, ধানমন্ডি, ঢাকা")
    assert d.current_step == "quantity"
    assert "ধানমন্ডি" in d.data["address"]

def test_order_quantity_bengali_digits():
    d = OrderDraft(PRODUCT)
    d.feed("রহিম উদ্দিন\n01712345678\nবাসা ৫, রোড ৩, ধানমন্ডি, ঢাকা")
    assert d.current_step == "quantity"
    r, s = d.feed("২")
    assert d.data["quantity"] == 2

def test_order_quantity_over_stock_blocked():
    d = OrderDraft(SAMPLE_PRODUCTS[3])  # হ্যান্ডব্যাগ, স্টক ৮
    r, s = d.feed("মীনা\n01812345678\nবাসা ১, চট্টগ্রাম")
    assert d.current_step == "quantity"
    r, s = d.feed("99")
    assert s == "collecting"  # স্টকের বেশি নেওয়া যায় না

def test_confirm_and_cancel_words():
    assert is_confirm("কনফার্ম")
    assert is_confirm("confirm")
    assert not is_confirm("পরে")
    assert is_cancel("বাতিল")
    assert is_cancel("cancel")

def test_handle_text_order_conversation():
    wa = "8801711111111"
    ACTIVE_DRAFTS.pop(wa, None)
    AWAITING_PRODUCT.discard(wa)
    reply = handle_text(wa, "পাঞ্জাবির দাম কত?")
    assert "1250" in reply
    reply = handle_text(wa, "অর্ডার করতে চাই")
    # প্রোডাক্ট না বলায় কোনটা অর্ডার করবে জিজ্ঞেস করা হয়
    assert "কোন প্রোডাক্ট" in reply
    reply = handle_text(wa, "পাঞ্জাবি অর্ডার করতে চাই")
    assert wa in ACTIVE_DRAFTS
    assert "নাম" in reply
    reply = handle_text(wa, "করিম")
    assert "মোবাইল" in reply
    handle_text(wa, "01912345678")
    handle_text(wa, "বাসা ২, ঢাকা")
    handle_text(wa, "1")
    reply = handle_text(wa, "L")
    assert "কনফার্ম" in reply
    reply = handle_text(wa, "কনফার্ম")
    assert "অর্ডার কনফার্ম" in reply and "DH-" in reply
    assert wa not in ACTIVE_DRAFTS
    AWAITING_PRODUCT.discard(wa)

def test_product_choice_after_order_question():
    # লাইভ বাগ: "কোন প্রোডাক্ট?" জিজ্ঞেসের পর "টি-শার্ট" লিখলে হ্যান্ডওভার হতো
    wa = "8801733333333"
    ACTIVE_DRAFTS.pop(wa, None)
    AWAITING_PRODUCT.discard(wa)
    reply = handle_text(wa, "অর্ডার করতে চাই")
    assert "কোন প্রোডাক্ট" in reply
    reply = handle_text(wa, "টি-শার্ট")
    assert wa in ACTIVE_DRAFTS
    assert ACTIVE_DRAFTS[wa].product["sku"] == "SHR-002"
    assert "নাম" in reply and "মোবাইল" in reply  # একসাথে তিনটাই চাওয়া হয়
    ACTIVE_DRAFTS.pop(wa, None)
    AWAITING_PRODUCT.discard(wa)
    handle_text(wa, "অর্ডার করতে চাই")
    reply = handle_text(wa, "পাঞ্জাবি")
    assert ACTIVE_DRAFTS[wa].product["sku"] == "PNJ-001"
    ACTIVE_DRAFTS.pop(wa, None)
    AWAITING_PRODUCT.discard(wa)

def test_handle_text_full_order_bengali_digits():
    # পুরো অর্ডার বাংলা সংখ্যায় — ফোন আর পরিমাণ দুটোই
    wa = "8801744444444"
    ACTIVE_DRAFTS.pop(wa, None)
    AWAITING_PRODUCT.discard(wa)
    reply = handle_text(wa, "প্রিমিয়াম টি-শার্ট অর্ডার করতে চাই")
    assert wa in ACTIVE_DRAFTS
    reply = handle_text(wa, "নাম: করিম\nমোবাইল: ০১৯১২৩৪৫৬৭৮\nঠিকানা: বাসা ২, ঢাকা")
    assert "কয়টি" in reply
    assert ACTIVE_DRAFTS[wa].data["phone"] == "01912345678"
    handle_text(wa, "১")
    reply = handle_text(wa, "L")
    assert "কনফার্ম" in reply
    reply = handle_text(wa, "কনফার্ম")
    assert "অর্ডার কনফার্ম" in reply
    ACTIVE_DRAFTS.pop(wa, None)
    AWAITING_PRODUCT.discard(wa)

def test_handle_text_unknown_hands_over():
    reply = handle_text("8801722222222", "আমার রিফান্ড নীতিমালা কী?")
    assert "এজেন্ট" in reply
