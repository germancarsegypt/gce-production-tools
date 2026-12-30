# -*- coding: utf-8 -*-
"""card_link — يربط كل كارت بسطره في beats.csv. مفيش ملف بيتغيّر اسمه.

الصورة تفضل باسمها، والسطر يفضل برقمه، والربط بيانات: صف السطر في beats بيشاور
على img/gid الكارت الصح. البوابة بتتأكد إن كل img له ملف، وإن كل كارت بيشترك
في كلمة مع سطره.

    python3 tools/card_link.py --ep queue_v6/s106 [--write]
"""
import argparse, csv, io, os, re, sys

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
    beats = list(csv.DictReader(open(ep + "/beats.csv", encoding="utf-8-sig")))
    cards = list(csv.DictReader(open(ep + "/card_texts.csv", encoding="utf-8-sig")))
    lines = [l.strip() for l in open(ep + "/lines.txt", encoding="utf-8") if l.strip()]
    L = {i + 1: toks(x) for i, x in enumerate(lines)}
    card_lines = [int(b["line"]) for b in beats if (b.get("gid") or "").startswith("c")]
    # كل كارت: أفضل سطر
    scored = []
    for r in cards:
        T = toks(r.get("text"))
        best, sc = None, 0
        for ln in card_lines:
            s = len(L.get(ln, set()) & T)
            if s > sc:
                best, sc = ln, s
        scored.append((sc, best, r["gid"]))
    scored.sort(reverse=True)
    taken, used = {}, set()
    for sc, ln, g in scored:
        if not ln or sc == 0 or ln in taken:
            continue
        taken[ln] = g; used.add(g)
    free = [l for l in card_lines if l not in taken]
    rest = [r["gid"] for r in cards if r["gid"] not in used]
    for g, l in zip(rest, free):
        taken[l] = g
    hit = sum(1 for ln, g in taken.items()
              if toks(next(r["text"] for r in cards if r["gid"] == g)) & L.get(ln, set()))
    print("== %s — %d كارت · %d سطر بكارت · تطابق %d/%d = %d%%"
          % (ep, len(cards), len(card_lines), hit, len(taken), round(100 * hit / max(1, len(taken)))))
    if not a.write:
        print("   --dry"); return 0
    # beats: صف السطر بياخد img/gid الكارت
    img_of = {}
    for b in beats:
        g = (b.get("gid") or "").strip()
        if g in taken.values() or g.startswith("c"):
            img_of[g] = b["img"]
    # الصور بأسمائها: خد مسار الصورة من أي صف كان بيشاور على نفس gid، وإلا من assets
    ad = os.path.join("fline", "assets", os.path.basename(ep))
    for b in beats:
        ln = int(b["line"])
        if ln in taken:
            g = taken[ln]
            b["gid"] = g
            if g in img_of:
                b["img"] = img_of[g]
            else:
                b["img"] = os.path.join(ad, g + ".png")
    with io.open(ep + "/beats.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(beats[0].keys())); w.writeheader(); w.writerows(beats)
    out = []
    for r in cards:
        r = dict(r)
        r["line"] = str(next((ln for ln, g in taken.items() if g == r["gid"]), ""))
        out.append(r)
    fn = list(cards[0].keys())
    if "line" not in fn:
        fn.append("line")
    with io.open(ep + "/card_texts.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fn); w.writeheader(); w.writerows(out)
    print("   اتكتب")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
