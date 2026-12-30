# -*- coding: utf-8 -*-
"""خمس ستايلات كارت: big · keyword · quote · car · badge."""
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


def fit_size(d, text, maxw, maxlines, start, floor, maxh):
    size = start
    while size > floor:
        f = af(size, text)
        lines = wrap(d, text, f, maxw)
        if len(lines) <= maxlines and size * 1.3 * len(lines) <= maxh:
            break
        size -= 6
    return size, wrap(d, text, af(size, text), maxw)


def draw_words(d, x_center, y_top, lines, size, gold_idx=None):
    """يرسم سطور العنوان كلمة كلمة عشان نلوّن كلمة واحدة.

    ترتيب الرسم من الشمال لليمين، فبنرسم التوكنز بالعكس عشان أول كلمة
    منطقيًا تطلع على اليمين (ترتيب عربي صح). gold_idx على التوكنز المنطقي.
    """
    f = af(size, ' '.join(lines))
    lead = int(size * 1.3)
    gi = 0
    for ln in lines:
        toks = ln.split()
        widths = [d.textlength(t + " ", font=f) for t in toks]
        x = x_center - sum(widths) / 2
        for k in range(len(toks) - 1, -1, -1):
            col = GOLD if gold_idx and (gi + k) in gold_idx else INK
            d.text((x, y_top), toks[k], font=f, fill=col, anchor="la")
            x += widths[k]
        gi += len(toks)
        y_top += lead
    return y_top


def logo(img):
    lg = Image.open(LOGO).convert("RGBA")
    lw = 150
    lh = int(lg.height * lw / lg.width)
    img.paste(lg.resize((lw, lh)), (70, 940), lg.resize((lw, lh)))


def base(panel=True, box=(110, 150, 1810, 880)):
    img = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(img, "RGBA")
    if panel:
        x0, y0, x1, y1 = box
        d.rounded_rectangle([x0 + 8, y0 + 14, x1 + 8, y1 + 14], radius=46, fill=(232, 224, 208))
        d.rounded_rectangle([x0, y0, x1, y1], radius=46, fill=WHITE,
                            outline=(233, 225, 211), width=4)
    return img, d


def draw(style, kicker, title, sub=None, num=None, chip=None, gold_idx=None, out=None):
    if style == "keyword":
        img, d = base(True)
        x0, y0, x1, y1 = 110, 150, 1810, 880
        top = y0
        if kicker:
            # الكيكر فوق العنوان — كان بيتبلع قبل كده (٢٧/١٢)
            d.text(((x0 + x1) // 2, y0 + 105), kicker, font=af(62, kicker), fill=GOLD, anchor="ma")
            top = y0 + 170
        size, lines = fit_size(d, title, x1 - x0 - 260, 2, 180, 84, y1 - top - 240)
        lead = int(size * 1.3)
        y = top + ((y1 - top) - lead * len(lines)) // 2
        draw_words(d, (x0 + x1) // 2, y, lines, size, gold_idx)

    elif style == "quote":
        img, d = base(False)
        x0, y0, x1, y1 = 300, 250, 1620, 800
        d.rounded_rectangle([x0, y0, x1, y1], radius=40, fill=WHITE, outline=GOLD, width=6)
        size, lines = fit_size(d, title, x1 - x0 - 160, 3, 96, 54, y1 - y0 - 140)
        lead = int(size * 1.35)
        y = y0 + ((y1 - y0) - lead * len(lines)) // 2
        draw_words(d, (x0 + x1) // 2, y, lines, size, gold_idx)
        if kicker:
            d.text(((x0 + x1) // 2, y0 - 78), kicker, font=af(52, kicker), fill=GOLD, anchor="mm")

    elif style == "car":
        img, d = base(False)
        cx0, cy0, cx1, cy1 = 800, 170, 1815, 905
        d.rounded_rectangle([cx0 + 8, cy0 + 12, cx1 + 8, cy1 + 12], radius=44,
                            fill=(232, 224, 208, 150))
        d.rounded_rectangle([cx0, cy0, cx1, cy1], radius=44, fill=(255, 255, 255, 242),
                            outline=(233, 225, 211), width=4)
        xr = (cx0 + cx1) // 2
        size, lines = fit_size(d, title, cx1 - cx0 - 150, 3, 104, 58, 600)
        lead = int(size * 1.3)
        y = 300 + max(0, (560 - lead * len(lines)) // 2)
        draw_words(d, xr, y, lines, size, gold_idx)
        if kicker:
            d.text((xr, 240), kicker, font=af(56, kicker), fill=GOLD, anchor="ma")

    elif style == "badge":
        img, d = base(True)
        x0, y0, x1, y1 = 110, 150, 1810, 880
        txt = chip or num or kicker or ""
        if txt:
            f = af(96, title)
            bw = d.textlength(txt, font=f) + 150
            cy = y0 + 190
            d.rounded_rectangle([(x0 + x1) // 2 - bw // 2, cy - 80, (x0 + x1) // 2 + bw // 2,
                                 cy + 80], radius=40, outline=GOLD, width=6)
            d.text(((x0 + x1) // 2, cy), txt, font=f, fill=GOLD, anchor="mm")
        size, lines = fit_size(d, title, x1 - x0 - 360, 3, 96, 54, 380)
        lead = int(size * 1.3)
        y = y0 + 330 + max(0, (380 - lead * len(lines)) // 2)
        draw_words(d, (x0 + x1) // 2, y, lines, size, gold_idx)
        if sub and sub != (chip or num or ""):
            d.text(((x0 + x1) // 2, y1 - 110), sub, font=af(56, sub), fill=GOLD, anchor="mm")

    else:  # big
        img, d = base(True)
        x0, y0, x1, y1 = 110, 150, 1810, 880
        if kicker:
            d.text(((x0 + x1) // 2, y0 + 105), kicker, font=af(62, kicker), fill=GOLD, anchor="ma")
        has_extra = bool(num or sub or chip)
        size, lines = fit_size(d, title, x1 - x0 - 400, 3, 120, 52, y1 - y0 - 330)
        lead = int(size * 1.32)
        y = y0 + (330 if num else 200) + max(0, ((y1 - y0 - (430 if has_extra else 300))
                                                - lead * len(lines)) // 2)
        draw_words(d, (x0 + x1) // 2, y, lines, size, gold_idx)
        if num:
            d.text(((x0 + x1) // 2, y0 + 210), num, font=af(150, num), fill=GOLD, anchor="ma")
        if sub:
            d.text(((x0 + x1) // 2, y1 - 150), sub, font=af(58, sub), fill=GOLD, anchor="mm")
        if chip:
            bw = d.textlength(chip, font=af(54, chip)) + 90
            d.rounded_rectangle([(x0 + x1) // 2 - bw // 2, y1 - 130, (x0 + x1) // 2 + bw // 2,
                                 y1 - 40], radius=24, outline=GOLD, width=4)
            d.text(((x0 + x1) // 2, y1 - 85), chip, font=af(54, chip), fill=GOLD, anchor="mm")

    logo(img)
    if out:
        img.save(out)
    return img
