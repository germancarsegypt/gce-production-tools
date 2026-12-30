# -*- coding: utf-8 -*-
"""طمس لوحات الأرقام قبل الرندر.

    python3 blur_plate.py <src_dir> <out_dir> [--verify]

- بيدوّر على اللوحة بمصنّف OpenCV، ويطمسها بـGaussian مع هامش.
- بيكتب plates.csv: file, found, blurred, boxes.
- --verify: يعيد الفحص على المخرَج ويتأكد إن مفيش لوحة اتقريت تاني.
"""
import csv
import os
import sys

import cv2
import numpy as np

CASC_PATH = os.path.join(cv2.data.haarcascades, "haarcascade_russian_plate_number.xml")
CASC = cv2.CascadeClassifier(CASC_PATH)
DET_W = 1400
NEIGH = 5  # نفحص على عرض مصغّر وبعدين نكبّر الإحداثيات


def detect(bgr):
    h, w = bgr.shape[:2]
    s = min(1.0, DET_W / float(w))
    small = cv2.resize(bgr, (int(w * s), int(h * s))) if s < 1.0 else bgr
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    boxes = []
    for sf in (1.05, 1.10, 1.15):
        r = CASC.detectMultiScale(gray, scaleFactor=sf, minNeighbors=NEIGH, minSize=(30, 8))
        boxes += [tuple(int(v / s) for v in b) for b in r]
    out = []
    for b in boxes:
        x, y, bw, bh = b
        if not any(abs(x - c[0]) < bw and abs(y - c[1]) < bh for c in out):
            out.append(b)
    return out


def blur(bgr, boxes):
    out = bgr.copy()
    H, W = out.shape[:2]
    for x, y, bw, bh in boxes:
        pad = int(0.18 * max(bw, bh))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(W, x + bw + pad), min(H, y + bh + pad)
        roi = out[y0:y1, x0:x1]
        if roi.size == 0:
            continue
        k = max(9, (min(roi.shape[:2]) // 2) * 2 + 1)
        out[y0:y1, x0:x1] = cv2.GaussianBlur(roi, (k, k), 0)
    return out


def manual_boxes(spec, fn, shape):
    """لوحات المصنّف ما لقهاش — إحداثيات نسبية من manual.json: {"file.jpg": [[x0,y0,x1,y1]]}"""
    H, W = shape[:2]
    out = []
    for x0, y0, x1, y1 in spec.get(fn, []):
        out.append((int(x0 * W), int(y0 * H), int((x1 - x0) * W), int((y1 - y0) * H)))
    return out


def main():
    src, dst = sys.argv[1], sys.argv[2]
    verify = "--verify" in sys.argv
    global NEIGH
    if "--neighbors" in sys.argv:
        NEIGH = int(sys.argv[sys.argv.index("--neighbors") + 1])
    spec = {}
    if "--manual" in sys.argv:
        import json
        spec = json.load(open(sys.argv[sys.argv.index("--manual") + 1], encoding="utf-8"))
    os.makedirs(dst, exist_ok=True)
    rows = []
    for fn in sorted(os.listdir(src)):
        if not fn.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        img = cv2.imread(os.path.join(src, fn), cv2.IMREAD_COLOR)
        if img is None:
            continue
        boxes = detect(img) + manual_boxes(spec, fn, img.shape)
        out = blur(img, boxes) if (boxes and not verify) else img
        cv2.imwrite(os.path.join(dst, fn), out, [cv2.IMWRITE_JPEG_QUALITY, 95])
        rows.append({"file": fn, "found": len(boxes), "blurred": int(bool(boxes) and not verify),
                     "boxes": " ".join("%d,%d,%d,%d" % b for b in boxes)})
    with open(os.path.join(dst, "plates.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["file", "found", "blurred", "boxes"])
        w.writeheader()
        w.writerows(rows)
    tot = sum(r["found"] for r in rows)
    print("files %d | لوحات %d | اطمست %d" % (len(rows), tot, sum(r["blurred"] for r in rows)))


if __name__ == "__main__":
    main()
