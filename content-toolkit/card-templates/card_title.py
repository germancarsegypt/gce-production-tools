# -*- coding: utf-8 -*-
"""كارت من غير العنوان (خلفية) + حساب مكان العنوان، عشان العنوان يتكتب في ASS ويلوّن كلمة بكلمة."""
import os

from PIL import Image, ImageDraw, ImageFont

try:
    from card_fonts import path_for
except ImportError:
    def path_for(_t):
        return "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf"

W, H = 1920, 1080
CREAM = (246, 240, 228)
INK = (48, 44, 39)
GOLD = (144, 105, 31)
WHITE = (255, 255, 255)
FB = "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf"
LOGO = os.environ.get("GCE_LOGO", "assets/logo_black.png")


def af(s, text=None):
    return ImageFont.truetype(path_for(text) if text else FB, s)


def wrap(d, text, font, maxw):
    words = text.split()
    lines, cur = [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if d.textlength(t, font=font) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def layout(title, has_extra):
    """نفس حساب الكارت الأصلي: حجم الخط، السطور، وأول سطر."""
    img = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = 110, 150, 1810, 880
    maxw = x1 - x0 - 400
    size = 120
    limit = y1 - y0 - (430 if has_extra else 330)
    while size > 52:
        f = af(size)
        lines = wrap(d, title, f, maxw)
        if len(lines) <= 3 and size * 1.32 * len(lines) <= limit:
            break
        size -= 6
    while size > 64:
        f = af(size)
        lines = wrap(d, title, f, maxw)
        if len(lines) < 2 or len(lines[-1].split()) >= 2:
            break
        size -= 8
    f = af(size)
    lines = wrap(d, title, f, maxw)
    lead = int(size * 1.32)
    span = y1 - y0 - (430 if has_extra else 300)
    return size, lines, lead, span


def base(path, kicker=None, num=None, sub=None, chip=None):
    img = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(img, "RGBA")
    x0, y0, x1, y1 = 110, 150, 1810, 880
    d.rounded_rectangle([x0 + 8, y0 + 14, x1 + 8, y1 + 14], radius=46, fill=(232, 224, 208))
    d.rounded_rectangle([x0, y0, x1, y1], radius=46, fill=WHITE, outline=(233, 225, 211), width=4)
    if kicker:
        d.text(((x0 + x1) // 2, y0 + 105), kicker, font=af(62), fill=GOLD, anchor="ma")
    if num:
        d.text(((x0 + x1) // 2, y0 + 210), num, font=af(150), fill=GOLD, anchor="ma")
    if sub:
        d.text(((x0 + x1) // 2, y1 - 150), sub, font=af(58), fill=GOLD, anchor="mm")
    if chip:
        bw = d.textlength(chip, font=af(54)) + 90
        d.rounded_rectangle([(x0 + x1) // 2 - bw // 2, y1 - 130, (x0 + x1) // 2 + bw // 2,
                             y1 - 40], radius=24, outline=GOLD, width=4)
        d.text(((x0 + x1) // 2, y1 - 85), chip, font=af(54), fill=GOLD, anchor="mm")
    lg = Image.open(LOGO).convert("RGBA")
    lw = 150
    lh = int(lg.height * lw / lg.width)
    img.paste(lg.resize((lw, lh)), (70, 940), lg.resize((lw, lh)))
    img.save(path)


def strip_tashkeel(t):
    marks = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0670\u0653\u0654\u0655"
    return "".join(c for c in t if c not in marks)


def norm(t):
    t = strip_tashkeel(t)
    return t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").strip("،.:!؟ ")
