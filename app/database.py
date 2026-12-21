"""Database — MVP ট্রায়ালের জন্য SQLite; পরে DATABASE_URL বদলে Postgres করা যাবে।"""
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import settings

connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# পুরনো DB-তে নতুন কলাম যোগ করা (create_all শুধু নতুন টেবিল বানায়,
# পুরনো টেবিলে কলাম যোগ করে না — তাই এই ছোট্ট migration)।
_NEW_COLUMNS = {
    "shops": {
        "owner_user_id": "INTEGER",
        "website_url": "VARCHAR(500) DEFAULT ''",
        "whatsapp_number": "VARCHAR(30) DEFAULT ''",
        "whatsapp_phone_number_id": "VARCHAR(100) DEFAULT ''",
        "whatsapp_waba_id": "VARCHAR(100) DEFAULT ''",
        "whatsapp_access_token_enc": "TEXT DEFAULT ''",
        "delivery_inside_dhaka": "FLOAT DEFAULT 60",
        "delivery_outside_dhaka": "FLOAT DEFAULT 120",
        "steadfast_api_key": "TEXT DEFAULT ''",
        "steadfast_secret_key": "TEXT DEFAULT ''",
        "knowledge_text": "TEXT DEFAULT ''",
        "is_active": None,  # dialect অনুযায়ী নিচে (BOOLEAN DEFAULT TRUE)
        # QB AI কন্ট্রোল — False মানে BOOLEAN DEFAULT FALSE
        "channel_whatsapp_enabled": None,
        "channel_messenger_enabled": False,
        "channel_instagram_enabled": False,
        "bot_paused": False,
        "business_hours_enabled": False,
        "business_hours_start": "VARCHAR(5) DEFAULT '09:00'",
        "business_hours_end": "VARCHAR(5) DEFAULT '22:00'",
        "outside_hours_message": "TEXT DEFAULT ''",
        "reply_delay_seconds": "INTEGER DEFAULT 0",
    },
}


def _ensure_columns(bind):
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    is_pg = bind.dialect.name == "postgresql"
    with bind.begin() as conn:
        for table, columns in _NEW_COLUMNS.items():
            if table not in tables:
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name in existing:
                    continue
                if ddl is None:  # boolean, default True
                    ddl = "BOOLEAN DEFAULT TRUE" if is_pg else "BOOLEAN DEFAULT 1"
                elif ddl is False:  # boolean, default False
                    ddl = "BOOLEAN DEFAULT FALSE" if is_pg else "BOOLEAN DEFAULT 0"
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    # models import করলেই সব টেবিল রেজিস্টার হয়
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    _ensure_columns(engine)
