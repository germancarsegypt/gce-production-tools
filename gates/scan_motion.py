#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""سكان الحركة على فيديو كامل — بيدوّر على أطول «هولد ساكن».

بياخد فريم كل ثانية بحجم ١٦٠×٩٠ رمادي، ويقيس الفرق بين كل فريم واللي بعده.
أي فرق أقل من الحد = الثانية دي ساكنة. بيطبع أطول هولد بالسنتيمتر (ثانية).

    python3 gates/scan_motion.py <video...> [--min 1.5] [--flag 4.0]
"""
import subprocess
import sys

import numpy as np

W, H = 160, 90


def scan(path, mn):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf",
                        "fps=1,scale=%d:%d" % (W, H), "-pix_fmt", "gray",
                        "-f", "rawvideo", "-"], capture_output=True)
    buf = p.stdout
    n = len(buf) // (W * H)
    if n < 2:
        return None
    frames = np.frombuffer(buf[:n * W * H], dtype=np.uint8).reshape(n, H, W).astype(np.int16)
    diffs = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))
    static = diffs < mn
    best = cur = 0
    for s in static:
        cur = cur + 1 if s else 0
        best = max(best, cur)
    return dict(dur=n, longest=best, static_ratio=float(static.mean()),
                min_diff=float(diffs.min()), mean_diff=float(diffs.mean()))


def main():
    args = sys.argv[1:]
    mn, flag = 1.5, 4.0
    files = []
    i = 0
    while i < len(args):
        if args[i] == "--min":
            mn = float(args[i + 1]); i += 2
        elif args[i] == "--flag":
            flag = float(args[i + 1]); i += 2
        else:
            files.append(args[i]); i += 1
    if not files:
        print("FAIL: مفيش ملف فيديو ولا shots.csv — البوابة مش بتفحص حاجة")
        return 3
    bad = 0
    for f in files:
        r = scan(f, mn)
        if not r:
            print("FAIL %-28s مش مقروء أو مش موجود" % f.split("/")[-1][:28])
            bad += 1
            continue
        if r["dur"] < flag:
            print("FAIL %-28s مدة %.1f ث أقل من الحد %.1f — مش ممكن أقيس هولد" % (f.split("/")[-1][:28], r["dur"], flag))
            bad += 1
            continue
        mark = "FAIL" if r["longest"] >= flag else "ok  "
        if mark.strip() == "FAIL":
            bad += 1
        print("%s %-28s %3ds · أطول هولد %2ds · ساكن %.0f%% · أقل فرق %.1f"
              % (mark, f.split("/")[-1][:28], r["dur"], r["longest"],
                 r["static_ratio"] * 100, r["min_diff"]))
    print("-- %d ملف، %d فيهم هولد ≥ %.0f ث" % (len(files), bad, flag))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
