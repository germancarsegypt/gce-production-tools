#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""خطوة تنزيل من غير `timeout-minutes` = سقف مفتوح على الـCI.

main، ٣٠ ديسمبر (من TECH_DEBT بتاع المايسترو): خطوة تنزيل (`pip install` ·
`apt-get install` · `npm install`) من غير سقف زمني ممكن تتعلّق لحد ما الـjob
يخلص وقته كله — ووقتها مفيش رسالة بتقول «التنزيل علّق»، الرسالة بتقول «الوقت خلص».

    python3 tools/ci_step_timeout.py                 # كل الووركفلوز
    python3 tools/ci_step_timeout.py --dir DIR

كود الخروج: ٠ كل خطوة تنزيل ليها سقف · ٣ فيه خطوة من غير سقف · ٢ استخدام غلط.
"""
import argparse
import glob
import os
import re
import sys

INSTALL_RE = re.compile(r'pip3? install|apt-get install|npm (?:i|install)|npx --yes')
STEP_RE = re.compile(r'^(\s*)- (?:name|uses|run):')


def steps(path):
    """[(السطر الأول، الاسم، نص الخطوة)] — كل خطوة لوحدها."""
    lines = open(path, encoding='utf-8').read().splitlines()
    starts = []
    for i, l in enumerate(lines):
        m = STEP_RE.match(l)
        if m:
            starts.append((i, len(m.group(1))))
    out = []
    for idx, (i, indent) in enumerate(starts):
        end = len(lines)
        for j, ind in starts[idx + 1:]:
            end = j
            break
        block = lines[i:end]
        # اسم الخطوة: أول سطر فيه name:
        name = ''
        for b in block:
            m = re.search(r'name:\s*(.+?)\s*$', b)
            if m and '- name:' in b or (m and b.strip().startswith('name:')):
                name = m.group(1)
                break
        out.append((i + 1, name, '\n'.join(block)))
    return out


def scan(path):
    bad = []
    for line_no, name, block in steps(path):
        body = '\n'.join(l.split('#', 1)[0] for l in block.splitlines())
        if not INSTALL_RE.search(body):
            continue
        if re.search(r'^\s+timeout-minutes:', body, re.M):
            continue
        bad.append((line_no, name or '(بلا اسم)'))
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
        for line_no, name in scan(f):
            total += 1
            print('REFUSED: %s:%d — خطوة تنزيل من غير سقف: %s'
                  % (os.path.basename(f), line_no, name))
    if total:
        print('REFUSED: %d خطوة تنزيل من غير timeout-minutes في %d ووركفلو — '
              'التعليق بياخد وقت الـjob كله ومحدش يعرف السبب' % (total, len(files)))
        return 3
    print('OK كل خطوة تنزيل ليها سقف (%d ووركفلو)' % len(files))
    return 0


if __name__ == '__main__':
    sys.exit(main())
