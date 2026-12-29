#!/usr/bin/env python3
"""Cut silent gaps out of a video (auto-editor replacement; auto-editor's binary needs GLIBC 2.38).

  python3 silence_cut.py --in video.mp4 --out video_cut.mp4 [--db -40] [--min-silence 0.35] [--pad 0.08]
"""
import argparse, re, subprocess, tempfile, os, sys

def detect(path, db, min_sil):
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path,
                        "-af", f"silencedetect=n={db}dB:d={min_sil}", "-f", "null", "-"],
                       capture_output=True, text=True)
    txt = p.stderr
    dur = float(re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", txt).group(0).split("Duration: ")[1].replace(":", "")) if False else None
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", txt)
    total = int(m.group(1))*3600 + int(m.group(2))*60 + float(m.group(3))
    starts = [float(x) for x in re.findall(r"silence_start: (-?\d+\.?\d*)", txt)]
    ends = [float(x) for x in re.findall(r"silence_end: (-?\d+\.?\d*)", txt)]
    sil = list(zip(starts, ends + [total] * (len(starts) - len(ends))))
    keep, cur = [], 0.0
    for s, e in sil:
        if s > cur:
            keep.append((cur, s))
        cur = max(cur, e)
    if cur < total:
        keep.append((cur, total))
    return total, sil, keep

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--db", type=float, default=-40)
    ap.add_argument("--min-silence", type=float, default=0.35)
    ap.add_argument("--pad", type=float, default=0.08, help="keep this much of the gap on each side")
    a = ap.parse_args()

    total, sil, keep = detect(a.inp, a.db, a.min_silence)
    keep = [(max(0, s - a.pad), min(total, e + a.pad)) for s, e in keep]
    print("duration %.2fs | %d silent gaps | %d kept segments" % (total, len(sil), len(keep)))
    tmp = tempfile.mkdtemp()
    parts = []
    for i, (s, e) in enumerate(keep):
        if e - s < 0.12:
            continue
        p = os.path.join(tmp, "p%03d.mp4" % i)
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", "%.3f" % s, "-to", "%.3f" % e,
                        "-i", a.inp, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", p], check=True)
        parts.append(p)
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join("file '%s'\n" % p for p in parts))
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                    "-i", lst, "-c", "copy", a.out], check=True)
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.out],
                         capture_output=True, text=True).stdout.strip()
    print("written %s (%.2fs, saved %.2fs)" % (a.out, float(out), total - float(out)))

if __name__ == "__main__":
    sys.exit(main())
