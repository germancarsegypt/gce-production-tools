#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""توليد فويس أوفر لشريحة من أسطر حلقة.

    python3 scripts/vo_shard.py --lines packs/ep97/lines_vo.txt --out out/ep97 \
        --shard 0 --shards 4 [--voice ar-EG-ShakirNeural] [--rate +22%]

كل تشغيل بياخد شريحة أسطر (0..shards-1). لو شغّلت نفس الأمر على ٤ أجهزة/أجنداء
في نفس الوقت، كل واحد بياخد ربع الأسطر من IP مختلف، والـthrottle بتاع Edge بيتفك.

الاحتياطات:
- التشكيل بيتشال قبل التوليد (Edge بيقفل الاتصال على أي سطر فيه تشكيل).
- سطر موجود وأكبر من ٤٠ كيلو = متخطّى (resume آمن).
- ٤ محاولات: وقفة ٦٠ ثانية بعد أول فشل، وبعدها ٢٠ و٤٠.
"""
import argparse
import os
import re
import subprocess
import sys
import time

DIAC = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED]")
TRIM = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05:"
        "stop_periods=-1:stop_threshold=-45dB:stop_silence=0.20")


def dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def synth(exe, voice, rate, text, mp3):
    try:
        subprocess.run([exe, "--voice", voice, "--rate=" + rate, "--text", text,
                        "--write-media", mp3], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return False
    return os.path.exists(mp3) and os.path.getsize(mp3) > 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--shards", type=int, required=True)
    ap.add_argument("--voice", default="ar-EG-ShakirNeural")
    ap.add_argument("--rate", default="+22%")
    ap.add_argument("--ep", default="")
    ap.add_argument("--gap", type=float, default=5.5)
    a = ap.parse_args()

    ep = a.ep or re.sub(r"\D", "", os.path.dirname(os.path.abspath(a.lines))) or "0"
    lines = [l.strip() for l in open(a.lines, encoding="utf-8") if l.strip()]
    mine = [(i, t) for i, t in enumerate(lines, 1) if (i - 1) % a.shards == a.shard]
    os.makedirs(a.out, exist_ok=True)

    exe = os.path.expanduser("~/.local/bin/edge-tts")
    if not os.path.exists(exe):
        exe = "edge-tts"

    made = skipped = failed = 0
    for n, (idx, text) in enumerate(mine):
        wav = os.path.join(a.out, "ep%s_l%02d.wav" % (ep, idx))
        if os.path.exists(wav) and os.path.getsize(wav) > 40000:
            skipped += 1
            continue
        clean = re.sub(r"\s+", " ", DIAC.sub("", text)).strip()
        mp3 = os.path.join("/tmp", "vo_%02d.mp3" % idx)
        ok = False
        for attempt in range(4):
            if attempt:
                time.sleep(60 if attempt == 1 else 20 * attempt)
            if synth(exe, a.voice, a.rate, clean, mp3):
                ok = True
                break
        if not ok:
            print("FAIL line %d" % idx, flush=True)
            failed += 1
            continue
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp3, "-af", TRIM,
                        "-ac", "1", "-ar", "24000", wav], check=True)
        print("line %02d %.2fs" % (idx, dur(wav)), flush=True)
        made += 1
        if n < len(mine) - 1:
            time.sleep(a.gap)

    print("shard %d/%d: made=%d skipped=%d failed=%d" % (a.shard, a.shards, made, skipped, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
