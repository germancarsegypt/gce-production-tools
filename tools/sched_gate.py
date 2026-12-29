#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الجدول — slots.json قبل ما أي نشر يتخطّط عليه.

`nightly-slots.yml` كان بيقرا `schedule/slots.json` في بايثون مكتوب جوه الـYAML،
وبيرجع ٠ في كل الحالات: ملف مش مقروء، شكل غلط، وقت مش من القايمة — كله «مفيش
تنبيه». ده مش فحص، ده سكوت.

    python3 tools/sched_gate.py                      # صلاحية الشكل
    python3 tools/sched_gate.py --require-day        # وكمان بكرة مليان
    python3 tools/sched_gate.py --date 2026-12-31 --json

الحكم:
  * الملف مش موجود أو مش JSON أو الشكل غلط → **رفض** (٣).
  * وقت في `days` مش من قايمة `slots`، أو يوم مكرر، أو وقت مكرر → رفض.
  * `--require-day`: اليوم المطلوب مالوش سلوتس → رفض. من غيرها الفاضي حالة
    مسجّلة، مش رفض — لأن الجدول بيتغذّى قبل النشر مش قبله.

كود الخروج: ٠ تمام · ٣ رفض · ٢ مفيش مدخل (مع ظرف بيقول كده).
"""
import argparse
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import handoff  # noqa: E402

DEFAULT = os.path.join(os.path.dirname(HERE), 'schedule', 'slots.json')
HHMM = re.compile(r'^([01]\d|2[0-3]):[0-5]\d$')
ISO_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def tomorrow_cairo(now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return (now + datetime.timedelta(hours=2) + datetime.timedelta(days=1)).strftime('%Y-%m-%d')


def check(path, date=None, require_day=False):
    """(checks, reasons, status, report) — الحكم كله هنا، والطباعة بره."""
    checks, reasons = {}, []
    rep = {'path': path, 'date': date, 'slots': [], 'filled': [], 'empty': []}
    if not os.path.isfile(path):
        return ({'file_present': False}, ['مفيش %s' % path], 'blocked', rep)
    checks['file_present'] = True
    try:
        with open(path, encoding='utf-8') as fh:
            d = json.load(fh)
    except ValueError as e:
        return ({'file_present': True, 'json_valid': False},
                ['%s مش JSON: %s' % (path, e)], 'failed', rep)
    checks['json_valid'] = True
    if not isinstance(d, dict):
        return (dict(checks, schema_valid=False),
                ['الشكل لازم قاموس فيه slots وdays'], 'failed', rep)
    slots = d.get('slots')
    days = d.get('days', {})
    ok_schema = isinstance(slots, list) and all(isinstance(s, str) and HHMM.match(s) for s in slots)
    ok_schema = ok_schema and isinstance(days, dict)
    if not ok_schema:
        reasons.append('slots لازم قايمة أوقات HH:MM وdays قاموس — جات slots=%r'
                       % (type(slots).__name__,))
    checks['schema_valid'] = bool(ok_schema)
    slots = slots if isinstance(slots, list) else []
    days = days if isinstance(days, dict) else {}
    rep['slots'] = list(slots)

    checks['slots_unique'] = len(set(slots)) == len(slots)
    if not checks['slots_unique']:
        dup = sorted({s for s in slots if slots.count(s) > 1})
        reasons.append('سلوتس مكررة: %s' % '، '.join(dup[:6]))

    bad_days = [k for k in days if not ISO_DATE.match(str(k))]
    unknown = sorted({s for v in days.values() if isinstance(v, list) for s in v
                      if s not in slots})
    checks['days_are_dates'] = not bad_days
    checks['day_slots_known'] = not unknown
    if bad_days:
        reasons.append('أيام بشكل غلط: %s' % '، '.join(bad_days[:5]))
    if unknown:
        reasons.append('أوقات في days مش من قايمة slots: %s' % '، '.join(unknown[:6]))

    if date:
        filled = [s for s in (days.get(date) or []) if s in slots]
        rep['filled'] = filled
        rep['empty'] = [s for s in slots if s not in filled]
        if require_day:
            checks['target_day_covered'] = bool(filled)
            if not filled:
                reasons.append('اليوم %s مالوش ولا سلوت مليان' % date)

    hard = [k for k, v in checks.items() if v is not True]
    status = 'ok' if not hard else ('blocked' if 'file_present' in hard else 'failed')
    return checks, reasons, status, rep


def main():
    ap = argparse.ArgumentParser(description='بوابة الجدول — slots.json')
    ap.add_argument('--path', default=DEFAULT)
    ap.add_argument('--date', default=None, help='اليوم اللي يتقاس (افتراضي بكرة بتوقيت القاهرة)')
    ap.add_argument('--require-day', action='store_true', help='الفاضي في اليوم المطلوب = رفض')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    date = a.date or tomorrow_cairo()
    checks, reasons, status, rep = check(a.path, date, a.require_day)
    env = handoff.emit_gate('sched', checks, 1.0, artifact=a.path,
                            status=status, reasons=reasons)
    if a.json:
        print(json.dumps({'report': rep, 'envelope': env}, ensure_ascii=False, indent=1))
    else:
        print('%s · %d سلوت · بكرة %s: %d/%d مليان'
              % (a.path, len(rep['slots']), date, len(rep['filled']), len(rep['slots'])))
        if rep['empty']:
            print('  فاضي: ' + '، '.join(rep['empty']))
        for r in reasons:
            print('  رفض: ' + r)
    if status == 'ok':
        return 0
    return 2 if 'file_present' in [k for k, v in checks.items() if v is not True] else 3


if __name__ == '__main__':
    sys.exit(main())
