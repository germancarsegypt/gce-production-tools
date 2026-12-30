# -*- coding: utf-8 -*-
"""revoice — يولّد سطر VO جديد بنفس الصوت ويقارن مدته بالأصل.

  python3 tools/revoice.py --dry                  # يقيس الأصول بس (مفيش شبكة)
  python3 tools/revoice.py                        # يولّد السطور الجاهزة
  python3 tools/revoice.py --ep s95 --line 16

المصدر: `fline/revoice_queue.csv` (episode · youtube_id · line · old_text · new_text · status).
الصوت: edge-tts · ar-EG-ShakirNeural · rate +22% — نفس `vo_gen.py` بالحرف.

قواعد:
- **فرق المدة ممنوع يعدّي ١٠٠ مللي في أي اتجاه** (rc=3). الأقصر بيسيب فراغ والأطول بيقطع.
- الملف الجديد بيتكتب جنب الأصلي باسم `<ep>_l<NN>_new.wav` — **الأصل ما بيتلمسش**.
"""
import argparse
import asyncio
import csv
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE = os.path.join(ROOT, "fline", "revoice_queue.csv")
VOICE = "ar-EG-ShakirNeural"
RATE = "+22%"
DIAC = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED]")
TRIM = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05:"
        "stop_periods=-1:stop_threshold=-45dB:stop_silence=0.20")
MAX_DELTA = 0.10           # ثانية — أي فرق (زيادة أو نقص) فوقه وقف، مش رندر


def clean(t):
    return re.sub(r"\s+", " ", DIAC.sub("", t)).strip()


def dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", p], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return -1.0


def find_old(ep, line):
    d = os.path.join(ROOT, "queue_v6", ep, "vo")
    _num = "".join(c for c in ep if c.isdigit())
    for cand in ("ep%s_l%02d.wav" % (_num, line), "%s_l%02d.wav" % (ep, line),
                 "%02d.wav" % line, "line_%03d.wav" % line, "%s_l%d.wav" % (ep, line)):
        p = os.path.join(d, cand)
        if os.path.exists(p):
            return p
    return None


async def gen(text, out_mp3):
    import edge_tts
    c = edge_tts.Communicate(clean(text), VOICE, rate=RATE)
    await c.save(out_mp3)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--ep")
    ap.add_argument("--line", type=int)
    a = ap.parse_args(argv[1:])
    rows = list(csv.DictReader(open(QUEUE, encoding="utf-8")))
    if a.ep:
        rows = [r for r in rows if r["episode"] == a.ep and
                (a.line is None or int(r["line"]) == a.line)]
    out = []
    rc = 0
    for r in rows:
        ep, line = r["episode"], int(r["line"])
        old_p = find_old(ep, line)
        old_d = dur(old_p) if old_p else -1.0
        item = {"episode": ep, "line": line, "old_file": old_p,
                "old_dur": round(old_d, 2) if old_d > 0 else None,
                "status": r.get("status", "")}
        if a.dry or "جاهزة" not in (r.get("status") or ""):
            item["action"] = "dry" if a.dry else "skipped"
            out.append(item)
            continue
        mp3 = "/tmp/revoice_%s_l%02d.mp3" % (ep, line)
        wav = os.path.join(ROOT, "queue_v6", ep, "vo", "ep%s_l%02d_new.wav" % (
        "".join(c for c in ep if c.isdigit()), line))
        try:
            asyncio.run(gen(r["new_text"], mp3))
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp3, "-af", TRIM,
                            "-ar", "24000", "-ac", "1", wav], check=True)
        except Exception as exc:
            item["action"] = "GEN_FAILED"
            item["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:120])
            rc = max(rc, 4)
            out.append(item)
            continue
        new_d = dur(wav)
        item.update({"new_file": wav, "new_dur": round(new_d, 2),
                     "growth": round(new_d - old_d, 2) if old_d > 0 else None})
        if old_d > 0 and abs(new_d - old_d) > MAX_DELTA:
            # الأقصر بيسيب فراغ، والأطول بيقطع أول كلمة من اللي بعده — الاتنين وقف
            item["action"] = "STOP_DURATION_MISMATCH"
            rc = max(rc, 3)
        else:
            item["action"] = "ok"
        out.append(item)
    with open("/tmp/revoice_report.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0].keys()) if out else ["episode"])
        w.writeheader()
        for i in out:
            w.writerow(i)
    for i in out:
        print(i)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
