"""ডেটা মডেল — workspace_id দিয়ে প্রতিটা দোকানের ডেটা আলাদা থাকে (SaaS-এর ভিত্তি)।

Postgres VARCHAR-এর দৈর্ঘ্য কড়াভাবে মানে (SQLite মানে না), তাই
নাম/URL/ছবির লিংকের কলামগুলো যথেষ্ট চওড়া রাখা হয়েছে।"""
from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text

from app.database import Base

class Shop(Base):
    """প্রতিটা গ্রাহক-দোকান (tenant)। ড্যাশবোর্ডের সেটিংস এখানেই থাকে।"""
    __tablename__ = "shops"
    id = Column(Integer, primary_key=True)
    name = Column(String(200), default="ধ্রুব শপ")
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    website_url = Column(String(1000), default="")  # URL-only ক্যাটালগ সিঙ্ক
    whatsapp_number = Column(String(30), default="")  # দোকানের WhatsApp নম্বর
    whatsapp_phone_number_id = Column(String(100), default="")  # Meta Phone ID
    whatsapp_waba_id = Column(String(100), default="")  # WhatsApp Business Account ID
    # দোকানের নিজের Meta access token — secrets_box দিয়ে এনক্রিপ্ট করা থাকে,
    # পেজে কখনো দেখানো হয় না (শুধু "বসানো আছে" অবস্থা)
    whatsapp_access_token_enc = Column(Text, default="")
    delivery_inside_dhaka = Column(Float, default=60)
    delivery_outside_dhaka = Column(Float, default=120)
    # দোকানের নিজের Steadfast কী — ড্যাশবোর্ডে বসায়, পেজে কখনো পুরোটা দেখানো হয় না
    steadfast_api_key = Column(Text, default="")
    steadfast_secret_key = Column(Text, default="")
    knowledge_text = Column(Text, default="")  # FAQ / দোকানের তথ্য (নলেজ বেস)
    is_active = Column(Boolean, default=True)  # admin approve না করলে False
    # ---- QB AI কন্ট্রোল (ড্যাশবোর্ডের সুইচ) ----
    # চ্যানেল সুইচ: WhatsApp বন্ধ থাকলে বট ওই চ্যানেলে চুপ থাকবে।
    # Messenger/Instagram এখনো যুক্ত হয়নি — সুইচটা পছন্দ হিসেবে সেভ থাকে।
    channel_whatsapp_enabled = Column(Boolean, default=True)
    channel_messenger_enabled = Column(Boolean, default=False)
    channel_instagram_enabled = Column(Boolean, default=False)
    bot_paused = Column(Boolean, default=False)  # Pause Bot — সব উত্তর বন্ধ
    # ব্যবসার সময় (Asia/Dhaka): চালু থাকলে সময়ের বাইরে শুধু
    # outside_hours_message যাবে, AI উত্তর নয়
    business_hours_enabled = Column(Boolean, default=False)
    business_hours_start = Column(String(5), default="09:00")  # HH:MM
    business_hours_end = Column(String(5), default="22:00")  # HH:MM
    outside_hours_message = Column(
        Text,
        default="ধন্যবাদ মেসেজ করার জন্য। এখন আমাদের ব্যবসার সময়ের বাইরে, "
                "সময় হলে আমরা উত্তর দেব।")
    reply_delay_seconds = Column(Integer, default=0)  # 0–20, typing দেখিয়ে অপেক্ষা
    created_at = Column(DateTime, default=datetime.utcnow)


class User(Base):
    """ড্যাশবোর্ড ব্যবহারকারী — রেজিস্ট্রেশন -> admin approve -> ড্যাশবোর্ড।"""
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(200), default="")
    email = Column(String(320), unique=True, nullable=False)
    password_hash = Column(String(300), nullable=False)  # pbkdf2, আসল পাসওয়ার্ড নয়
    role = Column(String(20), default="owner")  # admin / owner
    # pending / approved / rejected / suspended (hold)
    status = Column(String(20), default="pending")
    shop_id = Column(Integer, ForeignKey("shops.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    approved_at = Column(DateTime, nullable=True)


class AuthSession(Base):
    """লগইন সেশন — কুকিতে আসল টোকেন, DB-তে শুধু তার hash।"""
    __tablename__ = "auth_sessions"
    token_hash = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)

class PasswordResetToken(Base):
    """পাসওয়ার্ড রিসেট লিংক — DB-তে শুধু token-এর hash, মেয়াদ ১ ঘণ্টা,
    একবার ব্যবহার হলেই used_at বসে (আবার চলবে না)।"""
    __tablename__ = "password_reset_tokens"
    token_hash = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_by = Column(String(20), default="self")  # self / admin
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)


class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True)
    shop_id = Column(Integer, default=1)
    sku = Column(String(50), unique=True, nullable=False)
    name = Column(String(500), nullable=False)
    name_bn = Column(String(500), default="")
    price = Column(Float, nullable=False)  # টাকা
    stock = Column(Integer, default=0)
    variants = Column(String(1000), default="")  # যেমন: "S,M,L | লাল,নীল"
    image_url = Column(String(1000), default="")
    is_active = Column(Boolean, default=True)

class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True)
    shop_id = Column(Integer, default=1)
    wa_id = Column(String(50), unique=True, nullable=False)  # WhatsApp নম্বর
    name = Column(String(200), default="")
    phone = Column(String(30), default="")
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
    media_id = Column(String(300), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True)
    order_no = Column(String(30), unique=True, nullable=False)  # যেমন DH-1001
    shop_id = Column(Integer, default=1)
    customer_wa_id = Column(String(50), nullable=False)
    customer_name = Column(String(200), default="")
    phone = Column(String(30), default="")
    address = Column(Text, default="")
    product_sku = Column(String(50), default="")
    product_name = Column(String(500), default="")
    variant = Column(String(200), default="")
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
