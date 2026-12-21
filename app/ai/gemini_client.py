"""Gemini provider — chat, image, voice একই মডেলে (gemini-3.5-flash-lite).

কী শুধু .env-এর GEMINI_API_KEY থেকে আসে। GEMINI_API_KEY থাকলে এটাই
প্রথম পছন্দ; না থাকলে OpenAI, তাও না থাকলে mock/rule fallback।
"""
import base64
import json
import re
import httpx
from app.ai.llm_client import (LLMError, SYSTEM_PROMPT_TEMPLATE,
                               build_catalog_context, knowledge_section)

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


class GeminiClient:
    def __init__(self, api_key: str, model: str = DEFAULT_GEMINI_MODEL,
                 timeout: float = 30.0, http_client=None):
        if not (api_key or "").strip():
            raise LLMError("GEMINI_API_KEY সেট করা নেই — Render-এর Environment-এ বসান।")
        self.api_key = api_key
        self.model = model or DEFAULT_GEMINI_MODEL
        self.timeout = timeout
        self._http_client = http_client

    def _client(self):
        return self._http_client if self._http_client is not None else httpx.Client(timeout=self.timeout)

    def generate(self, parts, system: str = "", temperature: float = 0.3,
                 max_tokens: int = 300, history=None) -> str:
        # আগের কথোপকথন (শেষ ~১০ মেসেজ) — Gemini-র multi-turn ফরম্যাটে:
        # গ্রাহক = user, বট = model; বর্তমান মেসেজ সবার শেষে
        contents = []
        for msg in (history or []):
            content = str(msg.get("content") or "").strip()
            if not content:
                continue
            role = "model" if msg.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": content}]})
        contents.append({"role": "user", "parts": parts})
        payload = {"contents": contents,
                   "generationConfig": {"temperature": temperature,
                                        "maxOutputTokens": max_tokens}}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        try:
            resp = self._client().post(
                f"{GEMINI_BASE_URL}/models/{self.model}:generateContent",
                headers={"x-goog-api-key": self.api_key,
                         "Content-Type": "application/json"}, json=payload)
        except httpx.TimeoutException as e:
            raise LLMError("Gemini-এর উত্তর আসতে বেশি সময় লাগছে (timeout)।") from e
        except httpx.HTTPError as e:
            raise LLMError(f"Gemini সার্ভারে পৌঁছানো যায়নি: {e}") from e
        if resp.status_code != 200:
            raise LLMError(f"Gemini API ভুল করেছে (HTTP {resp.status_code}) — কী বা মডেল যাচাই করুন।")
        try:
            parts_out = resp.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts_out).strip()
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise LLMError("Gemini থেকে বোঝা যায়নি এমন উত্তর এসেছে।") from e
        if not text:
            raise LLMError("Gemini খালি উত্তর দিয়েছে।")
        return text

    def chat_reply(self, text: str, products=None, shop_name: str = "ধ্রুব শপ",
                   catalog_context: str = "", knowledge_text: str = "",
                   delivery_dhaka: int = 60, delivery_outside: int = 120,
                   history=None) -> str:
        if catalog_context:
            # context-এ নলেজ আগে থেকেই থাকলে দুবার যোগ হবে না
            section = knowledge_section(knowledge_text)
            context = catalog_context + (section if section and section.strip() not in catalog_context else "")
        else:
            context = build_catalog_context(
                products or [], shop_name, delivery_dhaka=delivery_dhaka,
                delivery_outside=delivery_outside, knowledge_text=knowledge_text)
        system = SYSTEM_PROMPT_TEMPLATE.format(shop=shop_name) + "\n\n" + context
        return self.generate([{"text": text}], system=system, history=history)

    def describe_image(self, image_bytes: bytes, prompt: str,
                       mime_type: str = "image/jpeg") -> str:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        return self.generate(
            [{"text": prompt},
             {"inline_data": {"mime_type": mime_type, "data": b64}}],
            temperature=0.0, max_tokens=200)

    def transcribe_audio(self, audio_bytes: bytes,
                         mime_type: str = "audio/ogg") -> str:
        b64 = base64.b64encode(audio_bytes).decode("ascii")
        return self.generate(
            [{"text": "Transcribe this voice message exactly as spoken "
                      "(Bengali/English/Banglish). Output only the transcript text."},
             {"inline_data": {"mime_type": mime_type, "data": b64}}],
            temperature=0.0, max_tokens=500)


    def normalize_query(self, text: str) -> str:
        """মেসেজ থেকে ওষুধ/পণ্যের নাম+শক্তি বের করা — খোঁজা ব্যর্থ হলে retry-র জন্য।"""
        raw = self.generate(
            [{"text": "Extract the medicine/product name and strength from this "
                      "customer message (Bengali/English/Banglish). Reply ONLY JSON: "
                      "{\"name\": \"...\", \"strength\": \"...\"} with English "
                      "spelling of the brand name. Empty strings if none.\n"
                      f"Message: {text}"}],
            temperature=0.0, max_tokens=80)
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            return ""
        try:
            data = json.loads(m.group(0))
        except ValueError:
            return ""
        return " ".join(str(data.get(k) or "").strip()
                        for k in ("name", "strength")).strip()
