# -*- coding: utf-8 -*-
"""Rebuild an episode's audio separately, then mux it onto the rendered video.

  python3 fix_audio.py ep7 105.40

Gate: I = -14.5 +-0.3 LUFS, TP <= -1.0 dBTP. loudnorm's linear mode kept
overshooting here, so this measures the finished mix with ebur128, applies the
exact gain, caps the peak with a limiter, then re-measures and corrects once.
"""
import json, os, re, subprocess, sys

ep = sys.argv[1]
total = float(sys.argv[2])
HERE = os.path.dirname(os.path.abspath(__file__))
BED = os.path.join(HERE, "assets", "music", "bed-quiet-engine-60s.wav")
voice = "voice/%s/voice.wav" % ep
raw = os.path.join(tempfile.mkdtemp(prefix="mix_"), "%s-mixraw.wav" % ep)
mix = os.path.join(os.path.dirname(raw), "%s-mix.wav" % ep)
mix2 = os.path.join(os.path.dirname(raw), "%s-mix2.wav" % ep)
vid = "out/%s-voice.mp4" % ep
tmpvid = "out/%s-video.mp4" % ep
TARGET, LIMIT = -14.5, 0.70   # -3.1 dBFS sample ceiling: AAC ringing overshoots a few dB
TP_MAX = -1.5   # main, 28 Dec: delivered true peak must be <= -1.5 dBTP

def dur(p):
    return subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                           "-of", "csv=p=0", p], capture_output=True, text=True).stdout.strip()

def measure(p):
    e = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", p,
                        "-filter_complex", "[0:a]ebur128=peak=true[a]", "-map", "[a]",
                        "-f", "null", "-"], capture_output=True, text=True).stderr
    i = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", e)[-1])
    tp = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", e)[-1])
    return i, tp

subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", voice, "-i", BED,
                "-filter_complex",
                "[0:a]aresample=48000,adelay=180|180,apad[v];"
                "[1:a]volume=0.12,afade=t=in:st=0:d=1.5,afade=t=out:st=%.2f:d=2.0[m];"
                "[v][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]" % max(0.0, total - 2.0),
                "-map", "[a]", "-ar", "48000", "-ac", "2", "-t", "%.3f" % total, raw], check=True)

i0, tp0 = measure(raw)
print("raw I %.1f  TP %.1f" % (i0, tp0))
# a leftover tmpvid means the mux would put NEW audio on the PREVIOUS video
if os.path.exists(tmpvid):
    os.remove(tmpvid)
if os.path.exists(vid):
    os.replace(vid, tmpvid)
# compress the crest a little so -14.5 LUFS and <= -1.0 dBTP can coexist, then
# normalise with a soft ceiling. Each pass measures the DELIVERED file.
COMP = "acompressor=threshold=-16dB:ratio=2.5:attack=8:release=120"
for attempt, limit in enumerate((0.85, 0.80, 0.75, 0.70, 0.64, 0.58)):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-af",
                    COMP + ",volume=0dB,alimiter=limit=%.2f:attack=5:release=50:level=disabled" % limit,
                    "-ar", "48000", "-ac", "2", "-t", "%.3f" % total, mix], check=True)
    i1, tp1 = measure(mix)
    gain = TARGET - i1
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", mix, "-af",
                    "volume=%.2fdB,alimiter=limit=%.2f:attack=5:release=50:level=disabled" % (gain, limit),
                    "-ar", "48000", "-ac", "2", "-t", "%.3f" % total, mix2], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", tmpvid, "-i", mix2,
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "160k", "-shortest", vid], check=True)
    i2, tp2 = measure(vid)
    print("  attempt %d limit %.2f -> final I %.1f LUFS  TP %.1f dBFS" % (attempt + 1, limit, i2, tp2))
    if abs(i2 - TARGET) <= 0.3 and tp2 <= TP_MAX:
        break
print("final I %.1f  TP %.1f  dur %s" % (*measure(vid), dur(vid)))
