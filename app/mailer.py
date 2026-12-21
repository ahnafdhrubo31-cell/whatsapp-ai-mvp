"""ইমেইল পাঠানো (SMTP) — পাসওয়ার্ড রিসেট লিংকের জন্য।

SMTP env (SMTP_HOST + SMTP_FROM) বসানো না থাকলে ইমেইল যায় না; তখন
admin পেজ থেকে রিসেট লিংক বানিয়ে গ্রাহককে নিজে পাঠাতে হয়।
token/পাসওয়ার্ড কখনো লগে লেখা হয় না।
"""
import logging
import smtplib
from email.message import EmailMessage

from app.config import settings

log = logging.getLogger(__name__)


def send_password_reset_email(to_email: str, name: str, reset_url: str) -> bool:
    """রিসেট লিংকের ইমেইল। SMTP না থাকলে/ব্যর্থ হলে False।"""
    if not settings.smtp_configured:
        return False
    msg = EmailMessage()
    msg["Subject"] = "QB AI — পাসওয়ার্ড বদলানোর লিংক"
    msg["From"] = settings.SMTP_FROM
    msg["To"] = to_email
    msg.set_content(
        f"আসসালামু আলাইকুম {name},\n\n"
        "আপনার QB AI ড্যাশবোর্ডের পাসওয়ার্ড বদলাতে নিচের লিংকে যান:\n"
        f"{reset_url}\n\n"
        "লিংকটা ১ ঘণ্টা চলবে এবং একবারই ব্যবহার করা যাবে।\n"
        "আপনি না চাইলে এই ইমেইল উপেক্ষা করুন — পাসওয়ার্ড আগেরটাই থাকবে।\n\n"
        "— QB AI (Quick Bikri)\n")
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT,
                          timeout=15) as server:
            if settings.SMTP_USE_TLS == "true":
                server.starttls()
            if settings.SMTP_USERNAME:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception as exc:  # noqa: BLE001 — ইমেইল ব্যর্থ হলেও generic উত্তরই যাবে
        # কারণটা লগে থাকুক (auth ব্যর্থ/সংযোগ ইত্যাদি), কিন্তু পাসওয়ার্ড/token নয়
        smtp_code = getattr(exc, "smtp_code", "")
        log.warning("password reset email failed user_email_domain=%s "
                    "error_type=%s smtp_code=%s",
                    to_email.rsplit("@", 1)[-1], type(exc).__name__, smtp_code)
        return False
