"""ফলোআপ শিডিউলার — অর্ডার না করা কাস্টমারকে ফিরিয়ে আনা (প্ল্যান §৭)।

নিয়ম (লকড):
- প্রথম ফলোআপ: আগ্রহ দেখানোর ~৪ ঘণ্টা পর
- দ্বিতীয় ফলোআপ: পরদিন (প্রথমটির ~২৪ ঘণ্টা পর)
- সর্বোচ্চ ২ বার; এরপর আর নয়
- বন্ধ হয় যদি: কাস্টমার উত্তর দেয় / অর্ডার করে / অপ্ট-আউট করে
- WhatsApp ২৪ ঘণ্টা উইন্ডো: শেষ মেসেজের ২৪ ঘণ্টার মধ্যে ফ্রি-ফর্ম,
  এর বাইরে Meta-অনুমোদিত টেমপ্লেট লাগে (আলাদা চার্জ হতে পারে)।
  তাই পাঠানোর আগে উইন্ডো যাচাই করা বাধ্যতামূলক।
"""
from datetime import datetime, timedelta

FIRST_DELAY = timedelta(hours=4)
SECOND_DELAY = timedelta(hours=24)
MAX_ATTEMPTS = 2
TEMPLATE_NAME = "followup_interested_bn"  # TODO: Meta-তে অনুমোদিত টেমপ্লেটের নাম বসান
WINDOW = timedelta(hours=24)

def schedule_first(interested_at: datetime) -> datetime:
    return interested_at + FIRST_DELAY

def schedule_second(first_sent_at: datetime) -> datetime:
    return first_sent_at + SECOND_DELAY

def within_24h_window(last_message_at: datetime | None, now: datetime) -> bool:
    if last_message_at is None:
        return False
    return (now - last_message_at) <= WINDOW

def should_send(followup: dict, now: datetime, last_message_at: datetime | None,
                ordered: bool, replied: bool, opted_out: bool) -> tuple[bool, str]:
    """ফলোআপ পাঠানো যাবে কি না — সব স্টপ-নিয়ম এক জায়গায় (টেস্টে যাচাই করা হয়)।"""
    if followup.get("status") != "scheduled":
        return False, "already_sent_or_stopped"
    if opted_out:
        return False, "opted_out"
    if ordered:
        return False, "ordered"
    if replied:
        return False, "replied"
    if followup.get("attempt", 0) >= MAX_ATTEMPTS:
        return False, "max_reached"
    if now < followup.get("next_at"):
        return False, "not_yet_due"
    return True, "ok"

def send_via(followup: dict, last_message_at: datetime | None, now: datetime) -> str:
    """'text' = ২৪ ঘণ্টার ভেতরে ফ্রি-ফর্ম, 'template' = বাইরে টেমপ্লেট।"""
    return "text" if within_24h_window(last_message_at, now) else "template"

def followup_message(product_name: str, price: float, attempt: int) -> str:
    if attempt == 1:
        return (f"আসসালামু আলাইকুম! আপনি {product_name} দেখছিলেন — দাম {price:.0f} টাকা। "
                f"অর্ডার করতে চাইলে আপনার নাম আর ঠিকানাটা দিলেই হবে।")
    return (f"আপনার দেখা {product_name} ({price:.0f} টাকা)-এর স্টক সীমিত আছে। "
            f"চাইলে আজই অর্ডারটি কনফার্ম করে রাখতে পারেন।")

def due_followups(followups: list[dict], now: datetime) -> list[dict]:
    return [f for f in followups
            if f.get("status") == "scheduled" and f.get("next_at") <= now
            and f.get("attempt", 0) < MAX_ATTEMPTS]
