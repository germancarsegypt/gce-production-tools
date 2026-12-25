#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""سياق الأرقام: لكل رقم في السطر، كل صف في المصدر فيه الرقم ده — والعنوان بتاعه.

    python3 tools/number_context.py --url https://.../600.xhtml?oid=5054 \
        --line "العزم كان ألفين وتمانية لفة." --line "الارتفاع كان ألف وأربعمية وتمانية وتمانين مللى."

**الأداة مش بتحكم.** مش بتقول «مدعوم» ولا «غلط». بتعرض: الرقم ده ظهر في المصدر فين،
وكل مرة جنبه إيه — والبني آدم يبص ويقرر في ثواني.

**وكل صف بيتطبع بمداه:** `600 — Units produced: 2190`. من غير العنوان، «٢١٩٠» بتتقري
إجمالي، وهي النسخة القصيرة بس (الإجمالي ٢٦٧٧ = ٢١٩٠ + ٤٢٨ + ٥٩ لاندوليه). الرقم يمشي مع
مدى المصدر، والمدى يبان — وإلا الغلطة بتبقى مستخبية جوه صف صحيح.

**ليه:** الغلط الحقيقي مش «رقم مش موجود في المصدر». الغلط إن الرقم **موجود في خانة
تانية**: «2,190» بتاع النسخة القصيرة مش الإجمالي، و«2800» لفة/دقيقة مش عزم. أي أداة
بتسأل «الرقم ده في الصفحة؟» بتعدّي الغلطين دول وبتقول «مدعوم» — وده أسوأ من الرفض.

الأرقام في السطر بتتقري **كلام** كمان («ألف وأربعمية وخمسة وتمانين» = 1485) عن طريق
`arabic_numbers.py`، واللي في الصفحة بيتقري أرقام (عربي-هندي أو لاتيني، بفاصلة آلاف أو
من غيرها).
"""
import argparse
import json
from html.parser import HTMLParser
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


class Scope(HTMLParser):
    """نص الصفحة + عنوانها + عنوان كل قسم جواها.

    العنوان لازم يبان جانب كل صف: `Units produced: 2190` لوحدها مضللة — الرقم ده بتاع
    صفحة «600» (النسخة القصيرة)، مش عيلة الـ600 كلها. الصف من غير مداه = غلطة مستخبية.
    """

    BLOCK = ('p', 'div', 'br', 'li', 'tr', 'td', 'th', 'section', 'article',
             'h1', 'h2', 'h3', 'h4', 'h5', 'h6')

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self._skip = [], 0
        self.title, self._intitle, self._tbuf = None, False, []
        self._head, self._hbuf = None, []

    def handle_starttag(self, tag, attrs):
        if tag in CC.SKIP_TAGS:
            self._skip += 1
        elif tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            self._head, self._hbuf = tag, []
        elif tag == 'title':
            self._intitle, self._tbuf = True, []
        if tag in self.BLOCK:
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in CC.SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6') and self._head:
            sec = ' '.join(''.join(self._hbuf).split())
            if sec:
                self.parts.append('\x01%s\x01' % sec)
            self._head, self._hbuf = None, []
        elif tag == 'title' and self._intitle:
            self.title = ' '.join(''.join(self._tbuf).split())
            self._intitle = False
        if tag in self.BLOCK:
            self.parts.append(' ')

    def handle_data(self, data):
        if self._skip:
            return
        if self._intitle:
            self._tbuf.append(data)
        elif self._head:
            self._hbuf.append(data)
        else:
            self.parts.append(data)

    def text(self):
        return ' '.join(''.join(self.parts).split())


def scope_text(raw, charset='utf-8'):
    """bytes → (نص فيه علامات الأقسام, عنوان الصفحة, [(مكان, عنوان القسم)]).

    العلامات بتفضل جوه النص عشان أماكن الأرقام تفضل صح؛ بتتشال وقت العرض بس.
    """
    try:
        page = raw.decode(charset, 'replace')
    except LookupError:
        page = raw.decode('utf-8', 'replace')
    if not (page.lstrip()[:1] == '<' or '<html' in page[:400].lower()):
        return ' '.join(page.split()), None, []
    p = Scope()
    p.feed(page)
    text = p.text()
    marks = [(m.start(), m.group(1)) for m in re.finditer(r'\x01([^\x01]{1,90})\x01', text)]
    return text, p.title, marks


MARK = re.compile(r'\x01[^\x01]{1,90}\x01')


def clean(s):
    """نص للعرض: من غير علامات الأقسام."""
    return ' '.join(MARK.sub(' ', s or '').split())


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


def page_numbers(text, marks=()):
    """كل رقم في الصفحة، والعنوان بتاعه، ونص الصف زي ما هو في المصدر."""
    out = []
    spans = [(m.start(), m.end()) for m in MARK.finditer(text)]
    for m in NUMRE.finditer(text):
        if any(a <= m.start() < b for a, b in spans):     # رقم جوه عنوان قسم
            continue
        v = to_float(m.group(0))
        if v is None:
            continue
        label, lstart = label_before(text, m.start())
        unit = None
        um = UNIT_AFTER.match(text[m.end():m.end() + 12])
        if um:
            unit = um.group(1)
        if lstart is not None:
            # نبدأ من أول كلمة: مقطع زي «roduction» مش صف
            while lstart < m.start() and lstart > 0 and (text[lstart - 1].isalnum()
                                                         or text[lstart - 1] == '_'):
                lstart += 1
            row_text = text[lstart:m.end()] + ((' ' + unit) if unit else '')
        else:
            row_text = text[max(0, m.start() - 40):m.end()] + ((' ' + unit) if unit else '')
        section = None
        for off, sec in marks:
            if off < m.start():
                section = sec
        out.append({'value': v, 'token': m.group(0), 'offset': m.start(),
                    'label': clean(label), 'unit': unit,
                    'section': section,
                    'row': clean(row_text),
                    'context': clean(text[max(0, m.start() - 70):m.end() + 50])})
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


def scope_label(row, title=None):
    """مدى الصف: عنوان الصفحة، وعنوان القسم لو فيه."""
    sec = (row.get('section') or '').strip()
    ti = (title or '').strip()
    if sec and ti and sec.lower() != ti.lower() and not ti.lower().startswith(sec.lower()):
        return '%s › %s' % (ti, sec)
    return ti or sec


def show(row, title=None):
    """الصف زي ما هو في المصدر، ومعاه مداه — عشان الرقم ما يتقراش بره خانته."""
    base = row.get('row') or row['token']
    sc = scope_label(row, title)
    return ('%s — %s' % (sc, base)) if sc else base


def uniq(rows):
    seen, out = set(), []
    for r in rows:
        key = (r.get('row'), r['value'])
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def disp(v):
    return int(v) if float(v).is_integer() else v


def sections_for(line, value, pnums, near=3, title=None):
    """(المطابق, القريب) — **قسمين منفصلين، وممنوع يخرجوا في نفس العمود**.

    الخلط بينهم هو غلطة ep97: صف فيه ٢٨٠٠ جانب رقم ٢٠٠٨ بيبان «صف مطابق» لو مفيش
    فاصل. المطابق قسم، والقريب قسم تاني، و«MATCHED: none» مكتوبة صريحة.
    """
    rows = rows_for(value, pnums)
    if rows:
        return (['%s → %s' % (disp(value), show(r, title)) for r in rows[:4]], [])
    slot = same_slot(line, pnums, near) or nearest(value, pnums, near)
    return ([], ['%s → %s' % (disp(value), show(r, title)) for r in slot])


def render_sections(matched, near_rows):
    """الشكل اللي العين بتقراه: MATCHED فوق، NEAREST تحت، ومفيش دمج بينهم."""
    out = []
    if matched:
        out.append('MATCHED (الصف فيه الرقم بنصه):')
        out += ['  - %s' % x for x in matched]
    else:
        out.append('MATCHED: none')
        if near_rows:
            out.append('NEAREST (الرقم مش في الصف — الصف ده مجرد أقرب حاجة):')
            out += ['  - %s' % x for x in near_rows]
    return out


SELFTEST_PAGE = """<html><head><title>600</title></head><body><h2>Technical data</h2>
<p>Rated output: 250 hp at 4000 rpm</p>
<p>Rated torque: 51 mkg at 2800 rpm</p>
<p>Acceleration 0-100 km/h: 9.7 s</p>
<p>Height: 1485 mm</p>
<p>Units produced: 2190</p>
<p>Wheelbase: 3200 mm</p></body></html>"""


def self_test():
    """اختبار على صفحة صناعية: الرقم الموجود، والرقم اللي في خانة تانية، ومن غير حكم."""
    text, title, marks = scope_text(SELFTEST_PAGE.encode('utf-8'))
    pnums = page_numbers(text, marks)
    cases = [
        # (السطر, الرقم, لازم القسم يحتوي إيه, القسم الصح)
        ('العزم كان ألفين وتمانية لفة.', 2008, ['Rated torque', '2800'], 'nearest'),
        ('من صفر لمية في سبعة فاصلة سبعة ثانية.', 7.7, ['Acceleration', '9.7'], 'nearest'),
        ('الارتفاع كان ألف وأربعمية وتمانين مللى.', 1488, ['Height', '1485'], 'nearest'),
        ('الارتفاع كان ألف وأربعمية وخمسة وتمانين مللى.', 1485, ['Height: 1485 mm'],
         'matched'),
        ('اتعملت منها ألفين ومية وتسعين عربية.', 2190, ['Units produced: 2190'], 'matched'),
    ]
    bad = 0
    for line, value, must, want in cases:
        matched, nr = sections_for(line, value, pnums, title=title)
        mine, other = (matched, nr) if want == 'matched' else (nr, matched)
        blob = ' '.join(mine)
        why = []
        if not mine:
            why.append('القسم %s فاضي' % want)
        if other:
            why.append('طلع في القسم التاني كمان')
        why += ['ناقص: %s' % m for m in must if m not in blob]
        if title not in blob:
            why.append('مفيش مدى')
        why += ['حكم: %s' % w for w in ('مدعوم', 'غلط', 'صح ') if w in blob]
        print('%s  %-8s %-6s %s' % ('PASS' if not why else 'FAIL', want, value,
                                    ' · '.join(why) if why else mine[0][:80]))
        bad += 1 if why else 0
    # رقم مش موجود → لازم «MATCHED: none» صريحة + قسم NEAREST
    _m, nr = sections_for('العزم كان ألفين وتمانية لفة.', 2008, pnums, title=title)
    block = '\n'.join(render_sections(_m, nr))
    if 'MATCHED: none' in block and 'NEAREST' in block:
        print('PASS  رقم مش موجود → MATCHED: none + NEAREST')
    else:
        print('FAIL  رقم مش موجود مش بيقول MATCHED: none')
        bad += 1
    # رقم موجود → MATCHED بس، وممنوع NEAREST
    m2, n2 = sections_for('اتعملت منها ألفين ومية وتسعين عربية.', 2190, pnums, title=title)
    if m2 and not n2 and 'NEAREST' not in '\n'.join(render_sections(m2, n2)):
        print('PASS  رقم موجود → MATCHED بس')
    else:
        print('FAIL  رقم موجود طلع NEAREST كمان')
        bad += 1
    # الرقم اللي في السطر بكلام عربي لازم يتقري صح
    words = AN.parse('الارتفاع كان ألف وأربعمية وخمسة وتمانين مللى')
    got = [f['value'] for f in words]
    if 1485.0 in got:
        print('PASS  كلام عربي → 1485')
    else:
        print('FAIL  كلام عربي → %r' % got)
        bad += 1
    if title:
        print('PASS  عنوان الصفحة اتقرا: %s' % title)
    else:
        print('FAIL  عنوان الصفحة مش موجود')
        bad += 1
    print('—' * 40)
    print('%d/%d' % (len(cases) + 4 - bad, len(cases) + 4))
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
        info = {'final_url': 'file://' + os.path.abspath(a.file), 'bytes': len(raw),
                'status': 200}
        text, title, marks = scope_text(raw)
    else:
        raw, info = CC.fetch_raw(a.url)
        if raw is None:
            print(json.dumps({'source': info, 'error': 'الصفحة مش بتحمّل'},
                             ensure_ascii=False, indent=1))
            return 2
        ctype = (info.get('content_type') or '').lower()
        if 'pdf' in ctype or (info.get('final_url') or '').lower().endswith('.pdf'):
            print(json.dumps({'source': info, 'error': 'المصدر PDF — الأداة بتقرا HTML/نص بس'},
                             ensure_ascii=False, indent=1))
            return 2
        charset = 'utf-8'
        m = re.search(r'charset=([\w-]+)', ctype)
        if m:
            charset = m.group(1)
        text, title, marks = scope_text(raw, charset)
    if text is None:
        print(json.dumps({'source': info, 'error': 'الصفحة مش بتحمّل'}, ensure_ascii=False,
                         indent=1))
        return 2

    pnums = page_numbers(text, marks)
    out = {'source': {**info, 'title': title, 'text_chars': len(text),
                      'numbers_found': len(pnums)},
           'note': 'الأداة بتعرض السياق بس — مش بتقول مدعوم ولا غلط. القرار للبني آدم.',
           'lines': []}

    if a.find:
        # وضع «فين الرقم ده في المصدر»: كل صف فيه الرقم، زي ما هو. مفيد لما السؤال
        # «الصفحة فيها ٢٦٧٧ ولا لأ» — الجواب صفوف، مش «أه/لأ».
        print('# الأرقام دي فين في المصدر — %s%s'
              % ((title + ' · ') if title else '', info.get('final_url') or ''))
        print('')
        for tok in [t.strip() for t in a.find.split(',') if t.strip()]:
            v = AN.parse(tok)
            val = v[0]['value'] if v else to_float(tok)
            rows = rows_for(val, pnums) if val is not None else []
            print('## %s' % tok)
            print('\n'.join(render_sections(
                ['%s → %s' % (tok, show(r, title)) for r in rows[:6]], [])))
            print('')
        print('')
        print('الصفحة: %s بايت · %d رقم · %s'
              % (info.get('bytes'), len(pnums), info.get('final_url')))
        return 0

    print('# سياق الأرقام — %s%s' % ((title + ' · ') if title else '',
                                     info.get('final_url') or ''))
    print('')
    print('**الأداة بتعرض، مش بتحكم.** كل رقم في السطر، وكل صف في المصدر فيه نفس الرقم.')
    print('')
    for line in lines:
        print('## %s' % line)
        found = AN.parse(line)
        entry = {'line': line, 'numbers': []}
        if not found:
            print('مفيش أرقام في السطر')
            print('')
            entry['numbers'] = []
            out['lines'].append(entry)
            continue
        for f in found:
            v = f['value']
            matched, nr = sections_for(line, v, pnums, a.near, title)
            print('\n'.join(render_sections(matched, nr)))
            print('')
            entry['numbers'].append({'value': disp(v), 'text': f['text'], 'unit': f['unit'],
                                     'matched': matched, 'nearest': nr})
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
