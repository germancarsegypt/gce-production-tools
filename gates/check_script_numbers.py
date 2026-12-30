# -*- coding: utf-8 -*-
"""بوابة السكربت: كل رقم وتعريف في السكربت لازم يبقى مسنود في اقتباس سطره.

    python3 gates/check_script_numbers.py <ep> [script.txt]

بتشتغل **قبل التسجيل** مش بعد الرندر. السبب: سكربت s107 اتكتب من المصدر
وبرضه طلعت فيه رقمين غلط («التلت» بدل «التلتين» · «القوة كلها تقريبًا»
بدل ٧٠٪/٨٥٪). إصلاح السكربت بجملة، وإصلاح الفيديو بإعادة تسجيل ورندر.

المصادر اللي بيتقابل معاها، بالترتيب: numbers.csv (سطر) → claims.csv (سطر)
→ sources.txt (كل الملف، تحذير مش رفض).
"""
import csv, os, re, sys

AR = "٠١٢٣٤٥٦٧٨٩"
NUM_WORDS = ["نص", "تلت", "تلتين", "ربع", "نصف", "سبعين", "تمانين", "خمسة وتمانين",
             "عشرة", "عشرين", "تلاتين", "أربعين", "خمسين", "ستين", "تسعين", "مليون", "ألف"]


def word_hit(txt, w):
    """كلمة رقم لازم تكون كلمة لوحدها — «ربع» جوه «الأربعة» مش رقم."""
    return re.search(r"(?<![\u0621-\u064A])" + re.escape(w) + r"(?![\u0621-\u064A])", txt) is not None
TOTAL_PHRASES = ["كل القوة", "القوة كلها", "كلها تقريبًا", "كل قوته", "كل العزم", "كلها كلها"]


def norm(s):
    s = s.replace("٫", ".")
    for i, d in enumerate(AR):
        s = s.replace(d, str(i))
    return re.sub(r"\s+", " ", s)


def numbers_in(text):
    out = set()
    for m in re.finditer(r"[٠-٩0-9]+(?:[.٫][٠-٩0-9]+)?", text):
        out.add(m.group(0))
    for m in re.finditer(r"[٠-٩0-9]+\s*(?:%|٪|في المية|في الميه)", text):
        out.add(re.sub(r"[%٪]|في المي[ةه]", "", m.group(0)).strip())
    return out


def _negated(txt, phrase):
    i = txt.find(phrase)
    if i < 0:
        return False
    pre = txt[max(0, i - 18):i]
    return any(w in pre for w in ("مش", "ما ", "لا ", "غير", "ماب", "مبت"))


def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: check_script_numbers.py <ep> [script.txt]")
        return 2
    ep = a[0].rstrip("/")
    name = os.path.basename(ep)
    sp = a[1] if len(a) > 1 else "/workspace/gce/fline/%s/script.txt" % name
    if not os.path.exists(sp):
        print("MISSING_INPUT: مفيش سكربت %s" % sp)
        return 2
    lines = {}
    for ln in open(sp, encoding="utf-8"):
        p = ln.rstrip("\n").split("|")
        if len(p) >= 3 and p[0].strip().isdigit():
            lines[p[0].strip()] = p[2].strip()
    by_line, claims, _numwords = {}, {}, {}
    np_ = os.path.join(ep, "numbers.csv")
    if os.path.exists(np_):
        for r in csv.DictReader(open(np_, encoding="utf-8")):
            _ln = str(r.get("line", "")).strip()
            by_line.setdefault(_ln, []).append(r.get("source") or "")
            _numwords.setdefault(_ln, set()).add((r.get("number") or "").strip())
    cp = os.path.join(ep, "claims.csv")
    if os.path.exists(cp):
        for r in csv.DictReader(open(cp, encoding="utf-8")):
            claims.setdefault(str(r.get("line", "")).strip(), []).append(r.get("quote") or "")
    src = "/workspace/gce/fline/%s/sources.txt" % name
    whole = norm(open(src, encoding="utf-8").read()) if os.path.exists(src) else ""

    bad, warn, checked = [], [], 0
    for ln, txt in sorted(lines.items(), key=lambda kv: int(kv[0])):
        toks = numbers_in(txt)
        words = [w for w in NUM_WORDS if word_hit(txt, w)]
        # نسبة مئوية بالكلام لازم يكون لها رقم مسجّل على السطر
        _pct = re.search(r"(?:[٠-٩0-9]+|سبعين|تمانين|تسعين|ستين|خمسين|أربعين|تلاتين|عشرين)\s*(?:في المي[ةه]|٪|%)", txt)
        if _pct and not any(w in _numwords.get(ln, set()) for w in NUM_WORDS if w in txt):
            bad.append("سطر %s: نسبة مئوية بالكلام «%s» ومفيش رقم مسجّل لسطره في numbers.csv"
                       % (ln, _pct.group(0)))
        # النفي مش ادعاء: «مش بتاخد القوة كلها» بيقول العكس
        phrases = [p for p in TOTAL_PHRASES if p in txt and not _negated(txt, p)]
        if not toks and not phrases and not words:
            continue
        checked += 1
        own = norm(" ".join(by_line.get(ln, []) + claims.get(ln, [])))
        for t in sorted(toks):
            n = norm(t)
            if own and (n in own or (len(n) > 2 and n.lstrip("0") in own)):
                continue
            if whole and n in whole:
                warn.append("سطر %s: الرقم %s مسنود في sources.txt بس مش في سطر مصدره" % (ln, t))
                continue
            bad.append("سطر %s: الرقم %s مش في اقتباس السطر — «%s»" % (ln, t, txt[:60]))
        _reg = set()
        for r in by_line.get(ln, []):
            pass
        for w in words:
            if w in _numwords.get(ln, set()):
                continue
            bad.append("سطر %s: رقم بالكلام «%s» مش مسجّل في numbers.csv لسطره — «%s»"
                       % (ln, w, txt[:60]))
        for p in phrases:
            if own and norm(p) in own:
                continue
            bad.append("سطر %s: عبارة «%s» مش في اقتباس السطر (تعريف بلا سند) — «%s»"
                       % (ln, p, txt[:60]))
    print("== أرقام السكربت: %s — %d سطر فيه رقم أو تعريف · %d مشكلة" % (name, checked, len(bad)))
    for w in warn[:10]:
        print("   ~", w)
    for b in bad[:20]:
        print("   -", b)
    if bad:
        return 3
    print("-- PASS: كل رقم وتعريف في السكربت مسنود في اقتباس سطره")
    return 0


if __name__ == "__main__":
    sys.exit(main())
