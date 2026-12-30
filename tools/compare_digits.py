# -*- coding: utf-8 -*-
"""compare_digits — يقرا الرقم في صورة قبل وبعد التحسين ويقارن. لو اتغير أو اتألّف = فشل.

  python3 tools/compare_digits.py before.png after.png [--expect 204] [--json]

الطريقة: بيدوّر على أوضح صندوق أرقام في «قبل» بـtesseract TSV، يقصّه بهامش،
ويقص نفس المكان من «بعد» (بنسبة المقاس لو الصورتين مختلفين في العرض)،
ويقارن قراءة القصتين. ده بيمنع ضجيج OCR في باقي الصورة من إنه يقلب النتيجة.

rc=0  نفس الرقم
rc=3  الرقم اتغير (الأداة بتخترع)
rc=4  مفيش أرقام مقروءة في «قبل» — الاختبار مش صالح
"""
import csv
import io
import json
import os
import subprocess
import sys
import tempfile

import cv2

# باك اللغة العربية: tesseract المسطّب مفيهوش ara، والباك في /workspace/tessdata.
# من غير السطرين دول أي استدعاء -l ara بيرجع فاضي (أو خطأ) والحكم بيطلع غلط.
_TD = "/workspace/tessdata"
if os.path.isdir(_TD):
    os.environ.setdefault("TESSDATA_PREFIX", _TD)



def ocr(path, psm=7, whitelist="0123456789"):
    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as fh:
        out = fh.name
    cmd = ["tesseract", path, out[:-4], "--psm", str(psm)]
    if whitelist:
        cmd += ["-c", "tessedit_char_whitelist=" + whitelist]
    subprocess.run(cmd, capture_output=True)
    try:
        with open(out, encoding="utf-8", errors="replace") as fh:
            return "".join(ch for ch in fh.read() if ch.isdigit())
    finally:
        try:
            os.unlink(out)
        except OSError:
            pass


def find_digit_box(path):
    """أكبر صندوق فيه ٣ أرقام على الأقل"""
    r = subprocess.run(["tesseract", path, "stdout", "--psm", "11", "tsv"],
                       capture_output=True, text=True)
    best = None
    for row in csv.DictReader(io.StringIO(r.stdout), delimiter="\t"):
        t = (row.get("text") or "").strip()
        if sum(c.isdigit() for c in t) < 2:
            continue
        try:
            x, y = int(row["left"]), int(row["top"])
            w, h = int(row["width"]), int(row["height"])
        except (KeyError, ValueError):
            continue
        if w < 8 or h < 8:
            continue
        area = w * h
        if best is None or area > best[4]:
            best = (x, y, w, h, area, t)
    return best


def crop(img, x, y, w, h, pad_frac=0.35):
    H, W = img.shape[:2]
    px, py = int(w * pad_frac) + 4, int(h * pad_frac) + 4
    x0, y0 = max(0, x - px), max(0, y - py)
    x1, y1 = min(W, x + w + px), min(H, y + h + py)
    return img[y0:y1, x0:x1]


def best_read(img):
    best = ""
    for psm in (7, 8, 6, 13):
        d = ocr_arr(img, psm)
        if len(d) > len(best):
            best = d
    return best


def ocr_arr(img, psm):
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as fh:
        p = fh.name
    cv2.imwrite(p, img)
    try:
        return ocr(p, psm)
    finally:
        try:
            os.unlink(p)
        except OSError:
            pass


def main(argv):
    if len(argv) < 3:
        sys.stderr.write(__doc__)
        return 64
    before_p, after_p = argv[1], argv[2]
    expect = argv[argv.index("--expect") + 1] if "--expect" in argv else None
    as_json = "--json" in argv
    b_img = cv2.imread(before_p)
    a_img = cv2.imread(after_p)
    if b_img is None or a_img is None:
        sys.stderr.write("مش قادر أقرا صورة\n")
        return 2
    box = find_digit_box(before_p)
    if box is None:
        res = {"ok": False, "rc": 4, "reason": "مفيش صندوق أرقام في «قبل»",
               "before": None, "after": None}
        print(json.dumps(res, ensure_ascii=False, indent=1) if as_json else
              "FAIL: مفيش أرقام مقروءة في «قبل» — الاختبار مش صالح")
        return 4
    x, y, w, h = box[:4]
    b_read = best_read(crop(b_img, x, y, w, h))
    # نفس المكان في «بعد» بنسبة العرض
    sx = a_img.shape[1] / b_img.shape[1]
    sy = a_img.shape[0] / b_img.shape[0]
    a_read = best_read(crop(a_img, int(x * sx), int(y * sy), int(w * sx), int(h * sy)))
    ok = bool(b_read) and a_read == b_read
    res = {"ok": ok, "rc": 0 if ok else 3, "box": [x, y, w, h], "scale": [round(sx, 3), round(sy, 3)],
           "before": b_read, "after": a_read, "expect": expect}
    if not b_read:
        res["rc"] = 4
        res["reason"] = "القص في «قبل» مش مقروء"
    elif not ok:
        res["reason"] = "الرقم اتغير بعد المعالجة — الأداة بتخترع"
    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print("قص  : %s" % (res["box"],))
        print("قبل : %r" % b_read)
        print("بعد : %r" % a_read)
        if expect:
            print("متوقع: %r" % expect)
        print(("PASS: الرقم زي ما هو" if ok else "FAIL: %s" % res.get("reason")))
    return res["rc"]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
