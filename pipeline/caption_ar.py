#!/usr/bin/env python3
"""Arabic word-by-word captions for vertical video (1080x1920), channel style.

Usage:
  python3 caption_ar.py --video in.mp4 --out out.mp4 [--model small] [--font "Noto Kufi Arabic"]
                        [--size 140] [--pos 55] [--color '&H0000C8FF']

Steps: extract 16k mono audio -> faster-whisper (word timestamps) -> ASS -> ffmpeg burn.
Requires: pip install faster-whisper ; ffmpeg built with libass ; an Arabic font (Noto Kufi Arabic).
"""
import argparse, json, os, subprocess, sys, tempfile

GATE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools')
sys.path.insert(0, GATE_DIR)
try:
    from caption_spellcheck import gate_texts, report_gate
except Exception:  # the gate is optional; it must never be the reason a render fails to start
    gate_texts = None

def ts(t):
    h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return "%d:%02d:%05.2f" % (h, m, s)

ASS_HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Word,{font},{size},{color},&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,5,60,60,{mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

def gate_segments(segments, label='transcript'):
    """Every word about to be burned has to pass the spell gate first."""
    if gate_texts is None:
        return True
    words = [w['w'] for seg in segments for w in seg.get('words', []) if w.get('w', '').strip()]
    problems = gate_texts(words)
    if problems:
        report_gate(problems, where=label)
        print('render stopped: fix the word above, or pass --no-spellcheck to override', file=sys.stderr)
        return False
    return True


def build_ass(segments, path, w=1080, h=1920, font="Noto Kufi Arabic", size=140, color="&H0000C8FF", mv=120):
    lines = [ASS_HEAD.format(w=w, h=h, font=font, size=size, color=color, mv=mv)]
    n = 0
    for seg in segments:
        for word in seg.get("words", []):
            txt = word["w"].strip()
            if not txt:
                continue
            n += 1
            lines.append("Dialogue: 0,%s,%s,Word,,0,0,0,,{\\fad(80,80)}%s" % (ts(word["s"]), ts(word["e"]), txt))
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return n

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="small")
    ap.add_argument("--font", default="Noto Kufi Arabic")
    ap.add_argument("--size", type=int, default=140)
    ap.add_argument("--color", default="&H0000C8FF", help="ASS &HAABBGGRR (default gold)")
    ap.add_argument("--marginv", type=int, default=120, help="bottom margin; keep clear of TikTok UI")
    ap.add_argument("--segs-json", default=None, help="reuse existing transcript instead of re-running whisper")
    ap.add_argument("--no-spellcheck", dest="no_spellcheck", action="store_true",
                    help="burn anyway; only for debugging, never for anything that ships")
    a = ap.parse_args()

    tmp = tempfile.mkdtemp(prefix="captions-")
    wav = os.path.join(tmp, "a.wav")

    if a.segs_json and os.path.exists(a.segs_json):
        segs = json.load(open(a.segs_json, encoding="utf-8"))
    else:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", a.video, "-ar", "16000", "-ac", "1", "-vn", wav], check=True)
        from faster_whisper import WhisperModel
        m = WhisperModel(a.model, device="cpu", compute_type="int8", cpu_threads=1)
        it, info = m.transcribe(wav, language="ar", word_timestamps=True, vad_filter=True, beam_size=5)
        segs = [{"start": s.start, "end": s.end, "text": s.text.strip(),
                 "words": [{"w": w.word, "s": w.start, "e": w.end} for w in (s.words or [])]} for s in it]
        json.dump(segs, open(os.path.join(tmp, "segs.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("transcript:", os.path.join(tmp, "segs.json"))

    if not a.no_spellcheck and not gate_segments(segs, label="transcript"):
        sys.exit(3)

    ass = os.path.join(tmp, "subs.ass")
    n = build_ass(segs, ass, font=a.font, size=a.size, color=a.color, mv=a.marginv)
    print("word events:", n)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", a.video, "-vf", "ass=%s" % ass,
                    "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", a.out], check=True)
    print("written:", a.out)

if __name__ == "__main__":
    sys.exit(main())
