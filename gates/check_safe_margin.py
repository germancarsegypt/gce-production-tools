#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الهامش الآمن: أي نص بيقرب أقل من ٦٪ من عرض الشاشة = FAIL.

بتحسب الهندسة اللي الرندرر بيرسم بيها فعلًا: الكابشن (cap_plan)، الفوتر،
ونصوص الكروت (card_frames.json) بعد تحويلها لإحداثيات الفريم.

    python3 gates/check_safe_margin.py <ep> [--strict]
"""
import csv
import json
import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import render_v6 as R  # noqa: E402


def main():
    ep = sys.argv[1]
    strict = "--strict" in sys.argv
    bad = []
    _N = [0]
    _untagged = [0]
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    for b in csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")):
        cap = (b.get("cap") or "").strip()
        if not cap:
            continue
        f, lines, lh, total, wmax = R.cap_plan(cap, d)
        _N[0] += 1
        left = R.CAP_R - int(wmax)
        if left < R.SAFE:
            bad.append("سطر %s كابشن: أول حرف عند %d (الحد %d)" % (b.get("line"), left, R.SAFE))
        if R.CAP_R > R.W - R.SAFE:
            bad.append("عمود الكابشن بيتعدى الهامش اليمين")
    if R.SAFE < int(0.06 * R.W):
        bad.append("الفوتر عند %d (الحد %d)" % (R.SAFE, int(0.06 * R.W)))

    name = os.path.basename(os.path.normpath(ep))
    man = os.path.join(ROOT, "fline", "assets", name, "card_frames.json")
    if os.path.exists(man):
        _d = json.load(open(man, encoding="utf-8"))
        texts = list(_d.get("texts", []))
        # بعض الحلقات بتسجّل الكروت كـ{"cards": {"d02": {"texts": [...]}}} — كانت البوابة بتتخطاها بصمت
        for _k, _v in (_d.get("cards") or {}).items():
            for _t in (_v.get("texts") or []):
                _t = dict(_t)
                _t.setdefault("card", _k if _k.endswith(".png") else _k + ".png")
                texts.append(_t)
        for p in sorted({r["img"] for r in csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")) if r.get("img")}):
            fp = os.path.join(ep, p)
            if not os.path.exists(fp):
                continue
            cw, ch = Image.open(fp).size
            k = min(R.IMG_W / float(cw), R.IMG_H / float(ch))
            for t in texts:
                tc = t.get("card")
                if tc and os.path.basename(p) != tc:
                    continue
                if not tc:
                    # نص من غير اسم كارت = مش ممكن نعرف هو مرسوم على أنهي كارت
                    _untagged[0] += 1
                    continue
                _N[0] += 1
                x0, y0, x1, y1 = t["bbox"]
                fx0 = R.IMG_X + (R.IMG_W - cw * k) / 2 + x0 * k
                fx1 = R.IMG_X + (R.IMG_W - cw * k) / 2 + x1 * k
                if fx0 < R.SAFE or fx1 > R.W - R.SAFE:
                    bad.append("كارت %s «%s»: %d..%d برّه الهامش" % (os.path.basename(p), t["s"][:24], fx0, fx1))

    print("== بوابة الهامش الآمن: %s (الحد %d بكسل) — %d نص مفحوص · %d من غير اسم كارت"
          % (ep, R.SAFE, _N[0], _untagged[0]))
    if _untagged[0]:
        bad.append("%d نص في card_frames.json من غير اسم كارت — مش ممكن فحصهم صح" % _untagged[0])
    if bad:
        print("-- %d مخالفة:" % len(bad))
        for b in bad[:20]:
            print("   -", b)
        sys.exit(3)
    else:
        print("-- PASS: كل النص جوّه الهامش")


if __name__ == "__main__":
    main()
