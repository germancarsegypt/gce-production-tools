#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_price_import — بوابة «بلا أسعار وبلا كلام استيراد» على نص السكربت.

قاعدتين من قواعد القناة (محمد، ديس ٢٠٢٦): مفيش أسعار في المحتوى، ومفيش كلام عن
الاستيراد والجمارك والتوكيل. الاتنين متطبقين في n8n (`Validate` في gce-script-v2
و`ParseCheck` في gce-upload-copy) على الأسعار بس — الاستيراد مش موجود كقاعدة هناك.
البوابة دي بتغطي الاتنين على مستوى السكربت، قبل الصوت والرندر.

    python3 gates/check_price_import.py <ep> [--file script.txt] [--list]

أكواد الخروج (نفس اتفاق gate_all):
    0  PASS            مفيش سعر ولا كلام استيراد
    1  FAIL            فيه سعر أو كلام استيراد — العنصر مايعديش
    2  MISSING_INPUT   ملف السكربت مش موجود أو فاضي

القاعدة: «صفر بايت» و«ملف مش موجود» = MISSING_INPUT مش PASS. البوابة اللي بتعدّي
عنصر من غير ما تقرا حاجة أسوأ من مفيش بوابة.
"""
import os
import re
import sys

# الأسعار: نفس اللي في n8n + صيغ مصرية شائعة
PRICE = re.compile(
    r"(جنيه|جنية|جينات|سعر|أسعار|اسعار|تكلفة|تكلف|دولار|ريال|يورو|درهم"
    r"|ج\.\s?م|EGP|USD|SAR|AED)"
)
# الاستيراد: الكلام اللي ممنوع على القناة
IMPORT = re.compile(
    r"(استيراد|استيراد|مستورد|مستوردة|جمارك|جمرك|توكيل|أوفر\s?برايس|اوفر\s?برايس"
    r"|كمالة|شحن\s+من\s+برة|بره\s+مصر)"
)
# استثناءات: كلمات فيها الجذر بس مش المقصود
EXCEPTIONS = ("السعرات", "سعرات", "سعرة")


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return [ln.strip() for ln in f if ln.strip()]


def find(pat, lines):
    hits = []
    for i, ln in enumerate(lines, 1):
        for word in pat.findall(ln):
            w = word if isinstance(word, str) else word[0]
            if any(ex in ln for ex in EXCEPTIONS):
                continue
            hits.append((i, w, ln))
    return hits


def main(argv):
    if len(argv) < 2:
        print("الاستخدام: check_price_import.py <ep> [--file script.txt] [--list]")
        return 2

    ep = argv[1]
    name = "script.txt"
    if "--file" in argv:
        name = argv[argv.index("--file") + 1]

    path = os.path.join(ep, name)
    if not os.path.exists(path):
        for alt in ("lines.txt", "script.txt", "fline/" + os.path.basename(ep) + "/script.txt"):
            cand = os.path.join(ep, alt)
            if os.path.exists(cand):
                path = cand
                break
        else:
            print("MISSING_INPUT: %s — مش موجود" % name)
            return 2

    if os.path.getsize(path) == 0:
        print("MISSING_INPUT: %s — صفر بايت" % path)
        return 2

    lines = read_lines(path)
    if not lines:
        print("MISSING_INPUT: %s — فاضي" % path)
        return 2

    price = find(PRICE, lines)
    imp = find(IMPORT, lines)

    if "--list" in argv:
        for i, w, ln in price:
            print("سطر %d · سعر «%s» · %s" % (i, w, ln[:80]))
        for i, w, ln in imp:
            print("سطر %d · استيراد «%s» · %s" % (i, w, ln[:80]))

    if not price and not imp:
        print("PASS: مفيش سعر ولا كلام استيراد (%d سطر)" % len(lines))
        return 0

    if price:
        print("FAIL: %d سطر فيه سعر — أولها سطر %d «%s»" % (len({h[0] for h in price}), price[0][0], price[0][2][:90]))
    if imp:
        print("FAIL: %d سطر فيه كلام استيراد — أولها سطر %d «%s»" % (len({h[0] for h in imp}), imp[0][0], imp[0][2][:90]))
    print("FAIL: العنصر مايعديش لحد ما الأسعار وكلام الاستيراد يتشالوا من السكربت")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
