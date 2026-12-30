# -*- coding: utf-8 -*-
"""رندر حلقة شورتس بصوت خارجي: تصميم → صوت → رندر → loudnorm → mux.

    python3 build_vo.py <ep> <vo_dir> <tempo> <out_name>
مثال: python3 build_vo.py s84 /downloads/vo_achird/gce_vo_out/s84 1.12 s84_achird_x112
"""
import csv, glob, json, os, re, shutil, subprocess, sys

LEAD, GAP, TAIL, PAD = 0.4, 0.6, 0.4, 0.35
G = "/workspace/gce"


def dur(p):
    o = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", p], capture_output=True, text=True).stdout.strip()
    try:
        return float(o)
    except ValueError:
        return 0.0


def main(ep, vodir, tempo, outname):
    base = os.path.join(G, "fline", ep)
    # ١) رجّع التصميم المعتمد لو موجود
    for cand in ("beats_approved.csv",):
        src = os.path.join(base, cand)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(base, "beats.csv"))
            break
    beats = list(csv.DictReader(open(os.path.join(base, "beats.csv"), encoding="utf-8-sig")))
    wavs = {}
    for i in range(1, len(beats) + 1):
        hit = sorted(glob.glob(os.path.join(vodir, "l%02d.wav" % i))) or \
              sorted(glob.glob(os.path.join(vodir, "*_l%02d.wav" % i)))
        if not hit:
            raise SystemExit("ناقص l%02d.wav في %s" % (i, vodir))
        wavs[i] = hit[0]
    for i, b in enumerate(beats, 1):
        vd = dur(wavs[i]) / tempo
        b["dur_s"] = str(round(max(float(b["dur_s"]), vd + PAD), 2))
    keys = list(beats[0].keys())
    with open(os.path.join(base, "beats.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(beats)
    # ٢) رندر الفيديو
    subprocess.run(["python3", os.path.join(G, "render_short.py"), "fline/" + ep],
                   cwd=G, check=True, capture_output=True, text=True)
    vid = os.path.join(G, "%s_short.mp4" % ep)
    # ٣) التراك
    total = LEAD + sum(float(b["dur_s"]) for b in beats) + GAP * (len(beats) - 1) + TAIL
    ins, t = [], LEAD
    for i, b in enumerate(beats, 1):
        ins.append((t + 0.10, wavs[i]))
        t += float(b["dur_s"]) + GAP
    inputs = ["-f", "lavfi", "-t", "%.2f" % total, "-i", "anullsrc=r=24000:cl=mono"]
    for _, p in ins:
        inputs += ["-i", p]
    fc, labels = [], ["[0:a]"]
    for k, (st, _) in enumerate(ins, 1):
        pre = ("atempo=%.3f," % tempo) if abs(tempo - 1.0) > 1e-6 else ""
        fc.append("[%d:a]%sadelay=%d|%d[a%d]" % (k, pre, int(st * 1000), int(st * 1000), k))
        labels.append("[a%d]" % k)
    fc.append("%samix=inputs=%d:normalize=0:duration=longest[out]" % ("".join(labels), len(labels)))
    raw = "/tmp/%s_%s_vo.wav" % (ep, outname)
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + inputs + ["-filter_complex", ";".join(fc),
                   "-map", "[out]", "-ac", "1", "-ar", "24000", raw], check=True)
    p = subprocess.run(["ffmpeg", "-v", "info", "-i", raw, "-af",
                        "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr, re.S)
    j = json.loads(m.group(0))
    ln = ("loudnorm=I=-16:TP=-1.5:LRA=11:measured_I=%s:measured_TP=%s:measured_LRA=%s:"
          "measured_thresh=%s:offset=%s:linear=true" %
          (j["input_i"], j["input_tp"], j["input_lra"], j["input_thresh"], j["target_offset"]))
    out = os.path.join(G, "queue_short", "%s.mp4" % outname)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", vid, "-i", raw, "-af", ln,
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", out], check=True)
    print("OUT %s  dur %.2f  cards %d  tempo %.2f" % (out, dur(out), len(beats), tempo))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4])
