#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة مراجعة الصور — الشرط «المراجع مش اللي عمل الشغل»، مش «المراجع إنسان».

**اللي كان غلط:** الشرط القديم كان `by in ("agent","task","instinct","self","me","")`
— أي مراجعة مصدرها وكيل بترفض. النتيجة إن كل حلقة محتاجة محمد يبص على الصور
بنفسه، وده مايقفش على ٢٥ فيديو في اليوم.

**الشرط الصح:**
  * كل صف لازم يكون فيه مراجع **مسمّى** (`by`). صف بدون مراجع = رفض.
  * `by_kind` لازم يتسجل: `human` أو `agent`. من غيره = رفض (مش عارفين مين راجع).
  * `by` لازم يكون **مختلف** عن اللي عمل الشغل (`producer`). نفس المعرّف = رفض،
    ولو الصف بيقول غير كده (`by_kind` مختلف عن `producer_kind`) = رفض كمان —
    التناقض في الصف نفسه مش تفصيلة.
  * `--human-only`: مراجع إنسان بس. **ده للحالات الحساسة** (صور فيها ناس أو لوحات
    أو أطفال) — السياسة نفسها في `RULES.md`، والكود بينفّذ العلم بس.

    python3 gates/check_photos.py review.tsv [--human-only] [--json]

الشكل (TSV بسطر رأس، أو JSONL بكائن لكل سطر):
    photo	producer	producer_kind	by	by_kind	verdict	flags
    img_012.png	copywriter-3	agent	photo-reviewer-1	agent	approve	-
    img_014.png	photo-agent	agent	mohamed	human	approve	people

كود الخروج: ٠ كل الصفوف عدّت · ٣ صف مرفوض (وبيقول ليه ومين) · ٢ مفيش مدخل.
"""
import argparse
import json
import os
import sys

KINDS = ('human', 'agent')
VERDICTS = ('approve', 'reject')


def load(path):
    if not os.path.isfile(path):
        return None, 'مفيش الملف: %s' % path
    raw = open(path, encoding='utf-8').read().strip()
    if not raw:
        return None, 'الملف فاضي: %s' % path
    rows = []
    if raw.lstrip().startswith('{'):
        for i, line in enumerate(raw.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except ValueError as e:
                return None, 'سطر %d مش JSON: %s' % (i, e)
            d['_line'] = i
            rows.append(d)
        return rows, None
    lines = raw.splitlines()
    head = [h.strip() for h in lines[0].split('\t')]
    need = {'photo', 'producer', 'by', 'by_kind', 'verdict'}
    if not need.issubset(set(head)):
        return None, 'الرأس ناقص: محتاج %s · لقيت %s' % ('، '.join(sorted(need)), '، '.join(head))
    for i, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split('\t')]
        if len(parts) < len(head):
            parts += [''] * (len(head) - len(parts))
        d = dict(zip(head, parts))
        d['_line'] = i
        rows.append(d)
    return rows, None


def check(row, human_only):
    """(ok, reasons) — كل سبب بيسمّي الصف والحقل، مش «مرفوض»."""
    r = []
    photo = row.get('photo') or '؟'
    by = (row.get('by') or '').strip()
    kind = (row.get('by_kind') or '').strip().lower()
    prod = (row.get('producer') or '').strip()
    pkind = (row.get('producer_kind') or '').strip().lower()
    verdict = (row.get('verdict') or '').strip().lower()

    if not by:
        r.append('%s: مفيش مراجع مسمّى (by فاضي)' % photo)
    if kind not in KINDS:
        r.append('%s: by_kind لازم human أو agent — جاي «%s»' % (photo, kind or 'فاضي'))
    if by and prod and by == prod:
        r.append('%s: المراجع هو اللي عمل الشغل (%s) — مراجعة النفس مش مراجعة' % (photo, by))
    if pkind in KINDS and kind in KINDS and pkind != kind and by and prod and by == prod:
        r.append('%s: الصف بيقول منتج %s ومراجع %s لنفس المعرّف' % (photo, pkind, kind))
    if verdict not in VERDICTS:
        r.append('%s: verdict لازم approve أو reject — جاي «%s»' % (photo, verdict or 'فاضي'))
    if human_only and kind == 'agent':
        r.append('%s: الحالة دي محتاجة مراجع إنسان (--human-only) — اللي راجع %s' % (photo, by))
    return (not r), r


def main():
    ap = argparse.ArgumentParser(description='بوابة مراجعة الصور')
    ap.add_argument('review')
    ap.add_argument('--human-only', action='store_true',
                    help='الحالات الحساسة (ناس · لوحات · أطفال) — السياسة في RULES.md')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    rows, err = load(a.review)
    if rows is None:
        print('MISSING_INPUT: %s' % err)
        return 2
    if not rows:
        print('MISSING_INPUT: مفيش صفوف في %s' % a.review)
        return 2

    out, bad, rejected = [], 0, 0
    for row in rows:
        ok, reasons = check(row, a.human_only)
        if not ok:
            bad += 1
        if (row.get('verdict') or '').strip().lower() == 'reject':
            rejected += 1
        out.append({'photo': row.get('photo'), 'by': row.get('by') or '',
                    'by_kind': row.get('by_kind') or '', 'ok': ok, 'reasons': reasons,
                    'line': row.get('_line')})

    if a.json:
        print(json.dumps({'rows': out, 'bad': bad, 'rejected': rejected}, ensure_ascii=False, indent=1))
    else:
        for o in out:
            mark = 'عدّى' if o['ok'] else 'رفض'
            print('  %-6s %-16s by=%-16s kind=%-5s %s'
                  % (mark, o['photo'], o['by'] or '—', o['by_kind'] or '—',
                     '؛ '.join(o['reasons'])))
        print('%d صف · %d عدّى · %d رفض · %d صورة مرفوضة من المراجع'
              % (len(out), len(out) - bad, bad, rejected))
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
