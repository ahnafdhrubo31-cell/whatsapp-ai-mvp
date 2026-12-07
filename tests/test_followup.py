"""ফলোআপ স্টপ-নিয়ম টেস্ট — সর্বোচ্চ ২ বার, উত্তর/অর্ডার/অপ্ট-আউটে বন্ধ।"""
from datetime import datetime, timedelta

from app.followup.scheduler import (
    MAX_ATTEMPTS, due_followups, followup_message, schedule_first,
    schedule_second, send_via, should_send, within_24h_window,
)

NOW = datetime(2026, 12, 7, 12, 0, 0)

def _fu(**kw):
    base = {"status": "scheduled", "attempt": 0, "next_at": NOW - timedelta(minutes=1)}
    base.update(kw)
    return base

def test_max_two_attempts():
    assert MAX_ATTEMPTS == 2
    ok, reason = should_send(_fu(attempt=2), NOW, NOW, False, False, False)
    assert not ok and reason == "max_reached"

def test_stop_on_reply_order_optout():
    assert should_send(_fu(), NOW, NOW, False, True, False)[1] == "replied"
    assert should_send(_fu(), NOW, NOW, True, False, False)[1] == "ordered"
    assert should_send(_fu(), NOW, NOW, False, False, True)[1] == "opted_out"

def test_not_due_yet():
    ok, reason = should_send(_fu(next_at=NOW + timedelta(hours=2)), NOW, NOW, False, False, False)
    assert not ok and reason == "not_yet_due"

def test_due_and_ok():
    ok, reason = should_send(_fu(), NOW, NOW, False, False, False)
    assert ok and reason == "ok"

def test_schedule_timing():
    interested = datetime(2026, 12, 7, 8, 0, 0)
    assert schedule_first(interested) == interested + timedelta(hours=4)
    first_sent = schedule_first(interested)
    assert schedule_second(first_sent) == first_sent + timedelta(hours=24)

def test_24h_window_decides_text_vs_template():
    assert send_via({}, NOW - timedelta(hours=2), NOW) == "text"
    assert send_via({}, NOW - timedelta(hours=25), NOW) == "template"
    assert within_24h_window(NOW - timedelta(hours=23), NOW) is True
    assert within_24h_window(NOW - timedelta(hours=25), NOW) is False

def test_due_followups_filters():
    rows = [_fu(), _fu(next_at=NOW + timedelta(hours=5)), _fu(status="stopped"),
            _fu(attempt=2)]
    assert len(due_followups(rows, NOW)) == 1

def test_followup_message_mentions_product_and_price():
    assert "পাঞ্জাবি" in followup_message("পাঞ্জাবি", 1250, 1)
    assert "1250" in followup_message("পাঞ্জাবি", 1250, 2)
