#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""توليد فويس أوفر لشريحة من أسطر حلقة.

⚠️ الصوت هنا **edge-tts (Microsoft)** — `ar-EG-ShakirNeural` — وده **مش صوت القناة
المعتمد** (achird). achird بيتولّد عند main بس. أي حلقة تتنشر بالصوت ده هتختلف عن
الحلقات اللي فاتت، فالملف ده للاختبار وللأسطر التجريبية، مش للإنتاج.

    python3 scripts/vo_shard.py --lines packs/ep97/lines_vo.txt --out out/ep97 \
        --shard 0 --shards 4 [--voice ar-EG-ShakirNeural] [--rate +22%]

كل تشغيل بياخد شريحة أسطر (0..shards-1). لو شغّلت نفس الأمر على ٤ أجهزة/أجنداء
في نفس الوقت، كل واحد بياخد ربع الأسطر من IP مختلف، والـthrottle بتاع Edge بيتفك.

التوازي: بيتولّد بمكتبة edge_tts نفسها (مش CLI لكل سطر) وبـ--conc 3 افتراضيًا.
كل نداء CLI بيفتح websocket ومصافحة TLS من الأول. محليًا: سطر واحد = ١.٠ ثانية،
و٤١ سطر بـconc=3 = **٣٨.٤ ثانية** (كانت ~٣٠ دقيقة بالسيريال). conc=8 بيتحظر فورًا.

الاحتياطات:
- التشكيل بيتشال قبل التوليد (Edge بيقفل الاتصال على أي سطر فيه تشكيل).
- سطر موجود وأكبر من ٤٠ كيلو = متخطّى (resume آمن).
- ٤ محاولات: وقفة ٦٠ ثانية بعد أول فشل، وبعدها ٢٠ و٤٠.
"""
import argparse
import asyncio
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lines_io  # noqa: E402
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


async def synth(voice, rate, text, mp3, timeout=90):
    """توليد سطر بمكتبة edge_tts نفسها، مش بعملية CLI لكل سطر.

    كل نداء CLI بيفتح اتصال websocket جديد + مصافحة TLS من الأول. محليًا ده ~٠.٣ ثانية،
    وعلى الـrunner كان ~٤٠ ثانية للسطر الواحد. المكتبة بتشيل تكلفة العملية، والتوازي
    المحدود بيشيل باقي المصافحات — من غير ما نفتح ٨ اتصالات مرة واحدة (ده بيتحظر).
    """
    import edge_tts
    try:
        await asyncio.wait_for(
            edge_tts.Communicate(text, voice, rate=rate).save(mp3), timeout=timeout)
    except Exception:
        return False
    return os.path.exists(mp3) and os.path.getsize(mp3) > 1000


async def one_line(idx, text, a, ep, sem, stats):
    wav = os.path.join(a.out, "ep%s_l%02d.wav" % (ep, idx))
    if os.path.exists(wav) and os.path.getsize(wav) > 40000:
        stats["skipped"] += 1
        return
    clean = re.sub(r"\s+", " ", DIAC.sub("", text)).strip()
    mp3 = os.path.join("/tmp", "vo_%02d_%d.mp3" % (idx, os.getpid()))
    async with sem:
        ok = False
        for attempt in range(4):
            if attempt:
                await asyncio.sleep(60 if attempt == 1 else 20 * attempt)
            if await synth(a.voice, a.rate, clean, mp3):
                ok = True
                break
        if not ok:
            print("FAIL line %d" % idx, flush=True)
            stats["failed"] += 1
            return
        await asyncio.to_thread(subprocess.run,
                                ["ffmpeg", "-v", "error", "-y", "-i", mp3, "-af", TRIM,
                                 "-ac", "1", "-ar", "24000", wav], check=True)
        print("line %02d %.2fs" % (idx, dur(wav)), flush=True)
        stats["made"] += 1
        if a.gap:
            await asyncio.sleep(a.gap)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--shards", type=int, required=True)
    ap.add_argument("--voice", default="ar-EG-ShakirNeural")
    ap.add_argument("--rate", default="+22%")
    ap.add_argument("--ep", default="")
    ap.add_argument("--gap", type=float, default=2.0,
                    help="وقفة بعد كل سطر داخل الشريحة (الافتراضي ٢ بدل ٥.٥)")
    ap.add_argument("--conc", type=int, default=3,
                    help="أسطر متوازية في نفس العملية. ٨ بتحظر، ٣ آمنة (اتقاس)")
    ap.add_argument("--renumber", action="store_true",
                    help="اسمح بالترقيم الجديد حتى لو فيه wav بأرقام قديمة (بيزح الصوت)")
    a = ap.parse_args()

    ep = a.ep or re.sub(r"\D", "", os.path.dirname(os.path.abspath(a.lines))) or "0"
    # العناوين (`== s166 ...`) مش سطور كلام: بتتشال قبل الترقيم من مكان واحد
    # (lines_io). قبل كده كانت بتتصوّر صوت وبتزح ترقيم السطور.
    lines = lines_io.read_lines(a.lines)
    warn = lines_io.guard_renumber(a.lines, a.out, ep, force=a.renumber)
    if warn:
        print(warn, file=sys.stderr); raise SystemExit(2)
    mine = [(i, t) for i, t in enumerate(lines, 1) if (i - 1) % a.shards == a.shard]
    os.makedirs(a.out, exist_ok=True)

    print("الصوت: edge-tts %s (مش achird — صوت القناة المعتمد)" % a.voice, flush=True)
    sem = asyncio.Semaphore(max(1, a.conc))
    stats = {"made": 0, "skipped": 0, "failed": 0}
    t0 = time.time()

    async def run_all():
        await asyncio.gather(*[one_line(i, t, a, ep, sem, stats) for i, t in mine])

    asyncio.run(run_all())

    print("shard %d/%d: made=%d skipped=%d failed=%d in %.1fs (conc=%d gap=%.1f)" % (
        a.shard, a.shards, stats["made"], stats["skipped"], stats["failed"],
        time.time() - t0, a.conc, a.gap))
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
