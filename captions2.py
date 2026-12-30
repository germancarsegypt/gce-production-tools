# -*- coding: utf-8 -*-
"""كابشن داخل نص الكارت: الكلمة اللي بتتقال دلوقتي ذهبي، والباقي أسود."""
import csv
import os

import card_title as CT

LEAD = 0.4
GAP = 0.8
TAIL = 0.4
GOLD = "{\\c&H1F6990&}"
INK = "{\\c&H272C30&}"


def ass_time(t):
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h:d}:{m:02d}:{s:05.2f}"


def build(vo_dir, cards, out_path, font="Noto Sans Arabic"):
    """cards: list of dicts فيها title/num/sub/chip وكمان مفاتيح lay (size, lines, lead, span)."""
    words = list(csv.DictReader(open(os.path.join(vo_dir, "words.csv"), encoding="utf-8-sig")))
    durs = list(csv.DictReader(open(os.path.join(vo_dir, "durations.csv"), encoding="utf-8-sig")))
    col = "dur_s" if "dur_s" in durs[0] else "duration_s"
    lines = sorted(int(r["line"]) for r in durs)
    start, t = {}, LEAD
    for k, ln in enumerate(lines):
        start[ln] = t
        d = float(next(r[col] for r in durs if int(r["line"]) == ln))
        t += d + (TAIL if k == len(lines) - 1 else GAP)

    by_line = {}
    for w in words:
        by_line.setdefault(int(w["line"]), []).append(w)

    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: T,{font},120,&H001F6990,&H00272C30,&H00272C30,&H00FFFFFF,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    for i, c in enumerate(cards, 1):
        ln = i
        if ln not in start or not c["title"]:
            continue
        size, tl, lead, span = c["lay"]
        has_extra = bool(c["num"] or c["sub"] or c["chip"])
        y0 = 150 + (330 if c["num"] else 200)
        ytop = y0 + max(0, (span - lead * len(tl)) // 2)
        ws = by_line.get(ln, [])
        t_start = start[ln]
        t_end = t_start + (float(next(r[col] for r in durs if int(r["line"]) == ln)))
        # طبقة ٠: العنوان كامل طول السطر
        for j, line_txt in enumerate(tl):
            yc = int(ytop + lead * j + size * 0.62)
            ev.append(f"Dialogue: 0,{ass_time(t_start)},{ass_time(t_end)},T,,0,0,0,,"
                      f"{{\\fs{size}\\pos(960,{yc})}}{line_txt}")
        # طبقة ١: كاريوكي — الكلمة بتتحوّل ذهبي وهي بتتقال
        for j, line_txt in enumerate(tl):
            toks = line_txt.split()
            wts = [max(1, len(CT.norm(tk))) for tk in toks]
            tot = sum(wts)
            span_t = t_end - t_start
            parts = []
            for k, tk in enumerate(toks):
                cs = int(round(span_t * wts[k] / tot * 100))
                parts.append("{\\k%d}%s" % (max(4, cs), tk))
            yc = int(ytop + lead * j + size * 0.62)
            txt = " ".join(parts)
            ev.append(f"Dialogue: 1,{ass_time(t_start)},{ass_time(t_end)},T,,0,0,0,,"
                      f"{{\\fs{size}\\pos(960,{yc})}}{txt}")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(ev) + "\n")
    return len(ev)
