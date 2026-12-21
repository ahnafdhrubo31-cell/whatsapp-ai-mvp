"""ভয়েস বোঝা (Speech-to-Text) — শুনবে, উত্তর দেবে টেক্সটে (ভয়েস রিপ্লাই নয়)।

MockSTT — টেস্টে নির্দিষ্ট টেক্সট ইনজেক্ট করা যায়।
RealSTTProvider — আসল Whisper API (ডিফল্ট whisper-1): WhatsApp .ogg/opus
অডিও পাঠিয়ে বাংলা/ইংরেজি/বাংলিশ টেক্সট নেয়। অডিও অনেক বড় (>২ মিনিট
ধরা হয়, ~২ MB-এর বেশি), খালি, বা API ব্যর্থ হলে ok=False — তখন
আবার বলতে বা টাইপ করতে বলা হয়, অনুমান করা হয় না।
"""
import httpx
from dataclasses import dataclass

# WhatsApp opus ভয়েস মোটামুটি ~১-২ KB/সেকেন্ড — ২ মিনিট ≈ ২ MB ধরা হলো
MAX_AUDIO_BYTES = 2 * 1024 * 1024

@dataclass
class Transcript:
    text: str
    language: str = "bn"
    ok: bool = True

class MockSTTProvider:
    """টেস্ট/ট্রায়ালের জন্য: preset_text দিলে সেটাই ফেরত দেয়।"""
    def __init__(self, preset_text: str = ""):
        self.preset_text = preset_text

    def transcribe(self, audio_bytes: bytes, filename: str = "") -> Transcript:
        if self.preset_text:
            return Transcript(text=self.preset_text)
        # আসল অডিও, কিন্তু STT কী নেই — অনুমান নয়, টাইপ করতে বলা হবে
        return Transcript(text="", ok=False)

class RealSTTProvider:
    """আসল Whisper API — অডিও -> টেক্সট (ভাষা অটো: বাংলা/ইংরেজি)।"""
    def __init__(self, api_key: str, model: str = "whisper-1",
                 base_url: str = "https://api.openai.com/v1",
                 timeout: float = 60.0, http_client=None):
        if not (api_key or "").strip():
            raise ValueError("RealSTTProvider-এর জন্য API key লাগবে — .env-এ OPENAI_API_KEY বসান")
        self.api_key = api_key
        self.model = model or "whisper-1"
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.timeout = timeout
        self._http_client = http_client

    def _client(self):
        return self._http_client if self._http_client is not None else httpx.Client(timeout=self.timeout)

    def transcribe(self, audio_bytes: bytes, filename: str = "") -> Transcript:
        if not audio_bytes:
            return Transcript(text="", ok=False)
        if len(audio_bytes) > MAX_AUDIO_BYTES:
            # ২ মিনিটের বেশি ভয়েস — ছোট করে আবার পাঠাতে বলতে হবে
            return Transcript(text="", ok=False)
        name = (filename or "voice.ogg").split("/")[-1] or "voice.ogg"
        files = {"file": (name, audio_bytes, "audio/ogg")}
        data = {"model": self.model}  # language দেওয়া হয়নি — Whisper নিজে চিনবে (bn/en)
        try:
            resp = self._client().post(
                f"{self.base_url}/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                files=files, data=data)
        except (httpx.TimeoutException, httpx.HTTPError):
            return Transcript(text="", ok=False)
        if resp.status_code != 200:
            return Transcript(text="", ok=False)
        try:
            text = (resp.json().get("text") or "").strip()
        except ValueError:
            return Transcript(text="", ok=False)
        if not text:
            return Transcript(text="", ok=False)
        return Transcript(text=text, ok=True)


class GeminiSTTProvider:
    """Gemini অডিও ইনপুট দিয়ে ভয়েস -> টেক্সট।"""
    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite", http_client=None):
        from app.ai.gemini_client import GeminiClient
        self._client = GeminiClient(api_key, model=model, http_client=http_client)
    def transcribe(self, audio_bytes: bytes, filename: str = "") -> Transcript:
        if not audio_bytes or len(audio_bytes) > MAX_AUDIO_BYTES:
            return Transcript(text="", ok=False)
        mime = "audio/mpeg" if (filename or "").endswith(".mp3") else "audio/ogg"
        try:
            text = self._client.transcribe_audio(audio_bytes, mime_type=mime).strip()
        except Exception as e:
            print(f"[stt] gemini transcribe failed bytes={len(audio_bytes)} mime={mime}: {type(e).__name__}: {e}")
            return Transcript(text="", ok=False)
        return Transcript(text=text, ok=bool(text))

def get_stt_provider(api_key: str = "", preset_text: str = "",
                     model: str = "whisper-1", gemini_key: str = "",
                     gemini_model: str = "gemini-3.5-flash-lite"):
    if gemini_key:
        return GeminiSTTProvider(gemini_key, model=gemini_model)
    return RealSTTProvider(api_key, model=model) if api_key else MockSTTProvider(preset_text)
