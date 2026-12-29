#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""قياس فيديوهات البنك: كارت ثابت ولا فوتاج؟ وكم حركة فيه؟

**ليه:** الحكم على مكتبة فيديوهات («كام واحد محتاج أنيميشن») اتعمل قبل كده على
عيّنة من عائلة تانية، لأن اللي عندهم مقدرش يفتح الملفات. القياس لازم يبقى على
الملفات نفسها، وبأرقام تتقال.

    python3 tools/card_measure.py --dir /path/to/videos [--json out.json]

بيطلع لكل فيديو: المدة · عدد القطعات · الحركة في أول ٣ ثواني · نسبة الفريمات
الثابتة · مركز الحركة الأفقي · نسبة الفريمات اللي فيها نص · المقاس.
وفي الآخر: المتوسط والوسيط والأدنى والأعلى، وكام واحد في كل حالة.

**حدود مقصودة (لازم تتقال مع أي رقم):**
- الكشف على النص **شكل حواف مش OCR** — tesseract عندنا `eng` بس، فالعربي مش
  مقروء. الرقم بيقول «فيه حاجة شكل نص»، مش «النص ده إيه».
- الحركة = متوسط فرق البكسل بين فريمين متتاليين على مقياس ٠–٢٥٥، بعد تصغير
  لـ160×90. رقم نسبي للمقارنة، مش وحدة فيزيائية.

كود الخروج: ٠ تمام · ٢ استخدام غلط · ٣ مفيش فيديوهات (قياس على صفر ملف مش قياس).
"""
import argparse
import json
import os
import statistics as st
import subprocess
import sys

import numpy as np

W, H = 160, 90
CUT_DIFF = 20.0     # فرق أكبر من ده بين فريمين = قطع
STATIC_DIFF = 1.0   # أقل من ده = فريم ثابت
VIDEO_EXT = ('.mp4', '.mov', '.mkv', '.avi', '.webm', '.m4v')


def probe(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                        '-show_entries', 'stream=width,height,r_frame_rate',
                        '-of', 'json', path], capture_output=True, text=True)
    try:
        d = json.loads(r.stdout or '{}')
    except ValueError:
        return 0.0, None, None, None
    st0 = (d.get('streams') or [{}])[0]
    return (float((d.get('format') or {}).get('duration') or 0),
            st0.get('width'), st0.get('height'), st0.get('r_frame_rate'))


def frames(path, fps, seconds=None):
    args = ['ffmpeg', '-v', 'error', '-i', path]
    if seconds:
        args += ['-t', str(seconds)]
    args += ['-vf', 'fps=%s,scale=%d:%d' % (fps, W, H), '-pix_fmt', 'gray',
             '-f', 'rawvideo', '-']
    r = subprocess.run(args, capture_output=True)
    b = np.frombuffer(r.stdout, dtype=np.uint8)
    n = len(b) // (W * H)
    return b[:n * W * H].reshape(n, H, W).astype(np.float32)


def has_text(img):
    import cv2
    e = cv2.Canny(img.astype(np.uint8), 80, 200)
    d = cv2.dilate(e, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 1)), iterations=1)
    cnts, _ = cv2.findContours(d, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if w >= 25 and 4 <= h <= 20 and w / max(1, h) >= 2.5 and (w * h) / (W * H) >= 0.01:
            return True
    return False


def measure(path):
    dur, w, h, fps = probe(path)
    fr = frames(path, 5)
    if len(fr) < 2:
        return {'file': os.path.basename(path), 'dur': round(dur, 2), 'error': 'مش قادر أقرا فريمات'}
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
    f3 = frames(path, 10, min(3.0, dur)) if dur > 0 else fr[:30]
    d3 = np.abs(np.diff(f3, axis=0)) if len(f3) >= 2 else None
    motion = float(d3.mean()) if d3 is not None else None
    cx = None
    if d3 is not None:
        col = d3.mean(axis=(0, 1))
        cx = float((col * np.arange(W)).sum() / max(1e-6, col.sum()) / W)
    wt, tot = 0, 0
    for frac in (0.1, 0.25, 0.4, 0.55, 0.7, 0.85):
        r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(dur * frac), '-i', path,
                            '-frames:v', '1', '-vf', 'scale=%d:%d' % (W * 2, H * 2),
                            '-pix_fmt', 'gray', '-f', 'rawvideo', '-'], capture_output=True)
        b = np.frombuffer(r.stdout, dtype=np.uint8)
        if len(b) == (W * 2) * (H * 2):
            tot += 1
            if has_text(b.reshape(H * 2, W * 2)):
                wt += 1
    return {'file': os.path.basename(path), 'dur': round(dur, 2), 'w': w, 'h': h, 'fps': fps,
            'cuts': int((d > CUT_DIFF).sum()), 'max_diff': round(float(d.max()), 2),
            'static_pct': round(float((d < STATIC_DIFF).mean()) * 100, 1),
            'motion3': None if motion is None else round(motion, 2),
            'cx': None if cx is None else round(cx, 3),
            'caption_pct': round(wt / tot * 100) if tot else None}


def agg(rows, key):
    v = [r[key] for r in rows if r.get(key) is not None]
    if not v:
        return None
    return {'mean': round(st.mean(v), 2), 'median': round(st.median(v), 2),
            'min': round(min(v), 2), 'max': round(max(v), 2), 'n': len(v)}


def main():
    ap = argparse.ArgumentParser(description='قياس فيديوهات: كارت ثابت ولا فوتاج')
    ap.add_argument('--dir', required=True, help='مجلد الفيديوهات')
    ap.add_argument('--json', default='', help='تقرير JSON')
    a = ap.parse_args()
    if not os.path.isdir(a.dir):
        print('مفيش مجلد: %s' % a.dir, file=sys.stderr)
        return 2
    files = sorted(os.path.join(a.dir, f) for f in os.listdir(a.dir)
                   if f.lower().endswith(VIDEO_EXT))
    if not files:
        print('مفيش فيديوهات في %s — قياس على صفر ملف مش قياس' % a.dir, file=sys.stderr)
        return 3
    rows = [measure(p) for p in files]
    ok = [r for r in rows if not r.get('error')]
    print('%-22s %6s %5s %7s %8s %6s %6s' % ('ملف', 'ثانية', 'قطعات', 'حركة', 'ثابت٪', 'مركز', 'نص٪'))
    for r in ok:
        print('%-22s %6.1f %5d %7s %8.1f %6s %6s'
              % (r['file'][:22], r['dur'], r['cuts'],
                 '—' if r['motion3'] is None else '%.2f' % r['motion3'],
                 r['static_pct'], '—' if r['cx'] is None else '%.2f' % r['cx'],
                 '—' if r['caption_pct'] is None else r['caption_pct']))
    print()
    for key, label in (('dur', 'المدة'), ('cuts', 'القطعات'), ('motion3', 'الحركة'),
                       ('static_pct', 'الفريمات الثابتة'), ('cx', 'مركز الحركة'),
                       ('caption_pct', 'نص على الشاشة')):
        s = agg(ok, key)
        if s:
            print('%-16s متوسط %-7s وسيط %-7s أدنى %-7s أعلى %-7s (n=%d)'
                  % (label, s['mean'], s['median'], s['min'], s['max'], s['n']))
    counts = {
        'بدون أي قطعة': sum(1 for r in ok if r['cuts'] == 0),
        'ثابت ≥ ٩٥٪': sum(1 for r in ok if r['static_pct'] >= 95),
        'نص في كل الفريمات': sum(1 for r in ok if r['caption_pct'] == 100),
        'حركة < ٠٫٣': sum(1 for r in ok if (r['motion3'] or 0) < 0.3),
    }
    print()
    print('من %d فيديو: ' % len(ok) + ' · '.join('%s = %d' % (k, v) for k, v in counts.items()))
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump({'files': rows, 'counts': counts}, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
