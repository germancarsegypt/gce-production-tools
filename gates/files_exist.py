#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""files_exist — بوابة «الملفات موجودة» قبل الرندر.

في ٢٤ ساعة، ١٠٥ من ١٦٨ وقفة بوابة (٦٣٪) كانت «ملف مدخل لسه مااتعملش»، مش عيب
في الفيديو. البوابة دي بتقول الناقص كله في ثانية واحدة، قبل ما الفيديو يترندر.

    python3 gates/files_exist.py <ep> [--list]

قاعدة الحكم:
    ملف مش موجود = ناقص · ملف صفر بايت = ناقص · CSV بالهيدر وبس = ناقص ·
    JSON فاضي = ناقص · مجلد واف من غير ولا wav = ناقص.

كود الخروج:
    0 — كل الملفات موجودة
    2 — MISSING_INPUT: الناقص مطبوع بالاسم (مش عيب فيديو)
    3 — ERROR: مجلد الحلقة نفسه مش موجود

الثمن: البوابة بتشوف وجود الملفات، مش صحتها. ملف موجود وفيه غلط بيعدّي من هنا
وبيتوقف في بوابته. عشان كده «صفر بايت» و«هيدر وبس» و«JSON فاضي» محسوبين ناقص:
أخطر حالة إن ملف موجود ومحدش شايفه.
"""

import json
import os
import sys

# (المسار، النوع، أقل عدد صفوف/عناصر)
ARTIFACTS = [
    ("lines.txt", "file", 1),
    ("script.txt", "file", 0),          # مش كل الحلقات عندها الاتنين
    ("sources.csv", "csv", 1),
    ("card_texts.csv", "csv", 1),   # اللي الخط بيقراه فعلًا (قرار الأب ٢٩/١٢) — cards.csv مش بيتولّد
    ("vo/manifest.json", "json", 1),
    ("vo", "wavdir", 1),
    ("beats.csv", "csv", 1),            # يظهر بعد أول تخطيط، مش قبل
]


def _rows(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = [ln for ln in f.read().splitlines() if ln.strip()]
    except OSError:
        return -1
    return max(0, len(lines) - 1)


def _json_empty(path):
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception as e:                        # noqa: BLE001
        return "مش JSON صالح (%s)" % e.__class__.__name__
    if data is None or data == {} or data == []:
        return "فاضي"
    return None


def check(ep):
    missing, ok = [], []
    for rel, kind, min_n in ARTIFACTS:
        path = os.path.join(ep, rel)
        if kind == "wavdir":
            if not os.path.isdir(path):
                missing.append("%s — المجلد مش موجود" % rel)
                continue
            wavs = [n for n in os.listdir(path) if n.lower().endswith(".wav")]
            if len(wavs) < min_n:
                missing.append("%s — ٠ واف" % rel)
            else:
                ok.append("%s (%d واف)" % (rel, len(wavs)))
            continue
        if not os.path.exists(path):
            # سجل المصادر: الحلقات القديمة عندها fline/<ep>/sources.txt بدل sources.csv.
            # الملفين بيسدّوا نفس المدخل — واللي بيقراه فعلًا بيتحدد في البوابات اللي بعده.
            if rel == "sources.csv":
                _alt = os.path.join("/workspace/gce", "fline", os.path.basename(ep.rstrip("/")),
                                    "sources.txt")
                if os.path.exists(_alt) and os.path.getsize(_alt) > 0:
                    ok.append("sources.txt (بديل sources.csv — حلقة قديمة)")
                    continue
            if min_n == 0:
                continue                          # اختياري
            missing.append("%s — مش موجود" % rel)
            continue
        if os.path.getsize(path) <= 0:
            missing.append("%s — موجود وفاضي" % rel)
            continue
        if kind == "csv":
            n = _rows(path)
            if n < max(1, min_n):
                missing.append("%s — هيدر وبس (%d صف)" % (rel, n))
            else:
                ok.append("%s (%d صف)" % (rel, n))
        elif kind == "json":
            bad = _json_empty(path)
            if bad:
                missing.append("%s — %s" % (rel, bad))
            else:
                ok.append(rel)
        else:
            ok.append(rel)
    return missing, ok


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if not args:
        print("الاستخدام: files_exist.py <ep> [--list]")
        return 3
    ep = args[0].rstrip("/")
    if not os.path.isdir(ep):
        print("ERROR: مجلد الحلقة مش موجود: %s" % ep)
        return 3

    missing, ok = check(ep)
    if "--list" in argv:
        for name in ok:
            print("  موجود: %s" % name)

    if missing:
        for m in missing:
            print("MISSING_INPUT: %s" % m)
        print("MISSING_INPUT: %d ناقص من %d — الرندر مبيبدأش قبل ما يتعملوا"
              % (len(missing), len(missing) + len(ok)))
        return 2

    print("PASS: كل الملفات موجودة (%d)" % len(ok))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
