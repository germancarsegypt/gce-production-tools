#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""سياق الأرقام — ملف واحد، من غير أي اعتماد على الريبو.

    python3 number_context.py --lines lines.txt --sources sources.csv --out ep97_numbers.md
    python3 number_context.py --url https://... --line "العزم كان ألفين وتمانية لفة."
    python3 number_context.py --file page.html --find "2677,2190"
    python3 number_context.py --self-test

**الأداة مش بتحكم.** مش بتقول «مدعوم» ولا «غلط». لكل رقم: الصف اللي في المصدر فيه الرقم
ده، بنصه ومداه — والبني آدم يقرا ويقرر.

**MATCHED قسم · NEAREST قسم.** ممنوع يخرجوا في عمود واحد: صف فيه ٢٨٠٠ جانب رقم ٢٠٠٨ بيبان
«صف مطابق» لو مفيش فاصل. ولو مفيش مطابق، `MATCHED: none` مكتوبة صريحة.

**وكل صف بيتطبع بمداه:** `600 — Units produced: 2190`. من غير العنوان، «٢١٩٠» بتتقري إجمالي،
وهي النسخة القصيرة بس (الإجمالي ٢٦٧٧ = ٢١٩٠ + ٤٢٨ + ٥٩ لاندوليه).

الأرقام في السطور بتتقري **كلام** كمان («ألف وأربعمية وخمسة وتمانين» = 1485) — الكود تحت
من `arabic_numbers.py` زي ما هو.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import time
import sys
import urllib.error
import urllib.request
from datetime import datetime
from html.parser import HTMLParser

UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/124.0 Safari/537.36')
MAX_BYTES = 4 * 1024 * 1024
SKIP_TAGS = {'script', 'style', 'noscript', 'svg', 'template'}


# ---------------------------------------------------------------- أرقام الكلام
# من `arabic_numbers.py` — منطق زي ما هو، من غير أي تعديل.
ONES = {
    'واحد': 1, 'واحدة': 1, 'اتنين': 2, 'اثنين': 2, 'إتنين': 2, 'تون': 2,
    'تلاتة': 3, 'ثلاثة': 3, 'تلات': 3, 'اربعة': 4, 'أربعة': 4, 'اربعه': 4,
    'خمسة': 5, 'خمس': 5, 'ستة': 6, 'ست': 6, 'سبعة': 7, 'سبع': 7,
    'تمانية': 8, 'ثمانية': 8, 'تمانيه': 8, 'تسعة': 9, 'تسع': 9,
}
TENS = {
    'عشرة': 10, 'عشر': 10, 'عشرين': 20, 'تلاتين': 30, 'ثلاثين': 30, 'تلاتيين': 30,
    'اربعين': 40, 'أربعين': 40, 'خمسين': 50, 'ستين': 60, 'سبعين': 70,
    'تمانين': 80, 'ثمانين': 80, 'تسعين': 90,
}
HUNDREDS = {
    'مية': 100, 'مئة': 100, 'مائة': 100, 'ميتين': 200, 'مئتين': 200,
    'تلاتمية': 300, 'ثلاثمائة': 300, 'ربعمية': 400, 'أربعمية': 400, 'اربعمية': 400,
    'خمسمية': 500, 'خمسمائة': 500, 'ستمية': 600, 'ستمائة': 600,
    'سبعمية': 700, 'سبعمائة': 700, 'تمانيةمية': 800, 'ثمانمائة': 800,
    'تسعمية': 900, 'تسعمائة': 900,
}
TEENS = {
    'حداشر': 11, 'اتناشر': 12, 'إتناشر': 12, 'تلاتاشر': 13, 'ثلاثتاشر': 13,
    'اربعتاشر': 14, 'أربعتاشر': 14, 'خمستاشر': 15, 'ستاشر': 16, 'سبعتاشر': 17,
    'تمانتاشر': 18, 'تسعتاشر': 19,
    'احدعشر': 11, 'اثناعشر': 12, 'ثلاثةعشر': 13,
}
SCALES = {
    'ألف': 1000, 'الف': 1000, 'آلاف': 1000, 'الاف': 1000,
    'ألفين': 2000, 'الفين': 2000,
    'مليون': 1000000, 'مليونين': 2000000, 'ملايين': 1000000, 'مليونات': 1000000,
}
ALL_WORDS = {}
for d in (ONES, TENS, TEENS, HUNDREDS, SCALES):
    ALL_WORDS.update(d)

DECIMAL_WORDS = {'فاصلة', 'فاصله', 'نقطة', 'نقطه'}
AR_UNIT_WORDS = {
    'مللى': 'مم', 'مللي': 'مم', 'مم': 'مم', 'سم': 'سم', 'متر': 'م', 'م': 'م',
    'كيلو': 'كجم', 'كجم': 'كجم', 'كيلوجرام': 'كجم', 'لتر': 'لتر',
    'حصان': 'حصان', 'نيوتن': 'نيوتن', 'ثانية': 'ث', 'ثواني': 'ث', 'ث': 'ث',
    'لفة': 'لفة', 'سي': 'سي سي', 'سي سي': 'سي سي', 'كم': 'كم',
}
CONNECT = {'و', 'ثم', 'كام', 'كام؟'}
# «بـسبع سنين» · «ولحداشر» · «فخمسة» — الحرف بيلزق في الكلمة في السكربت.
PREFIX = ('و', 'ب', 'ل', 'ف', 'ك')

NUMWORD = re.compile(r'[^\s،.؛:!؟()\[\]]+')


def _clean(tok):
    # التطويل (ـ) بيتكتب في الكابشنات للتمديد: «بـسبع» — لو مااتشالش، «سبع» بتضيع.
    tok = tok.replace('\u0640', '').replace('\u200c', '')
    return tok.strip('«»"\'.,،؛:!؟؟')


def _lookup(w):
    """الكلمة في أي جدول — ومعاها احتمال إنها متصلة بـ«و» (وأربعمية · وخمسة)."""
    if w in ALL_WORDS:
        return ALL_WORDS[w], 'num'
    if w in DECIMAL_WORDS:
        return None, 'dec'
    if len(w) > 2 and w[0] in PREFIX and w[1:] in ALL_WORDS:
        return ALL_WORDS[w[1:]], 'num'
    return None, None


def words_to_number(tokens):
    """قايمة كلمات → (القيمة أو None, عدد الكلمات اللي اتاكلت).

    «ألف وأربعمية وخمسة وتمانية» = 1488 · «ألفين ومية وتسعين» = 2190 ·
    «ستة آلاف وتلاتمية واتنين وتلاتين» = 6332 · «ألف وتسعمية وستاشر» = 1916 ·
    «ألف وتمانية وتلاتين» = 1830 (تمانية = ٨٠٠ مضمرة، لأن بعدها عشرات).
    """
    total, current, used, seen_any = 0, 0, 0, False
    toks = list(tokens)
    for idx, tok in enumerate(toks):
        w = _clean(tok)
        if not w or w in CONNECT:
            used += 1
            continue
        if w in DECIMAL_WORDS:
            break
        val, kind = _lookup(w)
        if kind == 'dec':
            break
        if kind is None:
            if re.fullmatch(r'[0-9٠-٩]+', w):
                current += int(w.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')))
                seen_any = True
                used += 1
                continue
            break
        base = w[1:] if (len(w) > 2 and w[0] in PREFIX and w[1:] in ALL_WORDS) else w
        nxt = _clean(toks[idx + 1]) if idx + 1 < len(toks) else ''
        nxt_base = (nxt[1:] if (len(nxt) > 2 and nxt[0] in PREFIX and nxt[1:] in ALL_WORDS)
                    else nxt)
        if val >= 1000:                     # مقياس: ألف · ألفين · آلاف · مليون
            if val == 2000:
                total += (current or 1) * 1000 if current else 2000
            elif val == 2000000:
                total += (current or 1) * 1000000 if current else 2000000
            else:
                total += (current or 1) * val
            current = 0
        elif base in ONES and current == 0 and total >= 1000 and nxt_base in TENS:
            # «ألف وتمانية وتلاتين» = ١٨٣٠: تمانية هنا ٨٠٠ مضمرة، مش ٨
            current += val * 100
        else:
            current += val                     # تراكمي: تسعمية + ستاشر = ٩١٦
        seen_any = True
        used += 1
    if not seen_any:
        return None, 0
    return total + current, used


def parse_numbers(text):
    """كل الأرقام في النص — أرقام صريحة أو مكتوبة بالكلام — بالوحدة اللي بعدها لو موجودة."""
    toks = text.split()
    out, i = [], 0
    while i < len(toks):
        w = _clean(toks[i])
        # رقم صريح (عربي-هندي أو لاتيني) — ممكن يكون عشري
        m = re.fullmatch(r'([0-9٠-٩]+(?:[.,٫][0-9٠-٩]+)?)', w)
        if m:
            val = float(m.group(1).translate(str.maketrans('٠١٢٣٤٥٦٧٨٩٫', '0123456789.')))
            unit = _unit_after(toks, i + 1)
            out.append({'text': w, 'value': val, 'kind': 'digits', 'unit': unit})
            i += 1
            continue
        if w in ALL_WORDS or (len(w) > 2 and w[0] in PREFIX and w[1:] in ALL_WORDS):
            # نجمع أطول سلسلة أرقام بالكلام متصلة بـ«و»
            j, value = i, None
            span = []
            while j < len(toks):
                v, used = words_to_number(toks[j:])
                if v is None:
                    break
                span = toks[j:j + used]
                value = v
                j += used
                if j < len(toks) and _clean(toks[j]) in DECIMAL_WORDS:
                    dec_v, dec_used = words_to_number(toks[j + 1:])
                    if dec_v is not None:
                        digits = len(str(dec_v))
                        value = value + dec_v / (10 ** digits)
                        span += toks[j:j + 1 + dec_used]
                        j += 1 + dec_used
                break
            if value is not None:
                unit = _unit_after(toks, j)
                out.append({'text': ' '.join(span), 'value': value,
                            'kind': 'words', 'unit': unit})
                i = j
                continue
        i += 1
    return out


def _unit_after(toks, i):
    while i < len(toks):
        w = _clean(toks[i])
        if not w or w in CONNECT:
            i += 1
            continue
        return AR_UNIT_WORDS.get(w)
    return None


# ---------------------------------------------------------------- تحميل الصفحة

TIMEOUT_S = 6          # مهلة كل محاولة تحميل (urllib وcurl) — التقرير بيشتغل جوه الرندر


def _curl(url, timeout=TIMEOUT_S):
    """محاولة تانية بـcurl لما urllib يترفض (بصمة TLS/HTTP)."""
    info = {'requested_url': url, 'final_url': url, 'status': None, 'content_type': None,
            'bytes': 0, 'sha256': None, 'error': None, 'via': 'curl'}
    if not subprocess.run(['sh', '-c', 'command -v curl'], capture_output=True).stdout:
        info['error'] = 'curl مش موجود'
        return None, info
    p = subprocess.run(['curl', '-sSL', '--max-time', str(timeout), '--compressed',
                        '-A', UA, '-w', '\n%{http_code} %{content_type}', url],
                       capture_output=True)
    if p.returncode != 0 or not p.stdout:
        info['error'] = 'curl فشل (%d)' % p.returncode
        return None, info
    body, _, meta = p.stdout.rpartition(b'\n')
    try:
        code, ctype = meta.decode('utf-8', 'replace').split(' ', 1)
        info['status'] = int(code)
        info['content_type'] = ctype.strip()
    except ValueError:
        # مش بنبلعها: الحالة بتفضل None، والشرط تحت لازم
        # يشوف «مفيش رقم» كفشل. `status = 0` كان بيعدّي كأنه مصدر شغال.
        pass
    if not info['status']:   # None أو 0 (curl بيكتب 000 لما الاتصال يفشل)
        info['error'] = 'رد مش مفهوم: مفيش سطر حالة HTTP (المصدر مش مقروء)'
        return None, info
    if info['status'] >= 400:
        info['error'] = 'HTTP %s' % info['status']
        return None, info
    info['bytes'] = len(body)
    info['sha256'] = hashlib.sha256(body).hexdigest()
    return body, info


def fetch_raw(url, timeout=TIMEOUT_S):
    """(raw bytes, معلومات) — أو (None, معلومات)."""
    info = {'requested_url': url, 'final_url': None, 'status': None, 'content_type': None,
            'bytes': 0, 'sha256': None, 'error': None, 'via': 'urllib'}
    try:
        req = urllib.request.Request(url, headers={'User-Agent': UA,
                                                   'Accept-Language': 'ar,en;q=0.8'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(MAX_BYTES + 1)
            info['final_url'] = r.geturl()
            info['status'] = getattr(r, 'status', None) or r.getcode()
            info['content_type'] = r.headers.get('Content-Type', '')
            info['bytes'] = len(raw)
            if len(raw) > MAX_BYTES:
                info['error'] = 'الصفحة أكبر من %d بايت' % MAX_BYTES
                return None, info
    except urllib.error.HTTPError as e:
        raw, info2 = _curl(url, timeout)
        if raw is not None:
            info2['urllib_error'] = 'HTTP %s' % e.code
            return raw, info2
        info['status'] = e.code
        info['error'] = 'HTTP %s (curl كمان فشل)' % e.code
        return None, info
    except Exception as e:
        raw, info2 = _curl(url, timeout)
        if raw is not None:
            info2['urllib_error'] = '%s: %s' % (type(e).__name__, str(e)[:120])
            return raw, info2
        info['error'] = '%s: %s' % (type(e).__name__, str(e)[:160])
        return None, info
    info['sha256'] = hashlib.sha256(raw).hexdigest()
    return raw, info


# ---------------------------------------------------------------- الصفحة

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
        if tag in SKIP_TAGS:
            self._skip += 1
        elif tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            self._head, self._hbuf = tag, []
        elif tag == 'title':
            self._intitle, self._tbuf = True, []
        if tag in self.BLOCK:
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self._skip:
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
    # عنوان خانة مافيهوش نقطة جملة ولا فاصلة — «as introduced in 1951. A badge such as» مش عنوان
    if re.search(r'[.،؛]', ' '.join(words)):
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
                    # صف جدول = فيه عنوان خانة على طول شماله. رقم في نص جملة مش صف،
                    # حتى لو «العنوان» اللي اتقري هو آخر كام كلمة من الجملة.
                    'row_ok': bool(clean(label)),
                    'section': section,
                    'row': clean(row_text),
                    'context': clean(text[max(0, m.start() - 70):m.end() + 50])})
    return out


def rows_for(value, pnums, tol=0.0):
    """صفوف الجدول بس — الأرقام اللي في نص جملة بتروح PROSE، مش MATCHED."""
    return [p for p in pnums if abs(p['value'] - value) <= tol and p.get('row_ok')]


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


SMALL_MAX = 10          # ١–١٠: أرقام صغيرة. مصدرها الجملة، مش صف في جدول.


def sentences_of(text):
    """الصفحة جمل جمل — عشان الرقم اللي في نص المقال يطلع بجملته."""
    return [x.strip() for x in re.split(r'(?<=[.!?])\s+', text or '') if x.strip()]


def prose_for(value, sentences, k=3, width=140):
    """جمل الصفحة اللي فيها الرقم بنصه — الجملة الأول، وجداول الصفحة بعدها."""
    tok = str(disp(value))
    pat = re.compile(r'(?<![0-9٠-٩.,])%s(?![0-9٠-٩.,])' % re.escape(tok))
    hits = []
    for s in sentences or ():
        m = pat.search(s)
        if not m:
            continue
        a = max(0, m.start() - width // 2)
        b = min(len(s), m.end() + width)
        snip = ('…' if a else '') + s[a:b].strip() + ('…' if b < len(s) else '')
        # شيل زخرفة الويكي/الماركداون: صورة ولينك و<sup>
        snip = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' ', snip)
        snip = re.sub(r'\]\([^)]*\)', ' ', snip)          # بقايا لينك اتقطع في النافذة
        snip = re.sub(r'https?://\S+', ' ', snip)
        snip = re.sub(r'<[^>]{1,40}>', ' ', snip)
        snip = ' '.join(snip.split())
        words = len(re.findall(r'[A-Za-z\u0600-\u06FF]{2,}', snip))
        hits.append((words, snip))
    hits.sort(key=lambda t: -t[0])          # الجملة (كلمات كتير) قبل صفوف الجدول
    return [h[1] for h in hits[:k]]


def sections_for(line, value, pnums, near=3, title=None, sentences=()):
    """(MATCHED, PROSE, NEAREST) — **تلات أقسام، وممنوع يختلطوا**.

    - MATCHED: صف في جدول فيه الرقم بنصه.
    - PROSE: الرقم في نص الصفحة — الحلقة ممكن تكون مدعومة بمقال مش بجدول. لو خرجت
      «مفيش مطابق» على مقال، البني آدم هيرفض حلقة صح.
    - NEAREST: مفيش مطابق — الصفوف اللي في نفس الخانة (أقرب حاجة، مش دليل).
    - أرقام ١–١٠: مصدرها الجملة بس. صف فيه «7» في رقم تليفون أو تاريخ مش دليل.
    """
    small = float(value).is_integer() and 1 <= value <= SMALL_MAX
    prose = ['«%s»' % x for x in prose_for(value, sentences)]
    if small:
        return ([], prose, [])
    rows = rows_for(value, pnums)
    if rows:
        # الصفوف اللي في نفس الخانة الأول: «100» في «W 100» صف مطابق بنصه، بس اللي
        # البني آدم داير عليه هو صف «Acceleration 0-100 km/h». الترتيب مش حكم.
        def score(r):
            lab = (r.get('label') or '').lower()
            hit = sum(1 for k, vals in AR_LABEL.items() if k in line for v in vals if v in lab)
            return -hit
        return (['%s → %s' % (disp(value), show(r, title))
                 for r in sorted(rows, key=score)[:4]], prose, [])
    slot = same_slot(line, pnums, near) or nearest(value, pnums, near)
    return ([], prose, ['%s → %s' % (disp(value), show(r, title)) for r in slot])


def render_sections(matched, prose, near_rows):
    """MATCHED فوق · PROSE في النص · NEAREST تحت — ومفيش دمج بينهم."""
    out = []
    if matched:
        out.append('MATCHED (الصف فيه الرقم بنصه):')
        out += ['  - %s' % x for x in matched]
    else:
        out.append('MATCHED: none')
    if prose:
        out.append('PROSE (الرقم في نص الصفحة):')
        out += ['  - %s' % x for x in prose]
    if near_rows:
        out.append('NEAREST (الرقم مش في الصف — الصف ده مجرد أقرب حاجة):')
        out += ['  - %s' % x for x in near_rows]
    return out


SELFTEST_PROSE = """<html><head><title>Mercedes 300</title></head><body>
<p>The 300 was introduced in 1951.</p>
<p>A badge such as '300' typically referred to a 3.0-litre engine.</p>
<p>Production ended after 7 years.</p>
</body></html>"""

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
    sents = sentences_of(text)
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
        matched, prose, nr = sections_for(line, value, pnums, title=title, sentences=sents)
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
    _m, _p, nr = sections_for('العزم كان ألفين وتمانية لفة.', 2008, pnums, title=title,
                              sentences=sents)
    block = '\n'.join(render_sections(_m, _p, nr))
    if 'MATCHED: none' in block and 'NEAREST' in block:
        print('PASS  رقم مش موجود → MATCHED: none + NEAREST')
    else:
        print('FAIL  رقم مش موجود مش بيقول MATCHED: none')
        bad += 1
    # رقم موجود → MATCHED بس، وممنوع NEAREST
    m2, _p2, n2 = sections_for('اتعملت منها ألفين ومية وتسعين عربية.', 2190, pnums,
                               title=title, sentences=sents)
    if m2 and not n2 and 'NEAREST' not in '\n'.join(render_sections(m2, _p2, n2)):
        print('PASS  رقم موجود → MATCHED بس')
    else:
        print('FAIL  رقم موجود طلع NEAREST كمان')
        bad += 1
    # PROSE: الحلقة ممكن تكون مدعومة بمقال مش بجدول. «مفيش مطابق» على مقال = رفض
    # حلقة صح. والرقم الصغير (١–١٠) مصدره الجملة بس — «7» في رقم تليفون مش دليل.
    ptxt, ptitle, pmarks = scope_text(SELFTEST_PROSE.encode('utf-8'))
    ppnums, psents = page_numbers(ptxt, pmarks), sentences_of(ptxt)
    pm, pp, pn = sections_for('الـ300 كانت 3 لتر', 300, ppnums, title=ptitle,
                              sentences=psents)
    if not pm and pp and 'badge' in ' '.join(pp):
        print('PASS  رقم في نص مقال → PROSE مش MATCHED')
    else:
        print('FAIL  PROSE: matched=%r prose=%r' % (pm, pp))
        bad += 1
    sm, sp, sn = sections_for('بعدها 7 سنين', 7, ppnums, title=ptitle, sentences=psents)
    if not sm and not sn and sp:
        print('PASS  رقم صغير (٧) → PROSE بس، مفيش MATCHED ولا NEAREST')
    else:
        print('FAIL  رقم صغير: matched=%r nearest=%r' % (sm, sn))
        bad += 1
    # كلام عربي → رقم. الحالات دي من تشغيل حقيقي على سطور ep29: التركيب المركب كان بيقف
    # عند «ألف وتسعمية» = ١٩٠٠ ويرمي «وستاشر»، فالأداة كانت بتخترع رقم وتلاقيله صف.
    word_cases = [
        ('الارتفاع كان ألف وأربعمية وخمسة وتمانين مللى', 1485),
        ('ألف وتسعمية وستاشر', 1916),
        ('ألف وتسعمية وتسعة', 1909),
        ('ألف وتسعمية وتمانية وتلاتين', 1938),
        ('ألف وتمانية وتلاتين', 1830),
        ('سبع سنين', 7),
        ('تلاتة', 3),
        ('خمستاشر', 15),
        ('ستة آلاف وتلاتمية واتنين وتلاتين', 6332),
        ('الدايرة اللي حواليها جت سنة ألف وتسعمية وستاشر، يعني بعدها بـسبع سنين', 7),
    ]
    for text, want in word_cases:
        got = [f['value'] for f in parse_numbers(text)]
        if any(abs(v - want) < 1e-6 for v in got):
            print('PASS  «%s» → %s' % (text[:40], want))
        else:
            print('FAIL  «%s» → %r (متوقع %s)' % (text[:40], got, want))
            bad += 1
    if title:
        print('PASS  عنوان الصفحة اتقرا: %s' % title)
    else:
        print('FAIL  عنوان الصفحة مش موجود')
        bad += 1
    # مصدر مش مقروء لازم يقول NOT CHECKED — مش «مفيش مطابق»
    import tempfile
    d = tempfile.mkdtemp()
    io.open(os.path.join(d, 'lines.txt'), 'w', encoding='utf-8').write('الـ300 كانت 3 لتر.\n')
    io.open(os.path.join(d, 'sources.csv'), 'w', encoding='utf-8').write(
        'line,kind,text,url\n0,مقال,x,http://127.0.0.1:9/dead\n')
    out_md = os.path.join(d, 'epNN_numbers.md')
    episode_report(lines_path=os.path.join(d, 'lines.txt'),
                   sources_path=os.path.join(d, 'sources.csv'), out_md=out_md)
    md = io.open(out_md, encoding='utf-8').read() if os.path.exists(out_md) else ''
    if ('NOT CHECKED — المصدر مش مقروء' in md and '⚠️ **المصدر مش مقروء' in md
            and '\nMATCHED: none\n' not in md):
        print('PASS  مصدر مش مقروء → NOT CHECKED (مش MATCHED: none)')
    else:
        print('FAIL  مصدر مش مقروء: المخرَج مش بيقول NOT CHECKED')
        bad += 1
    print('—' * 40)
    # ٧ فحوص ثابتة: NEAREST/none · MATCHED بس · PROSE · رقم صغير · NOT CHECKED · العنوان
    total = len(cases) + 7 + len(word_cases)
    print('%d/%d' % (total - bad, total))
    return 1 if bad else 0



# ---------------------------------------------------------------- وضع الحلقة
#
# المدخل: مجلد الحلقة (`lines.txt` + `sources.csv` بالشكل اللي publish_pack بيقراه).
# المخرَج: ملف `epNN_numbers.md` جانب الحلقة — **sidecar، مش بوابة**. مفيش كود خروج
# بيفشل، ومفيش «مدعوم». البني آدم بيقرا التقرير قبل ما يوافق، وده اللي بيخلي ٢٥ فيديو
# في اليوم ممكنين: مش هيفتح صفحة أرشيف لكل رقم، بس هيقرا تقرير.

def read_lines(ep=None, path=None):
    if path:
        return [l.strip() for l in io.open(path, encoding='utf-8') if l.strip()], \
            os.path.basename(path)
    for name in ('lines.txt', 'script.txt', 'lines_vo.txt'):
        p = os.path.join(ep, name)
        if os.path.exists(p):
            return [l.strip() for l in io.open(p, encoding='utf-8') if l.strip()], name
    return [], None


def read_sources(ep=None, path=None):
    """sources.csv: line,kind,text,url — نفس عقد publish_pack."""
    p = path or os.path.join(ep, 'sources.csv')
    if not os.path.exists(p):
        return [], None
    import csv
    rows = []
    with io.open(p, encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            url = (r.get('url') or '').strip()
            if not url:
                continue
            try:
                ln = int((r.get('line') or '').strip() or 0)
            except ValueError:
                ln = 0
            rows.append({'line': ln, 'kind': (r.get('kind') or '').strip(),
                         'text': (r.get('text') or '').strip(), 'url': url})
    return rows, 'sources.csv'


def load_page(url, cache_dir, min_chars=200, timeout=TIMEOUT_S):
    """الصفحة من الكاش لو موجودة، وإلا تحميل.

    بترجّع (نص, عنوان, علامات, كيف, خطأ). «كيف» = cache/fetched/failed.
    **مصدر مش مقروء ≠ مصدر مفيهوش الرقم.** التفرقة دي هي اللي بتمنع تقرير ساكت
    بيقرا «مفيش دليل» وهو في الحقيقة «الصفحة مقروءتش».
    """
    os.makedirs(cache_dir, exist_ok=True)
    key = hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]
    path = os.path.join(cache_dir, key + '.html')
    if os.path.exists(path) and os.path.getsize(path) > 512:
        raw = open(path, 'rb').read()
        text, title, marks = scope_text(raw)
        if len(text or '') >= min_chars:
            return text, title, marks, 'cache', None
    raw, info = fetch_raw(url, timeout)
    if raw is None:
        return None, None, None, 'failed', info.get('error') or 'مش بتحمّل'
    text, title, marks = scope_text(raw)
    if len(text or '') < min_chars:
        return (text, title, marks, 'failed',
                'نص أقل من %d حرف (%d)' % (min_chars, len(text or '')))
    with open(path, 'wb') as fh:
        fh.write(raw)
    return text, title, marks, 'fetched', None


def episode_report(ep=None, lines_path=None, sources_path=None, out_md=None, near=3,
                   budget_s=45.0):
    """تقرير الأرقام لكل حلقة: كل رقم منطوق، وتحت كل واحد MATCHED أو MATCHED: none."""
    ep = os.path.abspath(ep) if ep else None
    lines, lines_name = read_lines(ep, lines_path)
    sources, src_name = read_sources(ep, sources_path)
    if not lines:
        print(json.dumps({'error': 'مفيش سطور — محتاج --lines'}, ensure_ascii=False))
        return 2
    if not sources:
        print(json.dumps({'error': 'مفيش مصادر بروابط — محتاج --sources'}, ensure_ascii=False))
        return 2

    base_dir = os.path.dirname(os.path.abspath(out_md)) if out_md else (ep or '.')
    cache = os.path.join(base_dir, 'sources_cache')
    pages = []
    t_start = time.time()
    for src in sources:
        # ميزانية زمنية: تقرير الأرقام بيشتغل جوه الرندر، ومصدر ميت واحد كان بيضيف
        # ٥٠ ثانية (٢٥ urllib + ٢٥ curl) على كل رندر — من غير ما حد ياخد باله.
        left = budget_s - (time.time() - t_start)
        if left <= 2:
            pages.append({**src, 'title': None, 'pnums': [], 'how': 'failed', 'ok': False,
                          'err': 'مهلة التقرير (%ds) خلصت قبل التحميل' % int(budget_s),
                          'sents': [],
                          'domain': re.sub(r'^https?://(www\.)?', '', src['url']).split('/')[0]})
            continue
        text, title, marks, how, err = load_page(src['url'], cache,
                                                 timeout=min(TIMEOUT_S, max(2, left)))
        ok = how in ('cache', 'fetched')
        pnums = page_numbers(text, marks) if ok else []
        pages.append({**src, 'title': title, 'pnums': pnums, 'how': how,
                      'ok': ok, 'err': err,
                      'sents': sentences_of(text) if ok else [],
                      'domain': re.sub(r'^https?://(www\.)?', '', src['url']).split('/')[0]})

    def uniq_url(rows):
        seen, out = set(), []
        for p in rows:
            if p['url'] in seen:
                continue
            seen.add(p['url'])
            out.append(p)
        return out

    def pool(lineno):
        """مصادر السطر ده، ولو مفيش يبقى كل المصادر (من غير تكرار لنفس الرابط)."""
        own = uniq_url([p for p in pages if p['line'] == lineno])
        return own or uniq_url([p for p in pages if not p['line']]) or uniq_url(pages)

    body, stats = [], {'numbers': 0, 'matched': 0, 'none': 0, 'unchecked': 0}
    for i, line in enumerate(lines, 1):
        found = parse_numbers(line)
        body.append('')
        body.append('### سطر %d — %s' % (i, line))
        if not found:
            body.append('مفيش أرقام في السطر')
            continue
        for f in found:
            stats['numbers'] += 1
            v = f['value']
            srcs = pool(i)
            live = [p for p in srcs if p['ok']]
            dead = [p for p in srcs if not p['ok']]
            body.append('')
            body.append('**%s** ← «%s»' % (disp(v), f.get('text') or ''))
            if not live:
                # مفيش مصدر اتقرا للسطر ده — «معرفناش» مش «مفيش»
                stats['unchecked'] += 1
                body.append('NOT CHECKED — المصدر مش مقروء: %s'
                            % ' · '.join('%s (%s)' % (d['domain'], d['err'] or 'فشل')
                                         for d in dead))
                continue
            matched, prose, near_rows, from_src = [], [], [], None
            for p in live:
                m, pr, n = sections_for(line, v, p['pnums'], near, p['title'], p['sents'])
                if m:
                    matched += ['%s (%s)' % (x, p['domain']) for x in m]
                    from_src = p['domain']
                if pr and len(prose) < 3:
                    prose += ['%s (%s)' % (x, p['domain']) for x in pr]
                    from_src = from_src or p['domain']
                if n and not near_rows:
                    near_rows = ['%s (%s)' % (x, p['domain']) for x in n]
                    from_src = from_src or p['domain']
            if from_src:
                body[-1] = body[-1] + (' · من %s' % from_src)
            body += render_sections(matched, prose, near_rows)
            if dead:
                body.append('  ⚠️ ومصدر مش مقروء على السطر ده: %s'
                            % ' · '.join('%s (%s)' % (d['domain'], d['err'] or 'فشل')
                                         for d in dead))
            stats['matched' if matched else 'none'] += 1

    tag = (os.path.basename(out_md).replace('_numbers.md', '') if out_md
           else os.path.basename(ep or 'episode'))
    head = ['# %s — الأرقام في السطور' % tag,
            '',
            '**الأداة بتعرض، مش بتحكم.** تحت كل رقم: الصف اللي في المصدر بنصه ومداه.',
            'MATCHED = الصف فيه الرقم بنصه · PROSE = الرقم في نص الصفحة بجملته ·',
            'MATCHED: none = الصفحة اتقرت والرقم مش في صف · NEAREST = أقرب حاجة، مش دليل ·',
            'NOT CHECKED = المصدر مقروءش، فمعرفناش.',
            '',
            '- السطور: %s (%d سطر) · المصادر: %s (%d مصدر)'
            % (lines_name, len(lines), src_name, len(sources)),
            '- أرقام: %d · مطابق: %d · مفيش مطابق: %d · مش متفحص: %d'
            % (stats['numbers'], stats['matched'], stats['none'], stats['unchecked']),
            '- اتولد: %s' % datetime.now().strftime('%Y-%m-%d %H:%M')]
    for p in uniq_url(pages):
        if p['ok']:
            head.append('- مصدر: %s — %s%s' % (p['domain'], p['url'],
                                               ' (كاش)' if p['how'] == 'cache' else ''))
        else:
            head.append('⚠️ **المصدر مش مقروء: %s — %s · مفيش أي فحص اتعمل على المصدر ده**'
                        % (p['domain'], p['err'] or 'فشل'))
    md = '\n'.join(head + body) + '\n'

    out = out_md or os.path.join(ep, '%s_numbers.md' % os.path.basename(ep))
    with io.open(out, 'w', encoding='utf-8') as fh:
        fh.write(md)
    print('التقرير: %s' % out)
    print('أرقام %d · مطابق %d · مفيش مطابق %d · مش متفحص %d · سطور %d · مصادر %d'
          % (stats['numbers'], stats['matched'], stats['none'], stats['unchecked'],
             len(lines), len(sources)))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url')
    ap.add_argument('--file')
    ap.add_argument('--line', action='append', default=[])
    ap.add_argument('--lines', help='ملف فيه سطر في كل سطر')
    ap.add_argument('--out', help='ملف JSON')
    ap.add_argument('--near', type=int, default=3, help='لما الرقم مش موجود: كام أقرب رقم نعرضه')
    ap.add_argument('--find', help='أرقام مفصولة بفاصلة: طلّع كل صف في المصدر فيهم الرقم ده')
    ap.add_argument('--episode', help='مجلد الحلقة: lines.txt + sources.csv → epNN_numbers.md')
    ap.add_argument('--sources', help='sources.csv (line,kind,text,url) — مع --lines و--out')
    ap.add_argument('--out-md', help='مكان تقرير الحلقة (افتراضي: جانب الحلقة)')
    ap.add_argument('--self-test', action='store_true', help='اختبار سريع من غير نت')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.episode or a.sources:
        return episode_report(a.episode, a.lines, a.sources, a.out_md or a.out, a.near)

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
        raw, info = fetch_raw(a.url)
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
    sents = sentences_of(text)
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
            v = parse_numbers(tok)
            val = v[0]['value'] if v else to_float(tok)
            rows = rows_for(val, pnums) if val is not None else []
            print('## %s' % tok)
            print('\n'.join(render_sections(
                ['%s → %s' % (tok, show(r, title)) for r in rows[:6]],
                ['«%s»' % x for x in prose_for(val, sents)] if val is not None else [], [])))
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
        found = parse_numbers(line)
        entry = {'line': line, 'numbers': []}
        if not found:
            print('مفيش أرقام في السطر')
            print('')
            entry['numbers'] = []
            out['lines'].append(entry)
            continue
        for f in found:
            v = f['value']
            matched, prose, nr = sections_for(line, v, pnums, a.near, title, sents)
            print('**%s** ← «%s»' % (disp(v), f.get('text') or ''))
            print('\n'.join(render_sections(matched, prose, nr)))
            print('')
            entry['numbers'].append({'value': disp(v), 'text': f['text'], 'unit': f['unit'],
                                     'matched': matched, 'prose': prose,
                                     'nearest': nr})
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
