"""অর্ডার ফ্লো টেস্ট — নাম/ফোন/ঠিকানা/পরিমাণ/ভ্যারিয়েন্ট -> কনফার্ম -> মোট হিসাব।"""
from app.catalog.products import SAMPLE_PRODUCTS, delivery_charge
from app.conversations import ACTIVE_DRAFTS, handle_text
from app.orders.service import OrderDraft, is_cancel, is_confirm

PRODUCT = SAMPLE_PRODUCTS[0]  # পাঞ্জাবি, ১২৫০ টাকা

def test_delivery_charge():
    assert delivery_charge("বাসা ১২, ঢাকা") == 60
    assert delivery_charge("চট্টগ্রাম") == 120

def test_order_draft_full_flow():
    d = OrderDraft(PRODUCT)
    assert d.current_step == "name"
    r, s = d.feed("রহিম উদ্দিন")
    assert s == "collecting" and d.current_step == "phone"
    r, s = d.feed("ভুল নম্বর")
    assert s == "collecting"  # ভুল ফোনে এগোয় না
    r, s = d.feed("01712345678")
    assert d.data["phone"] == "01712345678"
    r, s = d.feed("বাসা ৫, রোড ৩, ধানমন্ডি, ঢাকা")
    assert d.current_step == "quantity"
    r, s = d.feed("2")
    assert d.data["quantity"] == 2
    r, s = d.feed("L, নীল")
    assert s == "confirm_pending"
    tot = d.totals()
    assert tot["total"] == 1250 * 2 + 60  # ঢাকা ডেলিভারি ৬০
    assert "কনফার্ম" in r

def test_order_quantity_over_stock_blocked():
    d = OrderDraft(SAMPLE_PRODUCTS[3])  # হ্যান্ডব্যাগ, স্টক ৮
    for ans in ["মীনা", "01812345678", "বাসা ১, চট্টগ্রাম"]:
        d.feed(ans)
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
    reply = handle_text(wa, "পাঞ্জাবির দাম কত?")
    assert "1250" in reply
    reply = handle_text(wa, "অর্ডার করতে চাই")
    # দাম জিজ্ঞেসে প্রোডাক্ট মেলেনি বলে অর্ডার শুরু নাও হতে পারে — নাম চাইলে শুরু হয়
    # তাই সরাসরি প্রোডাক্টসহ অর্ডার শুরু করা যাচাই করি
    ACTIVE_DRAFTS.pop(wa, None)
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

def test_handle_text_unknown_hands_over():
    reply = handle_text("8801722222222", "আমার রিফান্ড নীতিমালা কী?")
    assert "এজেন্ট" in reply
