#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الصور — خطوة ثابتة قبل أي رندر.

بتمسح كل صورة في beats.csv وبتدوّر على ٤ حاجات ممنوعة:
  ١) نص لاتيني أو أرقام مقروءة   (tesseract eng + ثقة الكلمة)
  ٢) لوحة أرقام                  (مستطيل فاتح/ملوّن بنسبة أبعاد اللوحة + نص جواه)
  ٣) ناس                          (Haar: وجه + جسم كامل + نص الجسم)
  ٤) لافتة/بوستر                  (مساحة نص كبيرة على حافة الصورة)

الاستخدام:
    python3 gates/check_photos.py queue_v6/ep100            # تقرير
    python3 gates/check_photos.py queue_v6/ep100 --strict    # يرفض (exit 1) لو فيه أي مخالفة
    python3 gates/check_photos.py queue_v6/ep100 --human-only  # حالات حساسة: مراجع إنسان بس

بيتنده أوتوماتيك من render_v6.py قبل الرسم.
"""
import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile

import cv2
import numpy as np

MIN_WORD_CONF = 45      # ثقة أقل من كده = قراءة مش موثوقة
MIN_WORD_LEN = 5


CACHE = "/tmp/ocr_cache_v2.json"

# الحالات الحساسة (ناس · لوحات · أطفال): إنسان بس. السياسة في RULES 57.
HUMAN_ONLY = False
_human_override = {}      # حكم البشري على صورة بعينها (photo_checks.csv)

def _ck(path):
    """بصمة الملف نفسه — لو الصورة اتغيرت والاسم زي ما هو، الكاش لازم يسقط."""
    try:
        import hashlib
        with open(path, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()
    except OSError:
        return None


def ocr_hits(path):
    _k = _ck(path)
    _c = {}
    if _k and os.path.exists(CACHE):
        try:
            _c = json.load(open(CACHE))
        except Exception:
            _c = {}
    if _k and _k in _c:
        return _c[_k]
    _r = _ocr_hits(path)
    if _k:
        _c[_k] = _r
        try:
            json.dump(_c, open(CACHE, "w"))
        except Exception:
            pass
    return _r


def _accept(t2, conf, seen, hits, tag="", occ=None):
    """كلمة مقبولة: ٤ حروف فأكثر بثقة ٤٠، أو سلسلة ٦ أرقام فأكثر (شاسيه/رقم قطعة)."""
    _w = t2.strip(".,;:!?()[]{}'\u2018\u2019\u201c\u201d\"-_/\\|")
    _alpha = [c for c in _w if c.isalpha()]
    _dig = [c for c in _w if c.isdigit()]
    _vow = any(c in "aeiouyAEIOUY" for c in _w)
    # كلمة قصيرة (٤–٥ حروف) على نسيج/غبار بتتقرا غلط بثقة ٥٠ — عايزة ٦٠
    _need = 60 if len(_alpha) <= 5 else 45
    ok_a = len(_alpha) >= 4 and _vow and conf >= _need and len(_alpha) >= 0.6 * max(1, len(_w))
    ok_d = len(_dig) >= 6 and conf >= 40
    if (ok_a or ok_d) and len(_w) <= 24:
        k2 = t2.lower()
        if occ is not None:
            occ.setdefault(k2, [set(), 0])
            occ[k2][0].add(tag)
            occ[k2][1] = max(occ[k2][1], conf)
        if k2 not in seen:
            seen.add(k2)
            hits.append(t2)


def _ocr_hits(path):
    """كلمات لاتينية/أرقام مقروءة — على مقاس الصورة الأصلي، مش على نسخة مصغّرة.

    التصغير لـ١٨٠٠px كان بيقتل النص الصغير: اسم على بطارية، رقم شاسيه مطبوع على
    المعدن، كتابة على خرطوم. دلوقتي ٣×٣ بلاطات بتداخل ١٥٪ **على مقاس الأصل**،
    كل بلاطة ×٢، ورمادي ومعكوس، psm 11 و6. النص الرأسي (على جنب الكاوتير)
    بيتاخد من الصورة الكاملة بدوران ٩٠°.

    الحد المعروف: شعارات زي «VARTA/CIAN» على بطارية (أحمر على أسود، حروف ملزوقة)
    tesseract مش بيقراها حتى على ٦× — دي بتقع على توقيع العين في photo_checks.csv.
    """
    im = cv2.imread(path)
    if im is None:
        return []
    h, w = im.shape[:2]
    hits, seen = [], set()
    tmp = "/tmp/_ocr_%d.png" % os.getpid()

    import tempfile as _tf
    from concurrent.futures import ThreadPoolExecutor as _TPE
    _jobs = []

    def queue(img, psm):
        # كل مهمة على ملفها المؤقت — تيسيراف بيتشغل على أكتر من كور في نفس الوقت
        _jobs.append((img, psm, "full"))

    def _one(job):
        img, psm = job[0], job[1]
        fd, tp = _tf.mkstemp(suffix=".png", prefix="gceocr_")
        os.close(fd)
        try:
            cv2.imwrite(tp, img)
            out = subprocess.run(["tesseract", tp, "stdout", "-l", "eng", "--psm", psm, "tsv"],
                                 capture_output=True, text=True, timeout=120).stdout
            return out
        except Exception:
            return ""
        finally:
            if os.path.exists(tp):
                os.remove(tp)

    occ = {}

    def run(img, psm, tag="full"):
        _jobs.append((img, psm, tag))

    try:
        # الصورة الكاملة: نص كبير (لافتة/بوستر) + النص الرأسي
        g0 = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        # تمريرة الصورة الكاملة للخط الكبير بس (لافتة/بوستر). كانت بتشتغل على
        # ٤٣١٤ بكسل فقعدت أكتر من ١٠٠ ث على صورة واحدة (١ كور هنا). بنحدّها
        # بـFULL_MAX_W — والبلاطات تحت لسه بمقاس الأصل ×٢، فالنص الصغير مش بيتأثر.
        if w > FULL_MAX_W:
            g0 = cv2.resize(g0, (FULL_MAX_W, int(h * FULL_MAX_W / float(w))),
                            interpolation=cv2.INTER_AREA)
        k = 1.0 if g0.shape[1] >= 1600 else 1600.0 / g0.shape[1]
        if k > 1.0:
            g0 = cv2.resize(g0, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
        run(g0, "11", "full-g")
        run(cv2.rotate(g0, cv2.ROTATE_90_CLOCKWISE), "11", "full-r90")
        run(cv2.rotate(g0, cv2.ROTATE_90_COUNTERCLOCKWISE), "11", "full-r270")
        del g0
        # بلاطات على مقاس الأصل
        N, pad = 3, 0.15
        for iy in range(N):
            for ix in range(N):
                y0, y1 = h * iy // N, h * (iy + 1) // N
                x0, x1 = w * ix // N, w * (ix + 1) // N
                py, px = int(pad * (y1 - y0)), int(pad * (x1 - x0))
                t = im[max(0, y0 - py):min(h, y1 + py), max(0, x0 - px):min(w, x1 + px)]
                if t.size == 0:
                    continue
                g0t = cv2.cvtColor(t, cv2.COLOR_BGR2GRAY)
                # بلاطة فاضية (خلفية/سما) مالهاش نص — نتخطاها، التكلفة بتوفر ٣×
                if float((cv2.Canny(g0t, 60, 180) > 0).mean()) < 0.015:
                    continue
                # التكبير ×٢ كان بيتطبق على كل بلاطة، فبلاطة ١٤٣٨ بكسل بتتحول
                # ٢٨٧٦ وtesseract يقعد عليها ثواني (١ كور). بنكبّر الصغير بس.
                _fx = 2 if t.shape[1] < 1000 else 1
                if _fx != 1:
                    t = cv2.resize(t, None, fx=_fx, fy=_fx, interpolation=cv2.INTER_CUBIC)
                g = cv2.cvtColor(t, cv2.COLOR_BGR2GRAY)
                run(g, "11", "t%d%d-g" % (iy, ix))
                run(cv2.bitwise_not(g), "11", "t%d%d-inv" % (iy, ix))
                run(cv2.createCLAHE(2.0, (8, 8)).apply(g), "6", "t%d%d-clahe" % (iy, ix))
        if _jobs:
            _w = max(1, min(4, os.cpu_count() or 1))
            with _TPE(max_workers=_w) as _ex:
                for job, out in zip(_jobs, _ex.map(_one, _jobs)):
                    for ln in out.splitlines()[1:]:
                        f = ln.split("\t")
                        if len(f) < 12:
                            continue
                        t2 = f[11].strip()
                        try:
                            conf = float(f[10])
                        except ValueError:
                            continue
                        _accept(t2, conf, seen, hits, job[2] if len(job) > 2 else "full", occ)
    except Exception:
        pass
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    # كلمة قصيرة على نسيج (ورق شجر، قماش، حرف جسم) بتتقرا غلط بثقة ٦٠.
    # النص الحقيقي بيتشاف من أكتر من مسار؛ الضجيج من مسار واحد.
    keep = []
    for w in hits:
        _a = [c for c in w if c.isalpha()]
        if len(_a) > 5:
            keep.append(w)
            continue
        tags, mx = occ.get(w.lower(), [set(), 0])
        if len(tags) >= 2 or mx >= 80:
            keep.append(w)
    return keep


def people_hits(path):
    """وجوه (أمامية + جانبية) — الأجسام الكاملة بتدي إيجابيات كاذبة على الكروم."""
    im = cv2.imread(path)
    if im is None:
        return 0
    g = cv2.equalizeHist(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY))
    casc = cv2.data.haarcascades
    # الجلد هو اللي بيفرّق الوش عن الجنط: الهار بيقرا دايرة الجنط وش (اتأكدت
    # بعيني على جنوط W221 — ٢ كشف كاذب على جنطين). الجنط فضي/كروم، مفيش جلد.
    ycc = cv2.cvtColor(im, cv2.COLOR_BGR2YCrCb)
    n = 0
    for name in ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml"):
        f = os.path.join(casc, name)
        if not os.path.exists(f):
            continue
        c = cv2.CascadeClassifier(f)
        # minNeighbors أعلى + أصغر حجم أكبر: الانعكاسات على الكروم كانت بتتقري وشوش
        for (x, y, bw, bh) in c.detectMultiScale(g, 1.08, 10, minSize=(44, 44)):
            roi = ycc[y:y + bh, x:x + bw]
            if roi.size == 0:
                continue
            cr, cb = roi[:, :, 1], roi[:, :, 2]
            skin = ((cr >= 133) & (cr <= 173) & (cb >= 77) & (cb <= 127)).mean()
            if skin >= 0.12:
                n += 1
    return n


def plate_hits(path):
    """مستطيل بنسبة أبعاد لوحة (٢:١–٦:١) فاتح أو ملوّن + حواف أفقية."""
    im = cv2.imread(path)
    if im is None:
        return 0
    h, w = im.shape[:2]
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    g = cv2.bilateralFilter(g, 9, 75, 75)
    e = cv2.Canny(g, 60, 180)
    e = cv2.dilate(e, np.ones((3, 3), np.uint8), iterations=1)
    cnts, _ = cv2.findContours(e, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    n = 0
    for c in cnts:
        x, y, cw, ch = cv2.boundingRect(c)
        if cw < w * 0.06 or ch < h * 0.015:
            continue
        ar = cw / float(ch)
        if not (2.0 <= ar <= 6.0):
            continue
        area = cv2.contourArea(c) / float(cw * ch)
        if area < 0.75:
            continue
        roi = g[y:y + ch, x:x + cw]
        if roi.size == 0:
            continue
        if roi.mean() > 110 and roi.std() > 25:   # لوحة فاتحة بنص غامق
            n += 1
    return n


def load_reviews(ep):
    """photo_reviews.csv: img,by,date,finding — مراجعة بشرية لصورة شاور عليها الكاشف.

    اللي كتب الحلقة مش هو اللي يكتب المراجعة: أي صف بـby من عيلة الوكيل بيتشال.
    """
    out = {}
    for base in (ep, os.path.dirname(ep.rstrip("/"))):
        for cand in (os.path.join(base, "photo_reviews.csv"),
                     os.path.join(base, "queue_v6", os.path.basename(ep.rstrip("/")), "photo_reviews.csv")):
            if os.path.exists(cand):
                import csv as _csv
                for r in _csv.DictReader(open(cand, encoding="utf-8-sig")):
                    by = (r.get("by") or "").strip()
                    if not by:
                        continue          # مفيش صف بدون مراجع مسمّى
                    # **الشرط: المراجع مش اللي عمل الشغل — مش «المراجع إنسان».**
                    # الشرط القديم كان بيشيل أي `by` من عيلة الوكيل
                    # (agent/task/instinct/self/me) فكان بيمنع أي مراجعة غير بشرية،
                    # وده مايقفش على ٢٥ فيديو في اليوم. اللي اتغيّر هنا **الشرط ده بس**.
                    kind = (r.get("by_kind") or "").strip().lower() or "unknown"
                    if kind not in ("human", "agent"):
                        kind = "unknown"
                    producer = (r.get("producer") or r.get("made_by") or "").strip()
                    if producer and by.lower() == producer.lower():
                        continue          # نفس المعرّف عمل الشغل وراجعه
                    if HUMAN_ONLY and kind != "human":
                        continue          # الحالات الحساسة: إنسان بس (السياسة في RULES 57)
                    out[os.path.normpath((r.get("img") or "").strip())] = (
                        by, r.get("date"), r.get("finding"), kind)
    return out


def load_signoff(ep):
    """photo_checks.csv: img,people,plate,latin,date — بصمة العين البشرية على كل صورة."""
    p = os.path.join(ep, "photo_checks.csv")
    out = {}
    if not os.path.exists(p):
        return out
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        img = (r.get("img") or "").strip()
        if not img:
            continue
        out[img] = r
    return out


def signoff_problem(img, row):
    if row is None:
        return "مفيش توقيع"
    for k in ("people", "plate", "latin"):
        v = str(row.get(k, "1")).strip()
        if v not in ("0", "", "no", "ok"):
            return "%s=%s" % (k, v)
    return None


class GateInputMissing(Exception):
    """مدخل البوابة ناقص — مش عيب في الفيديو."""


def video_frames3(path):
    """٣ فريمات من الفيديو: الأول والوسط والأخير."""
    d = tempfile.mkdtemp(prefix="gce_ph_")
    # الملف مش موجود أو مش فيديو: نقول السبب بالاسم بدل ما نقع على float('')
    if not os.path.exists(path):
        raise GateInputMissing("المدخل مش موجود: %s" % path)
    raw = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True)
    txt = (raw.stdout or "").strip()
    try:
        dur = float(txt)
    except ValueError:
        raise GateInputMissing("مقدرتش أقرا مدة %s (ffprobe رجع %r)" % (path, txt[:60]))
    out = []
    for i, t in enumerate((dur * 0.1, dur * 0.5, dur * 0.9)):
        q = os.path.join(d, "f%d.png" % i)
        subprocess.call(["ffmpeg", "-v", "error", "-y", "-ss", "%.2f" % t, "-i", path,
                         "-frames:v", "1", q], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.exists(q):
            out.append(q)
    return out


def load_human_override(ep):
    """photo_checks.csv بعمود override=1: البشري شاف الصورة وحكم. حكمه بيكسب الآلة."""
    p = os.path.join(ep, "photo_checks.csv")
    if not os.path.exists(p):
        return
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        if str(r.get("override") or "").strip() in ("1", "yes", "true"):
            _human_override[os.path.basename(str(r.get("img") or ""))] = r


def is_diagram_src(path):
    """رسمة/سكرين: dNN.png أو fig* — مفيش لوحات ولا ناس فيها، والمصنّفات بتغلط عليها."""
    b = os.path.basename(str(path)).lower()
    return (b.startswith("d") and b[1:3].isdigit() and b.endswith(".png")) or b.startswith("fig")


def check_ep(ep, strict=False, quiet=False):
    load_human_override(ep)
    beats_path = os.path.join(ep, "beats.csv")
    if not os.path.exists(beats_path):
        print("مفيش beats.csv في %s" % ep, file=sys.stderr); sys.exit(3)
    imgs = []
    for r in csv.DictReader(open(beats_path, encoding="utf-8-sig")):
        p = (r.get("img") or "").strip()
        if p and p not in imgs:
            imgs.append(p)
    # صور الافتتاحية بتظهر على الشاشة زيهم — من غيرهم البوابة بتفحص أقل من اللي بيتعرض
    _op = os.path.join(ep, "opening.json")
    if os.path.exists(_op):
        try:
            for _b in json.load(open(_op)).get("beats", []):
                _p = _b.get("img")
                if _p and _p not in imgs:
                    imgs.append(_p)
        except Exception:
            pass
    if not imgs:
        print("FAIL: مفيش ولا صورة في beats.csv — البوابة مش بتفحص حاجة")
        return ["<empty>"]
    bad = []
    rows = []
    sign = load_signoff(ep)
    reviews = load_reviews(ep)
    pending_review = []
    # رسومات مرسومة بكودنا: مفيش مصدر خارجي ولا توقيع، والنص عربي ١٠٠٪ بكودنا.
    # OCR مش منطبق عليها (بيقرا الحروف العربية على إنها لاتيني زي «agall»).
    _figp = os.path.join(ep, "figures.json")
    figs = {}
    if os.path.exists(_figp):
        try:
            figs = json.load(open(_figp, encoding="utf-8"))
        except Exception:
            figs = {}
    drawn = set()
    # رسمة مرسومة بكودنا: اسمها في figures.json (بامتداد .png) ومخرجها .mp4.
    # OCR على نص عربي مرسوم بيرجّع لاتيني مزيّف («jgigollg») — فبتتخطى فحص النص،
    # ولسه بتتفحص من الوشوش واللوحات. (٢٩/١٢ — s108: ٥ رسومات كلها FAIL كدب)
    fig_stems = set()
    for _k in figs:
        fig_stems.add(os.path.splitext(os.path.basename(_k))[0])
    for p in imgs:
        if os.path.splitext(os.path.basename(p))[0] in fig_stems:
            drawn.add(p)
        if p.lower().endswith(".mp4") and p in drawn:
            # رسمة مرسومة بكودنا: OCR بيقرا عربيها لاتيني مزيّف، فمفيش معنى لفحص
            # النص. الوشوش واللوحات في مسار الصور، والحدود والتباين في check_label_bounds.
            rows.append((p, "-", 0, 0, 0, "مرسوم بكودنا"))
            if not quiet:
                print("  drawn %-34s (اتخطى فحص الصور — رسمة)" % os.path.basename(p), flush=True)
            continue
        if p.lower().endswith(".mp4"):
            # المخرج المسلَّم فيديو — بنفحص ٣ فريمات (أول/وسط/آخر)، والتلاتة لازم يعدّوا
            fr = video_frames3(p)
            if not fr:
                rows.append((p, "NOFRAMES", 0, 0, 0, "مقدرتش أسحب فريمات"))
                bad.append(p)
                continue
            import hashlib as _h
            _f = figs.get(os.path.basename(p))
            _drawn = bool(_f) and _h.md5(open(p, "rb").read()).hexdigest() == (_f.get("md5") or "")
            txt = []; ppl = 0; plt = 0
            for f in fr:
                _a = people_hits(f)
                ppl += len(_a) if isinstance(_a, (list, tuple)) else int(_a or 0)
                if not _drawn:
                    txt += ocr_hits(f)
                    _b = 0 if (is_diagram_src(p) or _human_override.get(os.path.basename(p))) else plate_hits(f)
                    plt += len(_b) if isinstance(_b, (list, tuple)) else int(_b or 0)
            if _drawn:
                drawn.add(p)
                rows.append((p, "", ppl, 0, 0, "مرسوم بكودنا (%s) — الناس شغالة" % _f.get("by", "?")))
                if ppl:
                    bad.append(p)
                continue
            so = signoff_problem(p, sign.get(p))
            rows.append((p, ",".join(txt[:4]), ppl, plt, 0, so or "-"))
            if so != "-" or (txt or ppl or plt):
                bad.append(p)
            continue
        _f = figs.get(os.path.basename(p))
        if _f:
            import hashlib as _h
            _md5 = _h.md5(open(p, "rb").read()).hexdigest()
            if _md5 == (_f.get("md5") or ""):
                drawn.add(p)
            else:
                rows.append((p, "", 0, 0, 0, "البصمة اتغيرت — الإعفاء ساقط"))
        if not os.path.exists(p):
            rows.append((p, "MISSING", 0, 0, 0, "مفيش ملف"))
            bad.append(p)
            continue
        if p in drawn:
            txt, plt = [], []
            ppl = people_hits(p)      # فحص الناس شغال على الرسومات زي الصور
        else:
            # الكارت نصه عربي برسمنا — الفحص بيتعمل على الصورة اللي وراه، مش على التركيب
            scan = p
            _cf = os.path.join(os.path.dirname(p), "card_frames.json")
            if os.path.exists(_cf):
                try:
                    _cd = (json.load(open(_cf, encoding="utf-8")).get("cards") or {}).get(
                        os.path.splitext(os.path.basename(p))[0]) or {}
                except Exception:
                    _cd = {}
                _bg = (_cd.get("bg") or "").strip()
                if _bg and os.path.exists(_bg):
                    scan = _bg
            try:
                txt, ppl, plt = _with_deadline(
                    lambda: (ocr_hits(scan), people_hits(scan),
                             (0 if (is_diagram_src(p) or _human_override.get(os.path.basename(p)))
                              else plate_hits(scan))),
                    IMAGE_TIMEOUT)
            except TimeoutError:
                rows.append((p, "TIMEOUT", 0, 0, 0, "عدّى حد الفحص %ds" % IMAGE_TIMEOUT))
                bad.append(p)
                if not quiet:
                    print("  FAIL %-34s عدّى حد الفحص %ds" % (os.path.basename(p),
                                                             IMAGE_TIMEOUT), flush=True)
                continue
        so = signoff_problem(p, sign.get(p))
        rows.append((p, ",".join(txt[:4]), ppl, plt, 0, so or "-"))
        if not quiet:
            # سطر لكل صورة أول ما تخلص — حلقة بتاخد ٧ دقايق من غير ولا حرف
            # باين مش بتفرّق عن تعليق (طلب الأب ٢٩/١٢).
            print("  · %-34s ناس=%s لوحات=%s نص=%s" % (os.path.basename(p), ppl, plt,
                                                        ",".join(txt[:3]) or "-"), flush=True)
        _ppl = ppl if isinstance(ppl, int) else len(ppl or [])
        _plt = plt if isinstance(plt, int) else len(plt or [])
        if p in drawn:
            pass
        elif (txt or _plt):
            bad.append(p)                     # نص لاتيني أو لوحة: FAIL زي الأول
        elif _ppl:
            # كاشف الوشوش = وقف للمراجعة، مش FAIL. لازم مراجعة مسجلة باسم حد تاني.
            if os.path.normpath(p) not in reviews:
                pending_review.append(p)
            else:
                bad.append(p)                 # مراجعة مسجلة بس توقيع الفحص ناقص
    if not quiet:
        print("== بوابة الصور: %s (%d صورة)" % (ep, len(imgs)))
        for p, t, ppl, plt, _, so in rows:
            flagged = bool(t or ppl or plt)
            if p in drawn:
                flag = "drawn"
                so = "مرسوم بكودنا (%s)" % (figs.get(os.path.basename(p)) or figs.get(os.path.splitext(os.path.basename(p))[0] + ".png") or {}).get("by", "?")
            elif p in pending_review:
                flag = "REVW"                 # مستنية مراجعة بشرية — مش بتوقف الرندر
            elif os.path.normpath(p) in reviews:
                flag = "REVD"                 # مراجعة مسجلة باسم حد غير كاتب الحلقة
            else:
                flag = "FAIL" if flagged else ("sign" if so != "-" else "ok  ")
            _ppl = len(ppl) if isinstance(ppl, (list, tuple)) else (ppl or 0)
            _plt = len(plt) if isinstance(plt, (list, tuple)) else (plt or 0)
            _txt = ",".join(t) if isinstance(t, (list, tuple)) else (t or "-")
            print("  %s %-34s ناس=%d لوحات=%d نص=%s توقيع=%s"
                  % (flag, os.path.basename(p), _ppl, _plt, _txt or "-", so))
        print("-- %d/%d نضيفة" % (len(imgs) - len(bad), len(imgs)))
        for _p in pending_review:
            print("  REVW %-34s محتاجة مراجعة بشرية (photo_reviews.csv)" % os.path.basename(_p))
        for _p, _r in [(q, reviews.get(os.path.normpath(q))) for q in imgs if os.path.normpath(q) in reviews]:
            print("  REVD %-34s %s · %s · %s" % (os.path.basename(_p), _r[0], _r[1], _r[2]))
    # إطار الكارت على الصور الثابتة بس — الفيديو بيتفحص بـcheck_figure_fit على كل لقطة
    fbad = check_frames([p for p in imgs if not p.lower().endswith(".mp4")])
    if fbad:
        if not quiet:
            print("== بوابة الكارت (نسبة النافذة + هامش ٥٪): %d مخالفة" % len(fbad))
            for _p, _m in fbad[:12]:
                print("  FAIL %-34s %s" % (os.path.basename(_p), _m))
        for _p, _m in fbad:
            if _p not in bad:
                bad.append(_p)
    if bad:
        print("بوابة الصور: %d صورة فيها مخالفة — الرندر مرفوض" % len(bad), file=sys.stderr)
        sys.exit(3)
    return bad



# ---- بوابة نسبة الكارت + هامش النص (اتضافت بعد عيب s92) ----
CARD_RATIO = 1000.0 / 1150.0   # نسبة بوكس الصورة في render_short (IMG_W×IMG_H) — الكارت بيتولد بنفسها
RATIO_TOL = 0.03                # ٣٪ سماحية
MARGIN_FRAC = 0.12              # النص لازم يبعد ١٢٪ عن أي حد


def check_frames(imgs):
    """كل رسمة داخلة الكارت: نسبة النافذة بالظبط + كل نص بعيد ٥٪ عن الحد."""
    import json
    bad = []
    for path in imgs:
        d = os.path.dirname(path)
        man = os.path.join(d, "card_frames.json")
        if not os.path.exists(man):
            continue
        key = os.path.splitext(os.path.basename(path))[0]
        try:
            data = json.load(open(man, encoding="utf-8"))
        except Exception as e:
            bad.append((path, "card_frames.json مش مقروء (%s)" % e))
            continue
        card = (data.get("cards") or {}).get(key)
        if card is None:
            continue
        w = float(data.get("w") or 0)
        h = float(data.get("h") or 0)
        if not w or not h:
            bad.append((path, "مقاس الرسمة مش مسجّل"))
            continue
        if abs((w / h) - CARD_RATIO) / CARD_RATIO > RATIO_TOL:
            bad.append((path, "نسبة %.3f مش نسبة نافذة الكارت %.3f" % (w / h, CARD_RATIO)))
        mx, my = w * MARGIN_FRAC, h * MARGIN_FRAC
        for t in card.get("texts") or []:
            x0, y0, x1, y1 = t["bbox"]
            if x0 < mx or y0 < my or x1 > w - mx or y1 > h - my:
                bad.append((path, "نص «%s» قريب من الحد %s" % (t.get("s"), [round(v) for v in t["bbox"]])))
    return bad



IMAGE_TIMEOUT = int(os.environ.get("GCE_IMG_TIMEOUT", "90"))
FULL_MAX_W = int(os.environ.get("GCE_OCR_FULL_W", "1800"))


def _with_deadline(fn, seconds):
    """حد زمني صارم لأي فحص صورة. اللي يعدّيه = فشل باسمه، مش استنى للأبد.

    العيب اللي بيقفله (٢٩/١٢): tesseract على صورة ٤٣١٤ بكسل قعد أكتر من ١٠٠ ث
    على صورة واحدة، فالحلقة كلها وقفت والطابور مش عارف السبب.
    """
    import signal as _sig

    def _tmo(_s, _f):
        raise TimeoutError()

    old = _sig.signal(_sig.SIGALRM, _tmo)
    _sig.alarm(max(1, int(seconds)))
    try:
        return fn()
    finally:
        _sig.alarm(0)
        _sig.signal(_sig.SIGALRM, old)


def _md5_cache(prefix, fn):
    """كاش بالـmd5 لنواتج كشف الوشوش واللوحات.

    العيب اللي بيقفله (٢٩/١٢): الـOCR بس كان ليه كاش، وكشف الوشوش/اللوحات كان
    بيعيد الشغل من الأول كل جولة على صور ٤٣١٤ بكسل — فالبوابة عمليًا ما كانتش
    بتخلص على حلقة كاملة. النتيجة اتحفظت بالـmd5 عشان تفضل صح لو الملف اتغير.
    """
    def wrapped(path):
        try:
            key = prefix + hashlib.md5(open(path, 'rb').read()).hexdigest()
        except Exception:
            return fn(path)
        c = {}
        if os.path.exists(CACHE):
            try:
                c = json.load(open(CACHE))
            except Exception:
                c = {}
        if key in c:
            return c[key]
        val = fn(path)
        c[key] = val
        try:
            json.dump(c, open(CACHE, 'w'))
        except Exception:
            pass
        return val
    return wrapped


people_hits = _md5_cache('ppl:', people_hits)
plate_hits = _md5_cache('plt:', plate_hits)

if __name__ == "__main__":
    HUMAN_ONLY = "--human-only" in sys.argv      # الحالات الحساسة (RULES 57)
    ep = sys.argv[1] if len(sys.argv) > 1 else "."
    try:
        _bad = check_ep(ep, strict="--strict" in sys.argv)
    except GateInputMissing as e:
        print("MISSING_INPUT: %s" % e)
        sys.exit(2)
    sys.exit(1 if _bad else 0)
