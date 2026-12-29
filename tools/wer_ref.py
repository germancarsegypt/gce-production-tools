#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""المرجع اللي بيتقاس عليه WER: لازم يكون النص اللي اتسجّل، مش نص تاني شبهه.

**العيب اللي بيقفله:** الحلقة عندها أكتر من نص: `cards.csv` (اللي بيتكتب على
الشاشة) و`lines_vo.txt` (اللي بيتنطق) و`beats.csv` (خطة الرندر). لو قست WER
بمقارنة التفريغ بـ`cards.csv` والكروت مختصرة عن السكربت، الفرق بين النصين
بيتحسب **غلط في السمع** — رقم كداب على سطور سليمة.

المانيفست بيحمل `text_sha256` لكل سطر. الأداة بتقارن كل مصدر نص بالبصمات وتقول
مين المصدر اللي الصوت اتولد منه فعلاً — واللي مش مطابق بيتقال رقمه.

    python3 tools/wer_ref.py --manifest vo/manifest.json --cards cards.csv [--beats beats.csv] [--lines lines_vo.txt]

كود الخروج: ٠ فيه مصدر مطابق · ٣ مفيش مصدر مطابق (والفرق بيقول أنهي سطور) · ٢ استخدام غلط.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import sys


def _h(t):
    return hashlib.sha256((t or '').strip().encode('utf-8')).hexdigest()


def _rows(path):
    with io.open(path, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def sources(manifest, cards=None, beats=None, lines=None):
    """[(اسم المصدر, [نصوص], عدد السطور)] — كل مصدر بترتيبه."""
    out = []
    n = len(manifest.get('lines') or [])
    if cards:
        rows = _rows(cards)
        out.append(('cards', [(r.get('sub') or r.get('title') or '').strip() for r in rows], len(rows)))
    if beats:
        rows = _rows(beats)
        cap = 'cap' if rows and 'cap' in rows[0] else ('sub' if rows and 'sub' in rows[0] else '')
        if cap:
            out.append(('beats.' + cap, [(r.get(cap) or '').strip() for r in rows], len(rows)))
    if lines:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import lines_io
        ls = lines_io.read_lines(lines)
        out.append(('lines', ls, len(ls)))
    return out, n


def compare(manifest, texts):
    """(مطابق, مختلف[]) — بصمة كل سطر في المانيفست مقابل النص."""
    entries = manifest.get('lines') or []
    bad = []
    for i, e in enumerate(entries):
        t = texts[i] if i < len(texts) else None
        if t is None or _h(t) != e.get('text_sha256'):
            bad.append(int(e.get('n') or i + 1))
    return len(entries) - len(bad), bad


def main():
    ap = argparse.ArgumentParser(description='مين النص اللي الصوت اتولد منه؟')
    ap.add_argument('--manifest', required=True, help='vo/manifest.json')
    ap.add_argument('--cards', default='', help='cards.csv (نص الشاشة)')
    ap.add_argument('--beats', default='', help='beats.csv (خطة الرندر)')
    ap.add_argument('--lines', default='', help='lines_vo.txt (السكربت المنطوق)')
    ap.add_argument('--json', default='', help='تقرير JSON')
    a = ap.parse_args()
    if not (a.cards or a.beats or a.lines):
        print('محتاج مصدر واحد على الأقل: --cards أو --beats أو --lines', file=sys.stderr)
        return 2
    if not os.path.exists(a.manifest):
        print('مفيش مانيفست: %s' % a.manifest, file=sys.stderr)
        return 2
    try:
        man = json.load(io.open(a.manifest, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        print('المانيفست مش مقروء: %s' % e, file=sys.stderr)
        return 2
    srcs, n = sources(man, a.cards or None, a.beats or None, a.lines or None)
    if not n:
        print('المانيفست فاضي — مفيش بصمات أتقارن بيها', file=sys.stderr)
        return 2
    report, best = [], None
    for name, texts, count in srcs:
        good, bad = compare(man, texts)
        report.append({'source': name, 'lines': count, 'match': good, 'mismatch': bad})
        print('%-14s %d سطر · مطابق %d/%d%s'
              % (name, count, good, n, (' · مختلف: ' + '،'.join(map(str, bad[:8]))) if bad else ''))
        if best is None or good > best['match']:
            best = report[-1]
    if a.json:
        with io.open(a.json, 'w', encoding='utf-8') as f:
            json.dump({'lines': n, 'sources': report, 'best': best}, f, ensure_ascii=False, indent=1)
    if best and best['match'] == n:
        print('المرجع: %s — مطابق لبصمات المانيفست بالكامل' % best['source'])
        return 0
    top = best['match'] if best else 0
    print('GATE: مفيش مصدر نص مطابق للمانيفست (أحسن واحد %s بـ%d/%d) — '
          'القياس على نص تاني بيحسب فرق النص كأنه غلط في السمع'
          % (best['source'] if best else '—', top, n))
    return 3


if __name__ == '__main__':
    sys.exit(main())
