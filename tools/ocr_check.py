#!/usr/bin/env python3
"""Arabic OCR readback for cards and videos: proves the text on screen is the text we meant.

Needs tesseract with the `ara` language. In this environment the model lives in /workspace/tessdata
(downloaded from tesseract-ocr/tessdata_fast, Apache-2.0) and is selected with TESSDATA_PREFIX.

Usage:
  python3 ocr_check.py --video card.mp4 --expect "البوجيه الأصلي" --expect "نسبة الانضغاط 10.5:1"
  python3 ocr_check.py --image frame.png --expect "..."
  [--at 0.5,3.5]   seconds to sample (default: middle of the clip)
  [--min 0.75]     similarity below this is reported as a miss
"""
import argparse, difflib, json, os, re, subprocess, sys, tempfile

TESSDATA = os.environ.get('TESSDATA_PREFIX', '/workspace/tessdata')
TASHKEEL = re.compile(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]')


def norm_ar(s):
    s = TASHKEEL.sub('', s)
    s = re.sub(r'[أإآٱ]', 'ا', s)
    s = s.replace('ى', 'ي').replace('ة', 'ه')
    s = re.sub(r'[^\w\u0600-\u06ff]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip().lower()


def ocr_image(path, lang='ara+eng', psm=None):
    # TESSDATA_PREFIX بيتظبط بس لو المجلد موجود. على Actions الـtraineddata بييجي من
    # حزمة tesseract-ocr-ara في مكانه الافتراضي، ولو فرضنا /workspace/tessdata هدر
    # هيفشل هناك من غير سبب.
    env = dict(os.environ)
    if os.path.isdir(TESSDATA):
        env['TESSDATA_PREFIX'] = TESSDATA
    # --oem 1 = محرك LSTM بس. الافتراضي بيختلف بين نسخ tesseract: 4.1.1 عندي بتقرا
    # الكارت صح، و5.x على الـrunner قريت الكيكر بس (0.27 على نفس الفريم بالظبط).
    # تثبيت المحرك بيشيل افتراضي النسخة من المعادلة.
    cmd = ['tesseract', path, '-', '-l', lang, '--oem', '1']
    if psm is not None:
        cmd += ['--psm', str(psm)]
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=300)
    return p.stdout


def frames_from_video(path, times, tmp):
    outs = []
    for i, t in enumerate(times):
        o = os.path.join(tmp, f'f{i}.png')
        subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(t), '-i', path, '-frames:v', '1', '-y', o],
                       capture_output=True)
        if os.path.exists(o):
            outs.append(o)
    return outs


def score(expected, ocr_lines):
    """أعلى تشابه بين السطر المتوقع وOCR.

    الكارت بيلفّ على سطرين، وtesseract بيرجّعهم سطرين منفصلين - فمقارنة السطر الكامل
    بسطر واحد من الـOCR بتنهار (0.0) على أي كارت ملفوف. بنقارن كمان بالسطر الموصول.
    """
    e = norm_ar(expected)
    best, best_line = 0.0, ''
    joined = norm_ar(' '.join(ocr_lines))
    if e and joined:
        best = difflib.SequenceMatcher(None, e, joined).ratio()
        best_line = joined[:120]
    for line in ocr_lines:
        n = norm_ar(line)
        if not n:
            continue
        r = difflib.SequenceMatcher(None, e, n).ratio()
        if e and e in n:
            r = max(r, 0.95)
        if r > best:
            best, best_line = r, line.strip()
    return round(best, 3), best_line


def words(expected, ocr_text):
    """استرجاع الكلمات: كل كلمة في المتوقع موجودة في الـOCR ولا لأ.

    ده اللي بيمسك غلطة حرف واحد. التشابه على السطر كله بيفضل 0.98 لو حرف اتغير في
    كلمة من ثمانية - يعني بيعدي. استرجاع الكلمات بينزل لـ0.875 وبان.
    """
    exp = norm_ar(expected).split()
    got = set(norm_ar(ocr_text).split())
    if not exp:
        return 1.0, []
    miss = [w for w in exp if w not in got]
    return round(1 - len(miss) / len(exp), 3), miss


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--video')
    ap.add_argument('--image')
    ap.add_argument('--expect', action='append', default=[])
    ap.add_argument('--at', default=None)
    ap.add_argument('--min', type=float, default=0.75)
    a = ap.parse_args()
    if not a.video and not a.image:
        print('need --video or --image', file=sys.stderr); sys.exit(2)
    tmp = tempfile.mkdtemp()
    if a.video:
        times = [float(x) for x in a.at.split(',')] if a.at else None
        if not times:
            d = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                '-of', 'csv=p=0', a.video], capture_output=True, text=True).stdout.strip()
            dur = float(d or 1)
            times = [round(dur / 2, 2)]
        imgs = frames_from_video(a.video, times, tmp)
    else:
        imgs = [a.image]
    texts = [ocr_image(p) for p in imgs]
    all_lines = [ln for t in texts for ln in t.splitlines()]
    res = {'sources': imgs, 'ocr': texts, 'results': []}
    ok = True
    joined_text = ' '.join(texts)
    for exp in a.expect:
        s, line = score(exp, all_lines)
        w, missing = words(exp, joined_text)
        passed = s >= a.min and w >= a.min
        ok = ok and passed
        res['results'].append({'expected': exp, 'score': s, 'word_recall': w,
                               'missing_words': missing, 'best_ocr_line': line,
                               'pass': passed})
    res['pass'] = ok if a.expect else None
    print(json.dumps(res, ensure_ascii=False, indent=1))
    sys.exit(0 if ok else 3)   # ٣ = رفض · ٢ = مفيش مدخل


if __name__ == '__main__':
    # sys.exit: لو main رجّعت كود، من غيره بيترمي والأداة بتخرج ٠ دايمًا
    sys.exit(main())
