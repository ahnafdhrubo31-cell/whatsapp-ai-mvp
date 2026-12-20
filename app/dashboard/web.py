"""SaaS ড্যাশবোর্ড পেজ — রেজিস্ট্রেশন, লগইন, admin approve, দোকানের সেটিংস।

Agentrix-ধাঁচের ফ্লো: রেজিস্ট্রেশন -> admin approve -> auto ড্যাশবোর্ড।
পেজগুলো server-rendered বাংলা HTML; ফর্ম urlencoded (নতুন dependency নয়)।
"""
import html
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import auth, models
from app.config import settings
from app.database import get_db
from app.steadfast.client import SteadfastClient

router = APIRouter(tags=["saas-dashboard"])

_CSS = """
* { box-sizing: border-box; }
body { margin:0; font-family: system-ui, -apple-system, "Noto Sans Bengali", sans-serif;
       background:#f2f5f3; color:#1a2b22; }
header { background:#0b7a45; color:#fff; padding:16px 24px;
         display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; }
header h1 { margin:0; font-size:22px; }
header nav a { color:#fff; margin-left:16px; text-decoration:none; font-weight:600; }
header nav form { display:inline; margin-left:16px; }
header nav button { background:none; border:0; color:#fff; font-weight:600; cursor:pointer; font-size:15px; padding:0; }
main { max-width:960px; margin:0 auto; padding:20px 16px 40px; }
.card { background:#fff; border-radius:14px; padding:20px; box-shadow:0 2px 8px rgba(0,0,0,.06); margin-bottom:16px; }
.cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; margin-bottom:16px; }
.stat .label { color:#6b7a70; font-size:14px; }
.stat .num { font-size:32px; font-weight:800; color:#0b7a45; margin-top:4px; }
label { display:block; font-weight:600; margin:14px 0 6px; }
input, textarea { width:100%; padding:11px 12px; border:1px solid #cbd5cf; border-radius:10px; font-size:15px; }
textarea { min-height:180px; }
button.primary { background:#0b7a45; color:#fff; border:0; border-radius:10px;
                 padding:12px 22px; font-size:16px; font-weight:700; cursor:pointer; margin-top:18px; }
button.small { padding:7px 14px; font-size:14px; margin-top:0; }
button.danger { background:#b91c1c; }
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
"""


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


async def form_data(request: Request) -> dict:
    body = (await request.body()).decode("utf-8", "replace")
    return {k: v[0] for k, v in parse_qs(body).items()}


def _page(title: str, body: str, user: models.User | None = None,
          request: Request | None = None) -> HTMLResponse:
    nav = ""
    if user:
        admin_link = '<a href="/admin/users">ব্যবহারকারী অনুমোদন</a>' if user.role == "admin" else ""
        csrf = auth.csrf_token(request) if request else ""
        nav = f"""<nav>
          <a href="/dashboard">ড্যাশবোর্ড</a>
          <a href="/dashboard/conversations">কথোপকথন</a>
          <a href="/dashboard/orders">অর্ডার</a>
          <a href="/dashboard/knowledge">নলেজ বেস</a>
          <a href="/dashboard/settings">সেটিংস</a>
          {admin_link}
          <form method="post" action="/logout">
            <input type="hidden" name="csrf" value="{csrf}">
            <button type="submit">লগআউট ({esc(user.name)})</button>
          </form>
        </nav>"""
    return HTMLResponse(f"""<!DOCTYPE html>
<html lang="bn"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title><style>{_CSS}</style></head>
<body><header><h1>🛍️ AI সেলস এজেন্ট</h1>{nav}</header>
<main>{body}</main></body></html>""")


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
    <p class="note">অ্যাকাউন্ট নেই? <a href="/register">রেজিস্ট্রেশন করুন</a></p></div>"""
    return _page("লগইন", body)


@router.post("/login")
async def login_submit(request: Request, db: Session = Depends(get_db)):
    data = await form_data(request)
    email = data.get("email", "").strip().lower()
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user or not auth.verify_password(data.get("password", ""), user.password_hash):
        return _redirect("/login", err="ইমেইল বা পাসওয়ার্ড মেলেনি।")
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
    body = f"""{_flash(request)}<div class="card authbox">
    <h2>⏳ অনুমোদনের অপেক্ষায়</h2>
    <p>ধন্যবাদ {esc(user.name)}! আপনার রেজিস্ট্রেশন পৌঁছেছে।
    আমরা যাচাই করে অনুমোদন দিলেই আপনার ড্যাশবোর্ড খুলে যাবে।</p>
    <p class="note">কিছুক্ষণ পর আবার লগইন করে দেখুন।</p></div>"""
    return _page("অনুমোদনের অপেক্ষায়", body, user, request)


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
    body = f"""{_flash(request)}
    <h2>{esc(shop.name if shop else 'আমার দোকান')} — ড্যাশবোর্ড</h2>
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
      <p class="note"><a href="/dashboard/orders">সব অর্ডার দেখুন →</a></p></div>"""
    return _page("ড্যাশবোর্ড", body, user, request)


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
    return _page("কথোপকথন", body, user, request)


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
    return _page("কথোপকথন", body, user, request)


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
    return _page("অর্ডার", body, user, request)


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


@router.get("/dashboard/settings")
def settings_page(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    shop = _shop_of(db, user)
    csrf = auth.csrf_token(request)
    api_state = "✅ বসানো আছে (বদলাতে চাইলে নতুনটা লিখুন)" if shop and shop.steadfast_api_key else "বসানো হয়নি"
    secret_state = "✅ বসানো আছে (বদলাতে চাইলে নতুনটা লিখুন)" if shop and shop.steadfast_secret_key else "বসানো হয়নি"
    body = f"""{_flash(request)}<div class="card"><h2>⚙️ দোকানের সেটিংস</h2>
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
      <label>Steadfast API Key — {api_state}</label>
      <input name="steadfast_api_key" type="password" autocomplete="off" placeholder="খালি রাখলে আগেরটাই থাকবে">
      <label>Steadfast Secret Key — {secret_state}</label>
      <input name="steadfast_secret_key" type="password" autocomplete="off" placeholder="খালি রাখলে আগেরটাই থাকবে">
      <button class="primary" type="submit">সেভ করুন</button>
    </form>
    <p class="note">API key কখনো এই পেজে দেখানো হয় না।</p></div>"""
    return _page("সেটিংস", body, user, request)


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
    db.commit()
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
    return _page("নলেজ বেস", body, user, request)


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

@router.get("/admin/users")
def admin_users_page(request: Request, db: Session = Depends(get_db)):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    if user.role != "admin":
        return _redirect("/dashboard", err="এই পেজ শুধু admin-এর জন্য।")
    csrf = auth.csrf_token(request)
    users = db.query(models.User).order_by(models.User.id.desc()).all()
    status_bn = {"pending": "⏳ অপেক্ষায়", "approved": "✅ অনুমোদিত", "rejected": "❌ বাতিল"}
    trs = ""
    for u in users:
        shop = db.get(models.Shop, u.shop_id) if u.shop_id else None
        actions = ""
        if u.status == "pending":
            actions = f"""
            <form method="post" action="/admin/users/{u.id}/approve" style="display:inline">
              <input type="hidden" name="csrf" value="{csrf}">
              <button class="primary small" type="submit">✅ অনুমোদন</button></form>
            <form method="post" action="/admin/users/{u.id}/reject" style="display:inline">
              <input type="hidden" name="csrf" value="{csrf}">
              <button class="primary small danger" type="submit">❌ বাতিল</button></form>"""
        elif u.status == "rejected":
            actions = f"""
            <form method="post" action="/admin/users/{u.id}/approve" style="display:inline">
              <input type="hidden" name="csrf" value="{csrf}">
              <button class="primary small" type="submit">✅ অনুমোদন</button></form>"""
        trs += (f"<tr><td>{esc(u.name)}<br><span class='note'>{esc(u.email)}</span></td>"
                f"<td>{esc(shop.name if shop else '—')}<br>"
                f"<span class='note'>{esc(shop.website_url if shop else '')} "
                f"{esc(shop.whatsapp_number if shop else '')}</span></td>"
                f"<td>{esc(u.role)}</td>"
                f"<td>{status_bn.get(u.status, esc(u.status))}</td>"
                f"<td>{actions}</td></tr>")
    body = f"""{_flash(request)}<div class="card"><h2>👥 ব্যবহারকারী অনুমোদন</h2>
    <table><tr><th>নাম / ইমেইল</th><th>দোকান</th><th>ভূমিকা</th><th>অবস্থা</th><th>কাজ</th></tr>
    {trs}</table></div>"""
    return _page("ব্যবহারকারী অনুমোদন", body, user, request)


@router.post("/admin/users/{user_id}/approve")
async def admin_approve(user_id: int, request: Request, db: Session = Depends(get_db)):
    return await _admin_decide(user_id, request, db, approve=True)


@router.post("/admin/users/{user_id}/reject")
async def admin_reject(user_id: int, request: Request, db: Session = Depends(get_db)):
    return await _admin_decide(user_id, request, db, approve=False)


async def _admin_decide(user_id: int, request: Request, db: Session, approve: bool):
    user, redirect = _guard(request, db)
    if redirect:
        return redirect
    if user.role != "admin":
        return _redirect("/dashboard", err="এই কাজ শুধু admin-এর জন্য।")
    data = await form_data(request)
    if not auth.csrf_ok(request, data.get("csrf", "")):
        return _redirect("/admin/users", err="আবার চেষ্টা করুন।")
    target = db.get(models.User, user_id)
    if not target:
        return _redirect("/admin/users", err="ব্যবহারকারী পাওয়া যায়নি।")
    if target.id == user.id:
        return _redirect("/admin/users", err="নিজের অ্যাকাউন্টে এই কাজ করা যাবে না।")
    if approve:
        auth.approve_user(db, target)
        return _redirect("/admin/users", msg=f"{target.name}-কে অনুমোদন দেওয়া হয়েছে। তার ড্যাশবোর্ড এখন খোলা।")
    auth.reject_user(db, target)
    return _redirect("/admin/users", msg=f"{target.name}-এর আবেদন বাতিল করা হয়েছে।")
