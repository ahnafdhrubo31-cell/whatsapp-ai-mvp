"""ছবি চেনা (Vision) — প্লাগেবল মডিউল।

MockVision — ফাইলের নামে মেলায় (ট্রায়াল/টেস্টের জন্য)।
RealVisionProvider — আসল Vision LLM (ডিফল্ট gpt-4o): ছবি base64 করে
পাঠিয়ে প্রোডাক্টের বিবরণ নেয়, ক্যাটালগের সঙ্গে মেলায়। আত্মবিশ্বাস
(confidence) 0.7-এর কম হলে অনুমান নয় — needs_human=True।
"""
import base64
import json
import re

import httpx
from dataclasses import dataclass

# Vision মডেলের উত্তরের প্রোডাক্ট-লেবেল -> ক্যাটালগ SKU
_VISION_LABELS = {
    "panjabi": "PNJ-001", "পাঞ্জাবি": "PNJ-001",
    "t-shirt": "SHR-002", "tshirt": "SHR-002", "টি-শার্ট": "SHR-002",
    "sneakers": "SHOE-003", "sneaker": "SHOE-003", "shoe": "SHOE-003", "জুতা": "SHOE-003",
    "handbag": "BG-004", "bag": "BG-004", "ব্যাগ": "BG-004",
    "watch": "WCH-005", "ঘড়ি": "WCH-005",
}

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB-এর বেশি ছবি পাঠানো হয় না

@dataclass
class VisionResult:
    matched_sku: str | None
    confidence: float  # 0.0–1.0
    label: str  # AI কী দেখল
    needs_human: bool = False

class MockVisionProvider:
    """নাম-ভিত্তিক মক: 'panjabi.jpg' -> PNJ-001। ট্রায়াল/টেস্টের জন্য।"""
    KEYWORDS = {
        "panjabi": "PNJ-001", "পাঞ্জাবি": "PNJ-001",
        "tshirt": "SHR-002", "t-shirt": "SHR-002", "টি-শার্ট": "SHR-002",
        "sneaker": "SHOE-003", "shoe": "SHOE-003", "জুতা": "SHOE-003",
        "bag": "BG-004", "handbag": "BG-004", "ব্যাগ": "BG-004",
        "watch": "WCH-005", "ঘড়ি": "WCH-005",
    }

    def match(self, image_bytes: bytes, filename: str = "") -> VisionResult:
        name = (filename or "").lower()
        for kw, sku in self.KEYWORDS.items():
            if kw in name:
                return VisionResult(matched_sku=sku, confidence=0.92,
                                    label=f"ছবিতে {sku} প্রোডাক্টটি দেখা যাচ্ছে (mock)")
        return VisionResult(matched_sku=None, confidence=0.0,
                            label="ছবিটি ক্যাটালগের সঙ্গে নিশ্চিতভাবে মেলেনি",
                            needs_human=True)

class RealVisionProvider:
    """আসল Vision LLM — ছবি -> বিবরণ -> ক্যাটালগ মেলানো।

    কী না থাকলে তৈরি করাই যাবে না (ValueError)। ছবি খালি বা অনেক বড়
    হলে, বা আত্মবিশ্বাস 0.7-এর কম হলে, অনুমান না করে needs_human=True।
    """
    def __init__(self, api_key: str, model: str = "gpt-4o",
                 base_url: str = "https://api.openai.com/v1",
                 timeout: float = 30.0, http_client=None):
        if not (api_key or "").strip():
            raise ValueError("RealVisionProvider-এর জন্য API key লাগবে — .env-এ OPENAI_API_KEY বসান")
        self.api_key = api_key
        self.model = model or "gpt-4o"
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.timeout = timeout
        self._http_client = http_client

    def _client(self):
        return self._http_client if self._http_client is not None else httpx.Client(timeout=self.timeout)

    def match(self, image_bytes: bytes, filename: str = "") -> VisionResult:
        if not image_bytes:
            return VisionResult(matched_sku=None, confidence=0.0,
                                label="ছবি পাওয়া যায়নি",
                                needs_human=True)
        if len(image_bytes) > MAX_IMAGE_BYTES:
            return VisionResult(matched_sku=None, confidence=0.0,
                                label="ছবিটি অনেক বড় — ছোট/স্পষ্ট ছবি পাঠান",
                                needs_human=True)
        b64 = base64.b64encode(image_bytes).decode("ascii")
        prompt = ("Describe this product photo in JSON only, no other text: "
                  '{"product": "<one of: panjabi, t-shirt, sneakers, handbag, watch, other>", '
                  '"colour": "<colour>", "description": "<short description>", '
                  '"confidence": <0.0-1.0>}')
        payload = {
            "model": self.model,
            "max_tokens": 200,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]}],
        }
        try:
            resp = self._client().post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}",
                         "Content-Type": "application/json"},
                json=payload)
        except (httpx.TimeoutException, httpx.HTTPError):
            return VisionResult(matched_sku=None, confidence=0.0,
                                label="ছবি চিনতে সমস্যা হয়েছে — আবার চেষ্টা করুন",
                                needs_human=True)
        if resp.status_code != 200:
            return VisionResult(matched_sku=None, confidence=0.0,
                                label="ছবি চিনতে সমস্যা হয়েছে — আবার চেষ্টা করুন",
                                needs_human=True)
        try:
            content = resp.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError):
            return VisionResult(matched_sku=None, confidence=0.0,
                                label="ছবি চিনতে সমস্যা হয়েছে — আবার চেষ্টা করুন",
                                needs_human=True)
        return _vision_result_from_text(content)

    # নাম-ভিত্তিক মিল (filename-এ সূত্র থাকলে) — Vision-এর ব্যাকআপ হিসেবে
    def match_by_filename(self, filename: str = "") -> VisionResult:
        return MockVisionProvider().match(b"x", filename)


def _vision_result_from_text(content: str) -> VisionResult:
    """Vision মডেলের JSON উত্তর -> VisionResult। 0.7-এর কমে মানুষের কাছে।"""
    label = (content or "").strip()
    data = None
    try:
        data = json.loads(label)
    except ValueError:
        m = re.search(r"\{.*\}", label, re.S)
        if m:
            try:
                data = json.loads(m.group(0))
            except ValueError:
                data = None
    if not isinstance(data, dict):
        # JSON না এলে লেখা থেকে কীওয়ার্ড খোঁজা — নিশ্চিত না হলে মানুষের কাছে
        text = label.lower()
        for kw, sku in _VISION_LABELS.items():
            if kw in text:
                return VisionResult(matched_sku=sku, confidence=0.6,
                                    label=label, needs_human=True)
        return VisionResult(matched_sku=None, confidence=0.0,
                            label=label or "ছবিটি চিনতে পারিনি",
                            needs_human=True)
    try:
        confidence = float(data.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))
    product = str(data.get("product", "") or "").lower().strip()
    label = str(data.get("description", "") or label)
    sku = _VISION_LABELS.get(product)
    if not sku or confidence < 0.7:
        return VisionResult(matched_sku=None, confidence=confidence,
                            label=label, needs_human=True)
    return VisionResult(matched_sku=sku, confidence=confidence,
                        label=label, needs_human=False)


class GeminiVisionProvider:
    """Gemini দিয়ে ছবি চেনা — একই JSON চুক্তি, একই 0.7 নিয়ম।"""
    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite", http_client=None):
        from app.ai.gemini_client import GeminiClient
        self._client = GeminiClient(api_key, model=model, http_client=http_client)
    def match(self, image_bytes: bytes, filename: str = "") -> VisionResult:
        if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
            return VisionResult(matched_sku=None, confidence=0.0,
                                label="ছবি পাওয়া যায়নি বা অনেক বড়", needs_human=True)
        prompt = ("Describe this product photo in JSON only, no other text: "
                  '{"product": "<one of: panjabi, t-shirt, sneakers, handbag, watch, other>", '
                  '"colour": "<colour>", "description": "<short description>", '
                  '"confidence": <0.0-1.0>}')
        try:
            content = self._client.describe_image(image_bytes, prompt)
        except Exception:
            return VisionResult(matched_sku=None, confidence=0.0,
                                label="ছবি চিনতে সমস্যা হয়েছে — আবার চেষ্টা করুন",
                                needs_human=True)
        return _vision_result_from_text(content)

def get_vision_provider(api_key: str = "", model: str = "gpt-4o",
                        gemini_key: str = "", gemini_model: str = "gemini-3.5-flash-lite"):
    if gemini_key:
        return GeminiVisionProvider(gemini_key, model=gemini_model)
    return RealVisionProvider(api_key, model=model) if api_key else MockVisionProvider()

def reply_for_image(result: VisionResult, products) -> str:
    if result.matched_sku:
        p = next((x for x in products if x["sku"] == result.matched_sku), None)
        if p:
            stock = p.get("stock")
            stock_txt = (f"স্টকে {stock}টি আছে। " if stock
                         else "স্টক যাচাই করে জানাচ্ছি। " if stock is None
                         else "এই মুহূর্তে স্টক শেষ। ")
            return (f"ছবির প্রোডাক্টটি পেয়েছি — {p['name_bn']}, দাম {p['price']:.0f} টাকা। "
                    f"{stock_txt}অর্ডার করতে চাইলে 'অর্ডার করতে চাই' লিখুন।")
    return ("দুঃখিত, ছবিটি ক্যাটালগের সঙ্গে নিশ্চিতভাবে মেলাতে পারিনি। "
            "আরেকটু স্পষ্ট ছবি পাঠাবেন, অথবা প্রোডাক্টের নামটি লিখবেন? "
            "আমাদের এজেন্টও দেখে জানাচ্ছেন।")
