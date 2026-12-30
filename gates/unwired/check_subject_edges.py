#!/usr/bin/env python3
"""بوابة حدود الموضوع: العربية كلها في الكادر، أو قصّة تفصيلية واضحة.

القاعدة:
  - عربية لامسة ناحية واحدة بس  -> FAIL (الحالة اللي بتبان غلط)
  - عربية لامسة ناحيتين أو أكتر ومغطية >٧٠٪ -> OK كتفصيلة
  - عربية مش لامسة أي ناحية -> OK (عربية كاملة)
"""
import sys, os
from PIL import Image
import numpy as np

def analyse(path, edge_frac=0.015, grad_thr=40, bg_tol=28):
    im = Image.open(path).convert("RGB")
    a = np.asarray(im).astype(np.int16)
    h, w, _ = a.shape
    g = np.abs(np.diff(a.mean(axis=2), axis=1))  # تدرّج أفقي
    gv = np.abs(np.diff(a.mean(axis=2), axis=0))
    bx = max(2, int(w * edge_frac)); by = max(2, int(h * edge_frac))
    sides = {
        "left":   (g[:, :bx] > grad_thr).mean(),
        "right":  (g[:, -bx:] > grad_thr).mean(),
        "top":    (gv[:by, :] > grad_thr).mean(),
        "bottom": (gv[-by:, :] > grad_thr).mean(),
    }
    # تغطية تقريبية: بكسل مختلف عن لون الحدود الغالب
    border = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]]).reshape(-1, 3)
    bg = np.median(border, axis=0)
    diff = np.abs(a - bg).sum(axis=2)
    coverage = (diff > bg_tol * 3).mean()
    touched = [s for s, v in sides.items() if v > 0.15]
    return touched, sides, float(coverage)

def verdict(path):
    touched, sides, cov = analyse(path)
    n = len(touched)
    if n <= 1 and touched:
        v = "FAIL"
        why = "الموضوع لامس ناحية واحدة بس (%s) — الحالة اللي بتبان قص" % touched[0]
    elif n >= 2 and cov >= 0.70:
        v = "OK-det"
        why = "قصّة تفصيلية: لامس %d نواحي (%s) وتغطية %.0f%%" % (n, "·".join(touched), cov * 100)
    elif n >= 2:
        v = "WARN"
        why = "لامس %d نواحي بس التغطية %.0f%% (<٧٠٪) — تفصيلة مش واضحة" % (n, cov * 100)
    else:
        v = "OK-full"
        why = "مفيش ناحية ملامسة — العربية كاملة"
    return v, why, sides, cov

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("الاستخدام: check_subject_edges.py <صورة> [<صورة> ...]"); sys.exit(2)
    bad = 0
    for p in sys.argv[1:]:
        v, why, sides, cov = verdict(p)
        print("%-4s %-26s %s" % (v, os.path.basename(p), why))
        if v == "FAIL":
            bad += 1
    print("\n-- %d من %d فشلوا" % (bad, len(sys.argv) - 1))
    sys.exit(1 if bad else 0)
