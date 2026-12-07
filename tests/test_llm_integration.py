"""আসল AI (LLM / Vision / Whisper) ইন্টিগ্রেশন টেস্ট — আসল API কল নয়।

সব HTTP কল fake দিয়ে বদলে পরীক্ষা করা হয় — কোনো আসল কী লাগে না,
কোনো আসল OpenAI/Meta/Steadfast কল করা হয় না।
"""
import httpx
import pytest

from app.ai import llm_client as llm_mod
from app.ai.llm_client import LLMClient, LLMError, build_catalog_context
from app.ai.reply_engine import generate_reply, generate_with_llm
from app.ai.speech import RealSTTProvider, Transcript
from app.ai.vision import RealVisionProvider, VisionResult
from app.catalog.products import SAMPLE_PRODUCTS
from app.config import settings
from app.conversations import handle_voice


# ---------- fake HTTP ----------

class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class FakeClient:
    """httpx.Client-এর বদলে — post করলে আগেই ঠিক করা উত্তর দেয়।"""
    def __init__(self, response=None, exc=None):
        self.response = response or FakeResponse()
        self.exc = exc
        self.calls = []

    def post(self, url, headers=None, json=None, files=None, data=None):
        self.calls.append({"url": url, "json": json, "files": files, "data": data})
        if self.exc is not None:
            raise self.exc
        return self.response


def _chat_ok(text):
    return FakeResponse(200, {"choices": [{"message": {"content": text}}]})


def _vision_ok(product, confidence):
    import json as _json
    return FakeResponse(200, {"choices": [{"message": {"content": _json.dumps(
        {"product": product, "colour": "সাদা",
         "description": f"ছবিতে {product} দেখা যাচ্ছে", "confidence": confidence})}}]})


# ---------- LLM client ----------

def test_llm_missing_key_raises_clear_error():
    with pytest.raises(LLMError) as e:
        LLMClient(api_key="")
    assert "OPENAI_API_KEY" in str(e.value)

def test_llm_chat_success_with_fake_http():
    client = LLMClient(api_key="test-key", http_client=FakeClient(_chat_ok("সালাম! দোকান খোলা আছে।")))
    assert client.chat([{"role": "user", "content": "খোলা আছে?"}]) == "সালাম! দোকান খোলা আছে।"

def test_llm_chat_http_error_raises():
    client = LLMClient(api_key="test-key", http_client=FakeClient(FakeResponse(401, {})))
    with pytest.raises(LLMError):
        client.chat([{"role": "user", "content": "hi"}])

def test_llm_chat_timeout_raises():
    client = LLMClient(api_key="test-key",
                       http_client=FakeClient(exc=httpx.TimeoutException("slow")))
    with pytest.raises(LLMError):
        client.chat([{"role": "user", "content": "hi"}])

def test_catalog_context_has_real_prices_not_guesses():
    ctx = build_catalog_context(SAMPLE_PRODUCTS)
    assert "1250" in ctx and "সুতি পাঞ্জাবি" in ctx
    assert "60" in ctx and "120" in ctx and "COD" in ctx

# ---------- generate_with_llm ----------

def test_generate_with_llm_no_key_raises(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    with pytest.raises(LLMError):
        generate_with_llm("দোকান কখন খোলে?")

def test_generate_with_llm_success_mocked(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(llm_mod.httpx, "Client",
                        lambda **kw: FakeClient(_chat_ok("দোকান সকাল ৯টায় খোলে।")))
    assert generate_with_llm("দোকান কখন খোলে?") == "দোকান সকাল ৯টায় খোলে।"

# ---------- generate_reply: LLM শুধু অজানা প্রশ্নে, দামে নয় ----------

def test_generate_reply_unknown_uses_llm_when_key_set(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(llm_mod.httpx, "Client",
                        lambda **kw: FakeClient(_chat_ok("দোকান সকাল ৯টায় খোলে।")))
    r = generate_reply("আপনাদের দোকান কখন খোলে?", SAMPLE_PRODUCTS)
    assert r["reply"] == "দোকান সকাল ৯টায় খোলে।"
    assert r["handoff"] is False

def test_generate_reply_unknown_falls_back_on_llm_failure(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(llm_mod.httpx, "Client",
                        lambda **kw: FakeClient(exc=httpx.TimeoutException("slow")))
    r = generate_reply("আপনাদের দোকান কখন খোলে?", SAMPLE_PRODUCTS)
    assert r["handoff"] is True
    assert "বুঝতে পারিনি" in r["reply"]

def test_generate_reply_price_never_uses_llm(monkeypatch):
    # LLM ভুল দাম (৯৯৯) বললেও ক্যাটালগের দামই (১২৫০) আসতে হবে
    import app.ai.reply_engine as engine
    monkeypatch.setattr(engine, "generate_with_llm",
                        lambda *a, **k: "দাম 999 টাকা")
    r = generate_reply("পাঞ্জাবির দাম কত?", SAMPLE_PRODUCTS)
    assert "1250" in r["reply"] and "999" not in r["reply"]

def test_generate_reply_unknown_no_key_hands_over(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    r = generate_reply("আপনাদের রিফান্ড নীতি কী?", SAMPLE_PRODUCTS)
    assert r["handoff"] is True

# ---------- Vision (real) ----------

def test_vision_real_high_confidence_matches():
    p = RealVisionProvider("test-key", http_client=FakeClient(_vision_ok("panjabi", 0.92)))
    res = p.match(b"fake-image-bytes", "photo.jpg")
    assert res.matched_sku == "PNJ-001"
    assert res.confidence >= 0.7 and res.needs_human is False

def test_vision_real_low_confidence_goes_to_human():
    p = RealVisionProvider("test-key", http_client=FakeClient(_vision_ok("panjabi", 0.4)))
    res = p.match(b"fake-image-bytes", "photo.jpg")
    assert res.matched_sku is None
    assert res.needs_human is True

def test_vision_real_unknown_product_goes_to_human():
    p = RealVisionProvider("test-key", http_client=FakeClient(_vision_ok("other", 0.9)))
    res = p.match(b"fake-image-bytes", "photo.jpg")
    assert res.matched_sku is None and res.needs_human is True

def test_vision_real_api_failure_goes_to_human():
    p = RealVisionProvider("test-key", http_client=FakeClient(FakeResponse(500, {})))
    res = p.match(b"fake-image-bytes", "photo.jpg")
    assert res.needs_human is True and res.matched_sku is None

def test_vision_empty_bytes_no_api_call():
    def _boom(*a, **k):
        raise AssertionError("খালি ছবিতে API কল হওয়ার কথা নয়")
    p = RealVisionProvider("test-key", http_client=FakeClient(exc=AssertionError("no call")))
    res = p.match(b"", "photo.jpg")
    assert res.needs_human is True

# ---------- STT (real Whisper) ----------

def test_stt_real_success():
    p = RealSTTProvider("test-key",
                        http_client=FakeClient(FakeResponse(200, {"text": "পাঞ্জাবির দাম কত?"})))
    t = p.transcribe(b"ogg-bytes", "voice.ogg")
    assert t.ok is True and t.text == "পাঞ্জাবির দাম কত?"

def test_stt_real_api_failure_ok_false():
    p = RealSTTProvider("test-key", http_client=FakeClient(FakeResponse(400, {})))
    assert p.transcribe(b"ogg-bytes", "voice.ogg").ok is False

def test_stt_too_long_audio_ok_false_without_call():
    p = RealSTTProvider("test-key", http_client=FakeClient(exc=AssertionError("no call")))
    assert p.transcribe(b"x" * (2 * 1024 * 1024 + 1), "voice.ogg").ok is False

def test_handle_voice_stt_failure_asks_to_repeat_or_type(monkeypatch):
    import app.conversations as conv
    failing = RealSTTProvider("test-key", http_client=FakeClient(FakeResponse(400, {})))
    monkeypatch.setattr(conv, "get_stt_provider", lambda **kw: failing)
    reply = handle_voice("88017", b"ogg-bytes")
    assert "আবার" in reply or "টাইপ" in reply

# ---------- config ----------

def test_config_model_defaults_exist():
    assert settings.LLM_MODEL  # ডিফল্ট gpt-4o-mini
    assert settings.VISION_MODEL  # ডিফল্ট gpt-4o
    assert settings.STT_MODEL  # ডিফল্ট whisper-1
