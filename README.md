# WhatsApp AI Auto-Reply SaaS — MVP v0.1

ধ্রুবর জন্য WhatsApp-ভিত্তিক AI অটো-রিপ্লাই SaaS-এর প্রথম সংস্করণ।
প্ল্যান v2.0 অনুযায়ী: **WhatsApp only, ১ মাসের অভ্যন্তরীণ ট্রায়াল**।

WhatsApp-only AI auto-reply SaaS MVP for Dhruba, per plan v2.0.

## যা আছে / What's included

| ফিচার | অবস্থা |
|---|---|
| টেক্সট অটো-রিপ্লাই (দাম / স্টক / ডেলিভারি) | ✅ রুল ইঞ্জিন — দাম/মোট কখনো LLM বলে না, ক্যাটালগের দামই বলে |
| খোলা / অজানা প্রশ্নের উত্তর | ✅ আসল LLM (gpt-4o-mini) — কী থাকলে ক্যাটালগসহ উত্তর দেয়, ব্যর্থ হলে হ্যান্ডওভার |
| অর্ডার নেওয়া (নাম, ফোন, ঠিকানা, পরিমাণ, ভ্যারিয়েন্ট) | ✅ স্টেট মেশিন + কনফার্মের আগে যাচাই + মোট হিসাব + DB-তে সেভ |
| ছবি চেনা | ✅ কী থাকলে আসল Vision (gpt-4o), না থাকলে Mock — আত্মবিশ্বাস 0.7-এর কমে মানুষের কাছে |
| ভয়েস বোঝা | ✅ কী থাকলে আসল Whisper, না থাকলে Mock — শুনে **টেক্সটে** উত্তর; ভয়েস রিপ্লাই নয় |
| Steadfast অটো কুরিয়ার এন্ট্রি | 🟡 Mock API — আসল কী দিলে আসল কল; ব্যর্থ হলে ম্যানুয়াল ব্যাকআপ |
| ফলোআপ (অর্ডার না করা কাস্টমার) | ✅ ৪ ঘণ্টা পর ১ম, পরদিন ২য়, সর্বোচ্চ ২ বার; উত্তর/অর্ডার/অপ্ট-আউটে বন্ধ |
| ড্যাশবোর্ড API | ✅ অর্ডার তালিকা, স্ট্যাটাস, কুরিয়ার এন্ট্রি, ফলোআপ, পরিসংখ্যান |

## ফাইল কাঠামো / Structure

```
whatsapp-ai-mvp/
├── app/
│   ├── main.py               # FastAPI: /webhook/whatsapp (verify+receive), /health, /
│   ├── config.py             # .env সেটিং — কোডে কোনো আসল কী নেই
│   ├── database.py           # SQLite (MVP); DATABASE_URL বদলে Postgres
│   ├── models.py             # Shop, Product, Customer, Conversation, Message, Order, Shipment, FollowUp
│   ├── conversations.py      # মেসেজ রাউটিং: টেক্সট/ছবি/ভয়েস
│   ├── ai/
│   │   ├── llm_client.py   # আসল LLM ক্লায়েন্ট (OpenAI-compatible) + ক্যাটালগ কনটেক্সট
│   │   ├── reply_engine.py   # রুল ইঞ্জিন আগে, অজানা প্রশ্নে LLM, ব্যর্থ হলে হ্যান্ডওভার
│   │   ├── vision.py         # আসল Vision (কী থাকলে) / Mock (না থাকলে)
│   │   └── speech.py         # আসল Whisper (কী থাকলে) / Mock (না থাকলে)
│   ├── orders/service.py     # অর্ডার স্টেট মেশিন + হিসাব
│   ├── catalog/products.py   # ৫টি নমুনা প্রোডাক্ট + ডেলিভারি চার্জ (ঢাকা ৬০ / বাইরে ১২০)
│   ├── whatsapp/client.py    # Graph API ক্লায়েন্ট; MOCK_MODE-এ আসল কল নয়
│   ├── steadfast/client.py   # Steadfast create_order + ম্যানুয়াল ব্যাকআপ
│   ├── followup/scheduler.py # ফলোআপ নিয়ম: ৪ ঘণ্টা / পরদিন / সর্বোচ্চ ২ / ২৪ ঘণ্টা উইন্ডো
│   └── dashboard/router.py   # /api/orders, /api/orders/{no}/courier, /api/followups, /api/stats
├── tests/                    # pytest: অর্ডার ফ্লো, ফলোআপ স্টপ-নিয়ম, রিপ্লাই/ভিশন/ভয়েস, API
├── requirements.txt
├── .env.example
└── README.md
```

## চালানো / How to run

```bash
cd whatsapp-ai-mvp
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # কীগুলো খালি রাখলেই mock মোড চলবে
uvicorn app.main:app --reload --port 8000
```

খুলুন: http://127.0.0.1:8000/ — `{"mock_mode": true}` দেখাবে।
টেস্ট: `pytest -q` (venv-এর ভেতরে)

## Webhook পরীক্ষা (mock)

```bash
# যাচাই
curl "http://127.0.0.1:8000/webhook/whatsapp?hub.mode=subscribe&hub.challenge=abc123&hub.verify_token=dhruba-verify-123"
# মেসেজ পাঠানো (mock — আসল WhatsApp-এ যায় না)
curl -X POST http://127.0.0.1:8000/webhook/whatsapp -H 'Content-Type: application/json' \
  -d '{"entry":[{"changes":[{"value":{"messages":[{"from":"8801712345678","type":"text","text":{"body":"পাঞ্জাবির দাম কত?"}}]}}]}]}'
curl http://127.0.0.1:8000/debug/outbox   # কী উত্তর গেল তা দেখুন
```

## আসল AI চালু করা (পরে, চাবি পেলে)

কী ছাড়াই সব চলে — রুল ইঞ্জিন + Mock। আসল AI চালু করতে শুধু একটা কাজ:

1. `.env` ফাইল খুলে লিখুন: `OPENAI_API_KEY=আপনার-চাবি` (চাবি শুধু এখানেই — **কখনো চ্যাটে বা কোডে পাঠাবেন না**)
2. সার্ভার আবার চালু করুন — ব্যস, অজানা প্রশ্নে আসল LLM, ছবিতে আসল Vision, ভয়েসে আসল Whisper চলবে। কী মুছে ফেললে আবার Mock-এ ফিরে যাবে।

মডেল বদলাতে চাইলে `.env`-এ বসান: `LLM_MODEL=gpt-4o-mini` (টেক্সট, ডিফল্ট), `VISION_MODEL=gpt-4o` (ছবি), `STT_MODEL=whisper-1` (ভয়েস)।

**খরচের কথা:** প্রতিটা LLM উত্তরে অল্প টাকা খরচ হয় — তাই উত্তর ছোট রাখা হয়েছে (সাধারণত ৩-৪ লাইন), আর দাম/স্টক/ডেলিভারির উত্তর LLM-কে জিজ্ঞেস না করে রুল ইঞ্জিনই দেয়, যাতে অযথা খরচ না হয়। ভয়েস আর ছবির খরচ টেক্সটের চেয়ে বেশি। সঠিক দাম OpenAI-এর দামের পাতায় দেখে নিতে হবে — এখানে কোনো দাম ধরা হয়নি।

## Mock বনাম আসল / Mock vs real

| অংশ | Mock (কী না থাকলে) | আসল (কী থাকলে) |
|---|---|---|
| WhatsApp পাঠানো | ইন-মেমরি OUTBOX, আসল কল নয় | Meta Business অ্যাকাউন্ট, যাচাই করা ব্যবসা, ফোন নম্বর, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `VERIFY_TOKEN` |
| AI উত্তর | রুল ইঞ্জিন (দাম/স্টক/ডেলিভারি ঠিক) + অজানা প্রশ্নে হ্যান্ডওভার | `OPENAI_API_KEY` দিলে অজানা প্রশ্নে LLM (gpt-4o-mini) ক্যাটালগসহ উত্তর দেয়; ব্যর্থ হলে হ্যান্ডওভার |
| ছবি চেনা | ফাইলের নামে মেলায় | Vision LLM (gpt-4o) আসল ছবি চিনে মেলায়; আত্মবিশ্বাস কম হলে মানুষের কাছে |
| ভয়েস | preset টেক্সট / ব্যর্থতা জানায় | Whisper (whisper-1) আসল ভয়েস শুনে টেক্সটে বদলায় |
| Steadfast | `SF<নম্বর>` ট্র্যাকিং দেয় | প্রতিটা দোকানের নিজের `STEADFAST_API_KEY` + `STEADFAST_SECRET_KEY` |
| ফলোআপ (২৪ ঘণ্টার বাইরে) | টেমপ্লেট নাম প্লেসহোল্ডার | Meta-তে অনুমোদিত টেমপ্লেট (`followup_interested_bn`) |
| ডেটাবেস | SQLite `mvp.db` | Postgres URL + মাইগ্রেশন |

## লাইভে যাওয়ার আগে যা লাগবে (চেকলিস্ট)

1. Meta Business অ্যাকাউন্ট + WhatsApp Business Platform (Cloud API) অনুমোদন
2. LLM / Vision / Whisper-এর API key (কোনো কী চ্যাটে বা কোডে দেবেন না — শুধু `.env`-এ)
3. Steadfast মার্চেন্ট অ্যাকাউন্ট + API key/secret (প্রতিটা দোকানের নিজেরটা)
4. Meta-তে ফলোআপ টেমপ্লেট অনুমোদন
5. পেমেন্ট পদ্ধতি (COD / বিকাশ / নগদ), ডেলিভারি চার্জ ও ভ্যারিয়েন্ট চূড়ান্ত করা
6. Postgres + হোস্টিং (VPS/PaaS) — MVP-তে SQLite যথেষ্ট

**সতর্কতা:** ব্যক্তিগত WhatsApp নম্বরে আনঅফিসিয়াল বট চালাবেন না — নম্বর ব্যান হতে পারে।


## Gemini দিয়ে চালু করা (2026-12-20)

`GEMINI_API_KEY` থাকলে Gemini (`gemini-3.5-flash-lite`) প্রথম পছন্দ — খোলা প্রশ্নের উত্তর, ছবি চেনা আর ভয়েস শোনা, তিনটাই Gemini দিয়ে হয়। Gemini না থাকলে `OPENAI_API_KEY` থাকলে OpenAI, কোনোটাই না থাকলে রুল ইঞ্জিন/Mock চলবে। দাম/স্টক/মোটের হিসাব আগের মতোই রুল ইঞ্জিন দেয় — AI আন্দাজে দাম বলে না।

### Render-এ deploy (ধ্রুব নিজে করবেন)

1. GitHub repo-তে বদলানো ফাইলগুলো আপলোড করুন (`app/ai/gemini_client.py` নতুন ফাইলসহ)।
2. Render Dashboard → `whatsapp-ai-mvp` সার্ভিস → **Environment** → নতুন variable যোগ করুন: Key `GEMINI_API_KEY`, Value-তে POS-এ ব্যবহার করা একই Gemini key নিজে বসান (কী চ্যাটে বা কোডে পাঠাবেন না)।
3. **Manual Deploy → Deploy latest commit** চাপুন।
4. Deploy শেষ হলে `/health` খুলুন — `"ai_provider": "gemini"` দেখালে চালু হয়েছে।
5. WhatsApp-এ পরীক্ষা: খোলা প্রশ্ন (যেমন "দোকান কখন খোলে?"), একটা ভয়েস মেসেজ, একটা প্রোডাক্টের ছবি পাঠিয়ে দেখুন।

মনে রাখবেন: Gemini ফ্রি স্তরে দিনে সীমিত ব্যবহার (Flash-Lite-এ দিনে ৫০০ বার) — POS-এর ইনভয়েস স্ক্যানও একই key ব্যবহার করে, দুটো মিলে সীমা পার হলে AI উত্তর বন্ধ হয়ে রুল ইঞ্জিন/হ্যান্ডওভারে ফিরে যাবে, বট থামবে না।

## URL-only ক্যাটালগ সিঙ্ক (2026-12-20)

ক্লায়েন্টের ওয়েবসাইটে কোনো কোড বসাতে হয় না — শুধু URL দিলেই বট পণ্য পড়ে নেয়।
Render Environment-এ বসান: `CATALOGUE_URL=https://kopotakkhopharma.com`
(ঐচ্ছিক: `CATALOGUE_MAX_PAGES=30`, `CATALOGUE_CACHE_HOURS=6`)।
ক্রলার এই ক্রমে চেষ্টা করে: WooCommerce Store API → listing পেজ + pagination
(HTML কার্ড/JSON-LD) → sitemap-এর প্রোডাক্ট পেজ। ক্রলে পণ্য না পেলে
`CATALOGUE_API_URL` (/wa-products JSON) fallback চলে, তাও না পেলে নমুনা ক্যাটালগ।
লাইভ পরীক্ষা (৩ পেজ): kopotakkhopharma.com থেকে ১০৮ পণ্য (সব দামসহ),
kopotakkhomart.com থেকে ২৯ পণ্য (সব দামসহ)। ফার্মা সাইটে মোট ~৪২৪ listing
পেজ আছে — `CATALOGUE_MAX_PAGES` বাড়ালে বেশি পণ্য আসবে, ক্রল ধীর হবে।
