"""নমুনা ক্যাটালগ — বাংলাদেশি অনলাইন শপের ৫টি প্রোডাক্ট (ট্রায়ালের জন্য)।"""
import math
import re

from app.config import settings

SAMPLE_PRODUCTS = [
    {"sku": "PNJ-001", "name": "Cotton Panjabi - White", "name_bn": "সুতি পাঞ্জাবি - সাদা",
     "price": 1250, "stock": 24, "stock_known": True, "variants": "M,L,XL | সাদা,নীল"},
    {"sku": "SHR-002", "name": "Premium T-Shirt", "name_bn": "প্রিমিয়াম টি-শার্ট",
     "price": 650, "stock": 40, "stock_known": True, "variants": "M,L,XL | কালো,সাদা,লাল"},
    {"sku": "SHOE-003", "name": "Casual Sneakers", "name_bn": "ক্যাজুয়াল স্নিকার্স",
     "price": 1850, "stock": 12, "stock_known": True, "variants": "40,41,42,43 | সাদা,কালো"},
    {"sku": "BG-004", "name": "Leather Handbag", "name_bn": "লেদার হ্যান্ডব্যাগ",
     "price": 1450, "stock": 8, "stock_known": True, "variants": "বাদামি,কালো"},
    {"sku": "WCH-005", "name": "Analog Watch", "name_bn": "অ্যানালগ ঘড়ি",
     "price": 2200, "stock": 15, "stock_known": True, "variants": "সিলভার,গোল্ড"},
]

def delivery_charge(address: str) -> int:
    """ঢাকার ভেতরে ৬০, বাইরে ১২০ — ঠিকানায় 'ঢাকা' থাকলে ভেতরে ধরা হয়।"""
    addr = (address or "").lower()
    if "dhaka" in addr or "ঢাকা" in addr:
        return settings.DELIVERY_DHAKA
    return settings.DELIVERY_OUTSIDE_DHAKA

# দাম/স্টক/অর্ডারের প্রশ্নে প্রোডাক্টের নাম ছাড়া বাকি শব্দ —
# খোঁজার শব্দ বের করার সময় এগুলো বাদ যায় (website.py-ও এটাই ব্যবহার করে)
QUERY_STOP_WORDS = frozenset({
    "দাম", "কত", "price", "dam", "koto", "প্রাইস",
    "স্টক", "stock", "আছে", "ase", "available",
    "অর্ডার", "order", "করতে", "চাই", "কিনতে", "নিতে", "kinte", "chai",
    "কি", "কী", "আপনাদের", "কাছে", "তোমাদের", "আমাদের", "দেন", "দেখাও",
    "এর", "এটা", "ওটা", "কোন", "কোনো", "টা", "টি",
})

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_WORD_SPLIT = re.compile(r"[^\w\u0980-\u09FF]+")


# ওষুধের ধরন/একক — এগুলো মিললেই পণ্য ধরা যাবে না (maxpro চাইলে
# শুধু 20mg/tab মিলিয়ে Acifix আসত); শক্তির সংখ্যাটা আলাদা বোনাস পায়
FORM_WORDS = frozenset({
    "tab", "tablet", "cap", "capsule", "syp", "syrup", "susp", "suspension",
    "mg", "ml", "gm", "g", "mcg", "iu", "oint", "cream", "crm", "drops",
    "injection", "inj", "pcs", "pack",
})
_TOKEN_RE = re.compile(r"[a-z\u0980-\u09FF]+|\d+(?:\.\d+)?")


def _tokens(text: str) -> list:
    """শব্দ+সংখ্যা আলাদা টোকেন — '20mg' -> ['20','mg'], '১কেজি' -> ['1','কেজি']।"""
    return _TOKEN_RE.findall((text or "").translate(_BN_DIGITS).lower())


# ------------------------------------------------- বাংলা <-> ইংরেজি নাম মেলানো
# ক্রেতা বাংলায় (মোনাস) লিখলেও সাইটের ইংরেজি নাম (Monas) মিলবে, আবার
# সাইটে বাংলা নাম থাকলে ইংরেজি/Banglish খোঁজেও মিলবে — দুই দিকেই
# নামকে একই ল্যাটিন ধ্বনি-রূপে বদলে তুলনা করা হয়।
_BN_CONSONANTS = {
    "ক": "k", "খ": "kh", "গ": "g", "ঘ": "gh", "ঙ": "ng", "চ": "ch",
    "ছ": "chh", "জ": "j", "ঝ": "jh", "ঞ": "n", "ট": "t", "ঠ": "th",
    "ড": "d", "ঢ": "dh", "ণ": "n", "ত": "t", "থ": "th", "দ": "d",
    "ধ": "dh", "ন": "n", "প": "p", "ফ": "f", "ব": "b", "ভ": "bh",
    "ম": "m", "য": "j", "র": "r", "ল": "l", "শ": "sh", "ষ": "sh",
    "স": "s", "হ": "h", "ড়": "r", "ঢ়": "rh", "য়": "y", "ৎ": "t",
}
_BN_VOWELS = {"অ": "o", "আ": "a", "ই": "i", "ঈ": "i", "উ": "u",
              "ঊ": "u", "ঋ": "ri", "এ": "e", "ঐ": "oi", "ও": "o",
              "ঔ": "ou"}
_BN_MATRAS = {"া": "a", "ি": "i", "ী": "i", "ু": "u", "ূ": "u",
              "ৃ": "ri", "ে": "e", "ৈ": "oi", "ো": "o", "ৌ": "ou"}
# পরিচিত ওষুধ/শব্দ — নিয়মে না মিললে অভিধান
_TRANSLIT_DICT = {
    "মোনাস": "monas", "নাপা": "napa", "ম্যাক্সপ্রো": "maxpro",
    "ম্যাক্সপ্র": "maxpro", "প্যারাসিটামল": "paracetamol",
    "সেকলো": "seclo", "এসকিটালোপ্রাম": "escitalopram",
    "ওমিপ্রাজল": "omeprazole", "ইসোমিপ্রাজল": "esomeprazole",
    "অ্যান্টিবায়োটিক": "antibiotic", "ট্যাবলেট": "tablet",
    "ক্যাপসুল": "capsule", "সিরাপ": "syrup", "মধু": "honey",
    "হানি": "honey", "পিওর": "pure", "খাঁটি": "pure", "খাটি": "pure",
    # বহু-শব্দ পণ্যের অংশ — নিয়মে চপার->chopar হতো, chopper মিলত না
    "চপার": "chopper", "মিনি": "mini", "ওয়াশাকা": "washaka",
    "ওসাকা": "osaka", "ওশাকা": "osaka",
    "মাল্টিফাংশনাল": "multifunctional", "মাল্টিফাংশন": "multifunction",
    "কুকার": "cooker", "গ্রাইন্ডার": "grinder", "ব্লেন্ডার": "blender",
    "মিক্সার": "mixer", "ওভেন": "oven", "ফ্রিজ": "fridge",
    "স্লাইসার": "slicer", "কাটার": "cutter", "ইলেকট্রিক": "electric",
    # প্রেসার কুকার / রাইস কুকার — নিয়মে presar/rais হতো, সাইটের
    # pressure/rice-এর সঙ্গে মিলত না, লাইভ সার্চেও ওই শব্দ যেত
    "প্রেসার": "pressure", "প্রেশার": "pressure", "রাইস": "rice",
    # Banglish বানান — সাইটে খোঁজার সময় ইংরেজি রূপটা যাবে
    "kukar": "cooker", "presar": "pressure", "rais": "rice",
    "chopar": "chopper",
}


def bengali_to_latin(word: str) -> str:
    """বাংলা শব্দ -> ল্যাটিন ধ্বনি-রূপ (মোনাস->monas, ম্যাক্সপ্রো->myakspro)।"""
    word = (word or "").strip().lower()
    if word in _TRANSLIT_DICT:
        return _TRANSLIT_DICT[word]
    out, i, pending = [], 0, False  # pending = ব্যঞ্জনের অন্তর্নিহিত 'o' বাকি
    while i < len(word):
        ch = word[i]
        if ch in _BN_CONSONANTS:
            if pending:
                out.append("o")
            out.append(_BN_CONSONANTS[ch])
            pending = True
        elif ch in _BN_MATRAS:
            out.append(_BN_MATRAS[ch])
            pending = False
        elif ch in _BN_VOWELS:
            if pending:
                out.append("o")
            out.append(_BN_VOWELS[ch])
            pending = False
        elif ch == "্":  # হসন্ত — অন্তর্নিহিত স্বর নেই
            pending = False
        elif ch in "ংঃঁ":
            if pending:
                out.append("o")
            out.append("ng" if ch == "ং" else "")
            pending = False
        elif ch.isascii():
            if pending:
                out.append("o")
            out.append(ch)
            pending = False
        i += 1
    # শেষ ব্যঞ্জনের অন্তর্নিহিত স্বর সাধারণত উচ্চারিত হয় না (মোনাস=monas)
    return "".join(out)


def _phonetic_key(word: str) -> str:
    """দুই লিপির নাম একই ধ্বনি-চাবিতে — কুকার/cooker/kukar/coocker একই।

    নিয়ম: ph=f, ck=k, x=ks, v=b (ভ), z=j (জ), q=k, নরম c/g (ce, ci,
    ge, gi) = s/j, বাকি c=k (ch অটুট, sch=sk), oo=u (কুকারের উ),
    ee/ea=i, ou=u, ai=i (রাইস=rice), ay/ey=e, শেষের নীরব e বাদ,
    দ্বিত্ব অক্ষর সরল (pp, ss), শেষের -ar/-or/-ur = -er (কুকারের
    kukar আর cooker-এর kuker একই চাবি)। চাবি শুধু পুরো টোকেনের
    সঙ্গে মেলে, তাই napa দিয়ে anapril আসে না।
    """
    raw = (word or "").strip().lower()
    if re.search(r"[\u0980-\u09FF]", raw):
        w = bengali_to_latin(raw)
    else:
        w = _TRANSLIT_DICT.get(raw, raw)
    w = (w.replace("ph", "f").replace("sch", "sk").replace("ck", "k")
          .replace("x", "ks").replace("v", "b").replace("z", "j")
          .replace("q", "k"))
    w = re.sub(r"c(?=[eiy])", "s", w)   # rice/center/city — নরম c
    w = re.sub(r"g(?=[ei])", "j", w)    # digital/ginger — নরম g
    w = w.replace("ch", "\x01").replace("c", "k").replace("\x01", "ch")
    w = w.replace("bh", "b")            # ভ = bh = v = b
    w = (w.replace("oo", "u").replace("ee", "i").replace("ea", "i")
          .replace("ou", "u").replace("ai", "i")
          .replace("ay", "e").replace("ey", "e").replace("iu", "u"))
    w = w.replace("myaks", "maks").replace("ya", "a")
    if len(w) > 2 and w.endswith("y"):
        w = w[:-1] + "i"                # happy = হ্যাপি
    if len(w) > 3 and w.endswith("e") and w[-2] not in "aeiou":
        w = w[:-1]                      # rice/pressure — নীরব e
    w = re.sub(r"(.)\1+", r"\1", w)     # chopper/pressure — দ্বিত্ব সরল
    if len(w) > 3:
        w = re.sub(r"[aou]r$", "er", w)  # kukar/presur/sugar -> -er
    w = re.sub(r"[^a-z0-9]", "", w)
    return w


def transliterated_tokens(text: str) -> list:
    """টোকেন + তাদের ধ্বনি-রূপ — index ও query দুই দিকেই ব্যবহার হয়।"""
    out = []
    for tok in _tokens(text):
        out.append(tok)
        key = _phonetic_key(tok)
        if key and key != tok and key not in out:
            out.append(key)
    return out


def extract_query_words(text: str) -> list:
    """মেসেজ থেকে খোঁজার শব্দ — ছোট/অপ্রাসঙ্গিক/ধরনের শব্দ বাদ।"""
    out = []
    for w in _tokens(text):
        if w in QUERY_STOP_WORDS or w in FORM_WORDS or w in out:
            continue
        if len(w) < 3 and not w[0].isdigit():
            continue
        out.append(w)
        # অভিধানের ইংরেজি রূপ আগে (কুকার -> cooker) — সাইটে খোঁজার
        # শব্দ হিসেবে ধ্বনি-চাবি (kuker) চলবে না, আসল বানান লাগবে
        latin = bengali_to_latin(w)
        if latin and latin != w and latin not in out and len(latin) >= 3:
            out.append(latin)
        key = _phonetic_key(w)
        if key and key != w and key not in out and len(key) >= 3:
            out.append(key)
    return out


def _query_concepts(text: str) -> list:
    """খোঁজার প্রতিটা অর্থপূর্ণ শব্দ একটা ধারণা — তার সব রূপ একসঙ্গে।

    'মিনি' আর 'mini' আলাদা শব্দ নয়, একই ধারণার দুই রূপ; আলাদা গুনলে
    বাংলা নামের পণ্য (দুই রূপই মেলে) ইংরেজি নামের পণ্যের চেয়ে এগিয়ে
    যেত, আর শুধু 'মিনি' বললে বাকি মিনি পণ্য তালিকা থেকে বাদ পড়ত।
    ফেরত: [(রূপের সেট, সংখ্যা কিনা), ...]
    """
    concepts, seen = [], set()
    for w in _tokens(text):
        # "চপারটা" -> "চপার", "হানিটা" -> "হানি"
        if w.endswith(("টা", "টি")) and len(w) > 4:
            w = w[:-2]
        if w in QUERY_STOP_WORDS or w in FORM_WORDS:
            continue
        if len(w) < 3 and not w[0].isdigit():
            continue
        forms = {w}
        key = _phonetic_key(w)
        if key and len(key) >= 3:
            forms.add(key)
        if re.search(r"[\u0980-\u09FF]", w):
            latin = bengali_to_latin(w)
            if latin and len(latin) >= 3:
                forms.add(latin)
        marker = frozenset(forms)
        if marker in seen or any(forms & c[0] for c in concepts):
            continue
        seen.add(marker)
        concepts.append((forms, w[0].isdigit()))
    return concepts


def _product_text(product) -> str:
    parts = [product.get("sku") or "", product.get("name") or "",
             product.get("name_bn") or "", product.get("brand") or "",
             product.get("category") or ""]
    return " ".join(p for p in parts if p).lower()


def _product_tokens(product_text: str) -> list:
    return transliterated_tokens(product_text)


def _match_quality(query_word: str, product_tokens) -> float:
    """শব্দ-সীমানা মিলের মান — নামের ভেতরে লুকানো মিল (napa in anapril) 0।

    exact টোকেন 3, স্টেম/বহুবচন 2.5, টোকেনের শুরুতে মিল 2,
    খোঁজার শব্দের শুরুতে প্রোডাক্টের শব্দ (multinational/multi) 1।
    """
    if query_word in product_tokens:
        return 3.0
    if query_word[0].isdigit():
        return 0.0
    for tok in product_tokens:
        if tok[0].isdigit():
            continue
        # বাংলা স্টেম: মধুর -> মধু; ইংরেজি বহুবচন: cookers/cooker
        if len(query_word) >= 4 and query_word[:-1] == tok:
            return 2.5
        if len(tok) >= 4 and tok[:-1] == query_word:
            return 2.5
        if len(query_word) >= 4 and tok.startswith(query_word):
            return 2.0
    for tok in product_tokens:
        if len(tok) >= 4 and query_word.startswith(tok) and len(query_word) > len(tok):
            return 1.0
    return 0.0


def _ranked_with_scores(text: str, products):
    """মেলা প্রোডাক্ট স্কোরসহ — ব্র্যান্ড শব্দে শক্ত মিল ছাড়া কেউ আসবে না।

    নিয়ম: অক্ষরের (ব্র্যান্ড) শব্দ থাকলে অন্তত একটায় শব্দ-সীমানা মিল
    লাগবে; শুধু শক্তির সংখ্যা (20) বা ধরন (tab) মিললে হবে না।
    স্কোর: (ব্র্যান্ড মিলের সংখ্যা, মান+বিরলতা+শক্তি বোনাস)।
    """
    concepts = _query_concepts(text)
    if not concepts or not products:
        return []
    brand_concepts = [forms for forms, is_digit in concepts if not is_digit]
    strength_words = [next(iter(forms)) for forms, is_digit in concepts
                      if is_digit]
    prepared, seen_skus = [], set()
    for p in products:
        if p.get("sku") in seen_skus:
            continue
        seen_skus.add(p.get("sku"))
        prepared.append((p, _product_tokens(_product_text(p))))
    matched = []
    for p, toks in prepared:
        # ধারণা প্রতি সেরা রূপের মান — মিনি/mini একবারই গোনা হয়
        qualities = [max(_match_quality(f, toks) for f in forms)
                     for forms in brand_concepts]
        hits = [i for i, q in enumerate(qualities) if q > 0]
        if brand_concepts and not hits:
            continue
        if not brand_concepts and not any(w in toks for w in strength_words):
            continue
        strength_hits = sum(1 for w in strength_words if w in toks)
        matched.append((p, hits, qualities, strength_hits))
    if not matched:
        return []
    n = len(matched)
    idf = {}
    for i in range(len(brand_concepts)):
        df = sum(1 for _, hits, _, _ in matched if i in hits)
        idf[i] = math.log(n / df) if df else 0.0
    scored = []
    for p, hits, qualities, strength_hits in matched:
        quality = sum(qualities[i] + idf[i] for i in hits)
        # শক্তি মিললে বোনাস, না মিললে সামান্য কম — maxpro 20mg-তে 20-ই আগে
        strength_score = strength_hits * 1.5 if strength_words else 0
        score = (len(hits), round(quality + strength_score, 6))
        scored.append((score, p))
    scored.sort(key=lambda s: s[0], reverse=True)
    return scored


def rank_products_by_text(text: str, products):
    """নাম/SKU দিয়ে মেলা সব প্রোডাক্ট — সেরা মিল আগে।"""
    return [p for _, p in _ranked_with_scores(text, products)]


def top_products_by_text(text: str, products):
    """সেরা স্কোরের প্রোডাক্টগুলোই — একই স্কোরে সবাই, বাকিরা বাদ।

    যেমন 'Prestige multinational mini cooker'-তে শুধু কুকারগুলোই
    সেরা স্কোর পায় — 'Prestige' মিললেও স্লাইসার বাদ যায়।
    """
    ranked = _ranked_with_scores(text, products)
    if not ranked:
        return []
    best = ranked[0][0]
    return [p for s, p in ranked if s == best]


def partial_products_by_text(text: str, products):
    """আংশিক শব্দে খোঁজা — বহু-শব্দ নামের যেকোনো এক শব্দেই তালিকা।

    'Washaka Multifunctional Mini Chopper'-এর ক্ষেত্রে শুধু 'চপার',
    শুধু 'মিনি' বা 'মিনি চপার' বললেও ওই শব্দ থাকা সব পণ্য আসবে,
    বেশি শব্দ মেলা পণ্য আগে। তবে নির্দিষ্ট পুরো নাম (৩+ শব্দ, সবই
    মিলেছে যেমন 'prestige electric grinder') বললে শুধু পুরো মেলা
    পণ্যই আসবে — আংশিক মিলের ভিড়ে সঠিকটা হারাবে না। মাঝামাঝি
    ক্ষেত্রে সেরা মিলের অন্তত অর্ধেক শব্দ মিলতে হবে, যাতে
    'osaka multinational mini chopper'-এ শুধু 'mini' মেলা ওজন মাপার
    স্কেল তালিকায় না আসে। শব্দ-সীমানা নিয়ম আগের মতোই —
    'napa' দিয়ে 'anapril' আসবে না।
    """
    ranked = _ranked_with_scores(text, products)
    if not ranked:
        return []
    concepts = [c for c in _query_concepts(text) if not c[1]]
    best_hits = ranked[0][0][0]
    if len(concepts) >= 3 and best_hits >= len(concepts):
        threshold = best_hits
    elif len(concepts) <= 2:
        threshold = 1
    else:
        threshold = math.ceil(best_hits / 2)
    return [p for s, p in ranked if s[0] >= threshold]


def find_products_by_text(text: str, products):
    """নাম/SKU দিয়ে মেলা সব প্রোডাক্ট — সেরা মিল আগে।

    আগের নিয়মে যেকোনো একটা শব্দ মিললেই হতো আর ক্যাটালগের প্রথম
    মিলটাই আসত (তাই 'Prestige' মিলিয়ে স্লাইসার আসত কুকারের বদলে)।
    এখন র‍্যাংক অনুযায়ী সাজানো থাকে।
    """
    return rank_products_by_text(text, products)


def find_product_by_text(text: str, products):
    """নাম/SKU দিয়ে প্রোডাক্ট খোঁজা — বাংলা, ইংরেজি, বাংলিশ সবই চলে.

    সেরা মিলটাই ফেরত যায় (অর্ডার/একক উত্তরে সেটাই লাগে)।
    """
    ranked = rank_products_by_text(text, products)
    return ranked[0] if ranked else None
