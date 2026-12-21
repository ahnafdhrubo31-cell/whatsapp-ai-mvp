"""WhatsApp AI Auto-Reply SaaS — MVP v0.1 (FastAPI)

Webhook যাচাই (GET) + মেসেজ গ্রহণ (POST) + ড্যাশবোর্ড API।
MOCK_MODE=true (ডিফল্ট) হলে কোনো আসল Meta/Steadfast কল হয় না।
"""
from datetime import datetime

from fastapi import FastAPI, Query, Request
from fastapi.responses import PlainTextResponse

from app import models
from app.catalog.products import SAMPLE_PRODUCTS
from app.config import settings
from app.conversations import handle_incoming
from app.dashboard.router import router as dashboard_router
from app.dashboard.web import router as saas_router
from app.database import SessionLocal, init_db
from app.followup.scheduler import schedule_first
from app.whatsapp.client import OUTBOX, WhatsAppClient

app = FastAPI(title="WhatsApp AI Auto-Reply MVP", version="0.1.0")
app.include_router(dashboard_router)
app.include_router(saas_router)

init_db()

def seed_products():
    db = SessionLocal()
    try:
        if db.query(models.Product).count() == 0:
            db.add(models.Shop(name=settings.SHOP_NAME))
            for p in SAMPLE_PRODUCTS:
                db.add(models.Product(sku=p["sku"], name=p["name"], name_bn=p["name_bn"],
                                      price=p["price"], stock=p["stock"],
                                      variants=p["variants"]))
            db.commit()
    finally:
        db.close()

seed_products()

@app.get("/")
def root():
    return {"service": "whatsapp-ai-mvp", "version": "0.1.0",
            "mock_mode": settings.mock_mode, "shop": settings.SHOP_NAME,
            "channel": "whatsapp-only (trial 1 month)",
            "dashboard": "/dashboard", "register": "/register", "login": "/login"}

@app.get("/health")
def health():
    return {"ok": True, "mock_mode": settings.mock_mode, "ai_provider": settings.ai_provider, "time": datetime.utcnow().isoformat()}

# ---- WhatsApp Webhook যাচাই (Meta-র নিয়ম) ----
@app.get("/webhook/whatsapp")
def verify_webhook(hub_mode: str = Query("", alias="hub.mode"),
                   hub_challenge: str = Query("", alias="hub.challenge"),
                   hub_verify_token: str = Query("", alias="hub.verify_token")):
    if hub_mode == "subscribe" and hub_verify_token == settings.VERIFY_TOKEN:
        return PlainTextResponse(hub_challenge)
    return PlainTextResponse("verification failed", status_code=403)

# ---- WhatsApp মেসেজ গ্রহণ ----
@app.post("/webhook/whatsapp")
async def receive_webhook(request: Request):
    payload = await request.json()
    wa = WhatsAppClient()
    try:
        entry = payload["entry"][0]["changes"][0]["value"]
        messages = entry.get("messages", [])
        for m in messages:
            if not _claim_message(m.get("id", "")):
                continue  # Meta retry — এই মেসেজের উত্তর আগেই গেছে
            # উত্তর তৈরির আগেই read + "লিখছে…" দেখানো — কাস্টমার অপেক্ষা
            # করবে, হতাশ হবে না। Best effort, ব্যর্থ হলেও উত্তর চলবে।
            try:
                wa.mark_read_typing(m.get("id", ""))
            except Exception as e:
                print(f"[webhook] typing indicator failed: {e}")
            wa_id = m.get("from", "")
            mtype = m.get("type", "text")
            incoming_text = ""
            if mtype == "text":
                incoming_text = m.get("text", {}).get("body", "")
                reply = handle_incoming(wa_id, "text", body=incoming_text, wa_client=wa)
            elif mtype == "image":
                incoming_text = "[ছবি] " + m.get("image", {}).get("caption", "")
                try:
                    media, mime = wa.download_media_with_mime(m.get("image", {}).get("id", ""))
                except Exception as e:
                    print(f"[webhook] image download failed: {type(e).__name__}: {e}")
                    media, mime = b"", ""
                reply = handle_incoming(wa_id, "image", media_bytes=media,
                                        filename="product.jpg", wa_client=wa)
            elif mtype in ("audio", "voice"):
                incoming_text = "[ভয়েস মেসেজ]"
                media_obj = m.get("audio") or m.get("voice") or {}
                try:
                    media, mime = wa.download_media_with_mime(media_obj.get("id", ""))
                    print(f"[webhook] voice downloaded bytes={len(media)} mime={mime or media_obj.get('mime_type','')}")
                except Exception as e:
                    print(f"[webhook] voice download failed: {type(e).__name__}: {e}")
                    media, mime = b"", ""
                ext = "ogg" if "ogg" in (mime or media_obj.get("mime_type","")) else "mp3"
                reply = handle_incoming(wa_id, "audio", media_bytes=media,
                                        filename=f"voice.{ext}", wa_client=wa)
            else:
                incoming_text = f"[{mtype}]"
                reply = "দুঃখিত, এই ধরনের মেসেজ এখনো সাপোর্ট করা হয় না। টেক্সট, ছবি বা ভয়েস পাঠান।"
            # উত্তর পাঠানো ব্যর্থ হলেও webhook 200 দেবে — না হলে Meta একই
            # মেসেজ ৫ বার পাঠিয়ে লগ ভরে ফেলে; ভুলটা উপরে লগে থাকবে
            # খালি reply = দোকান hold/inactive, বট উত্তর দেবে না
            if reply:
                try:
                    wa.send_text(wa_id, reply)
                except Exception as e:
                    print(f"[webhook] reply failed for {wa_id}: {e}")
            # ড্যাশবোর্ডে কথোপকথন দেখানোর জন্য মেসেজ সেভ (default shop)
            _log_conversation(wa_id, mtype, incoming_text, reply,
                              m.get("id", ""))
            # আগ্রহী কাস্টমার চিহ্নিত করা — ফলোআপের জন্য (DB-তে FollowUp রো)
            _track_interest(wa_id, reply)
    except (KeyError, IndexError, TypeError):
        # Meta-র status update ইত্যাদি — উত্তর দেওয়ার কিছু নেই
        pass
    return {"ok": True}

_SEEN_MESSAGE_IDS: set = set()


def _claim_message(message_id: str) -> bool:
    """মেসেজ id প্রথমবার হলে True (DB-তে সেভ), retry হলে False।"""
    if not message_id:
        return True
    if message_id in _SEEN_MESSAGE_IDS:
        return False
    _SEEN_MESSAGE_IDS.add(message_id)
    if len(_SEEN_MESSAGE_IDS) > 5000:
        _SEEN_MESSAGE_IDS.clear()
        _SEEN_MESSAGE_IDS.add(message_id)
    db = SessionLocal()
    try:
        if db.get(models.ProcessedMessage, message_id):
            return False
        db.add(models.ProcessedMessage(wa_message_id=message_id))
        db.commit()
        return True
    except Exception:
        db.rollback()
        return True  # DB সমস্যায় উত্তর আটকানো যাবে না; in-memory dedupe আছে
    finally:
        db.close()


def _log_conversation(wa_id: str, msg_type: str, incoming: str,
                      reply: str, wa_message_id: str = ""):
    """কথোপকথন DB-তে রাখা — ড্যাশবোর্ডে দেখানোর জন্য।

    ব্যর্থ হলে চুপচাপ বাদ — বটের উত্তর কখনো আটকাবে না।
    বট আপাতত default shop (id 1)-এর; multi-tenant রাউটিং পরে।
    """
    db = SessionLocal()
    try:
        conv = (db.query(models.Conversation)
                .filter(models.Conversation.shop_id == 1,
                        models.Conversation.customer_wa_id == wa_id,
                        models.Conversation.status != "closed")
                .order_by(models.Conversation.id.desc()).first())
        if not conv:
            conv = models.Conversation(shop_id=1, customer_wa_id=wa_id)
            db.add(conv)
            db.flush()
        db.add(models.Message(conversation_id=conv.id, direction="in",
                              msg_type=msg_type, body=incoming,
                              wa_message_id=wa_message_id))
        if reply:  # hold অবস্থায় আসা মেসেজ থাকে, ভুয়া উত্তর নয়
            db.add(models.Message(conversation_id=conv.id, direction="out",
                                  msg_type="text", body=reply))
        db.commit()
    except Exception as e:
        db.rollback()
        print(f"[webhook] conversation log failed for {wa_id}: {e}")
    finally:
        db.close()


def _track_interest(wa_id: str, reply: str):
    """দাম জেনে অর্ডার না করলে ফলোআপ নির্ধারণ — প্রথমটি ~৪ ঘণ্টা পর।"""
    if "দাম" not in reply:
        return
    db = SessionLocal()
    try:
        existing = db.query(models.FollowUp).filter(
            models.FollowUp.customer_wa_id == wa_id,
            models.FollowUp.status == "scheduled").first()
        if not existing:
            db.add(models.FollowUp(customer_wa_id=wa_id, next_at=schedule_first(datetime.utcnow())))
            db.commit()
    finally:
        db.close()

@app.get("/debug/outbox")
def debug_outbox():
    """Mock-এ কী পাঠানো হলো তা দেখা (ট্রায়াল/ডিবাগের জন্য)।"""
    return {"outbox": OUTBOX}
