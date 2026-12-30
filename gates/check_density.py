#!/usr/bin/env python3
"""الكثافة: نسبة بكسلات الفريم اللي تختلف عن وسيط الإطار الخارجي (٣٠ بكسل) بأكتر من ١٢/٢٥٥.

الاستخدام:
    python3 check-density.py frame.png
    python3 check-density.py /path/to/frames/          # كل png/jpg في المجلد
    python3 check-density.py frame.png other.png ...

الخروج: 0 لو كل الفريمات ≥ ٥٠٪، و1 لو فيه فريم مرفوض.
"""
import os
import sys
import glob

import numpy as np
from PIL import Image

THRESH = 12      # فرق السطوع عن الوسيط
BORDER = 30      # عرض الإطار الخارجي المرجعي بالبكسل
MIN = 50.0       # الحد المقبول
# تخطيط v6 (١٩٢٠×١٠٨٠): عمود نص على أرضية تصميم غامقة + نافذة صورة. أرضية التصميم
# نفس لون الحد فبتتحسب «فاضية»، والفريم المصمم بيقع ٤٤–٤٩٪. الحد لـv6 = ٤٠٪،
# والفريم الفاضي فعلاً بيقرب من صفر فبيفضل يفشل.
MIN_V6 = 40.0
EXTS = ("*.png", "*.jpg", "*.jpeg", "*.PNG", "*.JPG")


def density(path):
    im = np.asarray(Image.open(path).convert("L")).astype(float)
    edge = np.concatenate([im[:BORDER].ravel(), im[-BORDER:].ravel(),
                           im[:, :BORDER].ravel(), im[:, -BORDER:].ravel()])
    return (np.abs(im - np.median(edge)) > THRESH).mean() * 100.0


def expand(args):
    out = []
    for a in args:
        if os.path.isdir(a):
            for e in EXTS:
                out += sorted(glob.glob(os.path.join(a, e)))
        elif os.path.isfile(a):
            out.append(a)
        else:
            print("مش موجود: %s" % a, file=sys.stderr)
            return None
    return out




# نافذة الصورة في تخطيط v6 — نفس إحداثيات check_card_bg
V6_IMG = (822, 141, 1872, 1062)


def _element_std(path):
    """تباين نافذة الصورة: صورة/رسمة حقيقية = تباين عالي، أرضية فاضية = قريب من صفر."""
    from PIL import Image as _I
    g = _I.open(path).convert("L")
    px = g.load()
    x0, y0, x1, y1 = V6_IMG
    vals = []
    for y in range(y0, min(y1, g.size[1]), max(1, (y1 - y0) // 90)):
        for x in range(x0, min(x1, g.size[0]), max(1, (x1 - x0) // 90)):
            vals.append(px[x, y])
    if not vals:
        return 0.0
    m = sum(vals) / float(len(vals))
    return (sum((v - m) ** 2 for v in vals) / float(len(vals))) ** 0.5

def main(args):
    paths = expand(args)
    if not paths:
        print("مفيش فريمات للقياس", file=sys.stderr)
        return 2
    bad = 0
    for p in paths:
        d = density(p)
        try:
            _sz = Image.open(p).size
        except Exception:
            _sz = (0, 0)
        _min = MIN_V6 if _sz == (1920, 1080) else MIN
        ok = d >= _min
        # شرط مستقل: لازم فيه عنصر فعلي (صورة/رسمة) في نافذة الصورة، مش أرضية بس.
        # نسبة البكسلات لوحدها ممكن تعدّي فريم فيه أرضية + نص وخلاص.
        if _sz == (1920, 1080):
            _el = _element_std(p)
            if _el < 12.0:
                ok = False
                print("%-44s %5.1f%%  FAIL — مفيش عنصر في نافذة الصورة (تباين %.1f)"
                      % (os.path.basename(p), d, _el))
                bad += 1
                continue
        bad += 0 if ok else 1
        print("%-44s %5.1f%%  %s (الحد %.0f)" % (os.path.basename(p), d,
                                                 "PASS" if ok else "FAIL", _min))
    print("-- %d/%d مقبول" % (len(paths) - bad, len(paths)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
