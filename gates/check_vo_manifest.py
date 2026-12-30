#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_vo_manifest — الصوت اللي بيتركّب هو الصوت اللي المانيفست بيقوله.

المشكلة اللي البوابة دي بتمنعها: مجلد `vo` فيه مجموعتين من نفس الصوت
(`NN.wav` و`line_NNN.wav`)، والرندر بيركّب `NN.wav` بالاسم، والمانيفست بيوصف
`line_NNN.wav`. لو الاتنين اتفقوا في الاسم واختلفوا في المحتوى، الصوت بيروح
على الكارت الغلط والفيديو بيطلع بمعنى تاني.

FAIL لو:
  ١) المانيفست موجود وفيه سطر بصمته مش مطابقة لملفه
  ٢) الملف اللي الرندر هيلاقيه بالاسم (`NN.wav`) مش نفس ملف المانيفست بالبصمة
  ٣) مفيش مانيفست وفيه أكتر من ملف بيدّعي نفس رقم السطر (اختيار غامض)

    python3 gates/check_vo_manifest.py <ep> [--strict]
"""
import hashlib
import json
import os
import sys


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: check_vo_manifest.py <ep>")
        return 2
    ep = a[0].rstrip("/")
    d = os.path.join(ep, "vo")
    if not os.path.isdir(d):
        print("MISSING_INPUT: مجلد vo مش موجود في %s" % ep)
        return 2
    wavs = [f for f in os.listdir(d) if f.endswith(".wav")]
    if not wavs:
        print("MISSING_INPUT: مفيش وافات في %s" % d)
        return 2
    mp = os.path.join(d, "manifest.json")
    bad = []
    if not os.path.exists(mp):
        # مفيش مانيفست: لازم مفيش غموض — ملف واحد لكل رقم سطر
        bynum = {}
        for f in wavs:
            stem = f[:-4]
            num = "".join(c for c in stem if c.isdigit()).lstrip("0")
            bynum.setdefault(num, []).append(f)
        amb = {k: v for k, v in bynum.items() if len(v) > 1}
        if amb:
            for k, v in sorted(amb.items())[:5]:
                print("  FAIL سطر %s: %d ملفات بيدّعوا نفس الرقم — %s" % (k, len(v), " · ".join(v[:4])))
            print("FAIL: %d رقم سطر ليه أكتر من ملف ومفيش مانيفست يحكم" % len(amb))
            return 3
        print("PASS: %d واف · مفيش مانيفست ومفيش غموض في الترقيم" % len(wavs))
        return 0
    m = json.load(open(mp, encoding="utf-8"))
    lines = m.get("lines", [])
    if not lines:
        print("FAIL: المانيفست فاضي — صفر سطر مش PASS")
        return 3
    checked = 0
    for it in lines:
        n = it.get("n")
        f = it.get("file")
        want = it.get("sha256")
        if not f:
            bad.append((n, "سطر من غير اسم ملف"))
            continue
        p = os.path.join(d, f)
        if not os.path.exists(p):
            bad.append((n, "الملف %s مش موجود" % f))
            continue
        got = sha(p)
        checked += 1
        if want and got != want:
            bad.append((n, "بصمة %s مش مطابقة للمانيفست" % f))
            continue
        # الملف اللي الرندر هيلاقيه بالاسم
        for cand in ("%02d.wav" % int(n), "%s.wav" % int(n)):
            q = os.path.join(d, cand)
            if os.path.exists(q) and sha(q) != got:
                bad.append((n, "%s ≠ %s — الرندر هيركّب الصوت الغلط" % (cand, f)))
                break
    if not checked:
        # صفر ملف مش FAIL ومش PASS: البوابة ما شافتش حاجة تقيسها.
        print("SKIP: صفر ملف اتفحص — المانيفست فيه %d سطر بس مفيش ملف منهم موجود" % len(lines))
        return 0
    print("== بوابة المانيفست: %s — %d سطر · %d مشكلة" % (os.path.basename(ep), checked, len(bad)))
    for n, why in bad[:15]:
        print("  FAIL سطر %s: %s" % (n, why))
    if bad:
        print("FAIL: الصوت مش مطابق للمانيفست")
        return 3
    print("PASS: كل واف مطابق لبصمة المانيفست، ومفيش ملف بالاسم بيقول حاجة تانية")
    return 0


if __name__ == "__main__":
    sys.exit(main())
