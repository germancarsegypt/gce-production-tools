#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الأبعاد: أي شورت لازم يبقى 1080×1920 عمودي — نقيس الأبعاد من الملف نفسه.

    python3 gates/check_dims.py <video> [--w 1080 --h 1920]

**الفيديو الأفقي مش شورت بايظ — ده البوابة الغلط.** البوابة دي بتخص الشورتس؛
الحلقة الطويلة ١٩٢٠×١٠٨٠، ورفضها بـ«FAIL» بيقول للخط إن الحلقة عيب وهي سليمة
(نفس عيلة `check_card_img` اللي كانت بتقصّ بمقاس الشورت على فيديو أفقي). فلو
الفيديو أفقي ومحدش قال المقاس صراحةً، النتيجة **٢ (مش قادر أقيس)** مع رسالة
بتقول إن ده مش مسار الشورت — مش ٣.
"""
import json
import subprocess
import sys

W, H = 1080, 1920


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for i, a in enumerate(sys.argv[1:]):
        if a == "--w":
            global W
            W = int(sys.argv[2 + i])
        if a == "--h":
            global H
            H = int(sys.argv[2 + i])
    if not args:
        print("usage: check_dims.py <video>", file=sys.stderr); sys.exit(3)
    v = args[0]
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height", "-of", "json", v],
                       capture_output=True, text=True)
    try:
        s = (json.loads(p.stdout or "{}").get("streams") or [{}])[0]
    except ValueError:
        s = {}
    w, h = s.get("width"), s.get("height")
    if not w or not h:
        print("-- FAIL: مش قادر أقرا أبعاد الفيديو")
        sys.exit(3)
    shape = "عمودي" if h > w else ("أفقي" if w > h else "مربع")
    explicit = any(a in ("--w", "--h") for a in sys.argv[1:])
    if w > h and not explicit:
        print("-- WRONG_PIPELINE: %dx%d (أفقي) — دي بوابة الشورتس (%dx%d عمودي). "
              "الحلقة الطويلة ليها بوابة تانية؛ مفيش FAIL على فيديو سليم." % (w, h, W, H))
        sys.exit(2)
    if (w, h) != (W, H):
        print("-- FAIL: %dx%d (%s) — المطلوب %dx%d عمودي" % (w, h, shape, W, H))
        sys.exit(3)
    print("-- PASS: %dx%d عمودي" % (w, h))


if __name__ == "__main__":
    main()
