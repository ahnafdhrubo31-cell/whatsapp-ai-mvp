"""ড্যাশবোর্ড API — লগইন করা ব্যবহারকারীর নিজের দোকানের ডেটাই শুধু।

অর্ডারে কাস্টমারের ফোন/ঠিকানা থাকে, তাই /api/orders ইত্যাদি লগইন ছাড়া
খোলা রাখা হয় না। পণ্যের তালিকা (নমুনা ক্যাটালগ) সবার জন্য খোলা।
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app import auth, models
from app.catalog.products import SAMPLE_PRODUCTS
from app.config import settings
from app.database import get_db
from app.followup.scheduler import MAX_ATTEMPTS
from app.steadfast.client import SteadfastClient

router = APIRouter(prefix="/api", tags=["dashboard"])


def _require_shop(request: Request, db: Session) -> models.Shop:
    user = auth.current_user(request, db)
    if not user or user.status != "approved":
        raise HTTPException(401, "লগইন করুন")
    shop = db.get(models.Shop, user.shop_id) if user.shop_id else None
    if not shop:
        raise HTTPException(403, "দোকান পাওয়া যায়নি")
    return shop


def _own_order(db: Session, shop: models.Shop, order_no: str) -> models.Order:
    order = (db.query(models.Order)
             .filter(models.Order.order_no == order_no,
                     models.Order.shop_id == shop.id).first())
    if not order:
        raise HTTPException(404, "অর্ডার পাওয়া যায়নি")
    return order


@router.get("/products")
def list_products():
    return {"products": SAMPLE_PRODUCTS}


@router.get("/orders")
def list_orders(request: Request, status: str | None = None,
                db: Session = Depends(get_db)):
    shop = _require_shop(request, db)
    q = db.query(models.Order).filter(models.Order.shop_id == shop.id)
    if status:
        q = q.filter(models.Order.status == status.upper())
    return [{"order_no": o.order_no, "customer": o.customer_name, "phone": o.phone,
             "product": o.product_name, "qty": o.quantity, "total": o.total,
             "status": o.status, "created_at": str(o.created_at)}
            for o in q.order_by(models.Order.id.desc()).all()]


@router.get("/orders/{order_no}")
def get_order(order_no: str, request: Request, db: Session = Depends(get_db)):
    shop = _require_shop(request, db)
    o = _own_order(db, shop, order_no)
    ship = db.query(models.Shipment).filter(models.Shipment.order_id == o.id).first()
    return {"order_no": o.order_no, "customer": o.customer_name, "phone": o.phone,
            "address": o.address, "product": o.product_name, "variant": o.variant,
            "qty": o.quantity, "total": o.total, "status": o.status,
            "shipment": ({"courier": ship.courier, "tracking_id": ship.tracking_id,
                          "status": ship.status, "mode": ship.entry_mode} if ship else None)}


@router.post("/orders/{order_no}/status")
def set_order_status(order_no: str, payload: dict, request: Request,
                     db: Session = Depends(get_db)):
    shop = _require_shop(request, db)
    o = _own_order(db, shop, order_no)
    new = (payload.get("status") or "").upper()
    allowed = {"CONFIRMED", "SHIPPED", "DELIVERED", "CANCELLED"}
    if new not in allowed:
        raise HTTPException(400, f"স্ট্যাটাস হতে হবে: {sorted(allowed)}")
    o.status = new
    db.commit()
    return {"order_no": o.order_no, "status": o.status}


@router.post("/orders/{order_no}/courier")
def courier_entry(order_no: str, payload: dict, request: Request,
                  db: Session = Depends(get_db)):
    """অটো (Steadfast API) বা ম্যানুয়াল — mode: 'auto' (ডিফল্ট) / 'manual'.

    অটো মোডে দোকানের সেটিংসে বসানো Steadfast কী ব্যবহার হয়;
    payload-এ কী পাঠালে সেটাই প্রাধান্য পায় (পুরনো আচরণ)।
    """
    shop = _require_shop(request, db)
    o = _own_order(db, shop, order_no)
    if o.status not in ("CONFIRMED", "SHIPPED"):
        raise HTTPException(400, "কুরিয়ার এন্ট্রির আগে অর্ডার CONFIRMED হতে হবে")
    mode = payload.get("mode", "auto")
    if mode == "manual":
        result = SteadfastClient.manual_entry(payload.get("tracking_id", ""),
                                              payload.get("consignment_id", ""))
    else:
        api_key = payload.get("api_key", "") or (shop.steadfast_api_key or "")
        secret_key = payload.get("secret_key", "") or (shop.steadfast_secret_key or "")
        if not api_key or not secret_key:
            raise HTTPException(
                400, "Steadfast API key বসানো হয়নি — ড্যাশবোর্ডের সেটিংসে বসান, "
                     "অথবা ম্যানুয়াল এন্ট্রি ব্যবহার করুন")
        client = SteadfastClient(api_key=api_key, secret_key=secret_key,
                                 mock=settings.mock_mode)
        result = client.create_consignment({
            "order_no": o.order_no, "customer_name": o.customer_name,
            "phone": o.phone, "address": o.address, "total": o.total})
    if not result.ok:
        raise HTTPException(502, f"কুরিয়ার এন্ট্রি ব্যর্থ: {result.error or 'অজানা ত্রুটি'} — ম্যানুয়াল এন্ট্রি ব্যবহার করুন")
    ship = models.Shipment(order_id=o.id, courier="steadfast",
                           tracking_id=result.tracking_id,
                           consignment_id=result.consignment_id,
                           status="created", entry_mode=result.mode)
    db.add(ship)
    o.status = "SHIPPED"
    db.commit()
    return {"order_no": o.order_no, "tracking_id": result.tracking_id,
            "consignment_id": result.consignment_id, "mode": result.mode, "status": "SHIPPED"}


@router.get("/followups")
def list_followups(request: Request, db: Session = Depends(get_db)):
    shop = _require_shop(request, db)
    rows = (db.query(models.FollowUp)
            .filter(models.FollowUp.shop_id == shop.id)
            .order_by(models.FollowUp.id.desc()).limit(50).all())
    return [{"customer": f.customer_wa_id, "product": f.product_sku, "attempt": f.attempt,
             "next_at": str(f.next_at), "status": f.status, "stop_reason": f.stop_reason}
            for f in rows]


@router.get("/stats")
def stats(request: Request, db: Session = Depends(get_db)):
    shop = _require_shop(request, db)
    base = db.query(models.Order).filter(models.Order.shop_id == shop.id)
    return {"total_orders": base.count(),
            "confirmed": base.filter(models.Order.status == "CONFIRMED").count(),
            "shipped": base.filter(models.Order.status == "SHIPPED").count(),
            "max_followups": MAX_ATTEMPTS, "mock_mode": settings.mock_mode}
