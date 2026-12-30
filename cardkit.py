# -*- coding: utf-8 -*-
"""دوال رسم الكروت المشتركة — كل حلقات الـfline بتاخد منها.

قاعدة Mohamed (٢٨/١٢): الصورة **بتغطي** مساحة الصورة (cover) مش بتتحط جوّاها (contain)،
والصورة بتفضل بتباينها الكامل — التغميق سكرم موضعي تحت الكارت بس.
"""
from PIL import Image, ImageDraw, ImageEnhance

# مقاس بوكس الصورة في render_short.py: IMG_X, IMG_Y, IMG_W, IMG_H = 40, 420, 1000, 1150
BOX_W, BOX_H = 1000, 1150


def cover(im, w, h):
    """الصورة تملأ w×h بالكامل — قص من الوسط، مفيش أي شريط."""
    r = max(w / im.width, h / im.height)
    im = im.resize((max(w, int(im.width * r + 0.5)), max(h, int(im.height * r + 0.5))),
                   Image.LANCZOS)
    x = (im.width - w) // 2
    y = (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def photo_canvas(bg, w, h, panel, scrim=16, scrim_alpha=70):
    """خلفية الكارت: صورة حقيقية بتباينها الكامل + سكرم موضعي تحت البانل."""
    im = cover(Image.open(bg).convert("RGB"), w, h)
    # الأب رفض «الصور الباهتة»: مفيش غسلة، وفوق كده تعزيز تشبع خفيف يخليها حيّة
    im = ImageEnhance.Color(im).enhance(1.55)
    im = ImageEnhance.Contrast(im).enhance(1.06)
    d = ImageDraw.Draw(im, "RGBA")
    x0, y0, x1, y1 = panel
    d.rounded_rectangle((x0 - scrim, y0 - scrim, x1 + scrim, y1 + scrim),
                        radius=34, fill=(20, 28, 36, scrim_alpha))
    return im, d
