# -*- coding: utf-8 -*-
"""يحوّل كليب القرص ال٣دي لغامق القناة: لوح أفتح جوه الكارت + rim light + أرقام أوف-وايت."""
import glob, os, subprocess, sys
import numpy as np
from PIL import Image, ImageFilter

SRC = "/tmp/disc_frames"
OUT = "/workspace/gce/assets/disc_dark"
NAVY = np.array([26.0, 29.0, 34.0])   # 1a1d22
GAMMA = 2.15
DISC_BOX = (666, 178, 1257, 688)      # x0,y0,x1,y1 اللوح الرمادي جوه الكليب
RIM = np.array([255.0, 250.0, 236.0])


def blur(mask, r):
    im = Image.fromarray((np.clip(mask, 0, 1) * 255).astype("uint8"))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(r))).astype(float) / 255.0


def process(path):
    a = np.asarray(Image.open(path).convert("RGB")).astype(float)
    x = np.clip(a / 255.0, 0, 1)
    y = 255.0 * (x ** GAMMA)
    # ميل بسيط للكحلي
    y = y * np.array([0.97, 0.99, 1.03])
    y = y + (NAVY - 32.0)
    # rim light من تدرّج السطوع
    L = y.mean(axis=2)
    gy, gx = np.gradient(L)
    g = np.hypot(gx, gy)
    rim = np.clip((g - 6.0) / 26.0, 0, 1)
    rim = np.maximum(rim, blur(rim, 2) * 0.55)
    rim = blur(rim, 0.8)
    for c in range(3):
        y[:, :, c] = y[:, :, c] + rim * RIM[c] * 0.85
    # الأرقام: الذهبي -> أوف-وايت مع ظل خفيف
    gold = ((a[:, :, 0] - a[:, :, 2]) > 55) & (a[:, :, 0] > 95) & (a[:, :, 1] > 60)
    if gold.any():
        sh = np.asarray(Image.fromarray((gold * 255).astype("uint8"))
                        .filter(ImageFilter.MaxFilter(3))
                        .filter(ImageFilter.GaussianBlur(2))).astype(float) / 255.0
        sh = np.roll(sh, 2, axis=0) * (1 - gold)
        for c in range(3):
            y[:, :, c] = y[:, :, c] * (1 - 0.45 * sh)
        white = np.array([244.0, 243.0, 238.0])
        for c in range(3):
            y[:, :, c] = np.where(gold, white[c], y[:, :, c])
    return Image.fromarray(np.clip(y, 0, 255).astype("uint8"))


def main():
    os.makedirs(OUT, exist_ok=True)
    fs = sorted(glob.glob(os.path.join(SRC, "f*.png")))
    only = sys.argv[1] if len(sys.argv) > 1 else None
    if only:
        im = process(only)
        im.save("/tmp/disc_preview.png")
        im.crop((640, 216, 1271, 690)).resize((540, 405)).save("/tmp/disc_preview_crop.png")
        print("preview ok")
        return
    for i, f in enumerate(fs, 1):
        process(f).save(os.path.join(OUT, os.path.basename(f)))
    print("frames", len(fs))


if __name__ == "__main__":
    main()
