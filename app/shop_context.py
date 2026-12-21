"""বট কোন দোকানের হয়ে উত্তর দেবে — multi-tenant রাউটিং।

Webhook-এর metadata.phone_number_id দিয়ে দোকান চেনা হয়: যে দোকানের
whatsapp_phone_number_id মিলবে, ক্যাটালগ/নলেজ/ডেলিভারি/অর্ডার সব
তারই হবে, উত্তর যাবে তার নিজের token দিয়ে। কোনো দোকান না মিললে
default/admin shop (আগের আচরণ) — env CATALOGUE_URL তখনই চলবে যখন
ড্যাশবোর্ডে URL বসানো নেই।
"""
from dataclasses import dataclass, field
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo

from app import models
from app.catalog.crawler import normalize_base_url
from app.config import settings
from app.database import SessionLocal
from app.secrets_box import decrypt_secret


@dataclass
class BotShopContext:
    shop_id: int | None = None
    shop_name: str = ""
    website_url: str = ""  # ড্যাশবোর্ডে বসানো URL (normalized), খালি = env
    knowledge_text: str = ""
    delivery_inside_dhaka: float | None = None
    delivery_outside_dhaka: float | None = None
    # দোকান hold/inactive হলে False — তখন বট উত্তর দেবে না।
    # env-fallback-এ (কোনো দোকানই নেই) True, যাতে বট অকারণে না থামে।
    is_active: bool = True
    # multi-tenant WhatsApp পরিচয় — token ডিক্রিপ্ট করা, repr-এ দেখা যাবে না
    whatsapp_phone_number_id: str = ""
    whatsapp_waba_id: str = ""
    whatsapp_access_token: str = field(default="", repr=False)
    routed_by_phone_id: bool = False  # webhook-এর phone id দিয়ে মিলেছে কিনা
    # ---- QB AI কন্ট্রোল (ড্যাশবোর্ডের সুইচ) ----
    channel_whatsapp_enabled: bool = True
    channel_messenger_enabled: bool = False
    channel_instagram_enabled: bool = False
    bot_paused: bool = False
    business_hours_enabled: bool = False
    business_hours_start: str = "09:00"
    business_hours_end: str = "22:00"
    outside_hours_message: str = ""
    reply_delay_seconds: int = 0

    @property
    def catalogue_url(self) -> str:
        """কার্যকর ক্যাটালগ URL — ড্যাশবোর্ডেরটা আগে, না থাকলে env।"""
        return self.website_url or normalize_base_url(settings.CATALOGUE_URL)

    def channel_enabled(self, channel: str = "whatsapp") -> bool:
        return bool(getattr(self, f"channel_{channel}_enabled", True))

    def is_within_business_hours(self, now: datetime | None = None) -> bool:
        """ব্যবসার সময়ের ভিতরে কিনা (Asia/Dhaka)।

        ফিচার বন্ধ থাকলে, সময় ভুল লেখা থাকলে, বা শুরু=শেষ (২৪ ঘণ্টা)
        হলে True — ভুল সেটিংসে বট অকারণে থামবে না। রাত পেরোনো
        সময়ও চলে (যেমন 22:00–02:00)।
        """
        if not self.business_hours_enabled:
            return True
        start = _parse_hhmm(self.business_hours_start)
        end = _parse_hhmm(self.business_hours_end)
        if start is None or end is None or start == end:
            return True
        if now is None:
            now = datetime.now(ZoneInfo("Asia/Dhaka"))
        elif now.tzinfo is not None:
            now = now.astimezone(ZoneInfo("Asia/Dhaka"))
        current = now.time()
        if start < end:
            return start <= current < end
        return current >= start or current < end  # রাত পেরোনো

    def gate_decision(self, channel: str = "whatsapp",
                      now: datetime | None = None) -> tuple[str, str]:
        """মেসেজে বট কী করবে: ("reply", "") / ("silent", "") /
        ("outside_hours", বার্তা)।

        Hold, Pause Bot, বা ওই চ্যানেলের সুইচ বন্ধ থাকলে silent —
        কোনো উত্তরই যাবে না (আসা মেসেজ ড্যাশবোর্ডে থাকবে)।
        ব্যবসার সময়ের বাইরে AI উত্তরের বদলে সেট করা বার্তাটা যাবে।
        """
        if not self.is_active or self.bot_paused:
            return ("silent", "")
        if not self.channel_enabled(channel):
            return ("silent", "")
        if not self.is_within_business_hours(now):
            message = (self.outside_hours_message or "").strip() or (
                "ধন্যবাদ মেসেজ করার জন্য। এখন আমাদের ব্যবসার সময়ের বাইরে, "
                "সময় হলে আমরা উত্তর দেব।")
            return ("outside_hours", message)
        return ("reply", "")


def _parse_hhmm(value: str) -> dt_time | None:
    try:
        hour, minute = (value or "").strip().split(":")
        return dt_time(int(hour), int(minute))
    except (ValueError, AttributeError):
        return None


def _context_from_shop(shop) -> BotShopContext:
    return BotShopContext(
        shop_id=shop.id,
        shop_name=(shop.name or "").strip() or settings.SHOP_NAME,
        website_url=normalize_base_url(shop.website_url or ""),
        knowledge_text=(shop.knowledge_text or "").strip(),
        delivery_inside_dhaka=shop.delivery_inside_dhaka,
        delivery_outside_dhaka=shop.delivery_outside_dhaka,
        # পুরনো DB-তে NULL থাকলে active ধরেই চলবে, শুধু False হলেই বন্ধ
        is_active=shop.is_active is not False,
        whatsapp_phone_number_id=(shop.whatsapp_phone_number_id or "").strip(),
        whatsapp_waba_id=(shop.whatsapp_waba_id or "").strip(),
        whatsapp_access_token=decrypt_secret(
            shop.whatsapp_access_token_enc or ""),
        # পুরনো DB-তে NULL থাকলে WhatsApp চালু, বাকি সব বন্ধ ধরা হয়
        channel_whatsapp_enabled=(
            getattr(shop, "channel_whatsapp_enabled", None) is not False),
        channel_messenger_enabled=bool(
            getattr(shop, "channel_messenger_enabled", False)),
        channel_instagram_enabled=bool(
            getattr(shop, "channel_instagram_enabled", False)),
        bot_paused=bool(getattr(shop, "bot_paused", False)),
        business_hours_enabled=bool(
            getattr(shop, "business_hours_enabled", False)),
        business_hours_start=(
            getattr(shop, "business_hours_start", "") or "09:00"),
        business_hours_end=(
            getattr(shop, "business_hours_end", "") or "22:00"),
        outside_hours_message=(
            getattr(shop, "outside_hours_message", "") or ""),
        reply_delay_seconds=max(0, min(20, int(
            getattr(shop, "reply_delay_seconds", 0) or 0))),
    )


def get_bot_shop_context(db=None) -> BotShopContext:
    """admin-এর দোকান আগে, না থাকলে default shop (id 1), তাও না থাকলে env।

    DB পড়তে ব্যর্থ হলে (টেবিল নেই ইত্যাদি) env-ভিত্তিক context ফেরত
    যায় — বট কখনো এই কারণে থামবে না।
    """
    own_session = db is None
    session = db or SessionLocal()
    try:
        admin = (session.query(models.User)
                 .filter(models.User.role == "admin",
                         models.User.status == "approved",
                         models.User.shop_id.isnot(None))
                 .order_by(models.User.id).first())
        shop = None
        if admin is not None:
            shop = session.get(models.Shop, admin.shop_id)
        if shop is None:
            shop = session.get(models.Shop, 1)
        if shop is not None:
            return _context_from_shop(shop)
    except Exception:
        try:
            session.rollback()
        except Exception:
            pass
    finally:
        if own_session:
            session.close()
    return BotShopContext(shop_name=settings.SHOP_NAME)


def effective_catalogue_url(catalogue_url: str | None = None) -> str:
    """URL স্পষ্টভাবে দেওয়া থাকলে সেটাই; না থাকলে dashboard -> env।"""
    if catalogue_url is not None:
        return normalize_base_url(catalogue_url) or normalize_base_url(
            settings.CATALOGUE_URL)
    return get_bot_shop_context().catalogue_url


def get_shop_context_by_phone_id(phone_number_id: str,
                                 db=None) -> BotShopContext:
    """Webhook-এর phone_number_id -> সেই দোকানের context।

    মিল না পেলে (বা id খালি হলে) default/admin shop — পুরনো এক-নম্বরের
    বট আগের মতোই চলবে। Hold করা দোকান মিললে is_active=False আসে,
    বট তখন চুপ থাকে (অন্য দোকানের হয়ে উত্তর যায় না)।
    """
    pid = (phone_number_id or "").strip()
    if pid:
        own_session = db is None
        session = db or SessionLocal()
        try:
            shop = (session.query(models.Shop)
                    .filter(models.Shop.whatsapp_phone_number_id == pid)
                    .order_by(models.Shop.id).first())
            if shop is not None:
                ctx = _context_from_shop(shop)
                ctx.routed_by_phone_id = True
                return ctx
        except Exception:
            try:
                session.rollback()
            except Exception:
                pass
        finally:
            if own_session:
                session.close()
    return get_bot_shop_context(db)
