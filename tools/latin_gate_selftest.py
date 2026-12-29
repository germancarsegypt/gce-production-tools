# -*- coding: utf-8 -*-
"""فحص ذاتي لبوابة اللاتيني في render30 — الطرفين، مش طرف واحد.

    python3 tools/latin_gate_selftest.py

البوابة بتفشل بطريقتين: بترفض حاجة مسموحة (صورة مرسيدس حقيقية عليها `190E`)، أو
بتعدّي حاجة ممنوعة (`GCE / EP 103`). كل واحدة لوحدها بتخلي البوابة أسوأ من مفيش بوابة،
فالاختبار هنا لازم يعدّي الحالتين:

  يعدّي: نص كارت عربي · أرقام عربي-هندي · صورة شارة لاتينية · اسم ملف فيه لاتيني
  يفشل:  `GCE / EP 103` · `23` · `2.3-16` · `NGK` · دومين

مفيش ffmpeg ومفيش صورة بتتفتح — دي دالة نص بحتة، والاختبار بيشتغل في مللي ثانية.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render30  # noqa: E402

FAIL = []


def expect_pass(label, card):
    hits = render30.latin_gate([card])
    ok = not hits
    print("%s %-46s %s" % ("PASS" if ok else "FAIL", label,
                           "" if ok else hits))
    if not ok:
        FAIL.append(label)


def expect_block(label, card, field=None, kind=None):
    hits = render30.latin_gate([card])
    ok = bool(hits)
    if ok and field:
        ok = any(h["field"] == field for h in hits)
    if ok and kind:
        ok = any(h["kind"] == kind for h in hits)
    print("%s %-46s %s" % ("PASS" if ok else "FAIL", label,
                           hits[:3] if hits else "مفيش منع"))
    if not ok:
        FAIL.append(label)


# ---- لازم تعدّي: اللي إحنا كتبناه عربي، والصور مش شغل البوابة ----
expect_pass("كارت عربي عادي", {"lines": 1, "kicker": "معلومة",
                               "title": "لو المؤشر بيطلع وينزل لوحده"})
expect_pass("أرقام عربي-هندي", {"lines": 2, "num": "٢٣", "chip": "٢٫٣-١٦"})
expect_pass("صورة عليها شارة 190E (شارة في الفوتو)", {
    "lines": 3, "kicker": "معلومة", "title": "غطا المتور بتاع الـ١٩٠",
    "image": "engine_190E_badge.jpg", "photo": "/bank/MERCEDES-BENZ_AMG_190E.jpg"})
expect_pass("اسم ملف فيه لاتيني في عمود مش على الشاشة", {
    "lines": 4, "title": "صورة من بنك الصور", "file": "p175_BOSCH_x2.jpg",
    "src": "https://germancars-eg.com/x.jpg"})

# ---- لازم يفشل: نص إحنا كتبناه على الشاشة ----
expect_block("نص لاتيني في الكارت", {"lines": 5, "kicker": "GCE / EP 103",
                                     "title": "لو المؤشر بيطلع وينزل"},
             field="kicker")
expect_block("أرقام لاتينية", {"lines": 6, "num": "23", "title": "حاجة"},
             field="num", kind="digits")
expect_block("كود قطعة لاتيني", {"lines": 7, "num": "2.3-16", "title": "حاجة"},
             field="num", kind="digits")
expect_block("ماركة لاتينية في العنوان", {"lines": 8, "title": "البوجيه NGK"},
             field="title", kind="latin")
expect_block("دومين على الكارت", {"lines": 9, "chip": "germancars-eg.com"},
             field="chip", kind="domain")

# ---- الرسالة لازم تقول البديل، مش «ممنوع» وخلاص ----
def expect_hint(label, card, needle):
    hits = render30.latin_gate([card])
    msg = "\n".join(render30.format_block(hits)) if hits else ""
    ok = needle in msg
    print("%s %-46s %s" % ("PASS" if ok else "FAIL", label,
                           "مكتوب" if ok else "البديل مش في الرسالة"))
    if not ok:
        FAIL.append(label)


expect_hint("الرسالة بتقول ٢٫٣-١٦ بدل 2.3-16", {"lines": 10, "num": "2.3-16"}, "'٢٫٣-١٦'")
expect_hint("الرسالة بتقول ١٠٣ بدل 103", {"lines": 11, "chip": "EP 103"}, "'١٠٣'")
expect_hint("الرسالة بتقول الدومين مكانه الوصف",
            {"lines": 12, "chip": "germancars-eg.com"}, "وصف اليوتيوب")
expect_hint("الرسالة بتمنع وبسّمة الحقل والسطر",
            {"lines": 13, "title": "البوجيه NGK"}, "سطر 13 / title")

print()
if FAIL:
    print("فشل %d حالة: %s" % (len(FAIL), " · ".join(FAIL)))
    print(1, file=sys.stderr); sys.exit(2)
print("كل الحالات عدّت — البوابة بتمنع اللي إحنا بنكتبه وبتسيب اللي في الصور.")
