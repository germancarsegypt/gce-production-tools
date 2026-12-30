# -*- coding: utf-8 -*-
"""check_master_dur — مدة الماستر لازم تساوي مجموع اللقطات + الفواصل.

اتولدت من عيب حقيقي (٢٨/١٢): ترقيم `GCE_PART` بدأ من ١ بدل ٠، فالجزء الأول
مااتعملش، والدمج أنتج ماستر ٥٠ ث بدل ٧٣ ث وهو ساكت — والبوابات قاست عليه
وقالت كل حاجة تمام، لأن ٥٠ ث فيديو سليم مواصفاته.

    python3 gates/check_master_dur.py <ep> <master.mp4> [--tol 0.5]
"""
import csv
import json
import os
import subprocess
import sys

LEAD, GAP, TAIL = 0.4, float(os.environ.get("GCE_GAP") or 0.6), 0.4


def dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", p], capture_output=True, text=True)
    return float(r.stdout.strip())


def main():
    a = sys.argv[1:]
    ep, vid = a[0].rstrip("/"), a[1]
    tol = float(a[a.index("--tol") + 1]) if "--tol" in a else 0.5
    beats = []
    bp = os.path.join(ep, "beats.csv")
    if os.path.exists(bp):
        beats = [r for r in csv.DictReader(open(bp, encoding="utf-8-sig")) if (r.get("dur_s") or "").strip()]
    if not beats:
        print("FAIL: مفيش beats.csv أو فاضي — صفر لقطة مش PASS")
        return 3
    exp = 0.0
    for i, b in enumerate(beats):
        exp += float(b["dur_s"])
        exp += LEAD if i == 0 else float(b.get("gap_after") or GAP)
        if i == len(beats) - 1:
            exp += TAIL
    # الافتتاحية (opening.json) بتتضاف للطول المتوقع — مش في beats.csv
    try:
        import json as _j
        _op = os.path.join(ep, "opening.json")
        if os.path.exists(_op):
            _d = _j.load(open(_op, encoding="utf-8"))
            exp += sum(max(0.0, float(b.get("t1", 0)) - float(b.get("t0", 0)))
                       for b in _d.get("beats", []))
    except Exception:
        pass
    got = dur(vid)
    diff = got - exp
    print("== مدة الماستر: %d لقطة · متوقع %.2f ث · الماستر %.2f ث · فرق %+.2f ث (الحد %.1f)"
          % (len(beats), exp, got, diff, tol))
    if abs(diff) > tol:
        print("FAIL: الماستر مش مطابق لمجموع اللقطات — دمج ناقص أو جزء فاضي")
        return 3
    print("PASS: مدة الماستر = مجموع اللقطات")
    return 0


if __name__ == "__main__":
    sys.exit(main())
