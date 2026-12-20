"""ডেটা মডেল — workspace_id দিয়ে প্রতিটা দোকানের ডেটা আলাদা থাকে (SaaS-এর ভিত্তি)।"""
from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text

from app.database import Base

class Shop(Base):
    __tablename__ = "shops"
    id = Column(Integer, primary_key=True)
    name = Column(String(200), default="ধ্রুব শপ")
    whatsapp_phone_number_id = Column(String(100), default="")
    # Steadfast কী এখানে রাখা হয় না — .env / সিক্রেট স্টোরে থাকে (প্ল্যান §১৩)
    created_at = Column(DateTime, default=datetime.utcnow)

class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True)
    shop_id = Column(Integer, default=1)
    sku = Column(String(50), unique=True, nullable=False)
    name = Column(String(200), nullable=False)
    name_bn = Column(String(200), default="")
    price = Column(Float, nullable=False)  # টাকা
    stock = Column(Integer, default=0)
    variants = Column(String(500), default="")  # যেমন: "S,M,L | লাল,নীল"
    image_url = Column(String(500), default="")
    is_active = Column(Boolean, default=True)

class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True)
    shop_id = Column(Integer, default=1)
    wa_id = Column(String(50), unique=True, nullable=False)  # WhatsApp নম্বর
    name = Column(String(200), default="")
    phone = Column(String(20), default="")
    address = Column(Text, default="")
    opted_out_followup = Column(Boolean, default=False)
    last_message_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Conversation(Base):
    __tablename__ = "conversations"
    id = Column(Integer, primary_key=True)
    shop_id = Column(Integer, default=1)
    customer_wa_id = Column(String(50), nullable=False)
    # interested = দাম/প্রোডাক্ট জেনেছে কিন্তু অর্ডার করেনি (ফলোআপের টার্গেট)
    status = Column(String(30), default="open")  # open/interested/ordered/handed_over/closed
    interested_product_sku = Column(String(50), default="")
    last_product_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True)
    wa_message_id = Column(String(100), default="")
    direction = Column(String(10), default="in")  # in / out
    msg_type = Column(String(20), default="text")  # text/image/audio
    body = Column(Text, default="")
    media_id = Column(String(200), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True)
    order_no = Column(String(30), unique=True, nullable=False)  # যেমন DH-1001
    shop_id = Column(Integer, default=1)
    customer_wa_id = Column(String(50), nullable=False)
    customer_name = Column(String(200), default="")
    phone = Column(String(20), default="")
    address = Column(Text, default="")
    product_sku = Column(String(50), default="")
    product_name = Column(String(200), default="")
    variant = Column(String(100), default="")
    quantity = Column(Integer, default=1)
    unit_price = Column(Float, default=0)
    delivery_charge = Column(Float, default=0)
    total = Column(Float, default=0)
    # DRAFT -> COLLECTING -> CONFIRM_PENDING -> CONFIRMED -> SHIPPED -> DELIVERED / CANCELLED
    status = Column(String(20), default="DRAFT")
    payment_method = Column(String(20), default="COD")  # আপাতত শুধু COD
    created_at = Column(DateTime, default=datetime.utcnow)
    confirmed_at = Column(DateTime, nullable=True)

class Shipment(Base):
    __tablename__ = "shipments"
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    courier = Column(String(50), default="steadfast")
    tracking_id = Column(String(100), default="")
    consignment_id = Column(String(100), default="")
    status = Column(String(50), default="pending")  # pending/picked/in_transit/delivered/returned
    entry_mode = Column(String(20), default="api")  # api / manual (ব্যাকআপ)
    created_at = Column(DateTime, default=datetime.utcnow)

class FollowUp(Base):
    __tablename__ = "followups"
    id = Column(Integer, primary_key=True)
    shop_id = Column(Integer, default=1)
    customer_wa_id = Column(String(50), nullable=False)
    conversation_id = Column(Integer, nullable=True)
    product_sku = Column(String(50), default="")
    attempt = Column(Integer, default=0)  # 0=নির্ধারিত, 1=প্রথম পাঠানো, 2=দ্বিতীয়
    next_at = Column(DateTime, nullable=False)
    status = Column(String(20), default="scheduled")  # scheduled/sent/stopped/done
    stop_reason = Column(String(50), default="")  # replied/ordered/opted_out/max_reached
    created_at = Column(DateTime, default=datetime.utcnow)


class ProcessedMessage(Base):
    """Webhook dedupe — Meta retry-তে একই মেসেজে দুবার উত্তর যাবে না।"""
    __tablename__ = "processed_messages"
    wa_message_id = Column(String(100), primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow)
