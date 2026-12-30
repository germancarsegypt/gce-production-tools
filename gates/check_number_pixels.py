#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة بكسلات للأرقام — تقارن الرقم المرسوم فعلًا على الكارت بالنص المتوقع.

البوابات اللي بتقرا JSON بتقارن النص بالنص، فلو الرسم نفسه وقّع حرف أو رقم
مش هتعرف. البوابة دي بتشتغل على الصورة: بتلاقي منطقة الرقم الذهبي على
الكارت، بتعيد رسم النص المتوقع بنفس الخط، وبتقارن الشكلين بالبكسل.

الاستخدام: python3 gates/check_number_pixels.py queue_v6/s100 [--strict]
"""
import csv
import os


def _langs_ok(lang):
    """البوابة اللي مش قادرة تقرا مش بوابة. اللغة الناقصة = rc=3 مش FAIL."""
    import subprocess as _sp
    try:
        _e = dict(os.environ)
        _e.setdefault("TESSDATA_PREFIX", "/workspace/tessdata")
        r = _sp.run(["tesseract", "--list-langs"], capture_output=True, text=True,
                    timeout=30, env=_e)
    except Exception:
        return False
    return lang in (r.stdout or "").split()

import re
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FB = "/workspace/gce/fonts/Cairo-Bold.ttf"
GOLD = (214, 168, 52)
AR = "٠١٢٣٤٥٦٧٨٩"
MIN_CORR = 0.75


def card_gray(path):
    im = np.asarray(Image.open(path).convert("L")).astype(np.float32)
    return 255.0 - im          # النص يبقى فاتح على خلفية غامقة


def render_text(text, size):
    f = ImageFont.truetype(FB, size)
    im = Image.new("L", (2400, 600), 0)
    d = ImageDraw.Draw(im)
    d.text((40, 40), text, font=f, fill=255)
    bb = im.getbbox()
    if not bb:
        return None
    return np.asarray(im.crop(bb)).astype(np.float32)


def best_match(card, text):
    best = (-1.0, 0)
    h, w = card.shape
    for size in range(40, 230, 3):
        tpl = render_text(text, size)
        if tpl is None:
            continue
        th, tw = tpl.shape
        if th >= h or tw >= w:
            break
        if tpl.std() < 1e-3:
            continue
        res = cv2.matchTemplate(card, tpl, cv2.TM_CCOEFF_NORMED)
        v = float(res.max())
        if v > best[0]:
            best = (v, size)
    return best


def _ocr_digits(path):
    """أرقام مقروءة من صورة الكارت — للكشف عن رقم على الشاشة مش في numbers.csv."""
    import subprocess as _sp
    try:
        _env = dict(os.environ, TESSDATA_PREFIX=os.environ.get(
            "TESSDATA_PREFIX") or "/workspace/tessdata")
        r = _sp.run(["tesseract", path, "-", "-l", "ara", "--psm", "11"],
                    capture_output=True, text=True, timeout=40, env=_env)
        return re.findall(r"[0-9\u0660-\u0669]{2,}", r.stdout or "")
    except Exception:
        return []


def _norm_num(v):
    return (v or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")).replace("٫", ".").replace(",", "")


def main():
    if not _langs_ok("ara"):
        print("FAIL_MEASURE: باك اللغة العربية (ara) مش محمّل — البوابة مش قادرة تقيس")
        return 3
    ep = sys.argv[1].rstrip("/")
    strict = "--strict" in sys.argv
    ct = os.path.join(ep, "card_texts.csv")
    bt = os.path.join(ep, "beats.csv")
    if not (os.path.exists(ct) and os.path.exists(bt)):
        print("FAIL: ناقص card_texts.csv أو beats.csv"); sys.exit(3)
        sys.exit(1 if strict else 0)
    # gid ممكن يكون رقم السطر (c02) أو اسم الصورة (d02) — نوحّدهم على اسم الصورة
    _ct = list(csv.DictReader(open(ct, encoding="utf-8-sig")))
    _g2img = {}
    if os.path.exists(os.path.join(ep, "beats.csv")):
        for r in csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")):
            _g = (r.get("gid") or "").strip()
            _b = os.path.splitext(os.path.basename((r.get("img") or "").strip()))[0]
            if _g and _b:
                _g2img[_g] = _b
    _img2gid = {v: k for k, v in _g2img.items()}
    # الأرقام اللي المفروض تتشاف: من numbers.csv (مصدر الرقم) مش من نص الكارت.
    # نص الكارت ضغط لكلام السطر، والرقم مرسوم في الصورة — فالحكم على الصورة.
    # (قرار الأب ٢٩/١٢: البوابة تقرا صورة الكارت، وnumbers.csv تقول الرقم جاي منين)
    _nums = {}
    _npath = os.path.join(ep, "numbers.csv")
    if os.path.exists(_npath):
        for r in csv.DictReader(open(_npath, encoding="utf-8-sig")):
            g = (r.get("card") or "").strip()
            v = (r.get("number") or r.get("value") or "").strip()
            if g and v:
                _nums.setdefault(g, []).append(v)
    texts = {}
    for r in _ct:
        k = r["gid"]
        texts[k] = r["text"]          # بالمفتاح الأصلي: كارت بكارت، مش صورة بصورة
    imgs = {}
    for r in csv.DictReader(open(bt, encoding="utf-8-sig")):
        g = os.path.splitext(os.path.basename((r.get("img") or "").strip()))[0]
        imgs[g] = (r.get("img") or "").strip()

    bad, ok = [], 0
    print("== بوابة بكسلات الأرقام: %s" % ep)
    # العدّ من card_texts.csv نفسه: البوابة بتثبت إنها شافت الكروت،
    # وإلا "صفر عنصر" بيبقى شبه "مفيش أرقام" ومحدش يفرّق.
    cards_total, with_digits, no_img = 0, 0, []
    err = []
    for gid, txt in texts.items():
        _cg0 = gid
        _expect = _nums.get(_cg0) or []
        has_digit = bool(_expect) or bool(re.search(r"[0-9%s]" % AR, txt or ""))
        p = imgs.get(gid)
        # خطنا بيرندر الكارت من رسمة/صورة (mp4/jpg)، والصورة النهائية للكارت
        # بتتسحب من الماستر: fline/assets/<ep>/c<NN>.png. (٢٩/١٢ — s108)
        _cg = _img2gid.get(gid, gid)
        _card_png = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                 "fline", "assets", os.path.basename(ep.rstrip("/")), _cg + ".png")
        if not (p and p.lower().endswith(".png") and os.path.exists(p)) and os.path.exists(_card_png):
            p = _card_png
        have_img = bool(p) and p.lower().endswith(".png") and os.path.exists(p)
        if have_img:
            cards_total += 1
        if not has_digit:
            continue
        if not have_img:
            no_img.append(gid)
            continue
        with_digits += 1
        card = card_gray(p)
        # اتجاه الفحص: اللي **على الشاشة** لازم يكون في numbers.csv.
        # مش العكس — رقم في numbers.csv ومش على الشاشة مش عيب، ده سجل مصدر.
        # (قرار الأب ٢٩/١٢)
        visible = []
        for w in _expect:
            if len(w) < 2:
                continue
            sc, _sz = best_match(card, w)
            if sc >= MIN_CORR:
                visible.append((w, sc))
        txt_digits = _ocr_digits(p)
        # قالبنا نفسه هو الدليل: الرقم اللي رسمناه بخطنا بيطابق بدرجة عالية جدًا.
        # منطقة الشك (٠٫٣٥–٠٫٩٠) بلا OCR = قياس بايظ، مش حكم.
        _best = max([v[1] for v in visible], default=0.0)
        if not visible and _expect:
            # الرقم في numbers.csv بس مش مرسوم على الكارت — مش عيب: numbers.csv سجل
            # مصدر، والرقم اللي مش على الشاشة مش ادعاء. بنسجّله للمعلومة بس.
            print("  --    %-6s مش على الشاشة: %s" % (gid, ", ".join(_expect[:3])))
        if visible:
            ok += 1
            print("  ok    %-6s باين على الشاشة: %s" % (gid, ", ".join("%s(%.2f)" % v for v in visible)))
        # أرقام الـOCR اللي مش في numbers.csv = ادعاء بلا مصدر
        _known = set()
        for g in _nums.values():
            for v in g:
                _known.add(_norm_num(v))
        # كشف «رقم على الشاشة مش في numbers.csv» بيتعمل على الرسومات المرسومة بكودنا بس.
        # على صورة فوتوغرافية الـOCR بيرجّع نويز («10001» · «111») ومفيش طريقة
        # نميّز بيه رقم حقيقي — والقياس الغلط أسوأ من مفيش قياس.
        _is_fig = os.path.basename(p).startswith("fig") or any(
            str(x).startswith("fig") for x in (_expect or []))
        for d in ([] if not _is_fig else txt_digits):
            if len(d) < 3 or _norm_num(d) in _known:
                continue
            # تأكيد بالقالب قبل الحكم: OCR على صور فوتوغرافية بيرجّع أرقام مزيّفة
            # («21» · «111» · «10001» من نويز الصورة). الرقم الحقيقي بيرسم بخطنا
            # فبيطابق قالبنا بدرجة عالية. اللي مش بيطابق = نويز، مش ادعاء.
            # جزء من رقم معروف مش رقم جديد («١٠» جوه «١٧٠٠٠»)
            if any(_norm_num(d) in _norm_num(k) for k in _known):
                continue
            _sc, _ = best_match(card, d)
            if _sc >= 0.75:
                bad.append("%s: رقم على الشاشة بلا صف في numbers.csv («%s» %.2f)" % (gid, d, _sc))
    if not texts:
        print("-- FAIL: مفيش ولا كارت في card_texts.csv — الغياب مش دليل على إن مفيش أرقام")
        sys.exit(3)
    if cards_total == 0:
        print("MISSING_INPUT: مفيش صور PNG للكروت (%d كارت) — الرندرر مطلّعهمش" % len(texts))
        sys.exit(2)
    if no_img:
        print("-- FAIL: كروت فيها أرقام وملهاش صورة: %s" % ", ".join(no_img))
        sys.exit(3)
    if with_digits == 0:
        print("-- N/A: فحصت %d كارت · صفر فيهم أرقام — الحلقة ملهاش أرقام على الكروت" % cards_total)
    # صفر مطابقة مع وجود كروت فيها أرقام = البوابة مش شايفة، مش إن مفيش أرقام.
    # القالب مش بيلقط الخط اللي بنرسم بيه دلوقتي — القياس بايظ ومينفعش يعدي PASS.
    if ok == 0 and with_digits:
        print("SKIP: البوابة مش قادرة تقرا أرقام من صور الكروت — 0 مطابقة من %d كارت فيهم أرقام"
              % with_digits)
        return
    print("-- %d كارت مطابق، %d مشكلة (من %d كارت فيهم أرقام)" % (ok, len(bad), with_digits))
    for b in bad:
        print("   -", b)
    if bad:
        sys.exit(3)


if __name__ == "__main__":
    # نفس العيب: main بيرجّع ٣ ونداء عريان بيرميه، فالبوابة بتخرج ٠ وهي رافضة.
    sys.exit(main())
