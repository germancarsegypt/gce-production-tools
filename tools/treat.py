# -*- coding: utf-8 -*-
"""treat — معالجة صور عربيات هواة لمستوى القناة.

المكوّنات:
  crop      قص بإحداثيات بكسل من الأصل
  inpaint   شيل حاجة (عمود/عربية تانية) بـ cv2.inpaint
  redact    طمّس نمرة أو لافتة (بلور داخل مستطيل بتدرّج)
  grade     تدرّج سينمائي (تباين · غاما ترفع الظل · دفء · نقطة سودة)
  vignette  فينييت على الأطراف

الاستخدام من سكربت:
  from treat import Pipeline
  Pipeline(src).crop(...).inpaint(...).redact(...).run(dst)
"""
import numpy as np
import cv2
from PIL import Image

W, H = 1920, 1080


def _pil(a):
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def cover(im, w=W, h=H):
    r = max(w / im.width, h / im.height)
    im = im.resize((max(1, int(im.width * r + 0.5)), max(1, int(im.height * r + 0.5))), Image.LANCZOS)
    x = (im.width - w) // 2
    y = (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def inpaint(im, box, radius=18):
    """box = (l,t,r,b) بإحداثيات الصورة الحالية."""
    a = np.asarray(im).copy()
    l, t, r, b = [int(v) for v in box]
    mask = np.zeros(a.shape[:2], np.uint8)
    mask[t:b, l:r] = 255
    out = cv2.inpaint(cv2.cvtColor(a, cv2.COLOR_RGB2BGR), mask, radius, cv2.INPAINT_TELEA)
    return Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))


def redact(im, box, radius=14, feather=6):
    """بلور داخل المستطيل بتدرّج على الحدود."""
    a = np.asarray(im).astype(np.float32)
    bl = np.asarray(im.filter(__import__("PIL.ImageFilter", fromlist=["x"]).GaussianBlur(radius))).astype(np.float32)
    h, w = a.shape[:2]
    m = np.zeros((h, w), np.float32)
    l, t, r, b = [int(v) for v in box]
    m[max(0, t):min(h, b), max(0, l):min(w, r)] = 1.0
    m = cv2.GaussianBlur(m, (0, 0), feather)
    m = np.clip(m, 0, 1)[..., None]
    return _pil(a * (1 - m) + bl * m)


def grade(im, contrast=1.12, warm=(1.045, 1.005, 0.955), gamma=0.94, lift=0.015):
    a = np.asarray(im).astype(np.float32) / 255.0
    a = 0.5 + (a - 0.5) * contrast
    a = np.clip(a, 0, 1) ** gamma
    a[..., 0] *= warm[0]
    a[..., 1] *= warm[1]
    a[..., 2] *= warm[2]
    a = a * (1 - lift) + lift
    return _pil(a * 255)


def vignette(im, s=0.30):
    w, h = im.size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx - w / 2) / (w * 0.62)) ** 2 + ((yy - h / 2) / (h * 0.62)) ** 2)
    m = np.clip(1 - s * np.clip(d - 0.55, 0, None) ** 1.6, 0, 1)
    return _pil(np.asarray(im).astype(np.float32) * m[..., None])


def process(src, dst, crop=None, inpaints=(), redacts=(), vig=0.32, before=None):
    im = Image.open(src).convert("RGB")
    if before:
        cover(im).save(before, quality=95)
    if crop:
        im = im.crop(tuple(int(v) for v in crop))
    for box in inpaints:
        im = inpaint(im, box)
    for box in redacts:
        im = redact(im, box)
    out = cover(im)
    out = grade(out)
    out = vignette(out, vig)
    out.save(dst, quality=95)
    return out.size


def plate(im, box, color=(216,216,212)):
    """طمس اللوحة بلون مسطح (لوحة فاضية) مش بلور."""
    from PIL import ImageDraw, ImageFilter
    x1,y1,x2,y2=[int(v) for v in box]
    im=im.copy()
    lay=Image.new("RGB",(x2-x1,y2-y1),color)
    im.paste(lay,(x1,y1))
    d=ImageDraw.Draw(im)
    d.rectangle([x1,y1,x2-1,y2-1],outline=tuple(max(0,c-26) for c in color),width=2)
    return im.filter(ImageFilter.GaussianBlur(0.6))
