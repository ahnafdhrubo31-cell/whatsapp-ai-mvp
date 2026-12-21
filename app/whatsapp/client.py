"""WhatsApp Cloud API ক্লায়েন্ট — MOCK_MODE=true হলে কোনো আসল কল হয় না।

আসল পথ: POST https://graph.facebook.com/{version}/{phone_number_id}/messages
হেডার: Authorization: Bearer WHATSAPP_TOKEN
"""
import httpx

from app.config import settings

# টেস্টে কী পাঠানো হলো তা দেখার জন্য ইন-মেমরি আউটবক্স (mock-এই ব্যবহৃত হয়)
OUTBOX: list[dict] = []

# typing indicator আউটবক্সে রাখা হয় না (ওটা উত্তর নয়) — টেস্টের জন্য আলাদা লগ
TYPING_LOG: list[dict] = []

class WhatsAppClient:
    def __init__(self, mock: bool | None = None,
                 phone_number_id: str = "", token: str = ""):
        # দোকানভিত্তিক পরিচয় দিলে সেটাই; না দিলে env-এর default নম্বর।
        # দোকানের token থাকলে mock নয় (MOCK_MODE=true জোর করে থাকলে mock-ই)।
        self.phone_number_id = phone_number_id or settings.WHATSAPP_PHONE_NUMBER_ID
        self.token = token or settings.WHATSAPP_TOKEN
        if mock is None:
            mock = settings.MOCK_MODE == "true" or not self.token
        self.mock = mock

    def _post_message(self, payload: dict, timeout: float = 20) -> dict:
        url = (f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/"
               f"{self.phone_number_id}/messages")
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        r = httpx.post(url, json=payload, headers=headers, timeout=timeout)
        try:
            r.raise_for_status()
        except httpx.HTTPStatusError:
            # Meta-র আসল ভুলের বার্তা (কোড/কারণ) Render লগে দেখা যাবে —
            # না হলে শুধু "400" দেখে কারণ বোঝা যায় না
            print(f"[whatsapp] send failed: status={r.status_code} body={r.text[:500]}")
            raise
        return r.json()

    def mark_read_typing(self, message_id: str) -> bool:
        """আসা মেসেজ read দেখানো + 'লিখছে…' (typing) ডট দেখানো।

        উত্তর তৈরি হতে সময় লাগলেও কাস্টমার বুঝবে ওপাশে কাজ চলছে,
        অপেক্ষা করবে। Best effort: ব্যর্থ হলে শুধু লগ, কখনো exception
        ছুড়ে উত্তর আটকায় না। ছোট timeout যাতে প্রসেসিং দেরি না হয়।
        Meta-র নিয়মে typing উত্তর পাঠালে বা ~২৫ সেকেন্ডে নিজে থামে।
        """
        if not message_id:
            return False
        payload = {"messaging_product": "whatsapp", "status": "read",
                   "message_id": message_id,
                   "typing_indicator": {"type": "text"}}
        if self.mock:
            TYPING_LOG.append({"message_id": message_id, "mock": True,
                               "payload": payload})
            return True
        if not self.phone_number_id or not self.token:
            return False
        try:
            self._post_message(payload, timeout=5)
            return True
        except Exception as e:
            print(f"[whatsapp] typing indicator failed: {type(e).__name__}: {e}")
            return False

    def send_text(self, to: str, body: str) -> dict:
        if self.mock:
            msg = {"to": to, "body": body, "from_phone_id": self.phone_number_id,
                   "id": f"mock-{len(OUTBOX)+1:04d}", "mock": True}
            OUTBOX.append(msg)
            return msg
        return self._post_message(
            {"messaging_product": "whatsapp", "to": to,
             "type": "text", "text": {"body": body}})

    def send_image(self, to: str, image_url: str, caption: str = "") -> dict:
        """প্রোডাক্টের আসল ছবি (ওয়েবসাইটের image link) WhatsApp-এ পাঠানো।"""
        if self.mock:
            msg = {"to": to, "type": "image", "image_url": image_url,
                   "caption": caption, "id": f"mock-img-{len(OUTBOX)+1:04d}",
                   "mock": True}
            OUTBOX.append(msg)
            return msg
        image = {"link": image_url}
        if caption:
            image["caption"] = caption[:1024]
        return self._post_message(
            {"messaging_product": "whatsapp", "to": to,
             "type": "image", "image": image})

    def send_template(self, to: str, template_name: str, params: list[str] | None = None) -> dict:
        """২৪ ঘণ্টার উইন্ডোর বাইরে ফলোআপ পাঠাতে Meta-অনুমোদিত টেমপ্লেট লাগে।
        TODO (লাইভে): Meta-তে টেমপ্লেট অনুমোদন নিয়ে নামটি এখানে বসান।"""
        if self.mock:
            msg = {"to": to, "template": template_name, "params": params or [],
                   "id": f"mock-tpl-{len(OUTBOX)+1:04d}", "mock": True}
            OUTBOX.append(msg)
            return msg
        url = (f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/"
               f"{self.phone_number_id}/messages")
        payload = {"messaging_product": "whatsapp", "to": to, "type": "template",
                   "template": {"name": template_name, "language": {"code": "bn"},
                                "components": [{"type": "body", "parameters":
                                    [{"type": "text", "text": p} for p in (params or [])]}]}}
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        r = httpx.post(url, json=payload, headers=headers, timeout=20)
        r.raise_for_status()
        return r.json()

    def download_media(self, media_id: str) -> bytes:
        return self.download_media_with_mime(media_id)[0]

    def download_media_with_mime(self, media_id: str):
        """Meta media id -> (bytes, mime). Graph: GET /{id} url, Bearer দিয়ে ডাউনলোড।"""
        if self.mock or not media_id:
            return b"", ""
        headers = {"Authorization": f"Bearer {self.token}"}
        meta = httpx.get(f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{media_id}",
                         headers=headers, timeout=20)
        meta.raise_for_status()
        info = meta.json()
        url, mime = info.get("url", ""), info.get("mime_type", "")
        if not url:
            raise ValueError("media url missing")
        r = httpx.get(url, headers=headers, timeout=30, follow_redirects=True)
        r.raise_for_status()
        return r.content, mime or r.headers.get("content-type", "")
