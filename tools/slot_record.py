#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بعد رفع ناجح: اكتب اليوم والسلوت في `schedule/slots.json`.

main، ٣٠ ديسمبر: `slots.json` كان بيتبني بإيد ومحدش بيغذّيه، فـ`days` فضل فاضي،
والحارس الليلي كان بيقول «مفيش جدول متغذّي» ويعدّي. الحارس بقى يرفض الفاضي —
يعني لازم حاجة تكتب. الكتابة دي بتحصل **بعد رفع ناجح بس**، فالخط الأحمر بكرة
يبقى معناه حاجة حقيقية: يوم محدش جدوله.

    slot_record.py --date 2026-12-31 --slot 21:00 --platform youtube
    slot_record.py --from-publish-at 2026-12-31T19:00:00Z --platform youtube

الشكل: `days[YYYY-MM-DD] = {"youtube": ["21:00"], "tiktok": [...]}` — قاموس منصة
لأوقات، عشان السقف اليومي يبقى قابل للفحص (القايمة المسطحة مش بتقول المنصة).

الكتابة: ملف مؤقت + `os.replace`، وبعدها **قراية تانية ومقارنة** — أداة بتكتب ملف
لازم تقرا اللي كتبته (قاعدة الريبو)، وإلا الكتابة الناقصة بتبان نجاح.

كود الخروج: ٠ اتسجل · ٣ مرفوض (تاريخ/وقت غلط أو الملف مش صالح) · ٢ استخدام غلط.
"""
import argparse
import datetime
import json
import os
import sys
import tempfile

DEFAULT = os.path.join('schedule', 'slots.json')
DATE_FMT = '%Y-%m-%d'
TIME_RE = r'^\d{2}:\d{2}$'


def cairo_slot(publish_at):
    """(التاريخ، الوقت) بتوقيت القاهرة من وقت نشر ISO/UTC."""
    t = datetime.datetime.fromisoformat(str(publish_at).replace('Z', '+00:00'))
    t = t + datetime.timedelta(hours=2)
    return t.strftime(DATE_FMT), t.strftime('%H:%M')


def record(path, date, slot, platform='youtube'):
    """يرجّع (ok, message, day_dict). بيرمي ValueError لو المدخل مش صالح."""
    if not (isinstance(date, str) and len(date) == 10 and date[4] == '-' and date[7] == '-'):
        raise ValueError('التاريخ مش YYYY-MM-DD: %r' % (date,))
    if not (isinstance(slot, str) and len(slot) == 5 and slot[2] == ':'):
        raise ValueError('الوقت مش HH:MM: %r' % (slot,))
    try:
        datetime.datetime.strptime(date, DATE_FMT)
        datetime.datetime.strptime(slot, '%H:%M')
    except Exception:
        raise ValueError('تاريخ/وقت مش صالح: %r %r' % (date, slot))

    if not os.path.isfile(path):
        raise ValueError('مفيش ملف جدول: %s' % path)
    with open(path, encoding='utf-8') as f:
        d = json.load(f)
    if not isinstance(d, dict):
        raise ValueError('الجدول مش كائن JSON: %s' % path)

    slots = d.get('slots') or []
    if slot not in slots:
        raise ValueError('الوقت %s مش من قايمة slots (%s)' % (slot, '، '.join(slots)))

    days = d.get('days')
    if not isinstance(days, dict):
        days = {}
    day = days.get(date)
    note = ''
    if isinstance(day, list):
        # الشكل القديم: قايمة مسطحة من غير منصة. بنحوّلها على يوتيوب ونقول.
        day = {'youtube': list(day)}
        note = ' (شكل قديم اتحوّل: قايمة → {"youtube": [...]})'
    elif not isinstance(day, dict):
        day = {}
    times = list(day.get(platform) or [])
    if slot in times:
        return True, 'مسجل أصلاً: %s %s/%s' % (date, platform, slot), day
    times.append(slot)
    times = sorted(set(times))
    day[platform] = times
    days[date] = day
    d['days'] = days

    # كتابة ذرّية: مؤقت في نفس المجلد، وبعدين replace.
    folder = os.path.dirname(os.path.abspath(path)) or '.'
    fd, tmp = tempfile.mkstemp(prefix='.slots_', suffix='.json', dir=folder)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
            f.write('\n')
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)

    # قراية تانية ومقارنة — الكتابة اللي مش متأكدة إنها وصلت مش كتابة.
    with open(path, encoding='utf-8') as f:
        back = json.load(f)
    got = ((back.get('days') or {}).get(date) or {}).get(platform) or []
    if slot not in got:
        raise ValueError('الكتابة مامسكتش: %s/%s مش في الملف بعد الحفظ' % (date, platform))
    return True, 'اتسجل: %s %s/%s%s' % (date, platform, slot, note), day


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--path', default=DEFAULT)
    ap.add_argument('--date', default='')
    ap.add_argument('--slot', default='')
    ap.add_argument('--from-publish-at', dest='publish_at', default='',
                    help='وقت النشر ISO/UTC — التاريخ والوقت بيتحسبوا بتوقيت القاهرة')
    ap.add_argument('--platform', default='youtube')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    date, slot = a.date, a.slot
    if a.publish_at:
        try:
            date, slot = cairo_slot(a.publish_at)
        except Exception as e:  # noqa: BLE001
            print('REFUSED: --from-publish-at مش وقت ISO مقروء (%s): %s' % (a.publish_at, e))
            return 3
    if not (date and slot):
        print('REFUSED: محتاج --date و--slot، أو --from-publish-at')
        return 2

    try:
        ok, msg, day = record(a.path, date, slot, a.platform)
    except ValueError as e:
        print('REFUSED: %s' % e)
        return 3
    if a.json:
        print(json.dumps({'ok': ok, 'date': date, 'slot': slot,
                          'platform': a.platform, 'day': day, 'path': a.path},
                         ensure_ascii=False))
    else:
        print('OK ' + msg)
    return 0


if __name__ == '__main__':
    sys.exit(main())
