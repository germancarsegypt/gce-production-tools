# -*- coding: utf-8 -*-
"""كارت بعنوان ملوّن كلمة بكلمة — صور PIL لكل حالة، بعدين فيديو بالتوقيت."""
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

try:
    from card_fonts import path_for
except ImportError:
    def path_for(_t):
        return "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf"

import card_title as CT

W, H = 1920, 1080
CREAM = (246, 240, 228)
INK = (48, 44, 39)
GOLD = (144, 105, 31)
WHITE = (255, 255, 255)
FPS = 30


def draw_card(kicker, title, sub, num, chip, gold_idx=None, out=None, style="big"):
    """كل الستايلات بقت في card_styles؛ دي واجهة متوافقة مع الكود القديم."""
    import card_styles as CS
    return CS.draw(style, kicker, title, sub, num, chip, gold_idx=gold_idx, out=out)


def _draw_card_big(kicker, title, sub, num, chip, gold_idx=None, out=None):
    """gold_idx: مجموعة أرقام الكلمات اللي تتلوّن ذهبي (على مستوى كل سطور العنوان)."""
    img = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(img, "RGBA")
    x0, y0, x1, y1 = 110, 150, 1810, 880
    d.rounded_rectangle([x0 + 8, y0 + 14, x1 + 8, y1 + 14], radius=46, fill=(232, 224, 208))
    d.rounded_rectangle([x0, y0, x1, y1], radius=46, fill=WHITE, outline=(233, 225, 211), width=4)
    if kicker:
        d.text(((x0 + x1) // 2, y0 + 105), kicker, font=CT.af(62), fill=GOLD, anchor="ma")
    if num:
        d.text(((x0 + x1) // 2, y0 + 210), num, font=CT.af(150), fill=GOLD, anchor="ma")
    size, lines, lead, span = CT.layout(title, bool(num or sub or chip)) if title else (120, [], 158, 300)
    if title:
        f = CT.af(size)
        y = y0 + (330 if num else 200) + max(0, (span - lead * len(lines)) // 2)
        gi = 0
        for ln in lines:
            # نرسم الكلمة كلمة عشان نلوّن اللي عايزينه
            total_w = d.textlength(ln, font=f)
            x = (x0 + x1) // 2 - total_w / 2
            for tk in ln.split():
                tw = d.textlength(tk + " ", font=f)
                col = GOLD if gold_idx and gi in gold_idx else INK
                d.text((x, y), tk, font=f, fill=col, anchor="la")
                x += tw
                gi += 1
            y += lead
    if sub:
        d.text(((x0 + x1) // 2, y1 - 150), sub, font=CT.af(58), fill=GOLD, anchor="mm")
    if chip:
        bw = d.textlength(chip, font=CT.af(54)) + 90
        d.rounded_rectangle([(x0 + x1) // 2 - bw // 2, y1 - 130, (x0 + x1) // 2 + bw // 2,
                             y1 - 40], radius=24, outline=GOLD, width=4)
        d.text(((x0 + x1) // 2, y1 - 85), chip, font=CT.af(54), fill=GOLD, anchor="mm")
    lg = Image.open(CT.LOGO).convert("RGBA")
    lw = 150
    lh = int(lg.height * lw / lg.width)
    img.paste(lg.resize((lw, lh)), (70, 940), lg.resize((lw, lh)))
    if out:
        img.save(out)
    return img


def shot_from_states(states, out, tmpdir):
    """states: [(png, seconds), ...] -> mp4 بطول مجموع المدد (concat filter)."""
    args = []
    for p, d in states:
        args += ["-loop", "1", "-t", "%.3f" % d, "-i", p]
    n = len(states)
    fc = "".join("[%d]fps=30,scale=1920:1080,setsar=1,setpts=PTS-STARTPTS[v%d];" % (i, i)
                 for i in range(n))
    dur_tot = sum(d for _, d in states)
    fc += "".join("[v%d]" % i for i in range(n)) + "concat=n=%d:v=1:a=0[vc];" % n
    fc += ("[vc]zoompan=z='min(1.0+0.03*on/%d,1.03)':x='iw/2-(iw/zoom/2)':"
           "y='ih/2-(ih/zoom/2)':d=1:s=1920x1080:fps=30,"
           "fade=t=in:st=0:d=0.25:color=0xF6F0E4,"
           "fade=t=out:st=%.3f:d=0.25:color=0xF6F0E4[v]"
           % (max(2, int(round(dur_tot * 30))), max(0.0, dur_tot - 0.25)))
    part = out + ".part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + args +
                   ["-filter_complex", fc, "-map", "[v]", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", part],
                   check=True)
    os.replace(part, out)
