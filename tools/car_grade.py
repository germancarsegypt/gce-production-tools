#!/usr/bin/env python3
"""معالجة صور عربيات هواة عشان تبان بمستوى القناة.

أربع خطوات (طلب الـparent ٢٣ ديسمبر):
  ١) قص قريب على العربية
  ٢) تدرّج سينمائي (غامق · تباين أعلى · ألوان أدفأ)
  ٣) فينييت خفيف على الأطراف
  ٤) بلور خفيف للخلفية (قناع بيضاوي مركزي)

الاستخدام:
  python3 car_grade.py in.jpg out.jpg [--crop L,T,R,B] [--no-blur]
"""
import argparse
import sys

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

W, H = 1920, 1080


def cover(im, w, h):
    r = max(w / im.width, h / im.height)
    im = im.resize((max(1, int(im.width * r + 0.5)), max(1, int(im.height * r + 0.5))), Image.LANCZOS)
    x = (im.width - w) // 2
    y = (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def grade(im):
    """تباين أعلى · ألوان أدفأ · غامق شوية."""
    im = ImageEnhance.Contrast(im).enhance(1.14)
    im = ImageEnhance.Color(im).enhance(1.08)
    im = ImageEnhance.Brightness(im).enhance(0.96)
    a = np.asarray(im).astype(np.float32)
    a[..., 0] *= 1.045   # أحمر أعلى
    a[..., 1] *= 1.005
    a[..., 2] *= 0.955   # أزرق أقل → دفء
    # منحنى S خفيف: يغمّق الغامق ويفتّح الفاتح
    x = a / 255.0
    x = np.clip(x, 0, 1)
    x = x * x * (3 - 2 * x) * 0.35 + x * 0.65
    return Image.fromarray(np.clip(x * 255, 0, 255).astype(np.uint8))


def vignette(im, strength=0.30):
    w, h = im.size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w / 2, h / 2
    d = np.sqrt(((xx - cx) / (w * 0.62)) ** 2 + ((yy - cy) / (h * 0.62)) ** 2)
    m = np.clip(1.0 - strength * np.clip(d - 0.55, 0, None) ** 1.6, 0.0, 1.0)
    a = np.asarray(im).astype(np.float32) * m[..., None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def bokeh(im, rx=0.46, ry=0.40, radius=9):
    """بلور خارج بيضاوي مركزي، بتدرّج ناعم على الحدود."""
    w, h = im.size
    blurred = im.filter(ImageFilter.GaussianBlur(radius))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx - w / 2) / (w * rx)) ** 2 + ((yy - h / 2) / (h * ry)) ** 2)
    # ٠ جوه البيضاوي (حاد) → ١ بره (مبلور)
    m = np.clip((d - 0.72) / 0.45, 0, 1)
    m = m * m * (3 - 2 * m)
    a = np.asarray(im).astype(np.float32)
    b = np.asarray(blurred).astype(np.float32)
    out = a * (1 - m[..., None]) + b * m[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--crop", default="", help="L,T,R,B كنسب ٠–١ من الأصل")
    ap.add_argument("--no-blur", action="store_true")
    ap.add_argument("--out-size", default=f"{W}x{H}")
    a = ap.parse_args()

    im = Image.open(a.src).convert("RGB")
    if a.crop:
        l, t, r, b = [float(v) for v in a.crop.split(",")]
        im = im.crop((int(l * im.width), int(t * im.height),
                      int(r * im.width), int(b * im.height)))
    ow, oh = [int(v) for v in a.out_size.lower().split("x")]
    im = cover(im, ow, oh)
    im = grade(im)
    if not a.no_blur:
        im = bokeh(im)
    im = vignette(im)
    im.save(a.dst, quality=95)
    print(f"{a.dst} {im.size[0]}x{im.size[1]}")


if __name__ == "__main__":
    sys.exit(main())
