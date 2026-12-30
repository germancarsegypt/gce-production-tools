# -*- coding: utf-8 -*-
"""card_fix — يربط كل كارت بسطره بالمحتوى، ويسمّيه برقم سطره.

    python3 tools/card_fix.py --ep queue_v6/s106 [--write]

القاعدة: الكارت يتطابق مع السطر اللي بيشترك معاه في كلمات. السطر ممكن يشيل أكتر
من كارت (c07a · c07b). الكارت اللي مالوش سطر متطابق = يتسجل، مش يتشال.
"""
import argparse
import csv
import io
import os
import re
import sys

STOP = {"في", "من", "على", "ال", "و", "بس", "ده", "دي", "مع", "عن", "إن", "ان",
        "ما", "لا", "هو", "هي", "بقى", "كان", "إيه", "ايه", "كل", "أو", "او"}


def toks(t):
    return {w for w in re.findall(r"[\w\u0600-\u06FF]+", t or "")
            if len(w) > 2 and w not in STOP}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ep", required=True)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv[1:])
    ep = a.ep.rstrip("/")
    ad = os.path.join("fline", "assets", os.path.basename(ep))
    cards = list(csv.DictReader(open(os.path.join(ep, "card_texts.csv"), encoding="utf-8-sig")))
    lines = [l.strip() for l in open(os.path.join(ep, "lines.txt"), encoding="utf-8") if l.strip()]
    beats = list(csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")))
    L = {i + 1: toks(x) for i, x in enumerate(lines)}
    assign, orphan = [], []
    for r in cards:
        T = toks(r.get("text"))
        best, sc = None, 0
        for ln, W in L.items():
            s = len(W & T)
            if s > sc:
                best, sc = ln, s
        if best is None:
            orphan.append(r["gid"])
            assign.append((r, None))
        else:
            assign.append((r, best))
    # تسمية: c<line> أو c<line>a/b…
    per = {}
    for r, ln in assign:
        if ln:
            per.setdefault(ln, []).append(r)
    names = {}
    for ln, rs in per.items():
        if len(rs) == 1:
            names[rs[0]["gid"]] = "c%02d" % ln
        else:
            for k, r in enumerate(rs):
                names[r["gid"]] = "c%02d%s" % (ln, "abcdefgh"[k])
    print("== %s — %d كارت · %d سطر · بلا سطر: %s" % (ep, len(cards), len(lines), orphan or "لا"))
    print("   سطور بأكتر من كارت:", {k: [r["gid"] for r in v] for k, v in per.items() if len(v) > 1} or "لا")
    print("   سطور بلا كارت:", [i for i in range(1, len(lines) + 1) if i not in per] or "لا")
    if not a.write:
        print("   --dry")
        return 0
    # إعادة تسمية الصور (تنازليًا لتفادي التصادم)
    for r, ln in sorted(assign, key=lambda x: -int(re.sub(r"\D", "", x[0]["gid"]))):
        if not ln:
            continue
        old = os.path.join(ad, r["gid"] + ".png")
        new = os.path.join(ad, names[r["gid"]] + ".png")
        if os.path.exists(old) and old != new:
            if os.path.exists(new):
                os.replace(new, new + ".old")
            os.replace(old, new)
    # beats
    for b in beats:
        g = (b.get("gid") or "").strip()
        if g in names:
            b["gid"] = names[g]
            b["img"] = os.path.join(ad, names[g] + ".png")
    with io.open(os.path.join(ep, "beats.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(beats[0].keys()))
        w.writeheader(); w.writerows(beats)
    # card_texts
    out = []
    for r, ln in assign:
        r = dict(r)
        if ln:
            r["gid"] = names[r["gid"]]
            r["line"] = str(ln)
        else:
            r["line"] = ""
        out.append(r)
    fn = list(cards[0].keys())
    if "line" not in fn:
        fn.append("line")
    with io.open(os.path.join(ep, "card_texts.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fn)
        w.writeheader(); w.writerows(out)
    print("   اتكتب")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
