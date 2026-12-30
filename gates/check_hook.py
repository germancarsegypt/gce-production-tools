#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الهوك: ٣ حركات في أول ٦ ثواني.

    python3 gates/check_hook.py <ep_dir>
بيقرا script.txt (line|vo|text) + beats.csv + badge.txt (أو عمود badge في template.csv).
"""
import csv
import os
import re
import sys

REFUSE = ("لأ", "لا", "مش", "غلط", "مش صح")
MAX_WORDS = 12
# الهوك ليه شكلين مقبولين: (أ) سؤال ← رفض ← «بس» · (ب) ادعاء تعارض في السطر الأول
CONTRA = [
    r"(?<!\S)(مش|لأ|لا|غلط|مش\s+صح)(?=[\s،,.!؟?:؛»]|$)",
    r"(فيها|جواها|تحتها|عليها|فوقها)\s+(موتور|ميكانيكا|قاعدة|شاسيه|محرك)",
    r"(مختلفين|مختلف|تاني)\s*.{0,12}(قاعدة|حاجة|عربية)\s*واحدة",
    r"(عكس|الحقيقة|المفاجأة)",
]


def _script_path(ep):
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
        print("FAIL: مفيش script.txt", file=sys.stderr); sys.exit(3)
    out = {}
    for ln in open(p, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split("|")
        if len(parts) >= 3 and parts[0].strip().isdigit():
            out[int(parts[0])] = parts[2].strip()
    if not out:                       # سكربت سطور عادية: كل سطر = سطر
        plain = [l.strip() for l in open(p, encoding="utf-8")
                 if l.strip() and not l.strip().startswith("#")]
        out = {i + 1: t for i, t in enumerate(plain)}
    return dict(sorted(out.items()))


def read_beats(ep):
    p = os.path.join(ep, "beats.csv")
    if not os.path.exists(p):
        print("FAIL: مفيش beats.csv", file=sys.stderr); sys.exit(3)
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))



# فورمولا الشورت (سؤال ← رفض ← بس) مش بتنفع على الحلقة الطويلة. قاعدة الطويل
# (قرار الأب ٢٩/١٢): السطر الأول ادعاء أو تغيير، مش تعريف. بنقبل كلمة تغيير/مقارنة،
# أو رقم/سنة/موديل مع حكم. وبنرفض التعريف الخالص زي «الإس كلاس عربية فاخرة».
CHANGE = [
    r"(?<!\S)(غيّرت|غيرت|غيّر|غير|بيغيّر|بيتغيّر|بيتغير|بتتغير|اتغير|تغيّر|أول|اول|مش|قبل|بعد|زاد|قل|بدأ|بدا|بقى|بقت)",
    r"(أكبر|اكبر|أصغر|اصغر|أوسع|اوسع|أعلى|اعلى|أقل|اقل|أطول|اطول)",
    r"(\d{4})",                      # سنة أو رقم محدد
]


def is_longform(ep, beats):
    """طويل لو مجموع اللقطات > ٩٠ ث أو السلوت ١٩/٢١ في slot.txt."""
    try:
        tot = sum(float(b["dur_s"]) for b in beats)
        if tot > 90:
            return True
    except Exception:
        pass
    sp = os.path.join(ep, "slot.txt")
    if os.path.exists(sp):
        m = re.search(r"(\d{1,2}):", open(sp, encoding="utf-8").read())
        if m and int(m.group(1)) in (19, 21):
            return True
    return False

def main():
    ep = sys.argv[1].rstrip("/")
    script, beats = read_script(ep), read_beats(ep)
    lines = list(script.items())[:4]
    fails = []
    if len(lines) < 3:
        fails.append("السكربت أقل من ٣ سطور — مفيش هوك")
    else:
        l1, l2, l3 = lines[0][1], lines[1][1], lines[2][1]
        w1 = [w for w in l1.split() if w]
        if len(w1) > MAX_WORDS:
            fails.append("السطر الأول %d كلمة (الحد %d)" % (len(w1), MAX_WORDS))
        question = "؟" in l1 or "?" in l1
        claim = any(re.search(p, " ".join([l1, l2])) for p in CONTRA)
        longform = is_longform(ep, beats)
        if longform:
            # الحلقة الطويلة: ادعاء تغيير في السطر الأول (سؤال أو تعارض مش مطلوبين)
            if not any(re.search(p, l1) for p in CHANGE):
                fails.append("السطر الأول تعريف خالص — الحلقة الطويلة عايزة ادعاء تغيير "
                             "أو رقم/سنة مع حكم: «%s»" % l1[:40])
            question = False
            claim = True
        elif not (question or claim):
            fails.append("السطر الأول مش سؤال ومش ادعاء تعارض — ده تعريف/تذكير")
        if longform:
            pass                                       # الطويل مالوش فورمولا الرفض/بس
        elif question:                                 # شكل (أ)
            if not l2.split()[0].strip(".:،") in REFUSE:
                fails.append("السطر التاني مش بيبدأ برفض: «%s»" % l2[:30])
            if not l3.split()[0].startswith("بس"):
                fails.append("السطر التالت مش بيبدأ بـ«بس»: «%s»" % l3[:30])
        else:                                          # شكل (ب)
            if not any(re.search(p, " ".join([l1, l2])) for p in CONTRA):
                fails.append("شكل الادعاء: مفيش تعارض في السطر الأول أو التاني")
        if len(l3.split()) < 3:
            fails.append("السطر التالت مش بيسمّي الموضوع (سطر قصير أوي)")
    # التوقيت
    t, marks = 0.0, {}
    for b in beats:
        dur = float(b["dur_s"])
        marks[int(b["line"])] = (t, t + dur)
        # الفاصل الحقيقي لكل سطر: gap_after في beats.csv، وإلا 0.6 الافتراضي في الريندرر
        t += dur + float(b.get("gap_after") or 0.6)
    question_form = len(lines) > 0 and ("؟" in lines[0][1] or "?" in lines[0][1])
    warns = []
    if question_form:
        if 1 in marks and marks[1][1] > 2.6:
            warns.append("الحركة ١ بتخلص عند %.1f ث (الحد ٢٫٥)" % marks[1][1])
        if 2 in marks and marks[2][1] > 4.0:
            warns.append("الرفض بيخلص عند %.1f ث (الحد ٤)" % marks[2][1])
        if 3 in marks and marks[3][1] > 6.0:
            warns.append("الانقلاب بيخلص عند %.1f ث (الحد ٦)" % marks[3][1])
    else:                                   # شكل الادعاء: التعارض لازم يبان قبل ٣ ث
        if 1 in marks and marks[1][1] > 3.0:
            warns.append("التعارض بيتقال عند %.1f ث (الحد ٣)" % marks[1][1])
        if 2 in marks and marks[2][1] > 5.0:
            warns.append("السطر التاني بيخلص عند %.1f ث (الحد ٥)" % marks[2][1])
    # البادج
    badge = ""
    bp = os.path.join(ep, "badge.txt")
    if os.path.exists(bp):
        badge = open(bp, encoding="utf-8").read().strip()
    if badge:
        n = len(badge.split())
        if not (2 <= n <= 4):
            fails.append("البادج %d كلمة (المطلوب ٢–٤)" % n)
        if re.search(r"[A-Za-z]", badge):
            fails.append("البادج فيه لاتيني")
    else:
        print("  ⚠ مفيش badge.txt — البادج بيتحقق منه في بوابة التخطيط")
    for w in warns:
        print("  ⚠", w, "(تنبيه — المعيار الملزم هو ٣ أحداث بصرية في أول ٣ ث)")
    for f in fails:
        print("  FAIL:", f)
    print("RESULT:", "FAIL" if fails else "PASS")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
