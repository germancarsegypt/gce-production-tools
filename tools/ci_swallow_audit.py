#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة: فحص في الـCI ونتيجته بتترمي — مش بوابة.

main، ٣٠ ديسمبر: «أي فحص مش قادر يشتغل، النتيجة «مش قادر» — مش «عدّى»». وفي
الووركفلوز فيه طريقتين لبلع النتيجة:
  - `python3 tools/video_qc.py ... || true`  → الكود بيتمسح
  - خطوة عليها `continue-on-error: true`     → فشلها مايأثرش على الـjob

الاتنين بيخلّوا الخط أحمر يبقى أخضر. البوابة دي بتقرا `.github/workflows/*.yml`
وبترفض أي سطر بينادي أداة فحص وبيبلع كود خروجها.

    python3 tools/ci_swallow_audit.py            # كل الووركفلوز
    python3 tools/ci_swallow_audit.py --dir DIR

كود الخروج: ٠ مفيش بلع · ٣ فيه · ٢ استخدام غلط.

الأدوات اللي بتتحسب «فحص» مكتوبة في CHECKS تحت — أي أداة جديدة تتضاف هنا، مش
يتعمل لها استثناء في مكان تاني.
"""
import argparse
import glob
import os
import re
import sys

CHECKS = (
    'gate_selftest.py', 'gates_selftest.py', 'secret_scan.py', 'video_qc.py',
    'wer.py', 'exit_code_audit.py', 'commit_email_gate.py', 'test_gate.py',
    'prepublish_gate.py', 'wer_receipt_gate.py', 'audio_qc.py', 'voice_qc.py',
)
CHECK_RE = re.compile(r'([\w./-]+_gate\.py)')
SWALLOW_RE = re.compile(r'\|\|\s*true\b')


def is_check(line):
    if any(t in line for t in CHECKS):
        return True
    return bool(CHECK_RE.search(line))


def scan(path):
    bad = []
    with open(path, encoding='utf-8') as f:
        lines = f.read().splitlines()
    for i, raw in enumerate(lines, 1):
        line = raw.split('#', 1)[0]
        if not line.strip():
            continue
        if is_check(line) and SWALLOW_RE.search(line):
            bad.append((i, '|| true', line.strip()[:120]))
        if re.match(r'\s*continue-on-error:\s*true\b', line):
            # الخطوة اللي فوقها: آخر ١٥ سطر
            window = '\n'.join(l.split('#', 1)[0] for l in lines[max(0, i - 15):i])
            if is_check(window):
                bad.append((i, 'continue-on-error', 'خطوة فحص فشلها مايأثرش على الـjob'))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='.github/workflows')
    a = ap.parse_args()
    if not os.path.isdir(a.dir):
        print('مفيش مجلد: %s' % a.dir)
        return 2
    files = sorted(glob.glob(os.path.join(a.dir, '*.yml')) + glob.glob(os.path.join(a.dir, '*.yaml')))
    if not files:
        print('مفيش ووركفلوز في %s — البوابة مابتعدّيش على مدخل فاضي' % a.dir)
        return 3
    total = 0
    for f in files:
        for line_no, how, text in scan(f):
            total += 1
            print('REFUSED: %s:%d — فحص ونتيجته بتترمى (%s): %s'
                  % (os.path.basename(f), line_no, how, text))
    if total:
        print('REFUSED: %d موضع بيبلع نتيجة فحص في %d ووركفلو — الخط بيبقى أخضر '
              'والفحص ماشتغلش' % (total, len(files)))
        return 3
    print('OK مفيش فحص بنتيجته بتترمي (%d ووركفلو)' % len(files))
    return 0


if __name__ == '__main__':
    sys.exit(main())
