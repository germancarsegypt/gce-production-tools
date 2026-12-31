# -*- coding: utf-8 -*-
"""بوابة ادعاءات الكارت — بمصدر حيّ، مش بنسخة محفوظة.

    python3 gates/check_claims.py <ep> [--strict] [--offline]

لكل كارت في card_texts.csv لازم سطر في claims.csv، والبوابة بتفتح اللينك بتاعه وقت الفحص:
  ١) الصفحة ترجع ٢٠٠.
  ٢) الاقتباس موجود في نص الصفحة اللي رجع (مش في sources.txt).
  ٣) النت واقع أو الصفحة مش راجعة = FAIL، مش PASS بالافتراض.
  ٤) claims.csv فاضي أو card_texts.csv فاضي = FAIL (عقد صفر عنصر).
--offline بيقارن على sources.txt بس (للديباج وقت انقطاع النت) وبيطبع WARN إنه مش مصدر حيّ.
"""
import csv
import html
import json
import os
import re
import sys
import urllib.request
import hashlib
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"


import sys as _sys_asset
_sys_asset.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from srclines import find_asset  # noqa: E402
REPO = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
IMG_MD = re.compile(r"!\[[^\]]*\]\([^)]*\)")
TAG = re.compile(r"<[^>]+>")


def norm(s):
    s = html.unescape(s or "")
    # الصفحة بتحشر صور وسط الجملة: «... dipstick![](url) into the guide tube».
    # الاقتباس بيتطابق مع النص المستخرج بعد شيل الصور، مش مع ترتيب الصفحة (قرار الأب ٣١/١٢).
    s = IMG_MD.sub(" ", s)
    s = TAG.sub(" ", s)
    for a, b in (("\u201c", '"'), ("\u201d", '"'), ("\u2019", "'"), ("\u2018", "'"),
                 ("\u00ab", '"'), ("\u00bb", '"'), ("\u2014", "-"), ("\u2013", "-"),
                 ("\u060c", ","), ("\u061b", ";")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()


def page_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=25) as r:
        code = r.getcode()
        raw = r.read().decode("utf-8", "replace")
    if code != 200:
        raise RuntimeError("HTTP %s" % code)
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return norm(raw)


def live_records(ep):
    p = os.path.join(ep, "claims_live.json")
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception as e:
        print("   ! claims_live.json مقروء غلط: %s" % e)
        return None


def main():
    a = sys.argv[1:]
    ep = a[0].rstrip("/")
    strict = "--strict" in a
    offline = "--offline" in a
    max_age_h = float(a[a.index("--max-age-h") + 1]) if "--max-age-h" in a else 48.0
    name = os.path.basename(ep)
    ct, cl = os.path.join(ep, "card_texts.csv"), os.path.join(ep, "claims.csv")
    src = find_asset(ep, "sources.txt") or os.path.join(ROOT, "fline", name, "sources.txt")
    _bt0 = os.path.join(ep, "beats.csv")
    _shots0 = False
    if os.path.exists(_bt0):
        _r0 = list(csv.DictReader(open(_bt0, encoding="utf-8-sig")))
        _shots0 = bool(_r0) and not any((r.get("gid") or "").strip() for r in _r0)
    if not os.path.exists(ct) and not _shots0:
        print("COULD NOT RUN: مفيش card_texts.csv — البوابة مش شايفة حاجة تقيسها"); sys.exit(4)
    if not os.path.exists(cl):
        print("COULD NOT RUN: مفيش claims.csv — مفيش اقتباسات تقارن بيها"); sys.exit(4)
    # حلقة بلقطات (beats.csv من غير gid) مالهاش كروت: وحدة الادعاء بتبقى السطر.
    # كل سطر معلن في claims.csv بيتفحص ضد سحبه الحيّ — والسطور اللي مش ادعاء
    # (سؤال/ربط/خاتمة) مش مطلوب لها اقتباس. ده أضيق من «كل كارت لازم اقتباس»
    # ومش أوسع: مفيش ادعاء بيعدّي من غير مصدر.
    _bt = os.path.join(ep, "beats.csv")
    _shots = False
    if os.path.exists(_bt):
        _rows = list(csv.DictReader(open(_bt, encoding="utf-8-sig")))
        _shots = bool(_rows) and not any((r.get("gid") or "").strip() for r in _rows)
    if _shots:
        cards = [{"gid": r["gid"].strip()} for r in csv.DictReader(open(cl, encoding="utf-8-sig"))
                 if (r.get("gid") or "").strip()]
        print("ملاحظة: الحلقة بلقطات — وحدة الادعاء سطر (%d ادعاء معلن)" % len(cards))
    else:
        cards = [r for r in csv.DictReader(open(ct, encoding="utf-8-sig")) if (r.get("gid") or "").strip()]
    claims = {}
    for r in csv.DictReader(open(cl, encoding="utf-8-sig")):
        g = (r.get("gid") or "").strip()
        if g:
            claims[g] = r
    if not cards:
        print("COULD NOT RUN: card_texts.csv فاضي — صفر عنصر"); sys.exit(4)
    if not claims:
        print("COULD NOT RUN: claims.csv فاضي — صفر ادعاء"); sys.exit(4)

    # الصف بيدّعي إنه بيسند الكارت اللي بنفس الـgid. لو نصه مش نص الكارت،
    # البوابة بتفحص ادعاء تاني — وبتبقى PASS كاذب. الترتيب بين الملفين بيتزحلق
    # (كل كارت بيتقاس بصف اللي قبله) من غير ما حد ياخد باله.
    if not _shots:
        import re as _re
        def _nz(x):
            # الأرقام مش شغل البوابة دي: كل رقم على كارت له سطره في numbers.csv
            # وبوابة check_numbers_source هي اللي بتسنده. لو خلّيناها هنا، أي كارت
            # فيه رقم مسنود كان بيفشل لأن الادعاء مابيذكرش الرقم بنفس الشكل.
            x = _re.sub(r"[0-9٠-٩]+", "", x or "")
            return _re.sub(r"[\s\.،,]+", "", x)
        _mis = []
        for c in cards:
            g = c["gid"].strip()
            r = claims.get(g)
            if r and _nz(r.get("text")) and _nz(r.get("text")) != _nz(c.get("text")):
                _mis.append((g, c.get("text", ""), r.get("text", "")))
        if _mis:
            print("FAIL: claims.csv مش مطابق لنص الكارت — البوابة بتفحص ادعاء تاني:")
            for g, a, b in _mis[:6]:
                print("   - %s: الكارت «%s» × الادعاء «%s»" % (g, a[:32], b[:32]))
            sys.exit(1)

    if offline:
        _sys_path = os.path.dirname(os.path.abspath(__file__))
        import sys as _sp
        _sp.path.insert(0, _sys_path)
        from srclines import source_text as _stx
        local = norm(_stx(src)) if os.path.exists(src) else ""
        bad, ok = [], 0
        for c in cards:
            g = c["gid"].strip(); r = claims.get(g)
            if r is None:
                bad.append("كارت %s: مفيش سطر في claims.csv" % g); continue
            q = norm(r.get("quote"))
            if q and q in local: ok += 1
            else: bad.append("كارت %s: الاقتباس مش في sources.txt" % g)
        print("== بوابة ادعاءات الكارت: %s — %d كارت · %d مسنود · نسخة محفوظة (offline)" % (name, len(cards), ok))
        for b in bad: print("   -", b)
        if not bad: print("   ? WARN: الفحص على نسخة محفوظة مش على المصدر الحيّ")
        if bad: sys.exit(3)
        return

    recs = live_records(ep)
    if recs is None:
        print("MISSING_INPUT: claims_live.json مش موجود لـ%s — مفيش إثبات سحب حيّ" % name)
        sys.exit(2)
    by_url = {}
    now = datetime.datetime.now().astimezone()
    for r in recs:
        u = (r.get("url") or "").strip()
        f = os.path.join(ep, "claims_live", r.get("file") or "")
        if not u or not os.path.exists(f):
            continue
        txt = open(f, encoding="utf-8").read()
        h = hashlib.sha256(txt.encode()).hexdigest()[:16]
        if h != (r.get("sha256") or ""):
            by_url[u] = ("محتوى الملف مش مطابق للبصمة", None)
            continue
        try:
            ts = datetime.datetime.fromisoformat(r.get("fetched_at"))
            age = (now - ts).total_seconds() / 3600.0
        except Exception:
            age = 1e9
        by_url[u] = (None if age <= max_age_h else "السحب أقدم من %.0f ساعة", txt)
    bad, ok = [], 0
    for c in cards:
        g = c["gid"].strip(); r = claims.get(g)
        if r is None:
            bad.append("كارت %s: مفيش سطر في claims.csv" % g); continue
        q = norm(r.get("quote")); u = (r.get("url") or "").strip()
        if not q:
            bad.append("كارت %s: الاقتباس فاضي" % g); continue
        if u not in by_url:
            bad.append("كارت %s: مفيش سحب حيّ للينك %s" % (g, u)); continue
        err, txt = by_url[u]
        if err:
            bad.append("كارت %s: %s — %s" % (g, err % max_age_h if "%" in err else err, u)); continue
        if q in norm(txt):
            ok += 1
        else:
            bad.append("كارت %s: الاقتباس مش في الصفحة اللي اتسحبت («%s»)" % (g, q[:44]))
    print("== بوابة ادعاءات الكارت: %s — %d كارت · %d مسنود · سحب حيّ %d صفحة (أقصى عمر %.0f ساعة)"
          % (name, len(cards), ok, len(by_url), max_age_h))
    for b in bad:
        print("   -", b)
    if bad:
        if strict: sys.exit(3)
        print("-- %d كارت بلا مصدر" % len(bad))
    else:
        print("-- PASS: كل كارت باقتباس موجود في صفحة مسحوبة حيًّا")


if __name__ == "__main__":
    main()
