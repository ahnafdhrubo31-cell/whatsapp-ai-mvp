"""Database — MVP ট্রায়ালের জন্য SQLite; পরে DATABASE_URL বদলে Postgres করা যাবে।"""
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import settings

connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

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
