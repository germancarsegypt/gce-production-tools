#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة المصدر — السطر اللي مالوش مصدر مش منشور.

الترتيب الصح: اللي بيكتب السطر هو اللي يعرف هو بيستند على إيه، فالمصدر بيتكتب
معه وقت التأليف (`sources.csv`: line,kind,text,url). البوابة دي بتتحقق بس — مش
بتخمّن مصدر بعد كده، لأن التخمين مش بوابة.

    python3 tools/source_gate.py --ep queue/ep47
    python3 tools/source_gate.py --ep queue/ep47 --check-http

الحكم:
  * سطر من غير صف مصدر، أو صف من غير رابط → **فشل** (٣).
  * صف بيشاور على سطر مش موجود → فشل (مصدر قديم = المانيفست مش مطابق للسكريبت).
  * `--check-http`: 403/429/401 = **المصدر بيرفض الأداة** (مش رابط ميت). السطر ده
    **موقوف** لحد ما حد يقرا المصدر ويكتب `quote` + `read_by` + `read_at` في
    `sources.csv` — وقتها الصف بيعدّي. مفيش براوزر جوه البوابة: البوابة بتتحقق من
    **وجود إثبات**، مش من إن أداة جرت. 404/410/5xx/مش موصول = رابط ميت → فشل.
  * مفيش سطور أو مفيش ملف سطور → فشل، مش «نضيف».
"""
import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lines_io  # noqa: E402

BLOCKED = (401, 403, 429)
URL_RE = re.compile(r'^https?://', re.I)


def read_sources(ep):
    """sources.csv → {رقم السطر: صف}. الرقم ١-أساسي زي ترقيم lines.txt."""
    p = os.path.join(ep, 'sources.csv')
    if not os.path.isfile(p):
        return None, p
    import csv
    rows = {}
    with open(p, encoding='utf-8-sig', newline='') as fh:
        for row in csv.DictReader(fh):
            r = {k: (v or '').strip() for k, v in row.items()}
            try:
                n = int(r.get('line') or '')
            except ValueError:
                continue
            rows[n] = r
    return rows, p


PROOF_COLS = ('quote', 'read_by', 'read_at')


def proof(row):
    """إثبات القراية: اقتباس مكتوب + مين قراه + إمتى.

    البوابة مابتقبلش «براوزر اشتغل» — بتقبل إن حد قرا المصدر وكتب منه. الفرق بين
    بوابة بتتحقق من وجود إثبات وبوابة بتقول إنها اشتغلت.
    """
    return all((row.get(c) or '').strip() for c in PROOF_COLS)


def http_status(url):
    """(كود, سبب). ٠ = مش موصول. مش بنستخدم urllib لأن curl بيقول الحالة الحقيقية."""
    if not subprocess.run(['sh', '-c', 'command -v curl'], capture_output=True).returncode == 0:
        return 0, 'curl مش موجود'
    p = subprocess.run(['curl', '-sS', '-o', '/dev/null', '--max-time', '25', '-L',
                        '-A', 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
                              '(KHTML, like Gecko) Chrome/120.0 Safari/537.36',
                        '-w', '%{http_code}', url], capture_output=True, text=True)
    code = (p.stdout or '').strip()
    try:
        return int(code), ''
    except ValueError:
        return 0, (p.stderr or 'رد مش مفهوم')[:120]


def main():
    ap = argparse.ArgumentParser(description='كل سطر له مصدر، وإلا مفيش نشر')
    ap.add_argument('--ep', required=True, help='مجلد الحلقة (فيه lines.txt وsources.csv)')
    ap.add_argument('--check-http', action='store_true', help='اتأكد إن كل رابط بيرد')
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args()

    lp = os.path.join(a.ep, 'lines.txt')
    if not os.path.isfile(lp):
        print('مفيش lines.txt في %s — مفيش سطور يعني مفيش حكم' % a.ep)
        return 3
    lines = lines_io.read_lines(lp)
    if not lines:
        print('lines.txt فاضي — الفحص ماعدّاش على سطر واحد')
        return 3
    rows, sp = read_sources(a.ep)
    if rows is None:
        print('مفيش sources.csv في %s — كل سطر مالوش مصدر' % a.ep)
        return 3

    missing, nolink, extra = [], [], []
    for n in range(1, len(lines) + 1):
        r = rows.get(n)
        if r is None:
            missing.append(n)
        elif not URL_RE.match(r.get('url') or ''):
            nolink.append(n)
    extra = sorted(n for n in rows if n < 1 or n > len(lines))

    blocked, dead, proven = [], [], []
    if a.check_http:
        for n, r in sorted(rows.items()):
            if n < 1 or n > len(lines):
                continue
            if not URL_RE.match(r.get('url') or ''):
                continue
            code, why = http_status(r['url'])
            if code in BLOCKED:
                # محجوب + مفيش إثبات = موقوف (مش منشور). محجوب + اقتباس مكتوب
                # ومين قراه وإمتى = مقروء فعلًا، والصف بيعدّي.
                if proof(r):
                    proven.append((n, code))
                else:
                    blocked.append((n, code, r['url']))
            elif code < 200 or code >= 400:
                dead.append((n, code or why, r['url']))

    # المحجوب من غير إثبات = السطر مش جاهز للنشر. مش عدّاد ومش «نضيف».
    bad = bool(missing or nolink or extra or dead or blocked)
    if not a.quiet:
        print('%d سطر · %d مصدر · ناقص %d · من غير رابط %d · مصدر لسطر مش موجود %d'
              % (len(lines), len(rows), len(missing), len(nolink), len(extra)))
        for n in missing:
            print('  سطر %-3d مالوش مصدر: %s' % (n, lines[n - 1][:60]))
        for n in nolink:
            print('  سطر %-3d مصدره من غير رابط' % n)
        for n in extra:
            print('  صف مصدر لسطر %d — السكريبت %d سطر بس (مانيفست قديم)' % (n, len(lines)))
        for n, code, url in blocked:
            print('  سطر %-3d موقوف: المصدر بيرفض الأداة (HTTP %s) — محتاج حد يقراه '
                  'ويكتب الاقتباس + read_by + read_at في sources.csv: %s'
                  % (n, code, url[:60]))
        for n, code in proven:
            print('  سطر %-3d مصدره محجوب (HTTP %s) بس عليه إثبات قراية — عدّى'
                  % (n, code))
        for n, why, url in dead:
            print('  سطر %-3d رابط ميت (%s): %s' % (n, why, url[:70]))
        if not bad:
            print('كل سطر له مصدر برابط شغال' if a.check_http else 'كل سطر له مصدر برابط')
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
