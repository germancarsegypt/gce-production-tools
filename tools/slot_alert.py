#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تنبيه واحد للسلوتس الفاضية — مش تنبيه كل يوم.

main، ٣٠ ديسمبر: الحارس الليلي بقى بيفشل لما بكرة مش متغطية، والتنبيه كان بيفتح
issue جديد كل يوم لأن العنوان فيه التاريخ. النتيجة: صندوق مليان نفس الشكوى،
والناس بتتعلم تتجاهله — وده بيرجّعنا لنفس المكان اللي بدأنا منه.

القاعدة هنا:
  * **issue واحد مفتوح** بعنوان ثابت، بيتحدّث في مكانه.
  * الجسم فيه آخر تاريخ اشتغل، وقايمة تواريخ التنبيه (محدودة)، والأوقات الفاضية،
    وسبب البوابة بكلامها.
  * **بيتقفل لوحده** أول ما يوم يتسجل (الحارس يعدّي).

    python3 tools/slot_alert.py fire  --day 2026-12-31 --empty "09:00,13:00" --reasons "..."
    python3 tools/slot_alert.py clear --day 2027-01-01

كود الخروج: ٠ تمام · ٣ فشل نداء gh · ٢ استخدام غلط.
"""
import argparse
import json
import os
import subprocess
import sys

TITLE = 'سلوتس فاضية'
MAX_DATES = 14
# أي تنبيه بنفس العيلة: العنوان القديم كان فيه التاريخ («سلوتس فاضية: 2026-12-31»).
FAMILY = 'سلوتس فاضية'
MARK = 'تواريخ التنبيه:'


def gh(args):
    r = subprocess.run(['gh'] + args, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError('gh %s فشل: %s' % (' '.join(args[:3]), (r.stderr or r.stdout).strip()[:200]))
    return r.stdout


def list_open():
    out = gh(['issue', 'list', '--state', 'open', '--json', 'number,title'])
    try:
        rows = json.loads(out or '[]')
    except Exception:
        rows = []
    return rows


def find_open(rows=None):
    for r in (rows if rows is not None else list_open()):
        if (r.get('title') or '').strip() == TITLE:
            return int(r['number'])
    return None


def retire_duplicates(rows, survivor):
    """يقفل أي تنبيه تاني من نفس العيلة، ويشاور على الباقي.

    ده مش تنظيف مرة واحدة: بيشتغل في كل تشغيل، فلو حاجة فتحت تنبيه تاني بكرة
    بيتقفل لوحده بدل ما يتراكم.
    """
    closed = []
    for r in rows:
        num = int(r.get('number') or 0)
        title = (r.get('title') or '').strip()
        if not num or num == survivor:
            continue
        if not title.startswith(FAMILY):
            continue
        try:
            gh(['issue', 'comment', str(num), '--body',
                'مكرر: التنبيه بقى واحد بعنوان ثابت (#%d). ده اتقفل عشان مايبقاش '
                'فيه تنبيهين مفتوحين لنفس المشكلة.' % survivor])
            gh(['issue', 'close', str(num)])
            closed.append(num)
        except Exception as e:  # noqa: BLE001
            print('تنبيه: #%d ماتقفلش: %s' % (num, e))
    return closed


def merge_dates(body, day):
    """يضيف اليوم لقايمة التواريخ لو مش موجود، ويقصّها على آخر MAX_DATES."""
    dates = []
    for line in (body or '').splitlines():
        if line.startswith(MARK):
            dates = [d.strip() for d in line[len(MARK):].split(',') if d.strip()]
            break
    if day and day not in dates:
        dates.append(day)
    dates = dates[-MAX_DATES:]
    rest = [l for l in (body or '').splitlines() if not l.startswith(MARK)]
    while rest and not rest[-1].strip():
        rest.pop()
    rest.append('%s %s' % (MARK, ', '.join(dates)))
    return '\n'.join(rest) + '\n', dates


def render_fire(day, empty, reasons, dates):
    lines = ['**آخر مرة اشتغل:** %s' % day,
             '',
             '**الأوقات الفاضية:** %s' % (empty or '—'),
             '**سبب البوابة:** %s' % (reasons or '—'),
             '',
             'التنبيه ده واحد ومابيتكررش — بيتحدّث في مكانه، وبيتقفل لوحده أول ما يوم يتسجل.']
    if len(dates) > 1:
        lines += ['', '**%s %s**' % (MARK, ', '.join(dates))]
    return '\n'.join(lines)


def fire(day, empty, reasons):
    rows = list_open()
    num = find_open(rows)
    if num is None:
        body = render_fire(day, empty, reasons, [day])
        gh(['issue', 'create', '--title', TITLE, '--body', body])
        # العنوان الجديد مش معروف قبل الإنشاء، فبنقرا القايمة تاني عشان نقفل
        # أي تنبيه قديم من نفس العيلة.
        dupes = retire_duplicates(list_open(), find_open(list_open()) or 0)
        return 0, 'issue جديد' + (' · اتقفل مكرر: %s' % dupes if dupes else '')
    old = gh(['issue', 'view', str(num), '--json', 'body'])
    try:
        old_body = (json.loads(old or '{}') or {}).get('body') or ''
    except Exception:
        old_body = ''
    _merged, dates = merge_dates(old_body, day)
    gh(['issue', 'edit', str(num), '--body', render_fire(day, empty, reasons, dates)])
    dupes = retire_duplicates(rows, num)
    return 0, ('issue #%d اتحدّث في مكانه' % num
               + (' · اتقفل مكرر: %s' % dupes if dupes else ''))


def clear(day):
    rows = list_open()
    num = find_open(rows)
    if num is None:
        return 0, 'مفيش تنبيه مفتوح'
    gh(['issue', 'comment', str(num), '--body', 'اتقفل: يوم %s اتسجل في الجدول.' % day])
    gh(['issue', 'close', str(num)])
    dupes = retire_duplicates(rows, num)
    return 0, 'issue #%d اتقفل' % num + (' · اتقفل مكرر: %s' % dupes if dupes else '')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['fire', 'clear'])
    ap.add_argument('--day', default='')
    ap.add_argument('--empty', default='')
    ap.add_argument('--reasons', default='')
    a = ap.parse_args()
    if not a.day:
        print('REFUSED: محتاج --day')
        return 2
    if not os.environ.get('GH_TOKEN'):
        print('REFUSED: GH_TOKEN مش متظبط — التنبيه مابيتبعتش من غير توكن')
        return 3
    try:
        rc, msg = (fire(a.day, a.empty, a.reasons) if a.mode == 'fire' else clear(a.day))
    except Exception as e:  # noqa: BLE001
        print('REFUSED: %s' % e)
        return 3
    print('OK ' + msg)
    return rc


if __name__ == '__main__':
    sys.exit(main())
