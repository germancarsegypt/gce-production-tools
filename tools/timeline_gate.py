#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""التايم لاين بتاع الماستر ضد خطة الصوت — فحص بلا مفاتيح.

**اللي بيمسكه:** الماستر ممكن يطلع سليم في الصورة والصوت و**سطر جوّاه مقصوص**:
السلوت اللي اتحسب للسطر أقصر من الصوت نفسه، فآخر الكلام بيتقطع. الفيديو بيعدّي
`video_qc` (الصورة سليمة والصوت موجود) والحلقة بتنشر بجملة ناقصة.

بيتحقق من:
  ١. الكروت مرتّبة ومتتالية (مفيش فجوة ولا تراكب).
  ٢. آخر كارت = مدة الفيديو.
  ٣. **سلوت كل كارت ≥ مدة صوته في المانيفست** — وإلا السطر اتقطع.
  ٤. عدد الكروت = عدد سطور المانيفست (سطر وقع في الرندر).
  ٥. مفيش كارت أقصر من ٠٫٨ ثانية (مش هيتقري).

    python3 tools/timeline_gate.py --ep queue/ep22 --cards out/ep22_cards.json --video out/ep22_final.mp4

كود الخروج: ٠ تمام · ٣ مخالفة · ٤ ناقص مدخلات · ٢ استخدام غلط.
"""
import argparse
import json
import os
import subprocess
import sys

MIN_SLOT = 0.8
TOL_GAP = 0.08      # فجوة/تراكب مسموح بين كروت
TOL_TAIL = 0.35     # آخر كارت ضد مدة الفيديو
TOL_SPEECH = 0.02   # سماحية بسيطة بين السلوت والصوت


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float((r.stdout or "").strip())
    except ValueError:
        return None


def load_manifest(ep):
    p = os.path.join(ep, "vo", "manifest.json")
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def check(cards, video_dur, manifest):
    problems = []
    cards = sorted(cards, key=lambda c: float(c.get("start", 0)))
    if not cards:
        return ["مفيش كروت في cards.json"]
    prev_end = None
    for c in cards:
        n = c.get("card") or c.get("line")
        try:
            s, e = float(c["start"]), float(c["end"])
        except (KeyError, TypeError, ValueError):
            problems.append("كارت %s: start/end مش أرقام" % n)
            continue
        if e <= s:
            problems.append("كارت %s: نهايته قبل بدايته (%.2f → %.2f)" % (n, s, e))
        slot = e - s
        if slot < MIN_SLOT:
            problems.append("كارت %s: السلوت %.2f ث — أقصر من %.1f، مش هيتقري" % (n, slot, MIN_SLOT))
        if prev_end is not None and abs(s - prev_end) > TOL_GAP:
            kind = "فجوة" if s > prev_end else "تراكب"
            problems.append("بين الكروت: %s %.2f ث (%.2f → %.2f)" % (kind, abs(s - prev_end), prev_end, s))
        prev_end = e
        if manifest:
            line = next((x for x in manifest.get("lines", [])
                         if int(x.get("n", -1)) == int(c.get("line") or n or -1)), None)
            if line:
                vo = float(line.get("dur") or 0)
                if slot + TOL_SPEECH < vo:
                    problems.append("كارت %s: السلوت %.2f ث والصوت %.2f ث — السطر اتقطع %.2f ث"
                                    % (n, slot, vo, vo - slot))
    if video_dur is not None and prev_end is not None:
        if abs(video_dur - prev_end) > TOL_TAIL:
            problems.append("آخر كارت عند %.2f ث والفيديو %.2f ث — التايم لاين مش مطابق"
                            % (prev_end, video_dur))
    if manifest:
        n_lines = len(manifest.get("lines") or [])
        if n_lines and len(cards) != n_lines:
            problems.append("الكروت %d والمانيفست %d سطر — سطر وقع في الرندر" % (len(cards), n_lines))
    return problems


def main():
    ap = argparse.ArgumentParser(description="تايم لاين الماستر ضد خطة الصوت")
    ap.add_argument("--cards", required=True, help="cards.json اللي الرندر كتبه")
    ap.add_argument("--video", required=True, help="الماستر mp4")
    ap.add_argument("--ep", default="", help="مجلد الحلقة (لمقارنة مدد الصوت)")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    for p, label in ((a.cards, "cards.json"), (a.video, "الفيديو")):
        if not os.path.exists(p):
            sys.stderr.write("مفيش %s: %s\n" % (label, p))
            return 4
    cards = json.load(open(a.cards, encoding="utf-8"))
    if isinstance(cards, dict):
        cards = cards.get("cards") or []
    video_dur = probe_duration(a.video)
    manifest = load_manifest(a.ep) if a.ep else None
    if a.ep and manifest is None:
        # مش خطأ قاتل، بس لازم يبان: بدون مانيفست الفحص بيغطي التايم لاين بس
        print("تنبيه: مفيش vo/manifest.json في %s — مدة الصوت مش متحقق منها" % a.ep, flush=True)
    problems = check(cards, video_dur, manifest)
    if problems:
        print("GATE: التايم لاين مش مطابق (%d مشكلة)" % len(problems), flush=True)
        for p in problems[:10]:
            print("  - " + p, flush=True)
        return 3
    if not a.quiet:
        print("التايم لاين مطابق: %d كارت · الفيديو %.2f ث%s"
              % (len(cards), video_dur or 0, " · الصوت متحقق" if manifest else ""), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
