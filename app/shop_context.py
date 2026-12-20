"""বট কোন দোকানের হয়ে উত্তর দেবে — dashboard সেটিংস থেকে।

এখন বট একটাই (default/admin shop)। ড্যাশবোর্ডে admin যে ওয়েবসাইট
URL বসাবেন, বটের ক্যাটালগ সেখান থেকেই আসবে — CATALOGUE_URL env
শুধু তখনই চলবে যখন ড্যাশবোর্ডে URL বসানো নেই। নলেজ বেসের লেখাও
এখান থেকেই প্রতি মেসেজে পড়া হয় (ক্যাশ নেই, সেভ করলেই কার্যকর)।
পরে multi-tenant হলে WhatsApp নম্বর অনুযায়ী shop বাছা যাবে।
"""
from dataclasses import dataclass

from app import models
from app.catalog.crawler import normalize_base_url
from app.config import settings
from app.database import SessionLocal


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
