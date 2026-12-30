# -*- coding: utf-8 -*-
"""VO بـ edge-tts حسب مواصفات الـparent (٢٣ ديسمبر ١٠:٣٨ م).

ENGINE edge-tts · VOICE ar-EG-ShakirNeural · RATE +22% · WAV mono 24000Hz
RETRY ٣ محاولات ٢/٨/٣٠ ث · RESUME: ملف موجود وأكبر من ٤٠ كيلو → تخطّى
TRIM إجباري · دفعات ١٢ سطر وبعدها وقفة ٦٠ ث (Edge بيحظر بعد ~٢٠ سطر)

    python3 vo_gen.py <pack_dir> <vo_dir>
"""
import asyncio, csv, os, re, subprocess, sys, time

DIAC = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED]")


def clean(t):
    """التشكيل بيكسر edge-tts (بيقفل الاتصال) — بنجرّده قبل التوليد."""
    return re.sub(r"\s+", " ", DIAC.sub("", t)).strip()

VOICE = "ar-EG-ShakirNeural"
RATE = "+22%"
RETRIES = [1, 3, 8]
BATCH = 12
PAUSE = 60
TRIM = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05:"
        "stop_periods=-1:stop_threshold=-45dB:stop_silence=0.20")


def dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", p], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def trim(src, dst):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af", TRIM,
                    "-ac", "1", "-ar", "24000", dst], check=True)


def synth_cli(text, mp3):
    """edge-tts CLI لكل سطر — المكتبة بتقع على نفس الاتصال، الـCLI ثابت."""
    exe = os.path.expanduser("~/.local/bin/edge-tts")
    for attempt in range(4):
        if attempt:
            time.sleep(RETRIES[attempt - 1])
        r = subprocess.run([exe, "--voice", VOICE, "--rate=" + RATE,
                            "--text", text, "--write-media", mp3],
                           capture_output=True, text=True, timeout=60)
        if os.path.exists(mp3) and os.path.getsize(mp3) > 1000:
            return True
    return False


def main():
    pack, outdir = sys.argv[1], sys.argv[2]
    lines = [l.strip() for l in open(os.path.join(pack, "lines_vo.txt"), encoding="utf-8") if l.strip()]
    num = "".join(ch for ch in os.path.basename(pack.rstrip("/")) if ch.isdigit())
    os.makedirs(outdir, exist_ok=True)
    t0 = time.time()
    chars = 0
    todo = []
    for i, text in enumerate(lines, 1):
        wav = os.path.join(outdir, "ep%s_l%02d.wav" % (num, i))
        if os.path.exists(wav) and os.path.getsize(wav) > 40000:
            continue
        todo.append((i, clean(text), os.path.join("/tmp", "vo_%s_%02d.mp3" % (num, i))))
        chars += len(text)
    print("todo %d سطر · %d حرف" % (len(todo), chars), flush=True)
    failed = []
    for k, (i, text, mp3) in enumerate(todo, 1):
        wav = os.path.join(outdir, "ep%s_l%02d.wav" % (num, i))
        if synth_cli(text, mp3):
            try:
                trim(mp3, wav)
                print("%02d %.2fs" % (i, dur(wav)), flush=True)
            except Exception as e:
                print("trim fail L%d %s" % (i, e), flush=True)
                failed.append(i)
        else:
            failed.append(i)
            print("%02d FAILED" % i, flush=True)
        if k % 10 == 0 and k < len(todo):
            print("  وقفة %d ث..." % PAUSE, flush=True)
            time.sleep(PAUSE)
        else:
            time.sleep(1.0)
    rows = []
    for i in range(1, len(lines) + 1):
        wav = os.path.join(outdir, "ep%s_l%02d.wav" % (num, i))
        mp3 = os.path.join("/tmp", "vo_%s_%02d.mp3" % (num, i))
        if not (os.path.exists(wav) and os.path.getsize(wav) > 40000) and os.path.exists(mp3):
            try:
                trim(mp3, wav)
            except Exception as e:
                print("trim fail L%d %s" % (i, e))
        if os.path.exists(wav) and dur(wav) > 0.3:
            rows.append((i, round(dur(wav), 3)))
        elif i not in failed:
            failed.append(i)
    with open(os.path.join(outdir, "durations.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["line", "dur_s"])
        w.writerows(rows)
    if failed:
        open(os.path.join(outdir, "vo_failed.txt"), "w").write("\n".join(str(x) for x in sorted(failed)))
    el = time.time() - t0
    print("DONE %d/%d · %.1f ث صوت · توليد %.1f ث · %.3f ث/حرف"
          % (len(rows), len(lines), sum(r[1] for r in rows), el, el / max(1, chars)), flush=True)


if __name__ == "__main__":
    main()
