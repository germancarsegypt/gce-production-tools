#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة: أي نص بيعدّي حدود إطار الكارت أو إطار أي لوحة جوّه الكارت = وقف.

بيقرا ملف card_frames.json اللي draw_*.py بيكتبه (كل label بموضعه الحقيقي
bbox + كل لوحة بيضا ليها إطار)، وبيتحقق من:
  1) النص جوّه حدود الكارت نفسه (بهامش).
  2) النص مش بيقطع إطار أي لوحة (لا بيدخلها من برّه ولا بيخرج منها).

الاستخدام:  python3 gates/check_card_frames.py fline/s90/card_frames.json
"""
import glob
import json
import os
import sys

CARD_MARGIN = 20      # هامش حدود الكارت
PANEL_BAND = 10       # سماحية حول إطار اللوحة = منطقة ممنوعة
PANEL_INSIDE = 16     # النص اللي جوّه اللوحة لازم يبعد عن إطارها بالقد ده


def inter(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def inside(inner, outer):
    return (inner[0] >= outer[0] and inner[1] >= outer[1]
            and inner[2] <= outer[2] and inner[3] <= outer[3])


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "fline/s90/card_frames.json"
    man = json.load(open(path, encoding="utf-8"))
    if "cards" in man:
        W, H = man["w"], man["h"]
        cards = man["cards"]
        flat = False
    else:
        # الشكل اللي draw_s*.py بيكتبه: texts/panels لكل الكروت مع بعض
        flat = True
        W, H = man.get("w"), man.get("h")
        if not W or not H:
            sib = sorted(glob.glob(os.path.join(os.path.dirname(path) or ".", "c*.png")))
            if sib:
                from PIL import Image
                W, H = Image.open(sib[0]).size
            else:
                W, H = 1200, 1400
        cards = {"كل الكروت": {"texts": man.get("texts") or [], "panels": []}}
    card_box = (CARD_MARGIN, CARD_MARGIN, W - CARD_MARGIN, H - CARD_MARGIN)
    ok_cards = 0
    bad = []
    for name, card in cards.items():
        fails = []
        for t in card["texts"]:
            bb = t["bbox"]
            if not inside(bb, card_box):
                fails.append("خارج الكارت: «%s» %s" % (t["s"], bb))
                continue
            for p in card["panels"]:
                grown = (p[0] - PANEL_BAND, p[1] - PANEL_BAND,
                         p[2] + PANEL_BAND, p[3] + PANEL_BAND)
                shrunk = (p[0] + PANEL_INSIDE, p[1] + PANEL_INSIDE,
                          p[2] - PANEL_INSIDE, p[3] - PANEL_INSIDE)
                if inter(bb, grown) and not inside(bb, shrunk):
                    fails.append("بيقطع إطار لوحة: «%s» %s / اللوحة %s"
                                 % (t["s"], bb, p))
        n = len(card["texts"])
        if fails:
            bad.append((name, fails))
            print("%-6s FAIL  (%d نص)" % (name, n))
            for f in fails:
                print("        - " + f)
        else:
            ok_cards += 1
            print("%-6s PASS  (%d نص، كله جوّه الإطار)" % (name, n))
    total = len(cards)
    print("-- %d/%d مقبول، صفر نص بيعدّي حدّ الإطار" % (ok_cards, total))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
