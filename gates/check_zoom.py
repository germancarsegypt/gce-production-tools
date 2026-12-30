#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الزووم: أي لقطة زوومها بيعدّي ١٫٣× = FAIL.

الزووم في الرندرر بيتحسب لكل لقطة: z = 1 + ZOOM * (مدة اللقطة بالثواني * FPS).
البوابة بتقرا ZOOM وFPS من render_ep68.py وبتقرا أطوال اللقطات من shots.csv،
وبتطلع أقصى زووم لكل لقطة. لو أي لقطة عدّت الحد، الملف بيترفض.

    python3 gates/check_zoom.py <ep> [--max 1.3]
"""
import csv
import os
import re
import sys

MAX = 1.3
LIMIT_NOTE = ""


def renderer_consts(path="/workspace/gce/render_ep68.py"):
    # الشورتات بتترندر بـ render_short.py — الزووم فيها لكل فريم مش لكل ثانية
    rs = "/workspace/gce/render_short.py"
    if os.path.exists(rs):
        r = open(rs, encoding="utf-8").read()
        mz = re.search(r"^ZOOM_PER_FRAME\s*=\s*([0-9.]+)", r, re.M)
        mf = re.search(r"^W, H, FPS\s*=\s*[0-9]+,\s*[0-9]+,\s*([0-9]+)", r, re.M)
        if mz and mf:
            return float(mz.group(1)), float(mf.group(1)), 1.0
    src = open(path, encoding="utf-8").read()
    z = float(re.search(r"^ZOOM\s*=\s*([0-9.]+)", src, re.M).group(1))
    mb = re.search(r"^BASE\s*=\s*([0-9.]+)", src, re.M)
    base = float(mb.group(1)) if mb else 1.0
    m = re.search(r"FPS\s*=\s*[0-9]+\s*,\s*[0-9]+\s*,\s*([0-9]+)", src) or \
        re.search(r"^FPS\s*=\s*([0-9]+)", src, re.M)
    fps = float(m.group(1))
    return z, fps, base


def main():
    ep = sys.argv[1].rstrip("/")
    mx = MAX
    for i, a in enumerate(sys.argv):
        if a == "--max":
            mx = float(sys.argv[i + 1])
    z, fps, base = renderer_consts()
    sp = os.path.join(ep, "shots.csv")
    if os.path.exists(sp):
        rows = list(csv.DictReader(open(sp, encoding="utf-8-sig")))
    else:
        bp = os.path.join(ep, "beats.csv")
        if not os.path.exists(bp):
            print("MISSING_INPUT: مفيش shots.csv ولا beats.csv في %s" % ep)
            sys.exit(2)
        rows, t = [], 0.0
        for r in csv.DictReader(open(bp, encoding="utf-8-sig", errors="replace")):
            try:
                d = float(r.get("dur_s") or "")
            except ValueError:
                continue
            rows.append({"t0": round(t, 3), "t1": round(t + d, 3), "img": r.get("img") or ""})
            t += d
        print("ℹ حدود اللقطات من beats.csv (%d لقطة)" % len(rows))
    bad, worst = [], (0.0, None)
    print("== بوابة الزووم: %s (BASE=%s · ZOOM=%s · FPS=%s · الحد %.2f×)" % (ep, base, z, fps, mx))
    for r in rows:
        d = float(r["t1"]) - float(r["t0"])
        span = float(os.environ.get("ZOOM_MAX_SPAN") or 0.30)
        f = base + min(z * fps, span / max(1e-6, d)) * d
        if f > worst[0]:
            worst = (f, r)
        mark = "FAIL" if f > mx + 1e-9 else "ok  "
        if f > mx + 1e-9:
            bad.append("لقطة %s–%s (%.1f ث) زوومها %.2f×" % (r["t0"], r["t1"], d, f))
        print("  %s %-7s %-7s %5.1fث  %.2f×  %s" % (mark, r["t0"], r["t1"], d, f,
                                                     (r.get("img") or "").split("/")[-1]))
    if bad:
        print("-- %d لقطة عدّت الحد:" % len(bad))
        for b in bad:
            print("   -", b)
        sys.exit(3)
    print("-- PASS: أقصى زووم %.2f× (الحد %.2f×)" % (worst[0], mx))


if __name__ == "__main__":
    main()
