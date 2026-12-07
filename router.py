"""ড্যাশবোর্ড API — অর্ডার দেখা, স্ট্যাটাস বদল, কুরিয়ার এন্ট্রি।"""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models
from app.catalog.products import SAMPLE_PRODUCTS
from app.database import get_db
from app.followup.scheduler import MAX_ATTEMPTS
from app.steadfast.client import SteadfastClient

router = APIRouter(prefix="/api", tags=["dashboard"])

@router.get("/products")
def list_products():
    return {"products": SAMPLE_PRODUCTS}

@router.get("/orders")
def list_orders(status: str | None = None, db: Session = Depends(get_db)):
    q = db.query(models.Order)
    if status:
        q = q.filter(models.Order.status == status.upper())
    return [{"order_no": o.order_no, "customer": o.customer_name, "phone": o.phone,
             "product": o.product_name, "qty": o.quantity, "total": o.total,
             "status": o.status, "created_at": str(o.created_at)}
            for o in q.order_by(models.Order.id.desc()).all()]

@router.get("/orders/{order_no}")
def get_order(order_no: str, db: Session = Depends(get_db)):
    o = db.query(models.Order).filter(models.Order.order_no == order_no).first()
    if not o:
        raise HTTPException(404, "অর্ডার পাওয়া যায়নি")
    ship = db.query(models.Shipment).filter(models.Shipment.order_id == o.id).first()
    return {"order_no": o.order_no, "customer": o.customer_name, "phone": o.phone,
            "address": o.address, "product": o.product_name, "variant": o.variant,
            "qty": o.quantity, "total": o.total, "status": o.status,
            "shipment": ({"courier": ship.courier, "tracking_id": ship.tracking_id,
                          "status": ship.status, "mode": ship.entry_mode} if ship else None)}

@router.post("/orders/{order_no}/status")
def set_order_status(order_no: str, payload: dict, db: Session = Depends(get_db)):
    o = db.query(models.Order).filter(models.Order.order_no == order_no).first()
    if not o:
        raise HTTPException(404, "অর্ডার পাওয়া যায়নি")
    new = (payload.get("status") or "").upper()
    allowed = {"CONFIRMED", "SHIPPED", "DELIVERED", "CANCELLED"}
    if new not in allowed:
        raise HTTPException(400, f"স্ট্যাটাস হতে হবে: {sorted(allowed)}")
    o.status = new
    db.commit()
    return {"order_no": o.order_no, "status": o.status}

@router.post("/orders/{order_no}/courier")
def courier_entry(order_no: str, payload: dict, db: Session = Depends(get_db)):
    """অটো (Steadfast API) বা ম্যানুয়াল — mode: 'auto' (ডিফল্ট) / 'manual'."""
    o = db.query(models.Order).filter(models.Order.order_no == order_no).first()
    if not o:
        raise HTTPException(404, "অর্ডার পাওয়া যায়নি")
    if o.status not in ("CONFIRMED", "SHIPPED"):
        raise HTTPException(400, "কুরিয়ার এন্ট্রির আগে অর্ডার CONFIRMED হতে হবে")
    mode = payload.get("mode", "auto")
    if mode == "manual":
        result = SteadfastClient.manual_entry(payload.get("tracking_id", ""),
                                              payload.get("consignment_id", ""))
    else:
        client = SteadfastClient(api_key=payload.get("api_key", ""),
                                 secret_key=payload.get("secret_key", ""))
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
def list_followups(db: Session = Depends(get_db)):
    rows = db.query(models.FollowUp).order_by(models.FollowUp.id.desc()).limit(50).all()
    return [{"customer": f.customer_wa_id, "product": f.product_sku, "attempt": f.attempt,
             "next_at": str(f.next_at), "status": f.status, "stop_reason": f.stop_reason}
            for f in rows]

@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    total_orders = db.query(models.Order).count()
    confirmed = db.query(models.Order).filter(models.Order.status == "CONFIRMED").count()
    shipped = db.query(models.Order).filter(models.Order.status == "SHIPPED").count()
    return {"total_orders": total_orders, "confirmed": confirmed, "shipped": shipped,
            "max_followups": MAX_ATTEMPTS, "mock_mode": True}
