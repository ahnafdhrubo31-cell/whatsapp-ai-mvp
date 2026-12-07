"""ড্যাশবোর্ড পেজ — সুন্দর বাংলা পেজ, /api/* থেকে ডেটা নিয়ে দেখায়।"""
from fastapi.responses import HTMLResponse

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ধ্রুব শপ — ড্যাশবোর্ড</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, "Noto Sans Bengali", sans-serif; background: #f2f5f3; color: #1a2b22; }
  header { background: #0b7a45; color: #fff; padding: 20px 24px; }
  header h1 { margin: 0; font-size: 26px; }
  header p { margin: 6px 0 0; opacity: .9; }
  .badge { display: inline-block; background: #ffc107; color: #4a3400; border-radius: 20px; padding: 3px 12px; font-size: 13px; font-weight: 700; margin-top: 10px; }
  main { max-width: 960px; margin: 0 auto; padding: 20px 16px 40px; }
  .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 14px; margin: 18px 0; }
  .card { background: #fff; border-radius: 14px; padding: 18px; box-shadow: 0 2px 8px rgba(0,0,0,.06); }
  .card .label { color: #6b7a70; font-size: 14px; }
  .card .num { font-size: 34px; font-weight: 800; margin-top: 4px; }
  .card.green .num { color: #0b7a45; }
  section { background: #fff; border-radius: 14px; padding: 18px; box-shadow: 0 2px 8px rgba(0,0,0,.06); margin-bottom: 16px; }
  section h2 { margin: 0 0 12px; font-size: 20px; }
  table { width: 100%; border-collapse: collapse; font-size: 15px; }
  th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid #e8ece9; }
  th { color: #6b7a70; font-size: 13px; }
  .empty { color: #6b7a70; padding: 12px 0; }
  .status { display: inline-block; padding: 2px 10px; border-radius: 20px; font-size: 13px; font-weight: 700; background: #e3f2e9; color: #0b7a45; }
  .status.SHIPPED { background: #e0ecff; color: #1d4ed8; }
  .status.CANCELLED { background: #fde8e8; color: #b91c1c; }
  button { background: #0b7a45; color: #fff; border: 0; border-radius: 10px; padding: 10px 18px; font-size: 15px; cursor: pointer; }
  .topbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
  .note { color: #6b7a70; font-size: 13px; line-height: 1.6; }
  a { color: #0b7a45; }
</style>
</head>
<body>
<header>
  <h1>🛍️ ধ্রুব শপ — ড্যাশবোর্ড</h1>
  <p>WhatsApp AI অটো-রিপ্লাই — অর্ডার, পণ্য আর ফলোআপ এক জায়গায়</p>
  <span class="badge">মক মোড — ট্রায়াল চলছে</span>
</header>
<main>
  <div class="topbar">
    <div class="note" id="updated">লোড হচ্ছে…</div>
    <button onclick="loadAll()">↻ আবার দেখো</button>
  </div>

  <div class="cards">
    <div class="card green"><div class="label">মোট অর্ডার</div><div class="num" id="total">–</div></div>
    <div class="card"><div class="label">কনফার্ম হয়েছে</div><div class="num" id="confirmed">–</div></div>
    <div class="card"><div class="label">শিপড হয়েছে</div><div class="num" id="shipped">–</div></div>
    <div class="card"><div class="label">ফলোআপ (সর্বোচ্চ)</div><div class="num" id="followups">–</div></div>
  </div>

  <section>
    <h2>📦 পণ্যের তালিকা</h2>
    <div id="products"><p class="empty">লোড হচ্ছে…</p></div>
  </section>

  <section>
    <h2>🧾 অর্ডারের তালিকা</h2>
    <div id="orders"><p class="empty">লোড হচ্ছে…</p></div>
  </section>

  <section>
    <h2>🔔 ফলোআপ</h2>
    <div id="followupList"><p class="empty">লোড হচ্ছে…</p></div>
  </section>

  <p class="note">
    মনে রাখবেন: Render ফ্রি প্ল্যানে ১৫ মিনিট কেউ না ঢুকলে সার্ভার ঘুমিয়ে যায়, আবার ঢুকলে জাগতে প্রায় ১ মিনিট লাগে।
    টেস্ট অর্ডার স্থায়ীভাবে থাকবে না। •
    <a href="/health">সার্ভার ঠিক আছে কিনা দেখো</a> •
    <a href="/api/products">পণ্যের ডেটা</a>
  </p>
</main>
<script>
async function get(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(url);
  return r.json();
}
function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }
async function loadAll() {
  try {
    const [stats, prod, orders, follows] = await Promise.all([
      get("/api/stats"), get("/api/products"), get("/api/orders"), get("/api/followups")
    ]);
    document.getElementById("total").textContent = stats.total_orders;
    document.getElementById("confirmed").textContent = stats.confirmed;
    document.getElementById("shipped").textContent = stats.shipped;
    document.getElementById("followups").textContent = stats.max_followups + " বার";
    document.getElementById("products").innerHTML =
      "<table><tr><th>পণ্য</th><th>দাম</th><th>স্টক</th><th>ভ্যারিয়েন্ট</th></tr>" +
      prod.products.map(p => "<tr><td>" + esc(p.name_bn) + "</td><td>৳" + p.price + "</td><td>" + p.stock + "</td><td>" + esc(p.variants) + "</td></tr>").join("") + "</table>";
    document.getElementById("orders").innerHTML = orders.length === 0
      ? "<p class='empty'>এখনো কোনো অর্ডার নেই। কাস্টমার অর্ডার করলে এখানে দেখাবে।</p>"
      : "<table><tr><th>অর্ডার নং</th><th>কাস্টমার</th><th>ফোন</th><th>পণ্য</th><th>পরিমাণ</th><th>মোট</th><th>স্ট্যাটাস</th></tr>" +
        orders.map(o => "<tr><td>" + esc(o.order_no) + "</td><td>" + esc(o.customer) + "</td><td>" + esc(o.phone) + "</td><td>" + esc(o.product) + "</td><td>" + o.qty + "</td><td>৳" + o.total + "</td><td><span class='status " + esc(o.status) + "'>" + esc(o.status) + "</span></td></tr>").join("") + "</table>";
    document.getElementById("followupList").innerHTML = follows.length === 0
      ? "<p class='empty'>এখনো কোনো ফলোআপ নেই। দাম জেনে অর্ডার না করলে এখানে ফলোআপ আসবে।</p>"
      : "<table><tr><th>কাস্টমার</th><th>পণ্য</th><th>চেষ্টা</th><th>পরের বার</th><th>স্ট্যাটাস</th></tr>" +
        follows.map(f => "<tr><td>" + esc(f.customer) + "</td><td>" + esc(f.product) + "</td><td>" + f.attempt + "</td><td>" + esc(f.next_at) + "</td><td>" + esc(f.status) + "</td></tr>").join("") + "</table>";
    document.getElementById("updated").textContent = "শেষ আপডেট: " + new Date().toLocaleString("bn-BD");
  } catch (e) {
    document.getElementById("updated").textContent = "ডেটা লোড হয়নি — পেজটা আবার রিলোড করুন।";
  }
}
loadAll();
setInterval(loadAll, 30000);
</script>
</body>
</html>
"""


def dashboard_response() -> HTMLResponse:
    return HTMLResponse(content=DASHBOARD_HTML)
