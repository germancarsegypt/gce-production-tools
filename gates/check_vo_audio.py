#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة صوت الـVO — الملف لازم يكون كلام، مش ملف صوت.

    python3 gates/check_vo_audio.py <ep_dir> [--json]

**ليه:** ٣١ ديسمبر، الراوتر رجّع ٤٧ ملف من ٦١ **ضجيج أبيض** بكود ٢٠٠ ومن غير خطأ.
الفحص اللي كان مكتوب (مدة > ٠ · ٢٤ كيلو · مونو · RMS مش صفر) **عدّاهم كلهم**:
الضجيج مدته أكبر من صفر، وعيّنته ٢٤ كيلو، ومونو، وRMS بتاعه **أعلى** من الكلام.
بوابة بتعدّي ضجيج أسوأ من مفيش بوابة.

**أربع قياسات، وكل واحدة بتقيس حاجة مختلفة:**
  ١) الشكل: مدة > ٠ · ٢٤ كيلو · مونو · RMS > ٠.
  ٢) عبور الصفر (ZCR): الكلام ٠٫٠٢–٠٫٢٥ · الضجيج الأبيض ≈ ٠٫٥.
  ٣) طاقة نطاق الكلام ٣٠٠–٣٠٠٠ هرتز كنسبة من الإجمالي: الكلام مركّز هناك،
     الضجيج الأبيض موزّع على كل الترددات.
  ٤) **ثانية لكل حرف** مقابل نص السطر: الكلام العربي في حدود ٠٫٠٥–٠٫١٨ ث/حرف
     (معايرة على ١٤ سطر حقيقي: ٠٫٠٧٦–٠٫١٢٥). الضجيج طلع ٠٫٠٢٠–٠٫٠٣١ —
     يعني **١٫٠٤ ث لسطر ٥٥ حرف مستحيل**، والرقم ده لوحده كان كفاية.

القياس الرابع هو اللي بيمسك النغمة والموسيقى: نغمة عدّت ZCR والنطاق، بس مدتها
مابتطابقش طول النص. من غير نص السطر القياس ده **مش قادر** (كود ٢) مش عدّى.

كود الخروج: ٠ كله كلام · ٣ فيه ملف مش كلام · ٢ مفيش نص أقيس عليه أو مدخل ناقص.
"""
import cmath
import json
import math
import os
import struct
import sys
import wave

ZCR_MIN, ZCR_MAX = 0.02, 0.25
BAND = (300.0, 3000.0)
BAND_MIN = 0.45          # نسبة الطاقة في نطاق الكلام
SPC_MIN, SPC_MAX = 0.05, 0.18   # ثانية لكل حرف
SR = 24000
FRAME = 1024


def _fft(a):
    n = len(a)
    if n <= 1:
        return a
    ev = _fft(a[0::2])
    od = _fft(a[1::2])
    out = [0j] * n
    for k in range(n // 2):
        t = cmath.exp(-2j * math.pi * k / n) * od[k]
        out[k] = ev[k] + t
        out[k + n // 2] = ev[k] - t
    return out


def band_ratio(samples, sr=SR):
    """طاقة ٣٠٠–٣٠٠٠ هرتز ÷ الطاقة الكلية — على إطارات ١٠٢٤ بنافذة Hann."""
    if len(samples) < FRAME:
        return None
    win = [0.5 - 0.5 * math.cos(2 * math.pi * i / (FRAME - 1)) for i in range(FRAME)]
    lo = int(BAND[0] * FRAME / sr)
    hi = int(BAND[1] * FRAME / sr)
    tot = band = 0.0
    for st in range(0, len(samples) - FRAME, FRAME):
        fr = [samples[st + i] * win[i] for i in range(FRAME)]
        spec = _fft(fr)
        for k in range(1, FRAME // 2):
            p = abs(spec[k]) ** 2
            tot += p
            if lo <= k <= hi:
                band += p
    if tot <= 0:
        return None
    return band / tot


def read_wav(path):
    with wave.open(path, 'rb') as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        raw = w.readframes(n)
    if ch != 1 or not raw:
        return sr, ch, [], raw
    vals = struct.unpack('<%dh' % (len(raw) // 2), raw[:len(raw) // 2 * 2])
    return sr, ch, list(vals), raw


def zcr(vals):
    if len(vals) < 2:
        return 0.0
    c = sum(1 for i in range(1, len(vals)) if (vals[i - 1] < 0) != (vals[i] < 0))
    return c / float(len(vals))


def rms(vals):
    if not vals:
        return 0.0
    return (sum(v * v for v in vals) / len(vals)) ** 0.5


def lines_of(ep):
    for f in ('lines_vo.txt', 'lines.txt'):
        p = os.path.join(ep, f)
        if os.path.exists(p):
            out = {}
            for i, ln in enumerate([l.strip() for l in open(p, encoding='utf-8')
                                    if l.strip() and not l.lstrip().startswith('#')], 1):
                out[i] = ln
            return out
    return {}


def check_file(path, text):
    sr, ch, vals, raw = read_wav(path)
    dur = (len(raw) / 2.0 / sr) if sr and ch == 1 else 0.0
    bad = []
    if dur <= 0:
        bad.append('مدة صفر أو الملف مش مقروء')
        return bad, {'dur': 0}
    if sr != SR:
        bad.append('عيّنة %d مش %d' % (sr, SR))
    if ch != 1:
        bad.append('%d قناة مش مونو' % ch)
        r = rms(vals)
        if r <= 0:
            bad.append('RMS صفر — ساكت')
        return bad, {'dur': round(dur, 2), 'rms': round(r)}
    r = rms(vals)
    if r <= 30:
        bad.append('RMS %.1f — ساكت' % r)
    z = zcr(vals)
    if not (ZCR_MIN <= z <= ZCR_MAX):
        bad.append('ZCR %.3f بره %.2f–%.2f — مش كلام' % (z, ZCR_MIN, ZCR_MAX))
    br = band_ratio(vals, sr)
    if br is None:
        bad.append('مش قادر أحسب نطاق الكلام (ملف قصير)')
    elif br < BAND_MIN:
        bad.append('طاقة نطاق الكلام %.2f < %.2f — الطيف موزّع زي الضجيج' % (br, BAND_MIN))
    spc = None
    if text:
        spc = dur / float(len(text))
        if not (SPC_MIN <= spc <= SPC_MAX):
            bad.append('%.3f ث/حرف بره %.2f–%.2f — المدة مش مدّة النص (%d حرف في %.2f ث)'
                       % (spc, SPC_MIN, SPC_MAX, len(text), dur))
    return bad, {'dur': round(dur, 2), 'rms': round(r), 'zcr': round(z, 3),
                 'band': round(br, 2) if br else None,
                 'spc': round(spc, 3) if spc else None}


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('-')]
    if not a:
        print('الاستخدام: check_vo_audio.py <ep_dir>')
        return 2
    ep = a[0].rstrip('/')
    vo = os.path.join(ep, 'vo')
    d = vo if os.path.isdir(vo) else ep
    wavs = sorted(f for f in os.listdir(d) if f.startswith('line_') and f.endswith('.wav'))
    if not wavs:
        print('MISSING_INPUT: مفيش line_*.wav في %s — صفر ملف مفحوص مش PASS' % d)
        return 2
    texts = lines_of(ep)
    if not texts:
        print('MISSING_INPUT: مفيش lines_vo.txt ولا lines.txt — مدة النص مش متقاسة. '
              'الملفات ممكن تكون كلام وممكن تكون نغمة، ومفيش حاجة تفرّق.')
        return 2
    bad, rows = [], []
    for f in wavs:
        try:
            n = int(f[5:8])
        except ValueError:
            continue
        probs, info = check_file(os.path.join(d, f), texts.get(n))
        rows.append((f, probs, info))
        if probs:
            bad.append((f, probs))
    print('== بوابة صوت الـVO: %s — %d ملف · %d مشكلة' % (os.path.basename(ep), len(rows), len(bad)))
    for f, probs in bad[:20]:
        print('  FAIL %s' % f)
        for p in probs:
            print('       %s' % p)
    if bad:
        print('FAIL: %d ملف مش كلام — الصوت محتاج إعادة توليد' % len(bad))
        return 3
    ok = [r for r in rows if r[2].get('zcr') is not None]
    print('PASS: %d ملف كلام · ZCR %.3f–%.3f · ث/حرف %.3f–%.3f'
          % (len(rows), min(r[2]['zcr'] for r in ok), max(r[2]['zcr'] for r in ok),
             min(r[2]['spc'] for r in ok), max(r[2]['spc'] for r in ok)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
