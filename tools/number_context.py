#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""سياق الأرقام: لكل رقم في السطر، كل صف في المصدر فيه الرقم ده — والعنوان بتاعه.

    python3 tools/number_context.py --url https://.../600.xhtml?oid=5054 \
        --line "العزم كان ألفين وتمانية لفة." --line "الارتفاع كان ألف وأربعمية وتمانية وتمانين مللى."

**الأداة مش بتحكم.** مش بتقول «مدعوم» ولا «غلط». بتعرض: الرقم ده ظهر في المصدر فين،
وكل مرة جنبه إيه — والبني آدم يبص ويقرر في ثواني.

**ليه:** الغلط الحقيقي مش «رقم مش موجود في المصدر». الغلط إن الرقم **موجود في خانة
تانية**: «2,190» بتاع النسخة القصيرة مش الإجمالي، و«2800» لفة/دقيقة مش عزم. أي أداة
بتسأل «الرقم ده في الصفحة؟» بتعدّي الغلطين دول وبتقول «مدعوم» — وده أسوأ من الرفض.

الأرقام في السطر بتتقري **كلام** كمان («ألف وأربعمية وخمسة وتمانين» = 1485) عن طريق
`arabic_numbers.py`، واللي في الصفحة بيتقري أرقام (عربي-هندي أو لاتيني، بفاصلة آلاف أو
من غيرها).
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import arabic_numbers as AN      # noqa: E402
import claim_check as CC         # noqa: E402

DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')
NUMRE = re.compile(r'[0-9٠-٩][0-9٠-٩,٬.]*')
UNIT_WORDS = {'km/h', 'mkg', 'nm', 'n·m', 'lb·ft', 'mm', 'cm', 'kg', 'kw', 'hp', 'ps',
              'rpm', 's', 'cc', 'l', 'mpg', '%', 'at', 'in', 'psi'}
# الوحدة والخانة بالعربي → اللي بيقابله في الصفحة. من غير الخريطة دي، الرقم اللي مش موجود
# بيرجع «أقرب أرقام» مالهاش معنى (سنين ومقاسات عشوائية) بدل الصف اللي في نفس الخانة.
AR_UNIT = {'مللى': 'mm', 'مللي': 'mm', 'مم': 'mm', 'سم': 'cm', 'متر': 'm', 'كيلو': 'kg',
           'كجم': 'kg', 'حصان': 'hp', 'ثانية': 's', 'لفة': 'rpm', 'نيوتن': 'Nm',
           'سي': 'cc', 'لتر': 'l', 'كم': 'km/h'}
AR_LABEL = {'عزم': ('torque',), 'ارتفاع': ('height',), 'طول': ('length',),
            'عرض': ('width',), 'وزن': ('weight', 'kerb'), 'قوة': ('output', 'hp', 'ps'),
            'سعة': ('capacity', 'displacement', 'cc'), 'سرعة': ('speed', 'acceleration'),
            'استهلاك': ('consumption',), 'خزان': ('tank',), 'فرامل': ('brake',),
            'قاعدة': ('wheelbase',), 'نسبة': ('ratio',), 'ضغط': ('compression',)}

UNIT_AFTER = re.compile(r'^\s*(km/h|mkg|Nm|N·m|lb·ft|mm|cm|kg|kW|hp|PS|rpm|s|cc|l|mpg|%)'
                        r'\b', re.IGNORECASE)


def to_float(tok):
    t = tok.translate(DIGITS).replace('٬', '').replace(',', '')
    t = t.rstrip('.')
    try:
        return float(t)
    except ValueError:
        return None


def label_before(text, start, window=200):
    """العنوان اللي قبل الرقم على طول. بترجّع (العنوان, مكان بدايته في النص).

    آخر «:» قبل الرقم، وبعد كده بنشيل من أول المقطع أي كلمة فيها رقم أو وحدة —
    عشان «Rated output: 250 hp at 4000 rpm Rated torque: 51 mkg at **2800** rpm»
    تدّي «Rated torque» مش «250 hp at 4000 rpm Rated torque».
    """
    left = text[max(0, start - window):start]
    idx = left.rfind(':')
    if idx == -1:
        return None, None
    seg = left[:idx]
    prev = seg.rfind(':')
    if prev != -1:
        seg = seg[prev + 1:]
    off = idx - len(seg)                      # مكان بداية المقطع في left
    words = seg.split()
    dropped = 0
    while words and (re.search(r'[0-9]', words[0]) or words[0].lower() in UNIT_WORDS):
        dropped += len(words[0]) + 1
        words.pop(0)
    if not words or len(words) > 6:
        return None, None
    label = ' '.join(words)
    if not re.search(r'[A-Za-z\u0600-\u06FF]', label):
        return None, None
    abs_start = max(0, start - window) + off + dropped
    # لو «»:» مش في الآخر بعد التنضيف، بنكمّل من مكان العنوان
    return label, abs_start


def page_numbers(text):
    """كل رقم في الصفحة، والعنوان بتاعه، ونص الصف زي ما هو في المصدر."""
    out = []
    for m in NUMRE.finditer(text):
        v = to_float(m.group(0))
        if v is None:
            continue
        label, lstart = label_before(text, m.start())
        unit = None
        um = UNIT_AFTER.match(text[m.end():m.end() + 12])
        if um:
            unit = um.group(1)
        if lstart is not None:
            row_text = text[lstart:m.end()] + ((' ' + unit) if unit else '')
        else:
            row_text = text[max(0, m.start() - 40):m.end()] + ((' ' + unit) if unit else '')
        out.append({'value': v, 'token': m.group(0), 'offset': m.start(),
                    'label': label, 'unit': unit,
                    'row': ' '.join(row_text.split()),
                    'context': text[max(0, m.start() - 70):m.end() + 50].strip()})
    return out


def rows_for(value, pnums, tol=0.0):
    return [p for p in pnums if abs(p['value'] - value) <= tol]


def same_slot(line, pnums, k=4):
    """الصفوف اللي في **نفس الخانة**: نفس الوحدة أو نفس اسم الخانة بالعربي."""
    words = [w.strip('.,،«»') for w in line.split()]
    units = {AR_UNIT[w] for w in words if w in AR_UNIT}
    labels = set()
    for w2 in words:
        for key, vals in AR_LABEL.items():
            if key in w2:
                labels.update(vals)
    hits = []
    for p in pnums:
        lab = (p.get('label') or '').lower()
        label_hit = any(v in lab for v in labels) if labels else False
        pu = p.get('unit') or ''
        unit_hit = bool(pu) and any(
            pu == u if u in ('s', 'l', 'm') else pu.lower() == u.lower() for u in units)
        if label_hit or unit_hit:
            hits.append((label_hit * 2 + unit_hit, p))
    hits.sort(key=lambda t: (-t[0], abs(t[1]['value'])))
    if any(p.get('label') for _, p in hits):
        hits = [(sc, p) for sc, p in hits if p.get('label')]
    return uniq([p for _, p in hits])[:k]


def nearest(value, pnums, k=3):
    scored = sorted(pnums, key=lambda p: abs(p['value'] - value))
    return scored[:k]


def show(row):
    """الصف زي ما هو في المصدر — عشان البني آدم يشوف الخانة والرقم مع بعض."""
    return row.get('row') or row['token']


def uniq(rows):
    seen, out = set(), []
    for r in rows:
        key = (r.get('row'), r['value'])
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def cell_for(line, value, pnums, near=3):
    """خانة الجدول لرقم واحد: الصف اللي فيه الرقم، أو الصفوف اللي في نفس الخانة.

    بترجّع (نص الخانة, صفوف الرقم, صفوف نفس الخانة). ومفيش أي حكم — مفيش «مدعوم» ولا «غلط».
    """
    rows = rows_for(value, pnums)
    slot = [] if rows else same_slot(line, pnums, near)
    if rows:
        cell = ' · '.join('**%s**' % show(r) for r in rows[:4])
        if len(rows) > 4:
            cell += ' · (+%d)' % (len(rows) - 4)
    elif slot:
        cell = ('**الرقم ده مش في الصفحة.** الصفوف اللي في نفس الخانة: '
                + ' · '.join('**%s**' % show(r) for r in slot))
    else:
        nr = nearest(value, pnums, near)
        cell = ('**الرقم ده مش في الصفحة.** أقرب أرقام فيها: '
                + ' · '.join(show(r) for r in nr)) if nr else 'الرقم ده مش في الصفحة.'
    return cell, rows, slot


SELFTEST_PAGE = """<html><body><h2>Technical data</h2>
<p>Rated output: 250 hp at 4000 rpm</p>
<p>Rated torque: 51 mkg at 2800 rpm</p>
<p>Acceleration 0-100 km/h: 9.7 s</p>
<p>Height: 1485 mm</p>
<p>Units produced: 2190</p>
<p>Wheelbase: 3200 mm</p></body></html>"""


def self_test():
    """اختبار على صفحة صناعية: الرقم الموجود، والرقم اللي في خانة تانية، ومن غير حكم."""
    t = CC.Text()
    t.feed(SELFTEST_PAGE)
    pnums = page_numbers(t.text())
    cases = [
        # (السطر, الرقم, لازم الخانة تحتوي إيه)
        ('العزم كان ألفين وتمانية لفة.', 2008, ['Rated torque', '2800']),
        ('من صفر لمية في سبعة فاصلة سبعة ثانية.', 7.7, ['Acceleration', '9.7']),
        ('الارتفاع كان ألف وأربعمية وتمانية وتمانين مللى.', 1488, ['Height', '1485']),
        ('الارتفاع كان ألف وأربعمية وخمسة وتمانين مللى.', 1485, ['Height: 1485 mm']),
        ('اتعملت منها ألفين ومية وتسعين عربية.', 2190, ['Units produced: 2190']),
    ]
    bad = 0
    for line, value, must in cases:
        cell, rows, slot = cell_for(line, value, pnums)
        missing = [m for m in must if m not in cell]
        verdict = [w for w in ('مدعوم', 'غلط', 'صح ') if w in cell]
        ok = not missing and not verdict
        print('%s  %-8s %s' % ('PASS' if ok else 'FAIL', value,
                               ('ناقص: %s' % missing) if missing else cell[:90]))
        if not ok:
            bad += 1
    # الرقم اللي في السطر بكلام عربي لازم يتقري صح
    words = AN.parse('الارتفاع كان ألف وأربعمية وخمسة وتمانين مللى')
    got = [f['value'] for f in words]
    if 1485.0 in got:
        print('PASS  كلام عربي → 1485')
    else:
        print('FAIL  كلام عربي → %r' % got)
        bad += 1
    print('—' * 40)
    print('%d/%d' % (len(cases) + 1 - bad, len(cases) + 1))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url')
    ap.add_argument('--file')
    ap.add_argument('--line', action='append', default=[])
    ap.add_argument('--lines', help='ملف فيه سطر في كل سطر')
    ap.add_argument('--out', help='ملف JSON')
    ap.add_argument('--near', type=int, default=3, help='لما الرقم مش موجود: كام أقرب رقم نعرضه')
    ap.add_argument('--find', help='أرقام مفصولة بفاصلة: طلّع كل صف في المصدر فيهم الرقم ده')
    ap.add_argument('--self-test', action='store_true', help='اختبار سريع من غير نت')
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    lines = list(a.line)
    if a.lines:
        lines += [l.strip() for l in open(a.lines, encoding='utf-8') if l.strip()]
    if not lines and not a.find:
        print('محتاج --line أو --lines أو --find', file=sys.stderr)
        return 2
    if not a.url and not a.file:
        print('محتاج --url أو --file', file=sys.stderr)
        return 2

    if a.file:
        raw = open(a.file, 'rb').read()
        page = raw.decode('utf-8', 'replace')
        p = CC.Text()
        p.feed(page)
        text = p.text()
        info = {'final_url': 'file://' + os.path.abspath(a.file), 'bytes': len(raw),
                'status': 200}
    else:
        text, info = CC.fetch(a.url)
    if text is None:
        print(json.dumps({'source': info, 'error': 'الصفحة مش بتحمّل'}, ensure_ascii=False,
                         indent=1))
        return 2

    pnums = page_numbers(text)
    out = {'source': {**info, 'text_chars': len(text), 'numbers_found': len(pnums)},
           'note': 'الأداة بتعرض السياق بس — مش بتقول مدعوم ولا غلط. القرار للبني آدم.',
           'lines': []}

    if a.find:
        # وضع «فين الرقم ده في المصدر»: كل صف فيه الرقم، زي ما هو. مفيد لما السؤال
        # «الصفحة فيها ٢٦٧٧ ولا لأ» — الجواب صفوف، مش «أه/لأ».
        print('# الأرقام دي فين في المصدر — %s' % (info.get('final_url') or ''))
        print('')
        print('| الرقم | الصفوف في المصدر |')
        print('|---|---|')
        for tok in [t.strip() for t in a.find.split(',') if t.strip()]:
            v = AN.parse(tok)
            val = v[0]['value'] if v else to_float(tok)
            rows = rows_for(val, pnums) if val is not None else []
            print('| %s | %s |' % (tok, ' · '.join('**%s**' % show(r) for r in rows)
                                   if rows else '**مفيش صف فيه الرقم ده.**'))
        print('')
        print('الصفحة: %s بايت · %d رقم · %s'
              % (info.get('bytes'), len(pnums), info.get('final_url')))
        return 0

    print('# سياق الأرقام — %s' % (info.get('final_url') or ''))
    print('')
    print('**الأداة بتعرض، مش بتحكم.** كل رقم في السطر، وكل صف في المصدر فيه نفس الرقم.')
    print('')
    print('| السطر | الرقم | اللي في المصدر |')
    print('|---|---|---|')

    for line in lines:
        found = AN.parse(line)
        entry = {'line': line, 'numbers': []}
        if not found:
            print('| %s | — | مفيش أرقام في السطر |' % line)
            entry['numbers'] = []
            out['lines'].append(entry)
            continue
        for f in found:
            v = f['value']
            disp = int(v) if float(v).is_integer() else v
            cell, rows, slot = cell_for(line, v, pnums, a.near)
            print('| %s | %s | %s |' % (line, disp, cell))
            entry['numbers'].append({'value': disp, 'text': f['text'], 'unit': f['unit'],
                                     'found': bool(rows),
                                     'rows': [{k: r[k] for k in
                                               ('value', 'token', 'label', 'unit', 'context')}
                                              for r in rows[:6]],
                                     'same_slot': [{k: r[k] for k in
                                                    ('value', 'token', 'label', 'unit', 'context')}
                                                   for r in slot]})
        out['lines'].append(entry)

    print('')
    print('الصفحة: %s بايت · %d رقم · %s'
          % (info.get('bytes'), len(pnums), info.get('final_url')))
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
        print('JSON: %s' % a.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
