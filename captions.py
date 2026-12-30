# -*- coding: utf-8 -*-
"""يبني ملف ASS للكابشن كلمة بكلمة من words.csv + durations.csv."""
import csv
import os

LEAD = 0.4
GAP = 0.8
TAIL = 0.4


def ass_time(t):
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h:d}:{m:02d}:{s:05.2f}"


def build(vo_dir, out_path, font="Noto Sans Arabic"):
    words = list(csv.DictReader(open(os.path.join(vo_dir, "words.csv"), encoding="utf-8-sig")))
    durs = list(csv.DictReader(open(os.path.join(vo_dir, "durations.csv"), encoding="utf-8-sig")))
    col = "dur_s" if "dur_s" in durs[0] else "duration_s"
    lines = sorted(int(r["line"]) for r in durs)
    start = {}
    t = LEAD
    for k, ln in enumerate(lines):
        start[ln] = t
        d = float(next(r[col] for r in durs if int(r["line"]) == ln))
        t += d + (TAIL if k == len(lines) - 1 else GAP)

    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},84,&H00272C30,&H00272C30,&H00E4F0F6,&H00E4F0F6,-1,0,0,0,100,100,0,0,3,14,0,2,140,140,64,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    by_line = {}
    for w in words:
        by_line.setdefault(int(w["line"]), []).append(w)
    ev = []
    GOLD = "{\\c&H1F6990&}"
    INK = "{\\c&H272C30&}"
    for ln, ws in by_line.items():
        off = start.get(ln, 0.0)
        for i, w in enumerate(ws):
            a = off + float(w["start"])
            b = off + float(w["end"])
            nxt = [x["word"] for x in ws[i + 1:i + 3]]
            cur = w["word"].replace("{", "").replace("}", "")
            txt = GOLD + cur + INK + (" " + " ".join(nxt) if nxt else "")
            ev.append(f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Cap,,0,0,0,,{txt}")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(ev) + "\n")
    return len(ev), t


if __name__ == "__main__":
    import sys
    n, total = build(sys.argv[1], sys.argv[2])
    print("events", n, "total", round(total, 2))
