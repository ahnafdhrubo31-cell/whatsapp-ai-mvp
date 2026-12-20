"""আসল AI (LLM) ক্লায়েন্ট — OpenAI-compatible API।

কী শুধু .env-এর OPENAI_API_KEY থেকে আসে, কোডে/চ্যাটে কখনো হার্ডকোড
করা হয় না। কী না থাকলে LLMClient তৈরি করলেই পরিষ্কার ভুল (বাংলায়)
দেখাবে, আর রুল-ভিত্তিক রিপ্লাই ইঞ্জিন চলতে থাকবে।

ডিজাইন: httpx দিয়ে সরাসরি HTTP কল (openai SDK লাগে না)।
টেস্টে আসল API কল হয় না — httpx.Client-কে fake দিয়ে বদলে পরীক্ষা করা হয়।
"""
import httpx

DEFAULT_BASE_URL = "https://api.openai.com/v1"


class LLMError(Exception):
    """LLM কলে কিছু গেলে — কী নেই, টাইমআউট, API ভুল ইত্যাদি।"""


SYSTEM_PROMPT_TEMPLATE = """তুমি {shop} দোকানের WhatsApp সহকারী। কাস্টমারের ভাষায় উত্তর দাও — \
কাস্টমার বাংলায় লিখলে বাংলায়, ইংরেজিতে লিখলে ইংরেজিতে, বাংলিশে লিখলে বাংলিশে।
উত্তর ছোট রাখো, WhatsApp-এর মতো করে — সাধারণত ৩-৪ লাইনের বেশি নয় (অর্ডারের হিসাব ছাড়া)।
নিচের ক্যাটালগের তথ্য ছাড়া দাম, স্টক, ডেলিভারি চার্জ বা পেমেন্ট নিয়ে কিছু বলবে না — \
কখনো আন্দাজে দাম বা স্টক বানাবে না। ক্যাটালগে নেই এমন প্রোডাক্ট চাইলে সেটা নেই বলে জানাও \
আর মানুষের (এজেন্টের) কাছে পাঠানোর কথা বলো। পেমেন্ট শুধু ক্যাশ অন ডেলিভারি (COD)।
ডেলিভারি: ঢাকার ভেতরে ৬০ টাকা, ঢাকার বাইরে ১২০ টাকা।"""


def build_catalog_context(products, shop_name: str = "ধ্রুব শপ",
                          delivery_dhaka: int = 60,
                          delivery_outside: int = 120) -> str:
    """RAG কনটেক্সট — ক্যাটালগের সত্যি তথ্য দিয়েই LLM উত্তর দেবে।"""
    lines = [f"দোকান: {shop_name}",
             f"ডেলিভারি চার্জ: ঢাকার ভেতরে {delivery_dhaka} টাকা, ঢাকার বাইরে {delivery_outside} টাকা।",
             "পেমেন্ট: শুধু ক্যাশ অন ডেলিভারি (COD)।",
             "প্রোডাক্ট ক্যাটালগ:"]
    for p in products or []:
        lines.append(
            f"- {p.get('sku', '')}: {p.get('name_bn', '')} ({p.get('name', '')}) — "
            f"দাম {p.get('price', 0):.0f} টাকা, "
            f"স্টক {str(p['stock']) + 'টি' if p.get('stock') is not None else 'অজানা (শেষ বলা যাবে না)'}, "
            f"ভ্যারিয়েন্ট: {p.get('variants', '')}")
    return "\n".join(lines)


class LLMClient:
    """OpenAI-compatible chat completion — পাতলা wrapper।"""

    def __init__(self, api_key: str, model: str = "gpt-4o-mini",
                 base_url: str = DEFAULT_BASE_URL, timeout: float = 20.0,
                 http_client=None):
        if not (api_key or "").strip():
            raise LLMError(
                "OPENAI_API_KEY সেট করা নেই — .env ফাইলে OPENAI_API_KEY বসান। "
                "কী কখনো চ্যাটে বা কোডে পাঠাবেন না, শুধু .env-এ রাখুন।")
        self.api_key = api_key
        self.model = model or "gpt-4o-mini"
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self._http_client = http_client  # টেস্টে fake দেওয়া যায়

    def _client(self):
        if self._http_client is not None:
            return self._http_client
        return httpx.Client(timeout=self.timeout)

    def chat(self, messages, temperature: float = 0.3,
             max_tokens: int = 300) -> str:
        """messages: [{"role": "system"/"user", "content": str}] -> উত্তরের টেক্সট।"""
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}",
                   "Content-Type": "application/json"}
        payload = {"model": self.model, "messages": messages,
                   "temperature": temperature, "max_tokens": max_tokens}
        try:
            resp = self._client().post(url, headers=headers, json=payload)
        except httpx.TimeoutException as e:
            raise LLMError("LLM-এর উত্তর আসতে বেশি সময় লাগছে (timeout) — আবার চেষ্টা করুন।") from e
        except httpx.HTTPError as e:
            raise LLMError(f"LLM সার্ভারে পৌঁছানো যায়নি: {e}") from e
        if resp.status_code != 200:
            raise LLMError(f"LLM API ভুল করেছে (HTTP {resp.status_code}) — কী বা মডেল যাচাই করুন।")
        try:
            content = resp.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise LLMError("LLM থেকে বোঝা যায়নি এমন উত্তর এসেছে।") from e
        if not (content or "").strip():
            raise LLMError("LLM খালি উত্তর দিয়েছে।")
        return content.strip()

    def chat_reply(self, text: str, products=None,
                   shop_name: str = "ধ্রুব শপ") -> str:
        """কাস্টমারের মেসেজ + ক্যাটালগ কনটেক্সট -> ছোট WhatsApp উত্তর।"""
        context = build_catalog_context(products or [], shop_name)
        messages = [
            {"role": "system",
             "content": SYSTEM_PROMPT_TEMPLATE.format(shop=shop_name) + "\n\n" + context},
            {"role": "user", "content": text},
        ]
        return self.chat(messages)
