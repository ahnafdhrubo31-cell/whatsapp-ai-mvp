"""ড্যাশবোর্ড লগইন — পাসওয়ার্ড hash (pbkdf2) + সার্ভার-সাইড সেশন কুকি।

নিয়ম:
- ADMIN_EMAIL-এ রেজিস্ট্রেশন = admin, সঙ্গে সঙ্গে approved।
- ADMIN_EMAIL খালি থাকলে সবার প্রথম ব্যবহারকারী admin (bootstrap)।
- বাকিরা pending — admin approve করলে তবেই ড্যাশবোর্ড খোলে।
- রেজিস্ট্রেশনের সময়ই দোকান (shop) তৈরি হয় কিন্তু is_active=False থাকে;
  approve হলে active হয় — অর্থাৎ ড্যাশবোর্ড auto তৈরি।
- admin-এর দোকান = আগে থেকে থাকা default shop (id 1), যাতে বটের
  অর্ডার/কথোপকথন admin ড্যাশবোর্ডেই দেখা যায়।
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app import models
from app.config import settings

COOKIE_NAME = "session"
_PBKDF2_ITERATIONS = 200_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), _PBKDF2_ITERATIONS)
    return f"pbkdf2${_PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _algo, iterations, salt, expected = stored.split("$", 3)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, AttributeError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: models.User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(models.AuthSession(
        token_hash=_token_hash(token), user_id=user.id,
        expires_at=datetime.utcnow() + timedelta(days=settings.SESSION_DAYS)))
    db.commit()
    return token


def destroy_session(db: Session, token: str) -> None:
    if token:
        row = db.get(models.AuthSession, _token_hash(token))
        if row:
            db.delete(row)
            db.commit()


def user_from_token(db: Session, token: str) -> models.User | None:
    if not token:
        return None
    row = db.get(models.AuthSession, _token_hash(token))
    if not row or row.expires_at < datetime.utcnow():
        return None
    return db.get(models.User, row.user_id)


def current_user(request, db: Session) -> models.User | None:
    return user_from_token(db, request.cookies.get(COOKIE_NAME, ""))


def csrf_token(request) -> str:
    """সেশন টোকেন থেকে তৈরি — ফর্মে hidden field হিসেবে যায়।"""
    token = request.cookies.get(COOKIE_NAME, "")
    return hashlib.sha256((token + ":csrf").encode()).hexdigest()[:32] if token else ""


def csrf_ok(request, submitted: str) -> bool:
    expected = csrf_token(request)
    return bool(expected) and hmac.compare_digest(expected, submitted or "")


def set_session_cookie(response, request, token: str) -> None:
    secure = (request.url.scheme == "https"
              or request.headers.get("x-forwarded-proto", "") == "https")
    response.set_cookie(
        COOKIE_NAME, token, max_age=settings.SESSION_DAYS * 86400,
        httponly=True, samesite="lax", secure=secure, path="/")


def clear_session_cookie(response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


def is_admin_email(email: str) -> bool:
    return bool(settings.ADMIN_EMAIL) and email.strip().lower() == settings.ADMIN_EMAIL


def register_user(db: Session, *, name: str, email: str, password: str,
                  shop_name: str = "", website_url: str = "",
                  whatsapp_number: str = "") -> tuple[models.User | None, str]:
    """(user, error) — error খালি হলে সফল।"""
    email = email.strip().lower()
    if not name.strip() or "@" not in email:
        return None, "নাম আর সঠিক ইমেইল দিন।"
    if len(password) < 6:
        return None, "পাসওয়ার্ড কমপক্ষে ৬ অক্ষরের হতে হবে।"
    if db.query(models.User).filter(models.User.email == email).first():
        return None, "এই ইমেইল দিয়ে আগেই অ্যাকাউন্ট খোলা আছে। লগইন করুন।"

    first_user = db.query(models.User).count() == 0
    make_admin = is_admin_email(email) or (first_user and not settings.ADMIN_EMAIL)

    user = models.User(
        name=name.strip(), email=email, password_hash=hash_password(password),
        role="admin" if make_admin else "owner",
        status="approved" if make_admin else "pending",
        approved_at=datetime.utcnow() if make_admin else None)
    db.add(user)
    db.flush()  # user.id পাওয়ার জন্য

    if make_admin:
        # বটের default shop-টাই admin-এর দোকান (থাকলে); না থাকলে নতুন
        shop = (db.query(models.Shop)
                .filter(models.Shop.owner_user_id.is_(None))
                .order_by(models.Shop.id).first())
        if shop is None:
            shop = models.Shop(name=shop_name.strip() or settings.SHOP_NAME)
            db.add(shop)
            db.flush()
        shop.owner_user_id = user.id
        shop.is_active = True
        if website_url.strip():
            shop.website_url = website_url.strip()
        if whatsapp_number.strip():
            shop.whatsapp_number = whatsapp_number.strip()
    else:
        shop = models.Shop(
            name=shop_name.strip() or f"{name.strip()}-এর দোকান",
            owner_user_id=user.id, website_url=website_url.strip(),
            whatsapp_number=whatsapp_number.strip(), is_active=False)
        db.add(shop)
        db.flush()
    user.shop_id = shop.id
    db.commit()
    db.refresh(user)
    return user, ""


def approve_user(db: Session, user: models.User) -> None:
    user.status = "approved"
    user.approved_at = datetime.utcnow()
    if user.shop_id:
        shop = db.get(models.Shop, user.shop_id)
        if shop:
            shop.is_active = True
    db.commit()


def reject_user(db: Session, user: models.User) -> None:
    user.status = "rejected"
    if user.shop_id:
        shop = db.get(models.Shop, user.shop_id)
        if shop:
            shop.is_active = False
    db.commit()
