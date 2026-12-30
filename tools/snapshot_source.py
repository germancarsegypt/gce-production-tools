#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""حفظ نسخة نصية من مصادر الحلقة على جهاز بيوصل للمصادر.

الرنر ساعات مش بيوصل لمصدر (timeout أو حظر IP). النسخة اللي هنا بتتقرا محله:
`queue/<episode>/sources/<line>.txt`. الأداة دي بتشتغل من أي جهاز بيوصل.
"""
import argparse
import csv
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maestro  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description='نسخة نصية من sources.csv')
    ap.add_argument('--episode', required=True, help='مجلد الحلقة (فيه sources.csv)')
    ap.add_argument('--force', action='store_true', help='اكتب فوق النسخة الموجودة')
    ap.add_argument('--timeout', type=int, default=25)
    a = ap.parse_args()

    src = os.path.join(a.episode, 'sources.csv')
    if not os.path.isfile(src):
        print('مفيش %s' % src, file=sys.stderr)
        return 2
    outdir = os.path.join(a.episode, 'sources')
    os.makedirs(outdir, exist_ok=True)

    ok = bad = 0
    with open(src, encoding='utf-8') as fh:
        for row in csv.DictReader(fh):
            line = (row.get('line') or '').strip() or '1'
            url = (row.get('url') or '').strip()
            path = os.path.join(outdir, '%s.txt' % line)
            if os.path.isfile(path) and not a.force:
                print('سطر %s: موجود، متساب' % line)
                ok += 1
                continue
            if not url.startswith('http'):
                print('سطر %s: مفيش url' % line)
                bad += 1
                continue
            try:
                text = maestro._fetch(url, timeout=a.timeout)
            except Exception as e:  # noqa: BLE001
                print('سطر %s: فشل — %s' % (line, str(e)[:120]))
                bad += 1
                continue
            with open(path, 'w', encoding='utf-8') as out:
                out.write(text)
            meta = {'url': url, 'http_status': 200, 'bytes': len(text),
                    'fetched_at': datetime.datetime.now(datetime.timezone.utc)
                    .replace(microsecond=0).isoformat(),
                    'tool': 'maestro._fetch (UA متصفح ← curl)'}
            with open(os.path.join(outdir, '%s.json' % line), 'w', encoding='utf-8') as mf:
                json.dump(meta, mf, ensure_ascii=False, indent=1)
            print('سطر %s: %d حرف → %s' % (line, len(text), path))
            ok += 1
    print('تم: %d · فشل: %d' % (ok, bad))
    return 0 if bad == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
