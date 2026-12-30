# -*- coding: utf-8 -*-
"""card_map — يربط كل كارت بسطره الحقيقي ويصلّح الترقيم.

القاعدة: الكروت مرقّمة بالتسلسل على السطور اللي ليها كارت. السطور اللي ليها صورة
بتاخد سطر بدون كارت، فكل كارت بعدها بيتزحلق. الحل: الكارت يتسمّى برقم سطره.

    python3 tools/card_map.py --ep queue_v6/s100 [--write]
"""
import argparse
import csv
import io
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def plan(ep):
    beats = list(csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")))
    cards = list(csv.DictReader(open(os.path.join(ep, "card_texts.csv"), encoding="utf-8-sig")))
    # السطور اللي ليها كارت (gid يبدأ بـc) بالترتيب
    card_lines = [int(b["line"]) for b in beats if (b.get("gid") or "").startswith("c")]
    mapping = []
    for k, r in enumerate(cards):
        target = card_lines[k] if k < len(card_lines) else None
        mapping.append((r["gid"], target, r))
    return beats, cards, card_lines, mapping


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ep", required=True)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv[1:])
    ep = a.ep.rstrip("/")
    beats, cards, card_lines, mapping = plan(ep)
    print("== %s — %d سطر · %d كارت · %d سطر بكارت" % (ep, len(beats), len(cards), len(card_lines)))
    shifts = [(g, t, g) for g, t, _ in mapping if t and int("".join(c for c in g if c.isdigit())) != t]
    print("   كروت محتاجة إعادة ربط: %d" % len(shifts))
    for g, t, _ in mapping[:6]:
        print("     %-5s → سطر %s" % (g, t))
    if not a.write:
        print("   --dry: مفيش كتابة")
        return 0
    # ١) إعادة تسمية ملفات الكروت + تحديث beats
    by_line = {}
    for g, t, r in mapping:
        if t:
            by_line[t] = (g, r)
    new_beats = []
    for b in beats:
        b = dict(b)
        ln = int(b["line"])
        g = (b.get("gid") or "").strip()
        if g.startswith("c") and ln in by_line:
            newg, r = by_line[ln]
            b["gid"] = "c%02d" % ln
            img = (b.get("img") or "").strip()
            if img.lower().endswith(".png"):
                newimg = os.path.join(os.path.dirname(img), "c%02d.png" % ln)
                if os.path.exists(img) and img != newimg:
                    shutil.move(img, newimg)
                b["img"] = newimg
        new_beats.append(b)
    with io.open(os.path.join(ep, "beats.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(beats[0].keys()))
        w.writeheader(); w.writerows(new_beats)
    # ٢) card_texts بعمود line
    new_cards = []
    for g, t, r in mapping:
        r = dict(r)
        r["gid"] = "c%02d" % t if t else r["gid"]
        r["line"] = str(t or "")
        new_cards.append(r)
    fn = list(cards[0].keys())
    if "line" not in fn:
        fn.append("line")
    with io.open(os.path.join(ep, "card_texts.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fn)
        w.writeheader(); w.writerows(new_cards)
    print("   اتكتب: beats + card_texts (بعمود line)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
