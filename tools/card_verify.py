#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""فحص نص الكارت بالبكسل، من غير OCR.

بنعيد رندر الكارت من النص المتوقع، وبنقارن الفريم المنشور بالرندر ده بكسل بكسل.
الرندر ثابت: نفس النص = صفر بكسل مختلف (اتقاس ١٠ مرات). فأي فرق = النص اتغيّر.

    python3 tools/card_verify.py --video card.mp4 --at 0.4 --kicker اختبار --title "زيت القطعة"
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageChops
import card_styles as CS

THR = 8  # فرق سطوع أقل من كده يعتبر ضجيج ترميز


def frame(video, at, out):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(at), '-i', video,
                    '-frames:v', '1', out], check=True)
    return out


def ndiff(a, b, thr=THR):
    A = Image.open(a).convert('L')
    B = Image.open(b).convert('L')
    if A.size != B.size:
        return None, 'size %s vs %s' % (A.size, B.size)
    d = ImageChops.difference(A, B)
    return sum(1 for px in d.getdata() if px > thr), None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--video', required=True)
    ap.add_argument('--at', type=float, default=0.4)
    ap.add_argument('--kicker', default=None)
    ap.add_argument('--title', required=True)
    ap.add_argument('--sub', default=None)
    ap.add_argument('--num', default=None)
    ap.add_argument('--chip', default=None)
    ap.add_argument('--style', default='big')
    ap.add_argument('--crf', type=int, default=20)
    ap.add_argument('--preset', default='veryfast')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    tmp = tempfile.mkdtemp()
    exp = os.path.join(tmp, 'expect.png')
    got = os.path.join(tmp, 'got.png')
    CS.draw(a.style, a.kicker, a.title, a.sub, a.num, a.chip, out=exp)
    # لازم نرمّز الرندر المتوقع بنفس إعدادات الفيديو، وإلا المقارنة بتقيس ضجيج h264 مش النص
    exp_mp4 = os.path.join(tmp, 'expect.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-loop', '1', '-i', exp, '-t', '1',
                    '-c:v', 'libx264', '-preset', a.preset, '-crf', str(a.crf),
                    '-pix_fmt', 'yuv420p', '-r', '30', exp_mp4], check=True)
    exp = os.path.join(tmp, 'expect_f.png')
    frame(exp_mp4, a.at, exp)
    frame(a.video, a.at, got)
    n, err = ndiff(exp, got)
    res = {'video': a.video, 'at': a.at, 'title': a.title,
           'differing_pixels': n, 'error': err,
           'verdict': 'error' if err else ('match' if n == 0 else 'changed')}
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print('%s  %s  بكسل مختلف: %s' % (res['verdict'], os.path.basename(a.video), n))
    return 0 if res['verdict'] == 'match' else 3


if __name__ == '__main__':
    sys.exit(main())
