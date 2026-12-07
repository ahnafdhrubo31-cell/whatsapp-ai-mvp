# Render ফ্রি-তে টেস্ট — সহজ গাইড (ধ্রুবর জন্য)

এই প্রজেক্ট এখন Render-এ চালানোর জন্য তৈরি।
`render.yaml`, `Procfile`, `runtime.txt` যোগ করা হয়েছে।

## মনে রাখার ৩টা কথা

1. **ফ্রি প্ল্যান ঘুমায়:** ১৫ মিনিট কেউ মেসেজ না পাঠালে সার্ভার ঘুমিয়ে যায়, আবার জাগতে প্রায় ১ মিনিট লাগে। শুধু টেস্টের জন্য ঠিক আছে, আসল কাস্টমারের জন্য নয়।
2. **অর্ডার মুছে যেতে পারে:** ফ্রি প্ল্যানে SQLite ফাইল (`mvp.db`) ঘুম থেকে জাগার পর মুছে যেতে পারে। তাই টেস্টের অর্ডারগুলো স্থায়ী মনে করবেন না।
3. **এখনো Mock Mode:** আসল WhatsApp / OpenAI / Steadfast কী ছাড়াই চলবে। দাম, ডেলিভারি চার্জ, অর্ডার ফ্লো — সব টেস্ট করা যাবে।

## ধাপ ১ — GitHub-এ কোড তোলা

Render GitHub থেকে কোড নেয়, তাই আগে কোড GitHub-এ তুলতে হয়।

1. github.com-এ গিয়ে ফ্রি অ্যাকাউন্ট খুলুন (ইমেইল + পাসওয়ার্ড)।
2. **New repository** → নাম দিন `whatsapp-ai-mvp` → **Public** → **Create repository**।
3. আপনার কম্পিউটারে এই ফোল্ডারের সব ফাইল আপলোড করুন।
   - সহজ উপায়: GitHub-এর ওই রিপোজিটরি পাতায় **uploading an existing file**-এ ক্লিক করে সব ফাইল টেনে দিন।
   - `.env` ফাইলটি আপলোড করবেন না — ওতে চাবি থাকে। `.gitignore` সেটা বাদ দেয়।
4. আপলোড শেষে **Commit changes** চাপুন।

## ধাপ ২ — Render-এ অ্যাকাউন্ট

1. render.com-এ গিয়ে **Get Started** → **GitHub দিয়ে সাইন আপ** করুন।
2. কার্ড লাগবে না ফ্রি প্ল্যানের জন্য।

## ধাপ ৩ — Web Service বানানো

1. Render ড্যাশবোর্ডে **New +** → **Web Service**।
2. **Build and deploy from a Git repository** → আপনার `whatsapp-ai-mvp` রিপোজিটরি বেছে **Connect** করুন।
3. এই সেটিংগুলো দেখে নিন (বেশিরভাগ `render.yaml` থেকে নিজে থেকেই বসে যাবে):
   - **Name:** whatsapp-ai-mvp
   - **Runtime:** Python
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Plan:** Free
4. **Environment Variables**-এ এগুলো থাকবে:
   - `MOCK_MODE=true`
   - `VERIFY_TOKEN=dhruba-verify-123`
   - `SHOP_NAME=ধ্রুব শপ`
   - `DELIVERY_DHAKA=60`
   - `DELIVERY_OUTSIDE_DHAKA=120`
5. **Create Web Service** চাপুন। ২-৫ মিনিট লাগবে। উপরে **Live** লেখা এলে তৈরি।

## ধাপ ৪ — লিংক টেস্ট করা

Render আপনাকে একটা লিংক দেবে, যেমন:
`https://whatsapp-ai-mvp-xxxx.onrender.com`

ব্রাউজারে গিয়ে দেখুন:
- `/` — `{"service": "whatsapp-ai-mvp", ...}` দেখাবে
- `/health` — `{"ok": true, "mock_mode": true}` দেখাবে
- `/api/products` — ৫টা নমুনা পণ্য দেখাবে

প্রথমবার খুলতে ১ মিনিট লাগতে পারে — সার্ভার ঘুম থেকে জাগছে।

## এরপর কী?

1. এই লিংকটা Meta WhatsApp webhook-এ বসাতে হবে — সেটা পরের ধাপ।
2. আসল কাস্টমার দিয়ে ট্রায়াল করতে চাইলে Render Starter ($7/মাস) নিতে হবে, নাহলে ঘুমের জন্য উত্তর দেরি হবে।
3. OpenAI কী লাগবে শুধু আসল AI চালু করতে — সেটা সার্ভার চালু হওয়ার পরে।

## সমস্যা হলে যা পাঠাবেন

- Render-এর **Logs** পাতার শেষ ২০ লাইনের ছবি
- আপনার Render লিংকটা
- কোন ধাপে আটকে গেছেন, সেটা
