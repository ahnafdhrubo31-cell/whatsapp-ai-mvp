"""SaaS ড্যাশবোর্ড পেজ — রেজিস্ট্রেশন, লগইন, admin approve, দোকানের সেটিংস।

Agentrix-ধাঁচের ফ্লো: রেজিস্ট্রেশন -> admin approve -> auto ড্যাশবোর্ড।
পেজগুলো server-rendered বাংলা HTML; ফর্ম urlencoded (নতুন dependency নয়)।
"""
import hmac
import html
import logging
from datetime import datetime, timedelta
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import auth, models
from app.catalog import crawler as catalogue_crawler
from app.catalog import website as website_catalog
from app.config import settings
from app.database import get_db
from app.mailer import send_password_reset_email
from app.secrets_box import encrypt_secret
from app.steadfast.client import SteadfastClient

router = APIRouter(tags=["saas-dashboard"])
log = logging.getLogger(__name__)

_CSS = """
* { box-sizing: border-box; }
body { margin:0; font-family: system-ui, -apple-system, "Noto Sans Bengali", sans-serif;
       background:#f2f5f3; color:#1a2b22; }
/* QB AI লেআউট — বাঁয়ে সাইডবার মেনু, উপরে টপবার (সবুজ-কমলা ব্র্যান্ডিং) */
.layout { display:flex; min-height:100vh; }
.sidebar { width:250px; flex:none; color:#fff; display:flex; flex-direction:column;
           background:linear-gradient(180deg,#063d26 0%,#0b7a45 72%,#0a6b3e 100%);
           position:sticky; top:0; height:100vh; overflow-y:auto; }
.brand { padding:22px 20px 14px; }
.brand .logo { font-size:27px; font-weight:800; letter-spacing:.3px; }
.brand .logo .zap { color:#ffb066; }
.brand .tag { color:#ffd9b8; font-size:13px; margin-top:2px; }
.side-nav { padding:6px 0 12px; }
.side-nav .group { color:#9fd8ba; font-size:12px; font-weight:700;
                   letter-spacing:.6px; padding:14px 20px 6px; }
.side-nav a { display:flex; align-items:center; gap:11px; padding:11px 14px;
              margin:2px 12px; border-radius:11px; color:#e2f4e9;
              text-decoration:none; font-weight:600; font-size:15px; }
.side-nav a:hover { background:rgba(255,255,255,.13); color:#fff; }
.side-nav a.active { background:linear-gradient(90deg,#e86a17,#f59e0b); color:#fff;
                     box-shadow:0 3px 10px rgba(232,106,23,.45); }
.side-nav a .ico { font-size:18px; width:22px; text-align:center; flex:none; }
.side-foot { margin-top:auto; padding:16px; border-top:1px solid rgba(255,255,255,.18); }
.side-foot .who { font-weight:700; font-size:15px; }
.side-foot .mail { color:#bfe6d2; font-size:12.5px; word-break:break-all; }
.side-foot button { margin-top:10px; width:100%; background:rgba(255,255,255,.14);
                    border:1px solid rgba(255,255,255,.35); color:#fff;
                    border-radius:10px; padding:9px; font-weight:700;
                    font-size:14.5px; cursor:pointer; }
.side-foot button:hover { background:rgba(255,255,255,.24); }
.content { flex:1; min-width:0; display:flex; flex-direction:column; }
.topbar { background:#fff; border-bottom:1px solid #e3eae5; padding:13px 24px;
          display:flex; justify-content:space-between; align-items:center;
          gap:12px; flex-wrap:wrap; position:sticky; top:0; z-index:20; }
.topbar .shop { font-size:19px; font-weight:800; color:#063d26; }
.topbar .shop .sub { display:block; font-size:12.5px; font-weight:600; color:#6b7a70; }
.plan-badge { display:inline-block; padding:6px 14px; border-radius:20px;
              font-size:13.5px; font-weight:700; background:#e3f2e9; color:#0b7a45;
              border:1px solid #bfe0cf; white-space:nowrap; }
.plan-badge.warn { background:#fff3e0; color:#9a4a08; border-color:#f3d3ae; }
.menu-btn { display:none; background:#0b7a45; color:#fff; border:0; border-radius:10px;
            padding:9px 13px; font-size:17px; cursor:pointer; line-height:1; }
.scrim { display:none; }
main { width:100%; max-width:1120px; margin:0 auto; padding:22px 20px 44px; }
main h2 { margin-top:4px; }
/* লগইন/রেজিস্ট্রেশন পেজ — সাইডবার ছাড়া, মাঝখানে কার্ড */
.auth-header { background:linear-gradient(90deg,#063d26,#0b7a45 60%,#e86a17);
               color:#fff; padding:18px 24px; display:flex;
               justify-content:space-between; align-items:center; gap:10px; }
.auth-header .logo { font-size:24px; font-weight:800; }
.auth-header .logo .zap { color:#ffb066; }
.auth-header .tag { color:#ffe3c7; font-size:13px; }
.auth-header button { background:none; border:0; color:#fff; font-weight:700;
                      cursor:pointer; font-size:15px; padding:0; }
@media (max-width:820px) {
  .sidebar { position:fixed; left:0; top:0; z-index:50; width:262px;
             transform:translateX(-105%); transition:transform .25s ease; }
  body.nav-open .sidebar { transform:none; box-shadow:0 0 40px rgba(0,0,0,.4); }
  body.nav-open .scrim { display:block; position:fixed; inset:0; z-index:40;
                         background:rgba(6,40,25,.5); }
  .menu-btn { display:inline-block; }
  .topbar { padding:11px 13px; }
  .topbar .shop { font-size:16.5px; }
  main { padding:16px 12px 36px; }
  .card { overflow-x:auto; }
  .hours-grid { grid-template-columns:1fr; }
}
.card { background:#fff; border-radius:14px; padding:20px; box-shadow:0 2px 8px rgba(0,0,0,.06); margin-bottom:16px; }
.cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; margin-bottom:16px; }
.stat .label { color:#6b7a70; font-size:14px; }
.stat .num { font-size:32px; font-weight:800; color:#0b7a45; margin-top:4px; }
label { display:block; font-weight:600; margin:14px 0 6px; }
input, textarea { width:100%; padding:11px 12px; border:1px solid #cbd5cf; border-radius:10px; font-size:15px; }
textarea { min-height:180px; }
button.primary { background:linear-gradient(90deg,#0b7a45,#e86a17); color:#fff; border:0; border-radius:10px;
                 padding:12px 22px; font-size:16px; font-weight:700; cursor:pointer; margin-top:18px; }
button.small { padding:7px 14px; font-size:14px; margin-top:0; }
button.danger { background:#b91c1c; }
button.warn { background:#d97706; }
button.ghost { background:#eef2f0; color:#1a2b22; border:1px solid #cbd5cf; }
.actions { display:flex; flex-wrap:wrap; gap:6px; }
.actions form { display:inline; }
.badge-pending { background:#fef3c7; color:#92400e; }
.badge-approved { background:#e3f2e9; color:#0b7a45; }
.badge-suspended { background:#ffedd5; color:#9a3412; }
.badge-rejected { background:#fde8e8; color:#b91c1c; }
table { width:100%; border-collapse:collapse; font-size:15px; }
th, td { text-align:left; padding:9px 8px; border-bottom:1px solid #e8ece9; vertical-align:top; }
th { color:#6b7a70; font-size:13px; }
.msg { background:#e3f2e9; border:1px solid #0b7a45; border-radius:10px; padding:12px 14px; margin-bottom:16px; }
.err { background:#fde8e8; border-color:#b91c1c; }
.note { color:#6b7a70; font-size:13px; line-height:1.6; }
.status { display:inline-block; padding:2px 10px; border-radius:20px; font-size:13px; font-weight:700; background:#e3f2e9; color:#0b7a45; }
a { color:#0b7a45; }
.authbox { max-width:460px; margin:40px auto; }
.msg-in { background:#eef2f0; border-radius:12px; padding:10px 14px; margin:8px 0; max-width:85%; }
.msg-out { background:#d9f2e4; border-radius:12px; padding:10px 14px; margin:8px 0 8px auto; max-width:85%; }
/* QB AI কন্ট্রোল — টগল সুইচ (সবুজ চালু, কমলা pause) */
.toggle-row { display:flex; justify-content:space-between; align-items:center;
              gap:12px; padding:12px 14px; border:1px solid #e8ece9;
              border-radius:12px; margin:10px 0; background:#fbfdfc; }
.toggle-row .t-label { font-weight:700; }
.toggle-row .t-note { color:#6b7a70; font-size:13px; font-weight:400; }
.switch { position:relative; display:inline-block; width:52px; height:30px; flex:none; }
.switch input { opacity:0; width:0; height:0; }
.switch .slider { position:absolute; inset:0; background:#cbd5cf; border-radius:30px;
                  cursor:pointer; transition:.2s; }
.switch .slider:before { content:""; position:absolute; width:24px; height:24px;
                  left:3px; top:3px; background:#fff; border-radius:50%; transition:.2s; }
.switch input:checked + .slider { background:#0b7a45; }
.switch input:checked + .slider:before { transform:translateX(22px); }
.switch.pause input:checked + .slider { background:#e86a17; }
.hours-grid { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
/* পাসওয়ার্ড ফিল্ডে চোখ (eye) বাটন — ডান পাশে, দেখা/লুকানো */
.pw-wrap { position:relative; display:block; }
.pw-wrap input { padding-right:50px; }
.pw-toggle { position:absolute; right:4px; top:50%; transform:translateY(-50%);
             width:42px; height:42px; margin:0; padding:0; border:0;
             background:none; border-radius:9px; cursor:pointer; color:#6b7a70;
             display:flex; align-items:center; justify-content:center;
             -webkit-tap-highlight-color:transparent; }
.pw-toggle:hover { color:#0b7a45; background:#eef6f1; }
.pw-toggle:focus-visible { outline:2px solid #0b7a45; outline-offset:1px; color:#0b7a45; }
.pw-toggle svg { width:22px; height:22px; pointer-events:none; }
"""

# সব পাসওয়ার্ড ফিল্ডে (type=password) ডান পাশে চোখের বাটন বসায় —
# চাপ দিলে লেখা দেখা যায়, আবার চাপ দিলে লুকিয়ে যায়। নতুন ফিল্ড
# যোগ হলেও নিজে থেকেই বাটন পাবে, আলাদা করে কিছু করতে হবে না।
_PW_TOGGLE_JS = """
<script>
(function () {
  var EYE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"'
    + ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
    + ' aria-hidden="true"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8'
    + '-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>';
  var EYE_OFF = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"'
    + ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
    + ' aria-hidden="true"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7'
    + ' 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1'
    + ' 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1'
    + '-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>';
  document.querySelectorAll('input[type="password"]').forEach(function (input) {
    if (input.dataset.pwToggle) return;
    input.dataset.pwToggle = "1";
    var what = /password|code/.test(input.name || "") ? "পাসওয়ার্ড" : "গোপন লেখা";
    var wrap = document.createElement("span");
    wrap.className = "pw-wrap";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pw-toggle";
    btn.innerHTML = EYE;
    btn.setAttribute("aria-label", what + " দেখান");
    btn.title = what + " দেখান";
    btn.setAttribute("aria-pressed", "false");
    btn.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.innerHTML = show ? EYE_OFF : EYE;
      btn.setAttribute("aria-label", what + (show ? " লুকান" : " দেখান"));
      btn.title = what + (show ? " লুকান" : " দেখান");
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      input.focus();
      try { input.setSelectionRange(input.value.length, input.value.length); }
      catch (e) {}
    });
    wrap.appendChild(btn);
  });
})();
</script>"""


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


async def form_data(request: Request) -> dict:
    body = (await request.body()).decode("utf-8", "replace")
    return {k: v[0] for k, v in parse_qs(body).items()}


# সাইডবার মেনু — (key, আইকন, লেবেল, ঠিকানা); admin আইটেম আলাদা যোগ হয়
_MENU = [
    ("home", "🏠", "হোম", "/dashboard"),
    ("orders", "🧾", "অর্ডার", "/dashboard/orders"),
    ("inbox", "💬", "ইনবক্স (কথোপকথন)", "/dashboard/conversations"),
    ("products", "📦", "পণ্য ও ক্যাটালগ", "/dashboard/products"),
    ("knowledge", "🧠", "AI Brain (নলেজ বেস)", "/dashboard/knowledge"),
    ("controls", "🤖", "বট কন্ট্রোল", "/dashboard/bot-controls"),
    ("settings", "⚙️", "সেটিংস", "/dashboard/settings"),
]
_PATH_TO_MENU = {href: key for key, _ico, _label, href in _MENU}
_PATH_TO_MENU["/admin/users"] = "admin"


def _plan_badge(user: models.User, shop) -> str:
    """টপবারের প্ল্যান/অবস্থা ব্যাজ — প্যাকেজ সিস্টেম এখনো আসেনি, তাই
    সৎভাবে 'ট্রায়াল প্ল্যান' + বটের আসল অবস্থা দেখানো হয়।"""
    if user.role == "admin":
        return '<span class="plan-badge">👑 Admin অ্যাকাউন্ট</span>'
    if shop is not None and not shop.is_active:
        return '<span class="plan-badge warn">⏸️ অ্যাকাউন্ট বন্ধ (hold)</span>'
    if shop is not None and getattr(shop, "bot_paused", False):
        return '<span class="plan-badge warn">ট্রায়াল প্ল্যান · ⏸️ বট Pause</span>'
    if shop is not None and shop.whatsapp_phone_number_id \
            and shop.whatsapp_access_token_enc:
        return '<span class="plan-badge">ট্রায়াল প্ল্যান · 🟢 WhatsApp যুক্ত</span>'
    return '<span class="plan-badge warn">ট্রায়াল প্ল্যান · 🟡 WhatsApp যুক্ত নয়</span>'


def _page(title: str, body: str, user: models.User | None = None,
          request: Request | None = None, active: str = "",
          shop=None) -> HTMLResponse:
    head = f"""<!DOCTYPE html>
<html lang="bn"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} — QB AI</title><style>{_CSS}</style></head>"""
    # লগইন করা ও অনুমোদিত ব্যবহারকারী: সাইডবার লেআউট
    if user is not None and user.status == "approved":
        if not active and request is not None:
            active = _PATH_TO_MENU.get(request.url.path, "")
            if request.url.path.startswith("/dashboard/conversations/"):
                active = "inbox"
            elif request.url.path.startswith("/admin/"):
                active = "admin"
        csrf = auth.csrf_token(request) if request else ""
        links = "".join(
            f'<a href="{href}" class="{"active" if key == active else ""}">'
            f'<span class="ico">{ico}</span>{label}</a>'
            for key, ico, label, href in _MENU)
        if user.role == "admin":
            links += (f'<div class="group">ADMIN</div>'
                      f'<a href="/admin/users" '
                      f'class="{"active" if active == "admin" else ""}">'
                      f'<span class="ico">👥</span>ব্যবহারকারী অনুমোদন</a>')
        shop_name = shop.name if shop is not None and shop.name else "আমার অনলাইন শপ"
        return HTMLResponse(f"""{head}
<body><div class="layout">
  <aside class="sidebar">
    <div class="brand"><div class="logo"><span class="zap">⚡</span> QB AI</div>
    <div class="tag">Quick Bikri — AI সেলস এজেন্ট</div></div>
    <nav class="side-nav"><div class="group">মেনু</div>{links}</nav>
    <div class="side-foot">
      <div class="who">{esc(user.name)}</div>
      <div class="mail">{esc(user.email)}</div>
      <form method="post" action="/logout">
        <input type="hidden" name="csrf" value="{csrf}">
        <button type="submit">লগআউট</button>
      </form>
    </div>
  </aside>
  <div class="scrim" onclick="document.body.classList.remove('nav-open')"></div>
  <div class="content">
    <div class="topbar">
      <div style="display:flex;align-items:center;gap:12px">
        <button class="menu-btn" type="button" aria-label="মেনু"
                onclick="document.body.classList.toggle('nav-open')">☰</button>
        <div class="shop">{esc(shop_name)}
          <span class="sub">{esc(title)}</span></div>
      </div>
      {_plan_badge(user, shop)}
    </div>
    <main>{body}</main>
  </div>
</div>{_PW_TOGGLE_JS}</body></html>""")
    # লগইন/রেজিস্ট্রেশন/অপেক্ষার পেজ: সাইডবার ছাড়া সহজ লেআউট
    logout = ""
    if user is not None and request is not None:
        logout = f"""<form method="post" action="/logout">
          <input type="hidden" name="csrf" value="{auth.csrf_token(request)}">
          <button type="submit">লগআউট ({esc(user.name)})</button></form>"""
    return HTMLResponse(f"""{head}
<body><header class="auth-header">
  <div><span class="logo"><span class="zap">⚡</span> QB AI</span>
  <span class="tag"> · Quick Bikri — AI সেলস এজেন্ট</span></div>{logout}
</header>
<main>{body}</main>{_PW_TOGGLE_JS}</body></html>""")


def _flash(request: Request) -> str:
    msg = request.query_params.get("msg", "")
    err = request.query_params.get("err", "")
    out = ""
    if msg:
        out += f'<div class="msg">{esc(msg)}</div>'
    if err:
        out += f'<div class="msg err">{esc(err)}</div>'
    return out


def _redirect(path: str, msg: str = "", err: str = "") -> RedirectResponse:
    params = []
    if msg:
        params.append("msg=" + quote(msg))
    if err:
        params.append("err=" + quote(err))
    if params:
        path += "?" + "&".join(params)
    return RedirectResponse(path, status_code=303)


def _guard(request: Request, db: Session):
    """(user, redirect) — লগইন/approve না হলে redirect ফেরত।"""
    user = auth.current_user(request, db)
    if not user:
        return None, _redirect("/login")
    if user.status == "pending":
        return user, _redirect("/pending")
    if user.status == "suspended":
        return user, _redirect("/login", err="আপনার অ্যাকাউন্ট সাময়িকভাবে বন্ধ (hold) করা হয়েছে। আমাদের সঙ্গে যোগাযোগ করুন।")
    if user.status == "rejected":
        return user, _redirect("/login", err="আপনার অ্যাকাউন্ট অনুমোদন পায়নি। আমাদের সঙ্গে যোগাযোগ করুন।")
    return user, None


def _shop_of(db: Session, user: models.User) -> models.Shop | None:
    return db.get(models.Shop, user.shop_id) if user.shop_id else None


# ---------------- রেজিস্ট্রেশন / লগইন ----------------

@router.get("/register")
def register_page(request: Request):
    body = f"""{_flash(request)}<div class="card authbox">
    <h2>নতুন অ্যাকাউন্ট খুলুন</h2>
    <p class="note">রেজিস্ট্রেশনের পর আমাদের অনুমোদন পেলেই আপনার নিজের ড্যাশবোর্ড তৈরি হয়ে যাবে।</p>
    <form method="post" action="/register">
      <label>আপনার নাম</label><input name="name" required>
      <label>ইমেইল</label><input name="email" type="email" required>
      <label>পাসওয়ার্ড (কমপক্ষে ৬ অক্ষর)</label><input name="password" type="password" required>
      <label>দোকানের নাম</label><input name="shop_name">
      <label>ওয়েবসাইটের ঠিকানা (URL)</label><input name="website_url" placeholder="https://yourshop.com">
      <label>WhatsApp নম্বর</label><input name="whatsapp_number" placeholder="01XXXXXXXXX">
      <button class="primary" type="submit">রেজিস্ট্রেশন করুন</button>
    </form>
    <p class="note">আগেই অ্যাকাউন্ট আছে? <a href="/login">লগইন করুন</a></p></div>"""
    return _page("রেজিস্ট্রেশন", body)


@router.post("/register")
async def register_submit(request: Request, db: Session = Depends(get_db)):
    data = await form_data(request)
    user, error = auth.register_user(
        db, name=data.get("name", ""), email=data.get("email", ""),
        password=data.get("password", ""), shop_name=data.get("shop_name", ""),
        website_url=data.get("website_url", ""),
        whatsapp_number=data.get("whatsapp_number", ""))
    if error:
        return _redirect("/register", err=error)
    token = auth.create_session(db, user)
    if user.status == "approved":
        resp = _redirect("/dashboard", msg="স্বাগতম! আপনার ড্যাশবোর্ড তৈরি।")
    else:
        resp = _redirect("/pending")
    auth.set_session_cookie(resp, request, token)
    return resp


@router.get("/login")
def login_page(request: Request):
    body = f"""{_flash(request)}<div class="card authbox">
    <h2>লগইন করুন</h2>
    <form method="post" action="/login">
      <label>ইমেইল</label><input name="email" type="email" required>
      <label>পাসওয়ার্ড</label><input name="password" type="password" required>
      <button class="primary" type="submit">লগইন</button>
    </form>
    <p class="note"><a href="/forgot-password">পাসওয়ার্ড ভুলে গেছেন?</a></p>
    <p class="note">অ্যাকাউন্ট নেই? <a href="/register">রেজিস্ট্রেশন করুন</a></p></div>"""
    return _page("লগইন", body)


@router.post("/login")
async def login_submit(request: Request, db: Session = Depends(get_db)):
    data = await form_data(request)
    email = data.get("email", "").strip().lower()
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user or not auth.verify_password(data.get("password", ""), user.password_hash):
        return _redirect("/login", err="ইমেইল বা পাসওয়ার্ড মেলেনি।")
    if user.status == "suspended":
        return _redirect("/login", err="আপনার অ্যাকাউন্ট সাময়িকভাবে বন্ধ (hold) করা হয়েছে। আমাদের সঙ্গে যোগাযোগ করুন।")
    if user.status == "rejected":
        return _redirect("/login", err="আপনার অ্যাকাউন্ট অনুমোদন পায়নি। আমাদের সঙ্গে যোগাযোগ করুন।")
    token = auth.create_session(db, user)
    resp = _redirect("/dashboard" if user.status == "approved" else "/pending")
    auth.set_session_cookie(resp, request, token)
    return resp


@router.post("/logout")
async def logout_submit(request: Request, db: Session = Depends(get_db)):
    data = await form_data(request)
    if auth.csrf_ok(request, data.get("csrf", "")):
        auth.destroy_session(db, request.cookies.get(auth.COOKIE_NAME, ""))
    resp = _redirect("/login", msg="লগআউট হয়েছে।")
    auth.clear_session_cookie(resp)
    return resp


@router.get("/pending")
def pending_page(request: Request, db: Session = Depends(get_db)):
    user = auth.current_user(request, db)
    if not user:
        return _redirect("/login")
    if user.status == "approved":
        return _redirect("/dashboard")
    if user.status == "suspended":
        return _redirect("/login", err="আপনার অ্যাকাউন্ট সাময়িকভাবে বন্ধ (hold) করা হয়েছে। আমাদের সঙ্গে যোগাযোগ করুন।")
    body = f"""{_flash(request)}<div class="card authbox">
    <h2>⏳ অনুমোদনের অপেক্ষায়</h2>
    <p>ধন্যবাদ {esc(user.name)}! আপনার রেজিস্ট্রেশন পৌঁছেছে।
    আমরা যাচাই করে অনুমোদন দিলেই আপনার ড্যাশবোর্ড খুলে যাবে।</p>
    <p class="note">কিছুক্ষণ পর আবার লগইন করে দেখুন।</p></div>"""
    return _page("অনুমোদনের অপেক্ষায়", body, user, request)


# ---------------- পাসওয়ার্ড ভুলে গেলে ----------------

_FORGOT_GENERIC = ("এই ইমেইলে অ্যাকাউন্ট থাকলে পাসওয়ার্ড বদলানোর লিংক "
                   "পাঠানো হয়েছে। ইমেইল না এলে আমাদের সঙ্গে যোগাযোগ করুন — "
                   "admin পেজ থেকে লিংক বানিয়ে দেওয়া যাবে।")


def _reset_url(request: Request, token: str) -> str:
    base = settings.APP_BASE_URL or str(request.base_url).rstrip("/")
    return f"{base}/reset-password?token={quote(token)}"


@router.get("/forgot-password")
def forgot_password_page(request: Request):
    body = f"""{_flash(request)}<div class="card authbox">
    <h2>পাসওয়ার্ড ভুলে গেছেন?</h2>
    <p class="note">অ্যাকাউন্টের ইমেইল দিন — পাসওয়ার্ড বদলানোর লিংক পাঠানো হবে।
    লিংকটা ১ ঘণ্টা চলবে, একবারই ব্যবহার করা যাবে।</p>
    <form method="post" action="/forgot-password">
      <label>ইমেইল</label><input name="email" type="email" required>
      <button class="primary" type="submit">রিসেট লিংক পাঠান</button>
    </form>
    <p class="note"><a href="/login">← লগইনে ফিরুন</a></p></div>"""
    return _page("পাসওয়ার্ড ভুলে গেছেন", body)


@router.post("/forgot-password")
async def forgot_password_submit(request: Request, db: Session = Depends(get_db)):
    data = await form_data(request)
    email = data.get("email", "").strip().lower()
    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        # উত্তর generic-ই থাকে, কিন্তু লগে কারণটা থাকে (ইমেইল পুরোটা নয়)
        log.info("password reset: no account for email_domain=%s",
                 email.rsplit("@", 1)[-1] if "@" in email else "?")
    else:
        # ঘন ঘন অনুরোধে ইমেইল-বোমা ঠেকানো: ২ মিনিটের মধ্যে আবার নয়
        recent = auth.pending_reset_request(db, user)
        too_soon = (recent is not None and recent.created_by == "self"
                    and recent.created_at > datetime.utcnow() - timedelta(minutes=2))
        if too_soon:
            log.info("password reset: too soon, skipped user_id=%s", user.id)
        else:
            token = auth.create_password_reset_token(db, user, created_by="self")
            # token কখনো লগে নয়; SMTP না থাকলে admin পেজে অনুরোধটা দেখাবে
            sent = send_password_reset_email(
                user.email, user.name, _reset_url(request, token))
            if not settings.smtp_configured:
                log.warning("password reset: SMTP not configured, "
                            "email not sent user_id=%s", user.id)
            else:
                log.info("password reset requested user_id=%s email_sent=%s",
                         user.id, sent)
    # অ্যাকাউন্ট আছে কিনা বোঝা যাবে না — সবার জন্য একই বার্তা
    return _redirect("/forgot-password", msg=_FORGOT_GENERIC)


@router.get("/reset-password")
def reset_password_page(request: Request, db: Session = Depends(get_db)):
    token = request.query_params.get("token", "")
    user = auth.user_for_reset_token(db, token)
    if user is None:
        body = f"""{_flash(request)}<div class="card authbox">
        <h2>লিংকটা কাজ করছে না</h2>
        <p>মেয়াদ শেষ হয়ে গেছে, অথবা লিংকটা আগেই ব্যবহার হয়েছে।</p>
        <p class="note"><a href="/forgot-password">আবার রিসেট লিংক চান</a> ·
        <a href="/login">লগইন</a></p></div>"""
        return _page("পাসওয়ার্ড বদলানো", body)
    body = f"""{_flash(request)}<div class="card authbox">
    <h2>নতুন পাসওয়ার্ড দিন</h2>
    <p class="note">{esc(user.email)} অ্যাকাউন্টের জন্য নতুন পাসওয়ার্ড বসান।
    বসালেই সব জায়গা থেকে লগআউট হয়ে যাবে, নতুন পাসওয়ার্ডে আবার লগইন করতে হবে।</p>
    <form method="post" action="/reset-password">
      <input type="hidden" name="token" value="{esc(token)}">
      <label>নতুন পাসওয়ার্ড (কমপক্ষে ৬ অক্ষর)</label>
      <input name="password" type="password" required autocomplete="new-password">
      <label>আবার লিখুন</label>
      <input name="password_confirm" type="password" required autocomplete="new-password">
      <button class="primary" type="submit">পাসওয়ার্ড বদলান</button>
    </form></div>"""
    return _page("নতুন পাসওয়ার্ড", body)


@router.post("/reset-password")
async def reset_password_submit(request: Request, db: Session = Depends(get_db)):
    data = await form_data(request)
    token = data.get("token", "")
    if data.get("password", "") != data.get("password_confirm", ""):
        return _redirect(f"/reset-password?token={quote(token)}",
                         err="দুইবার লেখা পাসওয়ার্ড মেলেনি।")
    user, error = auth.reset_password_with_token(db, token, data.get("password", ""))
    if error:
        if auth.user_for_reset_token(db, token) is None:
            return _redirect("/forgot-password", err=error)
        return _redirect(f"/reset-password?token={quote(token)}", err=error)
    return _redirect("/login", msg="পাসওয়ার্ড বদলানো হয়েছে। নতুন পাসওয়ার্ড দিয়ে লগইন করুন।")


# admin নিজে আটকে গেলে এককালীন উদ্ধার: Render env-এ ADMIN_RECOVERY_CODE
# (কমপক্ষে ২০ অক্ষর) বসালেই শুধু এই পেজ খোলে; কাজ শেষে env মুছে ফেলতে হবে।
def _recovery_enabled() -> bool:
    return len(settings.ADMIN_RECOVERY_CODE) >= 20


@router.get("/admin-recovery")
def admin_recovery_page(request: Request):
    if not _recovery_enabled():
        return _redirect("/login")
    body = f"""{_flash(request)}<div class="card authbox">
    <h2>admin পাসওয়ার্ড উদ্ধার</h2>
    <p class="note">Render-এ বসানো গোপন উদ্ধার-কোড দিয়ে admin অ্যাকাউন্টের
    নতুন পাসওয়ার্ড বসান। হয়ে গেলে Render env থেকে ADMIN_RECOVERY_CODE
    অবশ্যই মুছে ফেলুন।</p>
    <form method="post" action="/admin-recovery">
      <label>গোপন উদ্ধার-কোড</label>
      <input name="code" type="password" required autocomplete="off">
      <label>নতুন পাসওয়ার্ড (কমপক্ষে ৬ অক্ষর)</label>
      <input name="password" type="password" required autocomplete="new-password">
      <label>আবার লিখুন</label>
      <input name="password_confirm" type="password" required autocomplete="new-password">
      <button class="primary" type="submit">admin পাসওয়ার্ড বদলান</button>
    </form></div>"""
    return _page("admin পাসওয়ার্ড উদ্ধার", body)


@router.post("/admin-recovery")
async def admin_recovery_submit(request: Request, db: Session = Depends(get_db)):
    if not _recovery_enabled():
        return _redirect("/login")
    data = await form_data(request)
    if not hmac.compare_digest(data.get("code", ""), settings.ADMIN_RECOVERY_CODE):
        log.warning("admin recovery: wrong code")
        return _redirect("/admin-recovery", err="কোড মেলেনি।")
    if data.get("password", "") != data.get("password_confirm", ""):
        return _redirect("/admin-recovery", err="দুইবার লেখা পাসওয়ার্ড মেলেনি।")
    user = auth.admin_user(db)
    if user is None:
        log.warning("admin recovery: no users in DB at all")
        return _redirect("/admin-recovery", err="admin অ্যাকাউন্ট পাওয়া যায়নি।")
    if user.role != "admin":
        # কেউ admin চিহ্নিত ছিল না (ADMIN_EMAIL মেলেনি) — উদ্ধার পাওয়া
        # প্রথমজনকেই admin করে দেওয়া হয়, নইলে লগইন করেও admin পেজ পাবেন না
        log.warning("admin recovery: promoting user_id=%s to admin "
                    "(no admin was flagged)", user.id)
        user.role = "admin"
        user.status = "approved"
        user.approved_at = user.approved_at or datetime.utcnow()
        if user.shop_id:
            shop = db.get(models.Shop, user.shop_id)
            if shop:
                shop.is_active = True
        db.commit()
    error = auth.admin_set_password(db, user, data.get("password", ""))
    if error:
        return _redirect("/admin-recovery", err=error)
    log.info("admin recovery: password reset user_id=%s", user.id)
    return _redirect("/login",
                     msg="admin পাসওয়ার্ড বদলানো হয়েছে। এখন Render env থেকে "
                         "ADMIN_RECOVERY_CODE মুছে ফেলুন, তারপর লগইন করুন।")


# ---------------- ড্যাশবোর্ড ----------------

@router.get("/dashboard")
def dashboard_home(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    shop = _shop_of(db, user)
    shop_id = shop.id if shop else -1
    orders_q = db.query(models.Order).filter(models.Order.shop_id == shop_id)
    total = orders_q.count()
    confirmed = orders_q.filter(models.Order.status == "CONFIRMED").count()
    shipped = orders_q.filter(models.Order.status == "SHIPPED").count()
    revenue = (db.query(func.coalesce(func.sum(models.Order.total), 0))
               .filter(models.Order.shop_id == shop_id,
                       models.Order.status.in_(["CONFIRMED", "SHIPPED", "DELIVERED"]))
               .scalar())
    conversations = (db.query(models.Conversation)
                     .filter(models.Conversation.shop_id == shop_id).count())
    followups = (db.query(models.FollowUp)
                 .filter(models.FollowUp.shop_id == shop_id,
                         models.FollowUp.status == "scheduled").count())
    recent = (orders_q.order_by(models.Order.id.desc()).limit(5).all())
    recent_rows = "".join(
        f"<tr><td>{esc(o.order_no)}</td><td>{esc(o.customer_name)}</td>"
        f"<td>{esc(o.product_name)}</td><td>৳{o.total:.0f}</td>"
        f'<td><span class="status">{esc(o.status)}</span></td></tr>' for o in recent)
    if not recent_rows:
        recent_rows = '<tr><td colspan="5" class="note">এখনো কোনো অর্ডার নেই।</td></tr>'
    wa_connected = bool(shop and shop.whatsapp_phone_number_id
                        and shop.whatsapp_access_token_enc)
    bot_state = ("⏸️ Pause করা" if shop and getattr(shop, "bot_paused", False)
                 else "🟢 চালু")
    catalogue_state = (esc(shop.website_url) if shop and shop.website_url
                       else "ওয়েবসাইট URL বসানো হয়নি")
    body = f"""{_flash(request)}
    <h2>{esc(shop.name if shop else 'আমার অনলাইন শপ')} — ড্যাশবোর্ড</h2>
    <div class="cards">
      <div class="card stat"><div class="label">WhatsApp সংযোগ</div>
        <div class="num" style="font-size:19px;padding-top:8px">
        {'🟢 যুক্ত' if wa_connected else '🔴 যুক্ত নয়'}</div></div>
      <div class="card stat"><div class="label">বটের অবস্থা</div>
        <div class="num" style="font-size:19px;padding-top:8px">{bot_state}</div></div>
      <div class="card stat"><div class="label">ক্যাটালগের ওয়েবসাইট</div>
        <div class="num" style="font-size:15px;padding-top:10px;word-break:break-all">
        {catalogue_state}</div></div>
    </div>
    <div class="cards">
      <div class="card stat"><div class="label">মোট অর্ডার</div><div class="num">{total}</div></div>
      <div class="card stat"><div class="label">কনফার্ম হয়েছে</div><div class="num">{confirmed}</div></div>
      <div class="card stat"><div class="label">কুরিয়ারে গেছে</div><div class="num">{shipped}</div></div>
      <div class="card stat"><div class="label">মোট বিক্রি</div><div class="num">৳{revenue:.0f}</div></div>
      <div class="card stat"><div class="label">কথোপকথন</div><div class="num">{conversations}</div></div>
      <div class="card stat"><div class="label">ফলোআপ বাকি</div><div class="num">{followups}</div></div>
    </div>
    <div class="card"><h3>সাম্প্রতিক অর্ডার</h3>
      <table><tr><th>অর্ডার নং</th><th>কাস্টমার</th><th>পণ্য</th><th>মোট</th><th>অবস্থা</th></tr>
      {recent_rows}</table>
      <p class="note"><a href="/dashboard/orders">সব অর্ডার দেখুন →</a></p></div>
    {_bot_controls_card(shop, auth.csrf_token(request), back="/dashboard")}"""
    return _page("ড্যাশবোর্ড", body, user, request, shop=shop)


@router.get("/dashboard/conversations")
def conversations_page(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    shop = _shop_of(db, user)
    rows = (db.query(models.Conversation)
            .filter(models.Conversation.shop_id == (shop.id if shop else -1))
            .order_by(models.Conversation.id.desc()).limit(100).all())
    trs = ""
    for conv in rows:
        last = (db.query(models.Message)
                .filter(models.Message.conversation_id == conv.id)
                .order_by(models.Message.id.desc()).first())
        snippet = (last.body[:80] + "…") if last and len(last.body) > 80 else (last.body if last else "")
        trs += (f'<tr><td><a href="/dashboard/conversations/{conv.id}">{esc(conv.customer_wa_id)}</a></td>'
                f"<td>{esc(snippet)}</td>"
                f'<td><span class="status">{esc(conv.status)}</span></td>'
                f"<td>{esc(str(conv.created_at)[:16])}</td></tr>")
    if not trs:
        trs = '<tr><td colspan="4" class="note">এখনো কোনো কথোপকথন নেই। কাস্টমার WhatsApp-এ মেসেজ দিলে এখানে দেখাবে।</td></tr>'
    body = f"""{_flash(request)}<div class="card"><h2>💬 কথোপকথন</h2>
    <table><tr><th>কাস্টমার (WhatsApp)</th><th>শেষ মেসেজ</th><th>অবস্থা</th><th>শুরু</th></tr>
    {trs}</table></div>"""
    return _page("কথোপকথন", body, user, request, shop=shop)


@router.get("/dashboard/conversations/{conversation_id}")
def conversation_detail(conversation_id: int, request: Request,
                        db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    shop = _shop_of(db, user)
    conv = db.get(models.Conversation, conversation_id)
    if not conv or conv.shop_id != (shop.id if shop else -1):
        return _redirect("/dashboard/conversations", err="কথোপকথন পাওয়া যায়নি।")
    messages = (db.query(models.Message)
                .filter(models.Message.conversation_id == conv.id)
                .order_by(models.Message.id).limit(200).all())
    bubbles = "".join(
        f'<div class="{"msg-out" if m.direction == "out" else "msg-in"}">'
        f"{esc(m.body)}<div class='note'>{esc(str(m.created_at)[:16])}</div></div>"
        for m in messages) or '<p class="note">কোনো মেসেজ নেই।</p>'
    body = f"""{_flash(request)}<div class="card">
    <h2>💬 {esc(conv.customer_wa_id)}</h2>{bubbles}
    <p class="note"><a href="/dashboard/conversations">← সব কথোপকথন</a></p></div>"""
    return _page("কথোপকথন", body, user, request, shop=shop)


@router.get("/dashboard/orders")
def orders_page(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    shop = _shop_of(db, user)
    orders = (db.query(models.Order)
              .filter(models.Order.shop_id == (shop.id if shop else -1))
              .order_by(models.Order.id.desc()).limit(100).all())
    csrf = auth.csrf_token(request)
    trs = ""
    for o in orders:
        ship = (db.query(models.Shipment)
                .filter(models.Shipment.order_id == o.id)
                .order_by(models.Shipment.id.desc()).first())
        if ship and ship.tracking_id:
            courier_cell = f"✅ ট্র্যাকিং: {esc(ship.tracking_id)}"
        elif o.status == "CONFIRMED":
            courier_cell = f"""<form method="post" action="/dashboard/orders/{esc(o.order_no)}/courier">
              <input type="hidden" name="csrf" value="{csrf}">
              <button class="primary small" type="submit">🚚 কুরিয়ার এন্ট্রি</button></form>"""
        else:
            courier_cell = '<span class="note">—</span>'
        trs += (f"<tr><td>{esc(o.order_no)}</td><td>{esc(o.customer_name)}<br>"
                f"<span class='note'>{esc(o.phone)}</span></td>"
                f"<td>{esc(o.product_name)} × {o.quantity}</td>"
                f"<td>৳{o.total:.0f}</td>"
                f'<td><span class="status">{esc(o.status)}</span></td>'
                f"<td>{courier_cell}</td></tr>")
    if not trs:
        trs = '<tr><td colspan="6" class="note">এখনো কোনো অর্ডার নেই।</td></tr>'
    body = f"""{_flash(request)}<div class="card"><h2>🧾 অর্ডার</h2>
    <p class="note">কনফার্ম হওয়া অর্ডারে এক ক্লিকেই Steadfast কুরিয়ার এন্ট্রি হয়ে যাবে
    (সেটিংসে Steadfast API key বসানো থাকতে হবে)।</p>
    <table><tr><th>অর্ডার নং</th><th>কাস্টমার</th><th>পণ্য</th><th>মোট</th><th>অবস্থা</th><th>কুরিয়ার</th></tr>
    {trs}</table></div>"""
    return _page("অর্ডার", body, user, request, shop=shop)


@router.post("/dashboard/orders/{order_no}/courier")
async def courier_entry(order_no: str, request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    data = await form_data(request)
    if not auth.csrf_ok(request, data.get("csrf", "")):
        return _redirect("/dashboard/orders", err="আবার চেষ্টা করুন।")
    shop = _shop_of(db, user)
    order = (db.query(models.Order)
             .filter(models.Order.order_no == order_no,
                     models.Order.shop_id == (shop.id if shop else -1)).first())
    if not order:
        return _redirect("/dashboard/orders", err="অর্ডার পাওয়া যায়নি।")
    if order.status != "CONFIRMED":
        return _redirect("/dashboard/orders", err="কুরিয়ার এন্ট্রির আগে অর্ডার কনফার্ম হতে হবে।")
    existing = (db.query(models.Shipment)
                .filter(models.Shipment.order_id == order.id).first())
    if existing and existing.tracking_id:
        return _redirect("/dashboard/orders", msg=f"এই অর্ডারের কুরিয়ার এন্ট্রি আগেই হয়েছে। ট্র্যাকিং: {existing.tracking_id}")
    api_key = (shop.steadfast_api_key or "").strip() if shop else ""
    secret_key = (shop.steadfast_secret_key or "").strip() if shop else ""
    if not api_key or not secret_key:
        # stub — কী ছাড়া ভুয়া এন্ট্রি করা হয় না
        return _redirect("/dashboard/orders",
                         err="Steadfast API key বসানো হয়নি। সেটিংস পেজে key বসালে এক ক্লিকে কুরিয়ার এন্ট্রি হবে।")
    client = SteadfastClient(api_key=api_key, secret_key=secret_key,
                             mock=settings.mock_mode)
    result = client.create_consignment({
        "order_no": order.order_no, "customer_name": order.customer_name,
        "phone": order.phone, "address": order.address, "total": order.total})
    if not result.ok:
        return _redirect("/dashboard/orders",
                         err=f"কুরিয়ার এন্ট্রি ব্যর্থ: {result.error or 'অজানা ত্রুটি'}")
    db.add(models.Shipment(order_id=order.id, courier="steadfast",
                           tracking_id=result.tracking_id,
                           consignment_id=result.consignment_id,
                           status="created", entry_mode=result.mode))
    order.status = "SHIPPED"
    db.commit()
    label = " (পরীক্ষামূলক)" if settings.mock_mode else ""
    return _redirect("/dashboard/orders",
                     msg=f"কুরিয়ার এন্ট্রি হয়েছে{label}। ট্র্যাকিং: {result.tracking_id}")


def _toggle(name: str, label: str, note: str, checked: bool,
            pause: bool = False) -> str:
    cls = "switch pause" if pause else "switch"
    return f"""<div class="toggle-row">
      <div><span class="t-label">{label}</span><br>
      <span class="t-note">{note}</span></div>
      <label class="{cls}"><input type="checkbox" name="{name}" value="yes"
        {'checked' if checked else ''}><span class="slider"></span></label>
    </div>"""


def _bot_controls_card(shop, csrf: str, back: str = "/dashboard/settings") -> str:
    """QB AI কন্ট্রোল কার্ড — চ্যানেল সুইচ, Pause, ব্যবসার সময়, Reply Delay।"""
    if not shop:
        return ""
    wa_on = getattr(shop, "channel_whatsapp_enabled", None) is not False
    return f"""<div class="card"><h2>🤖 QB AI কন্ট্রোল</h2>
    <form method="post" action="/dashboard/bot-controls">
      <input type="hidden" name="csrf" value="{csrf}">
      <input type="hidden" name="back" value="{esc(back)}">
      {_toggle("channel_whatsapp_enabled", "💬 WhatsApp AI",
               "বন্ধ করলে WhatsApp-এ বট উত্তর দেবে না", wa_on)}
      {_toggle("channel_messenger_enabled", "🔵 Messenger AI",
               "শীঘ্রই আসছে — সুইচটা পছন্দ হিসেবে সেভ থাকবে",
               bool(getattr(shop, "channel_messenger_enabled", False)))}
      {_toggle("channel_instagram_enabled", "📸 Instagram AI",
               "শীঘ্রই আসছে — সুইচটা পছন্দ হিসেবে সেভ থাকবে",
               bool(getattr(shop, "channel_instagram_enabled", False)))}
      {_toggle("bot_paused", "⏸️ Pause Bot",
               "চালু করলে সব চ্যানেলে বটের উত্তর বন্ধ থাকবে",
               bool(getattr(shop, "bot_paused", False)), pause=True)}
      {_toggle("business_hours_enabled", "🕘 ব্যবসার সময়",
               "চালু থাকলে সময়ের বাইরে শুধু নিচের বার্তাটা যাবে",
               bool(getattr(shop, "business_hours_enabled", False)))}
      <div class="hours-grid">
        <div><label>শুরু (ঢাকার সময়)</label>
        <input name="business_hours_start" type="time"
               value="{esc(getattr(shop, 'business_hours_start', '') or '09:00')}"></div>
        <div><label>শেষ (ঢাকার সময়)</label>
        <input name="business_hours_end" type="time"
               value="{esc(getattr(shop, 'business_hours_end', '') or '22:00')}"></div>
      </div>
      <label>সময়ের বাইরে পাঠানোর বার্তা</label>
      <textarea name="outside_hours_message" style="min-height:80px">{esc(getattr(shop, 'outside_hours_message', '') or '')}</textarea>
      <label>Reply Delay — উত্তর পাঠানোর আগে অপেক্ষা (সেকেন্ড, ০–২০)</label>
      <input name="reply_delay_seconds" type="number" min="0" max="20" step="1"
             value="{esc(getattr(shop, 'reply_delay_seconds', 0) or 0)}">
      <p class="note">Delay-র সময় ক্রেতা "লিখছে…" ডট দেখবে — মানুষের মতো স্বাভাবিক লাগবে। ০ মানে সঙ্গে সঙ্গে উত্তর।</p>
      <button class="primary" type="submit">কন্ট্রোল সেভ করুন</button>
    </form></div>"""


@router.post("/dashboard/bot-controls")
async def bot_controls_submit(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    data = await form_data(request)
    back = data.get("back", "/dashboard/settings")
    if back not in ("/dashboard", "/dashboard/settings",
                    "/dashboard/bot-controls"):
        back = "/dashboard/settings"
    if not auth.csrf_ok(request, data.get("csrf", "")):
        return _redirect(back, err="আবার চেষ্টা করুন।")
    shop = _shop_of(db, user)
    if not shop:
        return _redirect(back, err="দোকান পাওয়া যায়নি।")
    import re as _re
    start = data.get("business_hours_start", "09:00").strip() or "09:00"
    end = data.get("business_hours_end", "22:00").strip() or "22:00"
    if not (_re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", start)
            and _re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", end)):
        return _redirect(back, err="ব্যবসার সময় ঠিকমতো দিন (ঘণ্টা:মিনিট)।")
    try:
        delay = int(float(data.get("reply_delay_seconds", "0") or 0))
    except ValueError:
        return _redirect(back, err="Reply Delay সংখ্যায় দিন (০–২০ সেকেন্ড)।")
    # চেকবক্স না থাকা মানেই সুইচ বন্ধ
    shop.channel_whatsapp_enabled = data.get("channel_whatsapp_enabled") == "yes"
    shop.channel_messenger_enabled = data.get("channel_messenger_enabled") == "yes"
    shop.channel_instagram_enabled = data.get("channel_instagram_enabled") == "yes"
    shop.bot_paused = data.get("bot_paused") == "yes"
    shop.business_hours_enabled = data.get("business_hours_enabled") == "yes"
    shop.business_hours_start = start
    shop.business_hours_end = end
    shop.outside_hours_message = data.get(
        "outside_hours_message", "").strip()[:500]
    shop.reply_delay_seconds = max(0, min(20, delay))
    db.commit()
    return _redirect(back, msg="QB AI কন্ট্রোল সেভ হয়েছে।")


@router.get("/dashboard/bot-controls")
def bot_controls_page(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    shop = _shop_of(db, user)
    body = f"""{_flash(request)}
    <p class="note">কোন চ্যানেলে AI উত্তর দেবে, বট Pause, ব্যবসার সময় আর
    Reply Delay — সব এখান থেকে নিয়ন্ত্রণ করুন।</p>
    {_bot_controls_card(shop, auth.csrf_token(request),
                        back="/dashboard/bot-controls")}"""
    return _page("বট কন্ট্রোল", body, user, request, shop=shop)


def _age_text(seconds: float | None) -> str:
    if seconds is None:
        return "এখনো সিঙ্ক হয়নি"
    minutes = int(seconds // 60)
    if minutes < 1:
        return "এইমাত্র সিঙ্ক হয়েছে"
    if minutes < 60:
        return f"{minutes} মিনিট আগে সিঙ্ক হয়েছে"
    return f"{minutes // 60} ঘণ্টা {minutes % 60} মিনিট আগে সিঙ্ক হয়েছে"


@router.get("/dashboard/products")
def products_page(request: Request, db: Session = Depends(get_db)):
    """পণ্য ও ক্যাটালগের অবস্থা — বট ওয়েবসাইট URL থেকে নিজে নিজে
    পণ্য-দাম পড়ে; এখানে শুধু অবস্থা দেখা যায়, ক্রল শুরু হয় না।"""
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    shop = _shop_of(db, user)
    website_url = (shop.website_url or "") if shop else ""
    cached, age = catalogue_crawler.peek_catalogue(website_url or None)
    db_products = (db.query(models.Product)
                   .filter(models.Product.shop_id == (shop.id if shop else -1))
                   .count())
    if website_url:
        sync_state = (f"🟢 {len(cached)}টি পণ্য ক্যাশে আছে — {_age_text(age)}"
                      if cached else
                      "🟡 এখনো সিঙ্ক হয়নি — প্রথম কাস্টমার মেসেজ এলেই "
                      "বট ওয়েবসাইট থেকে পণ্য পড়া শুরু করবে, ততক্ষণ "
                      "live search দিয়ে উত্তর দেবে")
        url_cell = esc(website_url)
    else:
        sync_state = ("🔴 ওয়েবসাইটের URL বসানো হয়নি — "
                      '<a href="/dashboard/settings">সেটিংসে গিয়ে URL বসান</a>, '
                      "তাহলেই বট আপনার অনলাইন শপের পণ্য-দাম জানবে")
        url_cell = "—"
    rows = "".join(
        f"<tr><td>{esc(item.get('name', ''))}</td>"
        f"<td>৳{float(item.get('price') or 0):.0f}</td></tr>"
        for item in cached[:20] if isinstance(item, dict))
    sample = (f"""<div class="card"><h3>সিঙ্ক হওয়া পণ্যের নমুনা
      (প্রথম {min(len(cached), 20)}টি)</h3>
      <table><tr><th>পণ্য</th><th>দাম</th></tr>{rows}</table></div>"""
              if rows else "")
    body = f"""{_flash(request)}<div class="card"><h2>📦 পণ্য ও ক্যাটালগ</h2>
    <p class="note">আপনার ওয়েবসাইটে কোনো কোড বসাতে হবে না — শুধু URL
    দিলেই QB AI নিজে নিজে পণ্য, দাম আর ছবি পড়ে নেয় এবং কয়েক ঘণ্টা
    পরপর আবার সিঙ্ক করে।</p>
    <table>
      <tr><th>ওয়েবসাইটের ঠিকানা</th><td>{url_cell}</td></tr>
      <tr><th>ক্যাটালগ সিঙ্কের অবস্থা</th><td>{sync_state}</td></tr>
      <tr><th>ডাটাবেসে রাখা পণ্য</th><td>{db_products}টি</td></tr>
    </table>
    <p class="note">ওয়েবসাইট বদলাতে চাইলে
    <a href="/dashboard/settings">সেটিংস পেজে</a> নতুন URL বসিয়ে সেভ করুন —
    পরের মেসেজ থেকেই বট নতুন সাইটের পণ্য দিয়ে উত্তর দেবে।</p></div>
    {sample}"""
    return _page("পণ্য ও ক্যাটালগ", body, user, request, shop=shop)


@router.get("/dashboard/settings")
def settings_page(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    shop = _shop_of(db, user)
    csrf = auth.csrf_token(request)
    api_state = "✅ বসানো আছে (বদলাতে চাইলে নতুনটা লিখুন)" if shop and shop.steadfast_api_key else "বসানো হয়নি"
    secret_state = "✅ বসানো আছে (বদলাতে চাইলে নতুনটা লিখুন)" if shop and shop.steadfast_secret_key else "বসানো হয়নি"
    wa_token_state = ("✅ বসানো আছে (বদলাতে চাইলে নতুনটা লিখুন)"
                      if shop and shop.whatsapp_access_token_enc else "বসানো হয়নি")
    wa_connected = bool(shop and shop.whatsapp_phone_number_id
                        and shop.whatsapp_access_token_enc)
    body = f"""{_flash(request)}{_bot_controls_card(shop, csrf)}
    <div class="card"><h2>⚙️ দোকানের সেটিংস</h2>
    <form method="post" action="/dashboard/settings">
      <input type="hidden" name="csrf" value="{csrf}">
      <label>দোকানের নাম</label>
      <input name="shop_name" value="{esc(shop.name if shop else '')}">
      <label>ওয়েবসাইটের ঠিকানা (URL) — এখান থেকেই বট পণ্য-দাম পড়বে</label>
      <input name="website_url" value="{esc(shop.website_url if shop else '')}" placeholder="https://yourshop.com">
      <label>WhatsApp নম্বর</label>
      <input name="whatsapp_number" value="{esc(shop.whatsapp_number if shop else '')}" placeholder="01XXXXXXXXX">
      <label>ডেলিভারি চার্জ — ঢাকার ভিতরে (টাকা)</label>
      <input name="delivery_inside_dhaka" type="number" min="0" step="1"
             value="{esc(f'{shop.delivery_inside_dhaka:.0f}' if shop and shop.delivery_inside_dhaka is not None else '60')}">
      <label>ডেলিভারি চার্জ — ঢাকার বাইরে (টাকা)</label>
      <input name="delivery_outside_dhaka" type="number" min="0" step="1"
             value="{esc(f'{shop.delivery_outside_dhaka:.0f}' if shop and shop.delivery_outside_dhaka is not None else '120')}">
      <label>WhatsApp Phone Number ID (Meta থেকে) — {'🟢 বট যুক্ত' if wa_connected else '🔴 বট এখনো যুক্ত নয়'}</label>
      <input name="whatsapp_phone_number_id" value="{esc(shop.whatsapp_phone_number_id if shop else '')}" placeholder="যেমন: 123456789012345">
      <label>WhatsApp Business Account ID (WABA ID)</label>
      <input name="whatsapp_waba_id" value="{esc(shop.whatsapp_waba_id if shop else '')}" placeholder="যেমন: 987654321098765">
      <label>WhatsApp Access Token — {wa_token_state}</label>
      <input name="whatsapp_access_token" type="password" autocomplete="off" placeholder="খালি রাখলে আগেরটাই থাকবে">
      <label style="font-weight:400"><input type="checkbox" name="whatsapp_token_clear" value="yes" style="width:auto">
        WhatsApp token মুছে ফেলুন (বটের সংযোগ বন্ধ হবে)</label>
      <label>Steadfast API Key — {api_state}</label>
      <input name="steadfast_api_key" type="password" autocomplete="off" placeholder="খালি রাখলে আগেরটাই থাকবে">
      <label>Steadfast Secret Key — {secret_state}</label>
      <input name="steadfast_secret_key" type="password" autocomplete="off" placeholder="খালি রাখলে আগেরটাই থাকবে">
      <button class="primary" type="submit">সেভ করুন</button>
    </form>
    <p class="note">API key/token কখনো এই পেজে দেখানো হয় না — token এনক্রিপ্ট করে রাখা হয়।
    Phone Number ID + token বসালেই এই নম্বরে আসা মেসেজে আপনার দোকানের বট উত্তর দেবে।
    কীভাবে পাবেন: WHATSAPP-CONNECT-GUIDE.md দেখুন।</p></div>"""
    return _page("সেটিংস", body, user, request, shop=shop)


@router.post("/dashboard/settings")
async def settings_submit(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    data = await form_data(request)
    if not auth.csrf_ok(request, data.get("csrf", "")):
        return _redirect("/dashboard/settings", err="আবার চেষ্টা করুন।")
    shop = _shop_of(db, user)
    if not shop:
        return _redirect("/dashboard/settings", err="দোকান পাওয়া যায়নি।")
    old_website_url = shop.website_url or ""
    if data.get("shop_name", "").strip():
        shop.name = data["shop_name"].strip()
    shop.website_url = data.get("website_url", "").strip()
    shop.whatsapp_number = data.get("whatsapp_number", "").strip()
    for field in ("delivery_inside_dhaka", "delivery_outside_dhaka"):
        try:
            value = float(data.get(field, ""))
            if value >= 0:
                setattr(shop, field, value)
        except ValueError:
            pass
    # খালি রাখলে আগের কী-ই থাকে
    if data.get("steadfast_api_key", "").strip():
        shop.steadfast_api_key = data["steadfast_api_key"].strip()
    if data.get("steadfast_secret_key", "").strip():
        shop.steadfast_secret_key = data["steadfast_secret_key"].strip()
    # WhatsApp সংযোগ — অন্য দোকান একই Phone ID দাবি করতে পারবে না
    new_phone_id = data.get("whatsapp_phone_number_id", "").strip()
    if new_phone_id and new_phone_id != (shop.whatsapp_phone_number_id or ""):
        clash = (db.query(models.Shop)
                 .filter(models.Shop.whatsapp_phone_number_id == new_phone_id,
                         models.Shop.id != shop.id).first())
        if clash:
            return _redirect("/dashboard/settings",
                             err="এই Phone Number ID অন্য দোকানে বসানো আছে।")
    shop.whatsapp_phone_number_id = new_phone_id
    shop.whatsapp_waba_id = data.get("whatsapp_waba_id", "").strip()
    if data.get("whatsapp_token_clear") == "yes":
        shop.whatsapp_access_token_enc = ""
    elif data.get("whatsapp_access_token", "").strip():
        shop.whatsapp_access_token_enc = encrypt_secret(
            data["whatsapp_access_token"].strip())
    db.commit()
    # ওয়েবসাইট URL বদলালে পুরনো+নতুন সাইটের ক্যাটালগ ক্যাশ খালি —
    # পরের মেসেজ থেকেই বট নতুন সাইটের পণ্য দিয়ে উত্তর দেবে
    if (shop.website_url or "") != old_website_url:
        website_catalog.clear_website_cache(old_website_url)
        website_catalog.clear_website_cache(shop.website_url or "")
    return _redirect("/dashboard/settings", msg="সেটিংস সেভ হয়েছে।")


@router.get("/dashboard/knowledge")
def knowledge_page(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    shop = _shop_of(db, user)
    csrf = auth.csrf_token(request)
    body = f"""{_flash(request)}<div class="card"><h2>📚 নলেজ বেস</h2>
    <p class="note">দোকান সম্পর্কে যা যা বটের জানা দরকার এখানে লিখুন —
    যেমন ডেলিভারি সময়, পেমেন্ট নিয়ম, রিটার্ন নীতি, সাধারণ প্রশ্নের উত্তর।
    বট এই তথ্য দেখে কাস্টমারকে উত্তর দেবে।</p>
    <form method="post" action="/dashboard/knowledge">
      <input type="hidden" name="csrf" value="{csrf}">
      <label>দোকানের তথ্য / সাধারণ প্রশ্ন-উত্তর</label>
      <textarea name="knowledge_text" placeholder="উদাহরণ:&#10;ডেলিভারি সময়: ঢাকায় ১-২ দিন, ঢাকার বাইরে ২-৩ দিন।&#10;পেমেন্ট: ক্যাশ অন ডেলিভারি, বিকাশেও দেওয়া যায়।&#10;রিটার্ন: পণ্য নষ্ট থাকলে ৩ দিনের মধ্যে বদলি।">{esc(shop.knowledge_text if shop else '')}</textarea>
      <button class="primary" type="submit">সেভ করুন</button>
    </form></div>"""
    return _page("নলেজ বেস", body, user, request, shop=shop)


@router.post("/dashboard/knowledge")
async def knowledge_submit(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    data = await form_data(request)
    if not auth.csrf_ok(request, data.get("csrf", "")):
        return _redirect("/dashboard/knowledge", err="আবার চেষ্টা করুন।")
    shop = _shop_of(db, user)
    if not shop:
        return _redirect("/dashboard/knowledge", err="দোকান পাওয়া যায়নি।")
    shop.knowledge_text = data.get("knowledge_text", "").strip()
    db.commit()
    return _redirect("/dashboard/knowledge", msg="নলেজ বেস সেভ হয়েছে।")


# ---------------- Admin ----------------

_STATUS_BADGE = {
    "pending": ("⏳ অপেক্ষায়", "badge-pending"),
    "approved": ("✅ অনুমোদিত", "badge-approved"),
    "suspended": ("⏸️ Hold (বন্ধ)", "badge-suspended"),
    "rejected": ("❌ বাতিল", "badge-rejected"),
}


def _admin_only(request: Request, db: Session):
    """(user, redirect) — admin না হলে redirect।"""
    user, redirect = _guard(request, db)
    if redirect:
        return user, redirect
    if user.role != "admin":
        return user, _redirect("/dashboard", err="এই পেজ শুধু admin-এর জন্য।")
    return user, None


def _action_form(user_id: int, action: str, label: str, csrf: str,
                 css: str = "") -> str:
    return f"""<form method="post" action="/admin/users/{user_id}/{action}">
      <input type="hidden" name="csrf" value="{csrf}">
      <button class="primary small {css}" type="submit">{label}</button></form>"""


@router.get("/admin/users")
def admin_users_page(request: Request, db: Session = Depends(get_db)):
    user, redirect = _admin_only(request, db)
    if redirect:
        return redirect
    csrf = auth.csrf_token(request)
    users = db.query(models.User).order_by(models.User.id.desc()).all()
    trs = ""
    for u in users:
        shop = db.get(models.Shop, u.shop_id) if u.shop_id else None
        label, badge = _STATUS_BADGE.get(u.status, (u.status, ""))
        shop_state = ""
        if shop is not None:
            shop_state = ("🟢 দোকান চালু" if shop.is_active
                          else "🔴 দোকান বন্ধ (বট উত্তর দেবে না)")
            shop_state += (" · 🟢 WhatsApp যুক্ত" if shop.whatsapp_phone_number_id
                           and shop.whatsapp_access_token_enc
                           else " · 🔴 WhatsApp যুক্ত নয়")
        pending_reset = auth.pending_reset_request(db, u)
        reset_note = ""
        if pending_reset is not None and pending_reset.created_by == "self":
            reset_note = ('<br><span class="note">🔑 পাসওয়ার্ড রিসেট চেয়েছে '
                          f"({esc(str(pending_reset.created_at)[:16])}) — "
                          "রিসেট লিংক বানিয়ে পাঠান</span>")
        buttons = []
        if u.role == "admin":
            buttons.append('<span class="note">admin অ্যাকাউন্ট — hold/মোছা যাবে না</span>')
        else:
            if u.status == "pending":
                buttons.append(_action_form(u.id, "approve", "✅ অনুমোদন", csrf))
                buttons.append(_action_form(u.id, "reject", "❌ বাতিল", csrf, "danger"))
            elif u.status == "approved":
                buttons.append(_action_form(u.id, "hold", "⏸️ Hold করুন", csrf, "warn"))
                buttons.append(_action_form(u.id, "withdraw", "↩️ অনুমোদন তুলুন", csrf, "ghost"))
            elif u.status == "suspended":
                buttons.append(_action_form(u.id, "reactivate", "▶️ আবার চালু", csrf))
                buttons.append(_action_form(u.id, "withdraw", "↩️ অনুমোদন তুলুন", csrf, "ghost"))
            elif u.status == "rejected":
                buttons.append(_action_form(u.id, "approve", "✅ অনুমোদন", csrf))
            buttons.append(
                f'<a href="/admin/users/{u.id}/delete">'
                f'<button class="primary small danger" type="button">🗑️ মুছে ফেলুন</button></a>')
        buttons.append(_action_form(u.id, "reset-link", "🔑 রিসেট লিংক", csrf, "ghost"))
        buttons.append(
            f'<a href="/admin/users/{u.id}/set-password">'
            f'<button class="primary small ghost" type="button">🔒 পাসওয়ার্ড বসান</button></a>')
        trs += (f"<tr><td>{esc(u.name)}<br><span class='note'>{esc(u.email)}</span>"
                f"{reset_note}</td>"
                f"<td>{esc(shop.name if shop else '—')}<br>"
                f"<span class='note'>{esc(shop.website_url if shop else '')} "
                f"{esc(shop.whatsapp_number if shop else '')}</span><br>"
                f"<span class='note'>{shop_state}</span></td>"
                f"<td>{esc(u.role)}</td>"
                f'<td><span class="status {badge}">{esc(label)}</span></td>'
                f'<td><div class="actions">{"".join(buttons)}</div></td></tr>')
    body = f"""{_flash(request)}<div class="card"><h2>👥 ব্যবহারকারী ব্যবস্থাপনা</h2>
    <p class="note">Hold করলে ব্যবহারকারীর ড্যাশবোর্ড লগইন বন্ধ হয়ে যাবে আর
    তার দোকানের বট উত্তর দেবে না। অনুমোদন তুললে সে আবার অপেক্ষায় (pending)
    চলে যাবে। মুছে ফেলা স্থায়ী — দোকানসহ সব ডেটা যাবে।</p>
    <table><tr><th>নাম / ইমেইল</th><th>দোকান</th><th>ভূমিকা</th><th>অবস্থা</th><th>কাজ</th></tr>
    {trs}</table></div>"""
    return _page("ব্যবহারকারী ব্যবস্থাপনা", body, user, request, shop=_shop_of(db, user))


# action -> (কোন status থেকে করা যাবে, কাজ, সফল বার্তা)
_ADMIN_ACTIONS = {
    "approve": ({"pending", "rejected"}, auth.approve_user,
                "{name}-কে অনুমোদন দেওয়া হয়েছে। তার ড্যাশবোর্ড এখন খোলা।"),
    "reject": ({"pending"}, auth.reject_user,
               "{name}-এর আবেদন বাতিল করা হয়েছে।"),
    "hold": ({"approved"}, auth.suspend_user,
             "{name}-কে hold করা হয়েছে। তার লগইন ও দোকানের বট বন্ধ।"),
    "reactivate": ({"suspended"}, auth.approve_user,
                   "{name}-কে আবার চালু করা হয়েছে। লগইন ও বট ফিরেছে।"),
    "withdraw": ({"approved", "suspended"}, auth.withdraw_user,
                 "{name}-এর অনুমোদন তোলা হয়েছে। সে আবার অপেক্ষায় (pending)।"),
}


async def _admin_action(user_id: int, action: str, request: Request, db: Session):
    user, redirect = _admin_only(request, db)
    if redirect:
        return redirect
    data = await form_data(request)
    if not auth.csrf_ok(request, data.get("csrf", "")):
        return _redirect("/admin/users", err="আবার চেষ্টা করুন।")
    target = db.get(models.User, user_id)
    if not target:
        return _redirect("/admin/users", err="ব্যবহারকারী পাওয়া যায়নি।")
    if target.id == user.id or target.role == "admin":
        return _redirect("/admin/users", err="admin অ্যাকাউন্টে এই কাজ করা যাবে না।")
    allowed_from, func, message = _ADMIN_ACTIONS[action]
    if target.status not in allowed_from:
        return _redirect("/admin/users",
                         err=f"{target.name} এখন '{target.status}' অবস্থায় — এই কাজ এখন করা যাবে না।")
    func(db, target)
    return _redirect("/admin/users", msg=message.format(name=target.name))


@router.post("/admin/users/{user_id}/approve")
async def admin_approve(user_id: int, request: Request, db: Session = Depends(get_db)):
    return await _admin_action(user_id, "approve", request, db)


@router.post("/admin/users/{user_id}/reject")
async def admin_reject(user_id: int, request: Request, db: Session = Depends(get_db)):
    return await _admin_action(user_id, "reject", request, db)


@router.post("/admin/users/{user_id}/hold")
async def admin_hold(user_id: int, request: Request, db: Session = Depends(get_db)):
    return await _admin_action(user_id, "hold", request, db)


@router.post("/admin/users/{user_id}/reactivate")
async def admin_reactivate(user_id: int, request: Request, db: Session = Depends(get_db)):
    return await _admin_action(user_id, "reactivate", request, db)


@router.post("/admin/users/{user_id}/withdraw")
async def admin_withdraw(user_id: int, request: Request, db: Session = Depends(get_db)):
    return await _admin_action(user_id, "withdraw", request, db)


@router.post("/admin/users/{user_id}/whatsapp")
async def admin_whatsapp(user_id: int, request: Request,
                         db: Session = Depends(get_db)):
    """Admin গ্রাহকের হয়ে WhatsApp Phone ID/WABA/token বসাতে পারেন।"""
    user, redirect = _admin_only(request, db)
    if redirect:
        return redirect
    data = await form_data(request)
    if not auth.csrf_ok(request, data.get("csrf", "")):
        return _redirect("/admin/users", err="আবার চেষ্টা করুন।")
    target = db.get(models.User, user_id)
    shop = db.get(models.Shop, target.shop_id) if target and target.shop_id else None
    if not shop:
        return _redirect("/admin/users", err="দোকান পাওয়া যায়নি।")
    new_phone_id = data.get("whatsapp_phone_number_id", "").strip()
    if new_phone_id:
        clash = (db.query(models.Shop)
                 .filter(models.Shop.whatsapp_phone_number_id == new_phone_id,
                         models.Shop.id != shop.id).first())
        if clash:
            return _redirect("/admin/users",
                             err="এই Phone Number ID অন্য দোকানে বসানো আছে।")
    shop.whatsapp_phone_number_id = new_phone_id
    shop.whatsapp_waba_id = data.get("whatsapp_waba_id", "").strip()
    if data.get("whatsapp_access_token", "").strip():
        shop.whatsapp_access_token_enc = encrypt_secret(
            data["whatsapp_access_token"].strip())
    db.commit()
    return _redirect("/admin/users",
                     msg=f"{shop.name}-এর WhatsApp সংযোগ সেভ হয়েছে।")


@router.post("/admin/users/{user_id}/reset-link")
async def admin_reset_link(user_id: int, request: Request,
                           db: Session = Depends(get_db)):
    """গ্রাহকের জন্য রিসেট লিংক বানানো — লিংকটা এই পেজেই একবার দেখায়
    (URL-এ পাঠানো হয় না), admin নিজে WhatsApp/ইমেইলে পাঠাবেন।"""
    user, redirect = _admin_only(request, db)
    if redirect:
        return redirect
    data = await form_data(request)
    if not auth.csrf_ok(request, data.get("csrf", "")):
        return _redirect("/admin/users", err="আবার চেষ্টা করুন।")
    target = db.get(models.User, user_id)
    if not target:
        return _redirect("/admin/users", err="ব্যবহারকারী পাওয়া যায়নি।")
    token = auth.create_password_reset_token(db, target, created_by="admin")
    link = _reset_url(request, token)
    body = f"""<div class="card authbox">
    <h2>🔑 পাসওয়ার্ড রিসেট লিংক</h2>
    <p><b>{esc(target.name)}</b> ({esc(target.email)})-এর জন্য লিংক তৈরি।
    কপি করে তাকে পাঠিয়ে দিন।</p>
    <label>লিংক (১ ঘণ্টা চলবে, একবারই ব্যবহার হবে)</label>
    <input readonly value="{esc(link)}" onclick="this.select()">
    <p class="note">এই লিংক যার কাছে যাবে সে-ই পাসওয়ার্ড বদলাতে পারবে —
    শুধু আসল গ্রাহককেই পাঠান। নতুন লিংক বানালে আগেরটা বাতিল হয়ে যাবে।</p>
    <p class="note"><a href="/admin/users">← ব্যবহারকারী তালিকায় ফিরুন</a></p></div>"""
    return _page("রিসেট লিংক", body, user, request, shop=_shop_of(db, user))


@router.get("/admin/users/{user_id}/set-password")
def admin_set_password_page(user_id: int, request: Request,
                            db: Session = Depends(get_db)):
    user, redirect = _admin_only(request, db)
    if redirect:
        return redirect
    target = db.get(models.User, user_id)
    if not target:
        return _redirect("/admin/users", err="ব্যবহারকারী পাওয়া যায়নি।")
    csrf = auth.csrf_token(request)
    body = f"""{_flash(request)}<div class="card authbox">
    <h2>🔒 পাসওয়ার্ড বসান</h2>
    <p><b>{esc(target.name)}</b> ({esc(target.email)})-এর নতুন পাসওয়ার্ড বসান।
    বসালেই তার সব লগইন বাতিল হয়ে যাবে; নতুন পাসওয়ার্ডটা তাকে জানিয়ে দিন,
    লগইন করে সে নিজের মতো বদলে নিতে পারবে (রিসেট লিংক দিয়ে)।</p>
    <form method="post" action="/admin/users/{target.id}/set-password">
      <input type="hidden" name="csrf" value="{csrf}">
      <label>নতুন পাসওয়ার্ড (কমপক্ষে ৬ অক্ষর)</label>
      <input name="password" type="password" required autocomplete="new-password">
      <label>আবার লিখুন</label>
      <input name="password_confirm" type="password" required autocomplete="new-password">
      <button class="primary" type="submit">পাসওয়ার্ড বসান</button>
    </form>
    <p class="note"><a href="/admin/users">← ব্যবহারকারী তালিকায় ফিরুন</a></p></div>"""
    return _page("পাসওয়ার্ড বসান", body, user, request, shop=_shop_of(db, user))


@router.post("/admin/users/{user_id}/set-password")
async def admin_set_password_submit(user_id: int, request: Request,
                                    db: Session = Depends(get_db)):
    user, redirect = _admin_only(request, db)
    if redirect:
        return redirect
    data = await form_data(request)
    if not auth.csrf_ok(request, data.get("csrf", "")):
        return _redirect("/admin/users", err="আবার চেষ্টা করুন।")
    target = db.get(models.User, user_id)
    if not target:
        return _redirect("/admin/users", err="ব্যবহারকারী পাওয়া যায়নি।")
    if data.get("password", "") != data.get("password_confirm", ""):
        return _redirect(f"/admin/users/{user_id}/set-password",
                         err="দুইবার লেখা পাসওয়ার্ড মেলেনি।")
    error = auth.admin_set_password(db, target, data.get("password", ""))
    if error:
        return _redirect(f"/admin/users/{user_id}/set-password", err=error)
    return _redirect("/admin/users",
                     msg=f"{target.name}-এর পাসওয়ার্ড বসানো হয়েছে। "
                         "নতুন পাসওয়ার্ডটা তাকে জানিয়ে দিন।")


@router.get("/admin/users/{user_id}/delete")
def admin_delete_confirm(user_id: int, request: Request, db: Session = Depends(get_db)):
    user, redirect = _admin_only(request, db)
    if redirect:
        return redirect
    target = db.get(models.User, user_id)
    if not target:
        return _redirect("/admin/users", err="ব্যবহারকারী পাওয়া যায়নি।")
    if target.id == user.id or target.role == "admin":
        return _redirect("/admin/users", err="admin অ্যাকাউন্ট মোছা যাবে না।")
    shop = db.get(models.Shop, target.shop_id) if target.shop_id else None
    orders = conversations = 0
    if shop is not None and shop.owner_user_id == target.id:
        orders = (db.query(models.Order)
                  .filter(models.Order.shop_id == shop.id).count())
        conversations = (db.query(models.Conversation)
                         .filter(models.Conversation.shop_id == shop.id).count())
    csrf = auth.csrf_token(request)
    body = f"""{_flash(request)}<div class="card authbox">
    <h2>🗑️ সত্যিই মুছে ফেলবেন?</h2>
    <p><b>{esc(target.name)}</b> ({esc(target.email)}) আর তার দোকান
    <b>{esc(shop.name if shop else '—')}</b> স্থায়ীভাবে মুছে যাবে —
    অর্ডার {orders}টা, কথোপকথন {conversations}টাসহ সব ডেটা।
    এটা ফেরত আনা যাবে না।</p>
    <p class="note">শুধু সাময়িক বন্ধ করতে চাইলে মুছবেন না — Hold করুন,
    পরে আবার চালু করা যাবে।</p>
    <form method="post" action="/admin/users/{target.id}/delete">
      <input type="hidden" name="csrf" value="{csrf}">
      <label><input type="checkbox" name="confirm" value="yes" required
             style="width:auto"> হ্যাঁ, আমি নিশ্চিত — স্থায়ীভাবে মুছে ফেলুন</label>
      <button class="primary danger" type="submit">🗑️ স্থায়ীভাবে মুছে ফেলুন</button>
    </form>
    <p class="note"><a href="/admin/users">← না, ফিরে যাই</a></p></div>"""
    return _page("মুছে ফেলার নিশ্চয়তা", body, user, request, shop=_shop_of(db, user))


@router.post("/admin/users/{user_id}/delete")
async def admin_delete(user_id: int, request: Request, db: Session = Depends(get_db)):
    user, redirect = _admin_only(request, db)
    if redirect:
        return redirect
    data = await form_data(request)
    if not auth.csrf_ok(request, data.get("csrf", "")):
        return _redirect("/admin/users", err="আবার চেষ্টা করুন।")
    target = db.get(models.User, user_id)
    if not target:
        return _redirect("/admin/users", err="ব্যবহারকারী পাওয়া যায়নি।")
    if target.id == user.id or target.role == "admin":
        return _redirect("/admin/users", err="admin অ্যাকাউন্ট মোছা যাবে না।")
    if data.get("confirm") != "yes":
        return _redirect(f"/admin/users/{user_id}/delete",
                         err="মুছতে হলে নিশ্চয়তার ঘরে টিক দিতে হবে।")
    name, email = target.name, target.email
    auth.delete_user(db, target)
    return _redirect("/admin/users",
                     msg=f"{name} ({email}) আর তার দোকান স্থায়ীভাবে মুছে ফেলা হয়েছে।")
