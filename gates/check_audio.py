#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الصوت: لازم يكون فيه audio stream ومتوسطه فوق الحد.

    python3 gates/check_audio.py <video> [--min-db -45]

الخروج: 0 لو فيه صوت وفوق الحد · 1 لو مفيش مسار صوت أو صامت.
"""
import json
import re
import subprocess
import sys

MIN_DB = -45.0      # قديم: متوسط dB (مش بيحكم على الجهارة)
LUFS_MIN, LUFS_MAX = -15.0, -13.0   # ماستر تيك توك: الهدف −14.0


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for i, a in enumerate(sys.argv[1:]):
        if a == "--min-db":
            global MIN_DB
            MIN_DB = float(sys.argv[2 + i])
    if not args:
        print("usage: check_audio.py <video> [--min-db -45]", file=sys.stderr); sys.exit(3)
    v = args[0]
    p = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", v],
                       capture_output=True, text=True)
    try:
        streams = json.loads(p.stdout or "{}").get("streams") or []
    except ValueError:
        streams = []
    a = [s for s in streams if s.get("codec_type") == "audio"]
    print("== بوابة الصوت: %s" % v.split("/")[-1])
    if not a:
        print("-- FAIL: مفيش audio stream خالص في الملف")
        sys.exit(3)
    codec = a[0].get("codec_name")
    r = subprocess.run(["ffmpeg", "-v", "info", "-nostats", "-i", v, "-map", "0:a:0",
                        "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True)
    txt = (r.stderr or "") + (r.stdout or "")
    li = re.findall(r"I:\s*(-?[\d.]+)\s*LUFS", txt)
    lufs = float(li[-1]) if li else None
    lp = re.findall(r"Peak:\s*(-?[\d.]+)\s*dBFS", txt)
    tpk = float(lp[-1]) if lp else None
    rv = subprocess.run(["ffmpeg", "-v", "info", "-nostats", "-i", v, "-map", "0:a:0",
                         "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    txt2 = (rv.stderr or "") + (rv.stdout or "")
    m = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", txt2)
    x = re.search(r"max_volume:\s*(-?[\d.]+)\s*dB", txt2)
    mean = float(m.group(1)) if m else None
    mx = float(x.group(1)) if x else None
    if mean is None:
        print("-- FAIL: مش قادر أقيس مستوى الصوت")
        sys.exit(3)
    line = "%s · I %.1f LUFS · TP %.1f dBFS · الحد %.1f…%.1f LUFS" % (
        codec, lufs if lufs is not None else -99.0, tpk if tpk is not None else 0.0, LUFS_MIN, LUFS_MAX)
    if lufs is None:
        print("-- FAIL: مش قادر أقيس LUFS")
        sys.exit(3)
    if mean < MIN_DB:
        print("-- FAIL: صوت صامت (mean %.1f dB) — %s" % (mean, line))
        sys.exit(3)
    if not (LUFS_MIN <= lufs <= LUFS_MAX):
        print("-- FAIL: الصوت بره المدى — %s" % line)
        sys.exit(3)
    if tpk is not None and tpk > -1.2:
        print("-- FAIL: الذروة عالية (TP %.1f dBFS) — خطر كليب بعد الترميز · الهدف −1.5" % tpk)
        sys.exit(3)
    print("-- PASS: %s" % line)


if __name__ == "__main__":
    main()
