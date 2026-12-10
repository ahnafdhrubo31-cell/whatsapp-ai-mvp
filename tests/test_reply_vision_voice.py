"""রিপ্লাই ইঞ্জিন, ভিশন (mock) ও ভয়েস (mock) টেস্ট।"""
from app.ai.reply_engine import detect_intent, generate_reply
from app.ai.speech import MockSTTProvider
from app.ai.vision import MockVisionProvider
from app.catalog.products import SAMPLE_PRODUCTS
from app.conversations import handle_image, handle_voice

def test_detect_intent():
    assert detect_intent("পাঞ্জাবির দাম কত?") == "price"
    assert detect_intent("ডেলিভারি চার্জ কত") == "delivery"
    assert detect_intent("অর্ডার করতে চাই") == "order"
    assert detect_intent("মানুষের সঙ্গে কথা বলতে চাই") == "human"

def test_price_reply_uses_catalog_price_not_guess():
    r = generate_reply("পাঞ্জাবির দাম কত?", SAMPLE_PRODUCTS)
    assert "1250" in r["reply"] and r["product"]["sku"] == "PNJ-001"

def test_unknown_question_hands_over_not_guesses():
    r = generate_reply("আপনাদের রিফান্ড নীতি কী?", SAMPLE_PRODUCTS)
    assert r["handoff"] is True

def test_vision_mock_matches_by_filename():
    v = MockVisionProvider()
    res = v.match(b"fake-bytes", "panjabi.jpg")
    assert res.matched_sku == "PNJ-001" and res.confidence > 0.8
    res2 = v.match(b"fake-bytes", "unknown-thing.jpg")
    assert res2.matched_sku is None and res2.needs_human is True

def test_handle_image_reply():
    reply = handle_image("88017", b"x", "watch.jpg")
    assert "ঘড়ি" in reply and "2200" in reply

def test_handle_image_no_match_asks_for_clarification():
    reply = handle_image("88017", b"x", "random.jpg")
    assert "মেলাতে পারিনি" in reply

def test_voice_mock_transcribes_preset_and_replies_in_text():
    reply = handle_voice("88017", b"ogg-bytes", preset_text="পাঞ্জাবির দাম কত?")
    assert "1250" in reply  # উত্তর টেক্সটে, ভয়েসে নয়

def test_voice_transcript_bengali_digits_normalized():
    # ভয়েসে বলা বাংলা সংখ্যার ফোনও চলবে — ট্রান্সক্রিপ্ট একইভাবে নরমালাইজ হয়
    from app.conversations import ACTIVE_DRAFTS, handle_text
    wa = "8801766666666"
    ACTIVE_DRAFTS.pop(wa, None)
    handle_text(wa, "পাঞ্জাবি অর্ডার করতে চাই")
    reply = handle_voice(wa, b"ogg-bytes",
                         preset_text="নাম: করিম\nমোবাইল: ০১৯১২৩৪৫৬৭৮\nঠিকানা: বাসা ২, ঢাকা")
    assert "কয়টি" in reply
    assert ACTIVE_DRAFTS[wa].data["phone"] == "01912345678"
    ACTIVE_DRAFTS.pop(wa, None)

def test_voice_unintelligible_asks_to_type():
    reply = handle_voice("88017", b"ogg-bytes", preset_text="")
    assert "টাইপ" in reply

def test_stt_preset():
    assert MockSTTProvider("দাম কত").transcribe(b"x").text == "দাম কত"
    assert MockSTTProvider().transcribe(b"x").ok is False
