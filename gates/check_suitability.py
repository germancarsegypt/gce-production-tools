#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""قرار «الفيديو مناسب للفورمة ولا لأ» — آلي بالكامل.

    python3 check_suitability.py <ep_dir>

المخرج: verdict = suitable | not-suitable، ومعه الأسباب بالكود.
القاعدة الحاكمة: أي علامة استبعاد (B) بتلغي الترشيح، مهما كانت علامات الأهلية (A) موجودة.
"""
import csv
import os
import re
import sys

# (١) علامات التعارض في أول ٣ سطور — نفي أو قلب للمتوقع
CONTRA = [
    r"(?<!\S)(مش|لأ|لا|غلط|مش\s+صح)(?=[\s،,.!؟?:؛»]|$)",
    r"(فيها|جواها|تحتها|عليها|فوقها)\s+(موتور|ميكانيكا|قاعدة|شاسيه|محرك)",
    r"(مختلفين|مختلف|تاني)\s*.{0,12}(قاعدة|حاجة|عربية)\s*واحدة",
    r"(عكس|الحقيقة|المفاجأة)",
    r"مش\s+من\s+عند",
]
PROCESS = [r"^(أول|تاني|تالت|رابع|بعدين|ثم|وبعد كده|في الآخر|الخطوة)"]
VERDICTISH = r"(المؤكد|الحكم|الخلاصة|يعني|عشان كده|اللي تعمله|متبدّلش|ركّب)"


def _script_path(ep):
    """script.txt لازم يبقى في مجلد الحلقة. لو موجود في fline/<ep> بس بنقوله ونكمل."""
    p = os.path.join(ep, "script.txt")
    if os.path.exists(p):
        return p
    alt = os.path.join("fline", os.path.basename(ep.rstrip("/")), "script.txt")
    if os.path.exists(alt):
        print("  ℹ script.txt في %s مش في مجلد الحلقة" % alt)
        return alt
    return None


def read_script(ep):
    p = _script_path(ep)
    if p is None:
        return None
    out = {}
    for ln in open(p, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split("|")
        if len(parts) >= 3 and parts[0].strip().isdigit():
            out[int(parts[0])] = parts[2].strip()
        elif len(parts) == 1:
            m = re.match(r"^(\d+)[.)]?\s+(.*)$", ln)
            if m:
                out[int(m.group(1))] = m.group(2).strip()
    if not out:                       # سكربت سطور عادية: كل سطر = سطر
        plain = [l.strip() for l in open(p, encoding="utf-8")
                 if l.strip() and not l.strip().startswith("#")]
        out = {i + 1: t for i, t in enumerate(plain)}
    return dict(sorted(out.items()))


def dur(ep):
    p = os.path.join(ep, "beats.csv")
    if not os.path.exists(p):
        return None
    return sum(float(r["dur_s"]) for r in csv.DictReader(open(p, encoding="utf-8-sig")))


def photos(ep):
    for d in (os.path.join(ep, "assets"), "/workspace/gce/fline/assets/%s" % os.path.basename(ep.rstrip("/"))):
        if os.path.isdir(d):
            return [f for f in os.listdir(d) if f.lower().endswith((".jpg", ".jpeg", ".png"))]
    return []


def main():
    ep = sys.argv[1].rstrip("/")
    script = read_script(ep)
    if script is None:
        print("FAIL: مفيش script.txt — مفيش قرار")
        sys.exit(2)
    lines = list(script.items())
    head = " ".join(t for _, t in lines[:3])
    tail = " ".join(t for _, t in lines[-max(2, len(lines) // 4):])
    A, B = [], []

    # ---- A: علامات الأهلية
    if any(re.search(p, head) for p in CONTRA):
        A.append("A1 تعارض في أول ٣ سطور")
    else:
        B.append("B1 مفيش تعارض — الهوك تعريف/تذكير/سرد")
    ph = photos(ep)
    if len(ph) >= 3:
        A.append("A2 دليل مرئي: %d صورة حقيقية" % len(ph))
    else:
        B.append("B4 صور حقيقية %d (المطلوب ≥٣)" % len(ph))
    d = dur(ep)
    if d is None:
        B.append("B2 مفيش beats.csv — المدة مش معروفة")
    elif 35 <= d <= 90:
        A.append("A3 تسليم: %.1f ث عمودي" % d)
    else:
        B.append("B2 المدة %.1f ث بره ٣٥–٩٠" % d)

    # ---- B: علامات الاستبعاد الإضافية
    nums_p = os.path.join(ep, "numbers.csv")
    src_p = os.path.join(ep, "sources.txt")
    if not os.path.exists(src_p):
        alt = os.path.join("fline", os.path.basename(ep.rstrip("/")), "sources.txt")
        if os.path.exists(alt):
            src_p = alt
    if os.path.exists(nums_p):
        nums = list(csv.DictReader(open(nums_p, encoding="utf-8-sig")))
        src = open(src_p, encoding="utf-8").read() if os.path.exists(src_p) else ""
        def _covered(r):
            raw = (r.get("source") or "").strip()
            if not raw:
                return False
            quote = raw.split(" — ")[0].strip().strip('"').strip("«»").strip()
            if quote and quote in src:
                return True
            for tok in re.findall(r"https?://\S+", raw):
                if tok in src:
                    return True
            return raw in src
        orphan = [r for r in nums if (r.get("value") or "").strip() and not _covered(r)]
        if orphan:
            B.append("B3 رقم على الشاشة بلا سطر مصدر: %d" % len(orphan))
    if re.search(r"[A-Za-z]{3,}", " ".join(t for _, t in lines)):
        B.append("B5 لاتيني في نص الشاشة")
    if sum(1 for _, t in lines if any(re.search(p, t) for p in PROCESS)) >= 3:
        B.append("B6 شرح عملية في ≥٣ خطوات — مفيش ادعاء، فيه تسلسل")

    verdict = "not-suitable" if B else "suitable"
    print("verdict:", verdict)
    for a in A:
        print("  ✔", a)
    for b in B:
        print("  ✘", b)
    if re.search(VERDICTISH, tail):
        print("  ℹ آخر ربع السكربت فيه سطر حكم (بند كتابة، مش شرط آلي)")
    sys.exit(0 if verdict == "suitable" else 1)


if __name__ == "__main__":
    main()
