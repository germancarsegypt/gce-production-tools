#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""مدقّق المصادر: كل ادعاء في السكربت لازم له سطر مصدر، وإلا FAIL.

    python3 audit_sources.py <ep_dir> [--json]

بيقرا: script.txt (line|vo|text) · sources.txt · numbers.csv (line,value,unit,claim,url,source)

بيمسك تلات أنواع:
١) رقم في نص السكربت (أرقام أو كلمات عدد) مش متسند لسطر مصدر.
٢) حكم مطلق: أول/أكبر/أصغر/وحيد/كل/مفيش/عمره ما/دايمًا/أبدًا/أغلى/أرخص.
٣) سنة، أو رقم موديل، أو كود قطعة، من غير سطر مصدر.

«متسند» = السطر مذكور في numbers.csv بمصدر، أو في sources.txt سطر فيه نفس القيمة/الكلمة.
الأداة بتقرا نص، فمش بتعرف إن المصدر بيقول الادعاء فعلًا — بتعرف إن الادعاء مالوش أي سنَد.
"""
import csv
import json
import os
import re
import sys

AR = "٠١٢٣٤٥٦٧٨٩"

# --- كلمات العدد المصرية (لتحويل «ألف وتسعمية وسبعة وستين» → 1967)
ONES = {"واحد": 1, "واحدة": 1, "اتنين": 2, "اثنين": 2, "تلاتة": 3, "ثلاثة": 3, "تلات": 3,
        "أربعة": 4, "اربعة": 4, "أربع": 4, "خمسة": 5, "ستة": 6, "سبعة": 7, "تمانية": 8,
        "ثمانية": 8, "تسعة": 9}
TENS = {"عشرة": 10, "عشرين": 20, "تلاتين": 30, "ثلاثين": 30, "أربعين": 40, "اربعين": 40,
        "خمسين": 50, "ستين": 60, "سبعين": 70, "تمانين": 80, "ثمانين": 80, "تسعين": 90}
HUND = {"مية": 100, "ميتين": 200, "تلتمية": 300, "تلاتمية": 300, "أربعمية": 400,
        "اربعمية": 400, "خمسمية": 500, "ستممية": 600, "سبعمية": 700, "تمنممية": 800,
        "تسعمية": 900}

SUP = [                       # «و» الاختيارية: «وكل»، «وأول» — الواو ملزوقة في العربي دايمًا
    ("أول", r"(?<![ء-ي])و?أول(?![ء-ي])"),
    ("أكبر", r"(?<![ء-ي])و?أكبر(?![ء-ي])"),
    ("أصغر", r"(?<![ء-ي])و?أصغر(?![ء-ي])"),
    ("وحيد", r"(?<![ء-ي])و?(الوحيد|وحيد|أوحيد)(?![ء-ي])"),
    ("كل", r"(?<![ء-ي])و?كل\s+(ال[ء-ي]+|[ء-ي]+\s+في)"),
    ("مفيش", r"(?<![ء-ي])و?مفيش(?![ء-ي])"),
    ("عمره ما", r"(?<![ء-ي])و?عمره\s+ما"),
    ("دايمًا", r"(?<![ء-ي])و?دايمًا(?![ء-ي])"),
    ("أبدًا", r"(?<![ء-ي])و?أبدًا(?![ء-ي])"),
    ("أغلى", r"(?<![ء-ي])و?أغلى(?![ء-ي])"),
    ("أرخص", r"(?<![ء-ي])و?أرخص(?![ء-ي])"),
]
YEAR = re.compile(r"(?<!\d)(1[89]\d\d|20\d\d)(?!\d)")
CODE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{1,4}[- ]?\d{2,4})(?![A-Za-z0-9])")
NUM = re.compile(r"\d+")


def norm(s):
    return "".join(str(AR.index(c)) if c in AR else c for c in s)


IDIOMS = ("مية في المية", "مية بالمية", "مية المية",
          "ألف مرة", "الف مرة", "ألفين مرة", "مليون مرة")


def words_to_numbers(text):
    """كلمات عدد متتالية → قيمة. بترجع (قيم، كلمات مش مفهومة)."""
    raw = [t for t in re.split(r"[\s،,:؟.!]+", text) if t]
    known = set(ONES) | set(TENS) | set(HUND) | {"ألف", "الف", "ألفين"}
    toks = []
    for t in raw:                      # «وتسعمية» → «تسعمية» (الواو ملزوقة)
        toks.append(t[1:] if (t.startswith("و") and len(t) > 2 and t not in known) else t)
    out, unknown = [], []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t not in known:
            i += 1
            continue
        total, cur, used = 0, 0, 0
        _tens_seen = 0
        while i < len(toks) and toks[i] in known:
            t = toks[i]
            if t in TENS:
                _tens_seen += 1
                if _tens_seen > 1:
                    break        # «سبعين وتمانين» قايمة مش جمع
            if t in ONES:
                cur += ONES[t]
            elif t in TENS:
                cur += TENS[t]
            elif t in HUND:
                cur += HUND[t]
            elif t in ("ألف", "الف"):
                total += (cur or 1) * 1000
                cur = 0
            elif t == "ألفين":
                total += 2000
                cur = 0
            used += 1
            i += 1
        if used:
            out.append(total + cur)
    return out, unknown


def _ep_file(ep, name):
    """السكربت والمصادر ممكن يكونوا في مجلد الحلقة أو في fline/<اسم الحلقة>/.

    ده اللي ضيّع ep40: الملفين في fline/ep40 والبوابة كانت بتدوّر في queue_v6/ep40 بس.
    """
    p = os.path.join(ep, name)
    if os.path.exists(p):
        return p
    alt = os.path.join("fline", os.path.basename(ep.rstrip("/")), name)
    if os.path.exists(alt):
        return alt
    return p


def read_script(ep):
    p = _ep_file(ep, "script.txt")
    out = {}
    for ln in open(p, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split("|")
        if len(parts) >= 3 and parts[0].strip().isdigit():
            out[int(parts[0])] = parts[2].strip()
    return dict(sorted(out.items()))


def read_sources(ep):
    p = _ep_file(ep, "sources.txt")
    if not os.path.exists(p):
        return []
    return [ln.strip() for ln in open(p, encoding="utf-8") if ln.strip() and not ln.startswith("#")]


def read_numbers(ep):
    p = os.path.join(ep, "numbers.csv")
    if not os.path.exists(p):
        return {}
    out = {}
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        try:
            ln = int(r.get("line") or 0)
        except ValueError:
            continue
        if (r.get("source") or "").strip() or (r.get("url") or "").strip():
            out.setdefault(ln, []).append(r)
    return out


STOP = {"في", "من", "على", "اللي", "ده", "دي", "هو", "هي", "مع", "عن", "إن", "أن", "كان",
        "كانت", "ال", "و", "بس", "كل", "مش", "أول", "أكبر", "أصغر", "اللي", "التي", "الذي"}


def content_words(text):
    ws = re.findall(r"[\u0600-\u06FF]{4,}", text)
    return {w for w in ws if w not in STOP}


def row_values(rows):
    out = set()
    for r in rows:
        for tok in re.findall(r"[0-9٠-٩]+", r.get("value") or ""):
            out.add(norm(tok))
    return out


def supported_superlative(name, line_text, src_lines, rows):
    """الحكم المطلق بيتسند بس لو سطر مصدر فيه نفس الكلمة + كلمة مضمون مشتركة مع السطر،
    أو صف numbers.csv لنفس السطر بيقول نفس الحكم في عمود claim."""
    for r in rows:
        if name in (r.get("claim") or ""):
            return "numbers.csv:" + (r.get("claim") or "")[:40]
    cw = content_words(line_text)
    for s in src_lines:
        if name in s and (cw & content_words(s)):
            return s
    return None


def supported(token, line_text, src_lines):
    """هل فيه سطر مصدر فيه التوكن؟ بترجع السطر أو None."""
    t = norm(token)
    for s in src_lines:
        if t and t in norm(s):
            return s
    return None


def audit(ep):
    """يرجع dict: {verdict, claims, lines, sources} — من غير طباعة."""
    script, src_lines, nums = read_script(ep), read_sources(ep), read_numbers(ep)
    if not script:
        return {"verdict": "NO-SCRIPT", "claims": [], "lines": 0, "sources": len(src_lines)}
    if not src_lines:
        return {"verdict": "NO-SOURCES", "claims": [], "lines": len(script), "sources": 0}

    claims, warns = [], []
    for ln, text in script.items():
        t = norm(text)
        rows = nums.get(ln, [])
        rvals = row_values(rows)
        # ١) أرقام رقمية
        for m in NUM.finditer(t):
            val = m.group(0)
            if len(val) == 1 and val in "0123456789" and not re.search(r"(?<!\d)%s(?!\d)" % val, t):
                continue
            if val in rvals:
                continue
            s = supported(val, text, src_lines)
            if not s:
                claims.append({"line": ln, "kind": "رقم", "token": val, "text": text})
        # ٢) كلمات عدد
        vals, _ = words_to_numbers(text)
        if any(i in text for i in IDIOMS):
            vals = []
        for v in vals:
            if v < 10:                       # واحد/اتنين في الكلام العادي مش ادعاء
                continue
            if str(v) in rvals or supported(str(v), text, src_lines):
                continue
            # «سبعين وتمانين مللي» قايمة مش جمع: لو المصدر فيه الرقمين منفصلين، يبقى مسنود
            _parts = [x for x in words_to_numbers(text)[0] if x != v and x < v]
            if len(_parts) >= 2 and any(a + b == v for a in _parts for b in _parts if a != b) \
                    and all(supported(str(x), text, src_lines) for x in _parts if x >= 10):
                continue
            claims.append({"line": ln, "kind": "عدد بالكلام", "token": str(v), "text": text})
        # ٣) حكم مطلق
        for name, pat in SUP:
            if re.search(pat, text):
                if supported_superlative(name, text, src_lines, rows):
                    continue
                claims.append({"line": ln, "kind": "حكم مطلق", "token": name, "text": text})
        # ٤) سنة / كود
        for m in YEAR.finditer(t):
            if m.group(1) in rvals or supported(m.group(1), text, src_lines):
                continue
            claims.append({"line": ln, "kind": "سنة", "token": m.group(1), "text": text})
        for m in CODE.finditer(text):
            if supported(m.group(1), text, src_lines):
                continue
            claims.append({"line": ln, "kind": "كود/موديل", "token": m.group(1), "text": text})

    # إزالة التكرار (نفس السطر ونفس التوكن)
    seen, uniq = set(), []
    for c in claims:
        k = (c["line"], c["token"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(c)
    return {"verdict": "FAIL" if uniq else "PASS", "claims": uniq,
            "lines": len(script), "sources": len(src_lines)}


def main():
    ep = sys.argv[1].rstrip("/")
    as_json = "--json" in sys.argv
    r = audit(ep)
    if r["verdict"] in ("NO-SCRIPT", "NO-SOURCES"):
        print("FAIL: " + ("مفيش script.txt" if r["verdict"] == "NO-SCRIPT"
                          else "مفيش sources.txt — مفيش سند لأي حاجة"))
        sys.exit(2)
    uniq, warns = r["claims"], []

    if as_json:
        print(json.dumps({"verdict": "FAIL" if uniq else "PASS", "claims": uniq,
                          "warnings": warns}, ensure_ascii=False, indent=1))
    else:
        for c in uniq:
            print("سطر %-3d [%s: %s]  «%s»" % (c["line"], c["kind"], c["token"], c["text"]))
        print("\nادعاءات من غير مصدر: %d · سطور السكربت: %d · سطور المصادر: %d"
              % (len(uniq), r["lines"], r["sources"]))
        print("RESULT:", "FAIL" if uniq else "PASS")
    sys.exit(1 if uniq else 0)


if __name__ == "__main__":
    main()
