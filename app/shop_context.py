"""বট কোন দোকানের হয়ে উত্তর দেবে — multi-tenant রাউটিং।

Webhook-এর metadata.phone_number_id দিয়ে দোকান চেনা হয়: যে দোকানের
whatsapp_phone_number_id মিলবে, ক্যাটালগ/নলেজ/ডেলিভারি/অর্ডার সব
তারই হবে, উত্তর যাবে তার নিজের token দিয়ে। কোনো দোকান না মিললে
default/admin shop (আগের আচরণ) — env CATALOGUE_URL তখনই চলবে যখন
ড্যাশবোর্ডে URL বসানো নেই।
"""
from dataclasses import dataclass, field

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

    @property
    def catalogue_url(self) -> str:
        """কার্যকর ক্যাটালগ URL — ড্যাশবোর্ডেরটা আগে, না থাকলে env।"""
        return self.website_url or normalize_base_url(settings.CATALOGUE_URL)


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
