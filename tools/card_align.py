# -*- coding: utf-8 -*-
"""card_align — الكارت k بيروح للسطر k من السطور اللي ليها كارت.

    python3 tools/card_align.py --ep queue_v6/s106 [--write]
"""
import argparse, csv, io, os, re, sys

def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ep", required=True)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv[1:])
    ep = a.ep.rstrip("/"); ad = os.path.join("fline", "assets", os.path.basename(ep))
    cards = list(csv.DictReader(open(ep + "/card_texts.csv", encoding="utf-8-sig")))
    beats = list(csv.DictReader(open(ep + "/beats.csv", encoding="utf-8-sig")))
    card_lines = [int(b["line"]) for b in beats if (b.get("gid") or "").startswith("c")]
    mapping, seen = {}, {}
    for k, r in enumerate(cards, 1):
        if k <= len(card_lines):
            ln = card_lines[k - 1]
        else:
            ln = card_lines[-1]
        seen[ln] = seen.get(ln, 0) + 1
        new = "c%02d%s" % (ln, "" if seen[ln] == 1 else "abcdefgh"[seen[ln] - 1])
        mapping[r["gid"]] = (ln, new)
    print("== %s — %d كارت · %d سطر بكارت · %d سطر" % (ep, len(cards), len(card_lines), len(beats)))
    extra = [(g, m) for g, m in mapping.items() if m[1].endswith(("b", "c", "d"))]
    if extra:
        print("   كروت زيادة على سطر واحد:", [(g, m[1]) for g, m in extra])
    if not a.write:
        print("   --dry"); return 0
    for g, (ln, new) in sorted(mapping.items(), key=lambda x: -int(re.sub(r"\D", "", x[0]))):
        o, n = os.path.join(ad, g + ".png"), os.path.join(ad, new + ".png")
        if os.path.exists(o) and o != n:
            if os.path.exists(n):
                os.replace(n, n + ".old")
            os.replace(o, n)
    for b in beats:
        g = (b.get("gid") or "").strip()
        if g in mapping:
            b["gid"] = mapping[g][1]
            b["img"] = os.path.join(ad, mapping[g][1] + ".png")
    with io.open(ep + "/beats.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(beats[0].keys())); w.writeheader(); w.writerows(beats)
    out = []
    for r in cards:
        r = dict(r); ln, new = mapping[r["gid"]]; r["gid"] = new; r["line"] = str(ln); out.append(r)
    fn = list(cards[0].keys())
    if "line" not in fn: fn.append("line")
    with io.open(ep + "/card_texts.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fn); w.writeheader(); w.writerows(out)
    print("   اتكتب")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv))
