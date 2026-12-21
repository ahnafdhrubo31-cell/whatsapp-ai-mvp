"""Configuration — সব সেটিং .env থেকে আসে, কোডে কোনো আসল কী থাকে না।"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()

class Settings:
    # WhatsApp Cloud API (Meta) — খালি থাকলে MOCK_MODE চালু হয়
    WHATSAPP_TOKEN: str = _env("WHATSAPP_TOKEN")
    WHATSAPP_PHONE_NUMBER_ID: str = _env("WHATSAPP_PHONE_NUMBER_ID")
    VERIFY_TOKEN: str = _env("VERIFY_TOKEN", "dhruba-verify-123")
    WHATSAPP_API_VERSION: str = _env("WHATSAPP_API_VERSION", "v21.0")
    # দোকানভিত্তিক WhatsApp token এনক্রিপশনের চাবি (Render env-এ বসাতে হবে)
    TOKEN_ENCRYPTION_KEY: str = _env("TOKEN_ENCRYPTION_KEY")

    # AI / LLM — খালি থাকলে রুল-ভিত্তিক রিপ্লাই ইঞ্জিন চলে
    OPENAI_API_KEY: str = _env("OPENAI_API_KEY")
    GEMINI_API_KEY: str = _env("GEMINI_API_KEY")
    GEMINI_MODEL: str = _env("GEMINI_MODEL", "gemini-3.5-flash-lite")
    LLM_MODEL: str = _env("LLM_MODEL", "gpt-4o-mini")
    VISION_MODEL: str = _env("VISION_MODEL", "gpt-4o")
    STT_MODEL: str = _env("STT_MODEL", "whisper-1")

    # Steadfast — প্রতিটা দোকানের নিজের কী; এখানে শুধু প্লেসহোল্ডার
    STEADFAST_API_KEY: str = _env("STEADFAST_API_KEY")
    STEADFAST_SECRET_KEY: str = _env("STEADFAST_SECRET_KEY")
    STEADFAST_BASE_URL: str = _env(
        "STEADFAST_BASE_URL", "https://portal.steadfast.com.bd/api/v1"
    )

    # ড্যাশবোর্ড admin — এই ইমেইলে রেজিস্ট্রেশন করলেই admin + auto-approved।
    # খালি থাকলে সবার প্রথম রেজিস্ট্রেশনকারীই admin হয় (bootstrap)।
    ADMIN_EMAIL: str = _env("ADMIN_EMAIL").lower()
    SESSION_DAYS: int = int(_env("SESSION_DAYS", "30") or 30)

    # পাসওয়ার্ড রিসেট ইমেইল (SMTP) — খালি থাকলে ইমেইল যাবে না, তখন
    # admin পেজ থেকে রিসেট লিংক বানিয়ে গ্রাহককে পাঠাতে হবে।
    SMTP_HOST: str = _env("SMTP_HOST")
    SMTP_PORT: int = int(_env("SMTP_PORT", "587") or 587)
    SMTP_USERNAME: str = _env("SMTP_USERNAME")
    SMTP_PASSWORD: str = _env("SMTP_PASSWORD")
    SMTP_FROM: str = _env("SMTP_FROM")  # যেমন: QB AI <no-reply@example.com>
    SMTP_USE_TLS: str = _env("SMTP_USE_TLS", "true").lower()
    # রিসেট লিংকের মূল ঠিকানা (যেমন https://whatsapp-ai-mvp-1bc9.onrender.com);
    # খালি থাকলে অনুরোধের ঠিকানা থেকেই বানানো হয়
    APP_BASE_URL: str = _env("APP_BASE_URL").rstrip("/")
    # admin নিজে পাসওয়ার্ড ভুলে আটকে গেলে এককালীন উদ্ধার-কোড: Render env-এ
    # কমপক্ষে ২০ অক্ষরের গোপন কোড বসিয়ে /admin-recovery-তে ব্যবহার করে
    # সঙ্গে সঙ্গে env থেকে মুছে ফেলতে হবে। খালি/ছোট হলে পেজটাই বন্ধ থাকে।
    ADMIN_RECOVERY_CODE: str = _env("ADMIN_RECOVERY_CODE")

    DATABASE_URL: str = _env("DATABASE_URL", f"sqlite:///{BASE_DIR}/mvp.db")
    MOCK_MODE: str = _env("MOCK_MODE", "true").lower()  # "true" = আসল API কল নয়
    SHOP_NAME: str = _env("SHOP_NAME", "ধ্রুব শপ")

    # আসল প্রোডাক্ট — URL-only সিঙ্ক: শুধু ওয়েবসাইটের URL দিলেই ক্রলার
    # পণ্য পড়ে নেয় (ক্লায়েন্টের সাইটে কোড বসাতে হয় না)।
    CATALOGUE_URL: str = _env(
        "CATALOGUE_URL", "https://kopotakkhopharma.com")
    # ক্রলে কয় পেজ পর্যন্ত যাওয়া হবে / ক্যাশ কত ঘণ্টা থাকবে
    CATALOGUE_MAX_PAGES: int = int(_env("CATALOGUE_MAX_PAGES", "120") or 120)
    CATALOGUE_CACHE_HOURS: float = float(_env("CATALOGUE_CACHE_HOURS", "6") or 6)
    # ঐচ্ছিক: সাইটে /wa-products জাতীয় JSON API থাকলে সেটা fallback হিসেবে
    # চলে (ক্রলে পণ্য না পেলে)। খালি রাখলে শুধু ক্রলারই চলবে।
    CATALOGUE_API_URL: str = _env("CATALOGUE_API_URL")
    # পুরনো নাম — CATALOGUE_API_URL না থাকলে এটাই API fallback
    WEBSITE_PRODUCTS_URL: str = _env(
        "WEBSITE_PRODUCTS_URL", "https://kopotakkhomart.com/wa-products")

    # ডেলিভারি চার্জ (টাকা) — প্ল্যানে এখনো চূড়ান্ত হয়নি, .env থেকে বদলানো যায়
    DELIVERY_DHAKA: int = int(_env("DELIVERY_DHAKA", "60") or 60)
    DELIVERY_OUTSIDE_DHAKA: int = int(_env("DELIVERY_OUTSIDE_DHAKA", "120") or 120)

    @property
    def mock_mode(self) -> bool:
        # টোকেন না থাকলে জোর করে mock
        if not self.WHATSAPP_TOKEN:
            return True
        return self.MOCK_MODE == "true"

    @property
    def smtp_configured(self) -> bool:
        return bool(self.SMTP_HOST and self.SMTP_FROM)

    @property
    def has_llm(self) -> bool:
        return bool(self.GEMINI_API_KEY or self.OPENAI_API_KEY)

    @property
    def ai_provider(self) -> str:
        if self.GEMINI_API_KEY:
            return "gemini"
        if self.OPENAI_API_KEY:
            return "openai"
        return "mock"

settings = Settings()
