#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تحديث حالة docs/NEXT.md من آخر صفوف CYCLE_LOG.

الفكرة: المعرفة اللي على صندوق واحد بتضيع. NEXT.md في الريبو، وكل دورة بتحط
سطرها في البلوك اللي بين العلامتين. البلوك هو الوحيد اللي بيتغيّر، والباقي
مكتوب بالإيد ومحدش بيلمسه.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maestro  # noqa: E402

START = '<!-- cycle-status:start -->'
END = '<!-- cycle-status:end -->'


def render(rows, limit=10):
    lines = [START]
    for r in rows[-limit:]:
        if not isinstance(r, list) or len(r) < 3:
            continue
        cid = str(r[0]).strip()
        ts = str(r[1]).strip()
        kind = str(r[2]).strip()
        acts = str(r[3]).strip() if len(r) > 3 else ''
        lines.append('- %s · `%s` · %s%s' % (ts, cid, kind, (' · ' + acts[:160]) if acts else ''))
    if len(lines) == 1:
        lines.append('- (مفيش دورات مسجّلة)')
    lines.append(END)
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description='حدّث بلوك الحالة في docs/NEXT.md')
    ap.add_argument('--path', default='docs/NEXT.md')
    ap.add_argument('--state-dir', default='state')
    ap.add_argument('--limit', type=int, default=10)
    args = ap.parse_args()

    if not os.path.exists(args.path):
        print('مفيش %s' % args.path, file=sys.stderr)
        return 2

    wb = maestro.Workbook(args.state_dir)
    rows = wb.read_rows('CYCLE_LOG')
    if not rows and not wb.live:
        print('الوركبوك مش موصول (%s) — مالمستش الملف' % wb.note, file=sys.stderr)
        return 3

    text = open(args.path, encoding='utf-8').read()
    block = render(rows, args.limit)
    if START in text and END in text:
        new = re.sub(re.escape(START) + r'.*?' + re.escape(END), block, text, flags=re.S)
    else:
        new = text.rstrip() + '\n\n## حالة الدورات\n\n' + block + '\n'

    if new == text:
        print('مفيش تغيير')
        return 0
    open(args.path, 'w', encoding='utf-8').write(new)
    print('اتحدّث %s (%d صف)' % (args.path, len(rows)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
