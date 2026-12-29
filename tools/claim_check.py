#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تحقق من جملة مقابل مصدر: الاقتباس الحرفي هو الحكم الوحيد.

    python3 tools/claim_check.py --url https://example.com/part --claim "الجملة زي ما هي"
    python3 tools/claim_check.py --url ... --claims claims.txt      # جملة في كل سطر
    python3 tools/claim_check.py --file page.html --claim "..."      # صفحة محفوظة

القواعد في الكود، مش في الكلام:

1. **الاقتباس الحرفي هو الحكم الوحيد.** مفيش «قريب كفاية» ومفيش «المعنى واحد».
   إما الجملة موجودة في نص الصفحة، أو مفيش دعم.
2. **أقرب تطابق فيه فرق في رقم أو وحدة = رفض.** «٢٥٬٠٠٠» و«٢٨٬٠٠٠» مش نفس الحاجة،
   ومش «تقريب».
3. **مفيش تطابق حرفي → «مفيش دعم في الصفحة».** مفيش اختراع اقتباس.
4. **بيطلّع الملف اللي اتقرا** (المسار + sha256 + الحجم + نوع المحتوى + الحالة) عشان
   البني آدم يعرف إذا كانت الصفحة اتحمّلت أصلًا ولا لأ.
5. **مفيش أي API مدفوع:** `urllib` من المكتبة القياسية بس.

المخرَج: JSON على الشاشة (و`--out` لو عايز ملف) + كود خروج 0 لو كل الجمل مدعومة،
3 لو فيه جملة واحدة مش مدعومة (RULES 42: ١ = وقعة، مش رفض)، 2 لو الصفحة نفسها مش بتحمّل.
"""
import argparse
import difflib
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import handoff  # noqa: E402import urllib.error
import urllib.request
from html.parser import HTMLParser

UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/124.0 Safari/537.36')
MAX_BYTES = 4 * 1024 * 1024
SKIP_TAGS = {'script', 'style', 'noscript', 'svg', 'template'}


class Text(HTMLParser):
    """نص الصفحة بس: مفيش tags ولا script ولا style. بيفصل بين البلوكات بمسافة واحدة."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self._skip += 1
        elif tag in ('p', 'div', 'br', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'td', 'th',
                     'section', 'article', 'title'):
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag in ('p', 'div', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'td', 'th',
                     'section', 'article'):
            self.parts.append(' ')

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)

    def text(self):
        return ' '.join(''.join(self.parts).split())



def _curl(url):
    """محاولة تانية بـcurl. بترجّع (bytes أو None, معلومات)."""
    info = {'requested_url': url, 'final_url': url, 'status': None, 'content_type': None,
            'bytes': 0, 'sha256': None, 'path': None, 'error': None, 'via': 'curl'}
    if not shutil.which('curl'):
        info['error'] = 'curl مش موجود'
        return None, info
    p = subprocess.run(['curl', '-sSL', '--max-time', '25', '--compressed',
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
        # 403/429/401 = الموقع بيرفض الأداة، مش إن الرابط غلط. الفرق مهم: ده
        # بيتقرا ببراوزر، واللي بيعتمد عليه ما ينشرش لحد ما يتأكد — والفيديو
        # كله مايقفش عشان موقع بيحجب curl.
        if info['status'] in (401, 403, 429):
            info['blocked'] = True
            info['error'] = ('المصدر بيرفض الأداة (HTTP %s) — محتاج قراية ببراوزر'
                             % info['status'])
        else:
            info['error'] = 'HTTP %s' % info['status']
        return None, info
    info['bytes'] = len(body)
    info['sha256'] = hashlib.sha256(body).hexdigest()
    return body, info


def _decode(raw, info):
    """bytes → نص (HTML بيتفك بـText، غيره نص عادي)."""
    ctype = (info['content_type'] or '').lower()
    if 'pdf' in ctype or (info.get('final_url') or '').lower().endswith('.pdf'):
        info['error'] = 'المصدر PDF — الأداة بتقرا HTML/نص بس (مش هتخمّن جوه PDF)'
        return None, info
    charset = 'utf-8'
    m = re.search(r'charset=([\w-]+)', ctype)
    if m:
        charset = m.group(1)
    try:
        page = raw.decode(charset, 'replace')
    except LookupError:
        page = raw.decode('utf-8', 'replace')
    if 'html' in ctype or page.lstrip()[:1] == '<':
        p = Text()
        p.feed(page)
        return p.text(), info
    return ' '.join(page.split()), info


def fetch_raw(url):
    """بيرجّع (raw bytes, معلومات) — أو (None, معلومات). عشان اللي عايز يقرا HTML بنفسه."""
    return _get(url)


def fetch(url):
    """بيرجّع (نص الصفحة, معلومات الملف) — أو (None, معلومات) لو فشلت."""
    raw, info = _get(url)
    if raw is None:
        return None, info
    return _decode(raw, info)


def _get(url):
    """تحميل خام. بيرجّع (raw, info) — أو (None, info)."""
    info = {'requested_url': url, 'final_url': None, 'status': None, 'content_type': None,
            'bytes': 0, 'sha256': None, 'path': None, 'error': None}
    try:
        req = urllib.request.Request(url, headers={'User-Agent': UA,
                                                   'Accept-Language': 'ar,en;q=0.8'})
        with urllib.request.urlopen(req, timeout=25) as r:
            raw = r.read(MAX_BYTES + 1)
            info['final_url'] = r.geturl()
            info['status'] = getattr(r, 'status', None) or r.getcode()
            info['content_type'] = r.headers.get('Content-Type', '')
            info['bytes'] = len(raw)
            if len(raw) > MAX_BYTES:
                info['error'] = 'الصفحة أكبر من %d بايت — مش هقراها كلها' % MAX_BYTES
                return None, info
    except urllib.error.HTTPError as e:
        # بعض المواقع بترفض urllib (بصمة TLS/HTTP) وبتقبل curl عادي. بنجرّب curl قبل
        # ما نقول إن الصفحة مش بتحمّل — وإحنا بنقول بأي طريقة اتقرت.
        raw, info2 = _curl(url)
        if raw is not None:
            info2['via'] = 'curl'
            info2['urllib_error'] = 'HTTP %s' % e.code
            return raw, info2
        info['status'] = e.code
        info['error'] = 'HTTP %s (curl كمان فشل)' % e.code
        return None, info
    except Exception as e:                                  # DNS، timeout، شهادة، إلخ
        raw, info2 = _curl(url)
        if raw is not None:
            info2['via'] = 'curl'
            info2['urllib_error'] = '%s: %s' % (type(e).__name__, str(e)[:120])
            return raw, info2
        info['error'] = '%s: %s' % (type(e).__name__, str(e)[:160])
        return None, info

    info['sha256'] = hashlib.sha256(raw).hexdigest()
    return raw, info


# توحيد شكل الأرقام **للمقارنة بس**: ٢٥٠٠٠ و25000 نفس الرقم، والفرق في الشكل مش في
# المعلومة. كمان فاصلة الآلاف (٬ أو ,) بتتشال لأنها شكل مش قيمة. كل تحويل بيحتفظ بمكانه
# في النص الأصلي، فالاقتباس اللي بيرجع للبني آدم بيتقص من نص الصفحة **زي ما هو**.
DMAP = {ord(a): b for a, b in zip('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٬٫',
                                  '01234567890123456789,.')}


def cmp_build(s):
    """(نص المقارنة, خريطة مكان كل حرف فيه -> مكانه في الأصل)."""
    out, pos = [], []
    for i, ch in enumerate(s or ''):
        if ch in ',٬':
            continue
        out.append(ch.translate(DMAP))
        pos.append(i)
    return ''.join(out), pos


def norm(s):
    """تطبيع الحروف البيضا بس. مفيش توحيد همزات ولا تشكيل — الاقتباس حرف حرف."""
    return ' '.join((s or '').split())


UNITS = ('جنيه', 'دولار', 'يورو', 'كم', 'كجم', 'كيلو', 'لتر', 'حصان', 'نيوتن', 'متر',
         'مم', 'سم', 'لتر/100كم', '٪', '%', 'rpm', 'nm', 'hp', 'km', 'kg', 'l')


def units(s):
    """الوحدات اللي في النص. نفس الرقم بوحدة تانية = رفض، مش تقريب."""
    t = (s or '').lower()
    return sorted({u for u in UNITS if u in t})


NUM = re.compile(r'[0-9٠-٩][0-9٠-٩.,٬٫]*\s*(?:%|٪|كم|كجم|كيلو|لتر|حصان|نيوتن|متر|مم|سم|كم/س|rpm|nm|hp|km|kg)?',
                 re.IGNORECASE)


def numbers(s):
    out = []
    for m in NUM.finditer(s or ''):
        tok = ' '.join(m.group(0).split())
        if re.search(r'[0-9٠-٩]', tok):
            out.append(tok)
    return out


def find(page_text, claim):
    """بيرجّع dict: supported / number_mismatch / unit_mismatch / no_support + مكان الاقتباس.

    الحكم الأول حرفي بحت. لو مفيش تطابق حرفي، بنقيس **أطول جزء مشترك** بين الجملة والصفحة:
    لو الجزء المشترك طويل (≥٧٥٪ من الجملة) يبقى فيه نص قريب وبنقول **ليه** اترفض (رقم أو
    وحدة). لو الجزء المشترك قصير، يبقى مفيش دعم — ومفيش «أقرب نص» وهمي يتقال للبني آدم.
    """
    c = norm(claim)
    if not c:
        return {'verdict': 'no_support', 'why': 'جملة فاضية'}
    pc, ppos = cmp_build(page_text)
    cc, _ = cmp_build(c)
    idx = pc.find(cc)
    if idx >= 0 and cc:
        start = ppos[idx]
        end = ppos[idx + len(cc) - 1] + 1
        return {'verdict': 'supported', 'offset': start,
                'sentence_no': page_text[:start].count('.') + 1,
                'quote': page_text[start:end],
                'context': page_text[max(0, start - 90):end + 90]}

    sm = difflib.SequenceMatcher(None, cc, pc, autojunk=False)
    m = sm.find_longest_match(0, len(cc), 0, len(pc))

    # النافذة اللي بنقارن بيها = نص الصفحة اللي فيه أطول جزء مشترك، بنفس طول الجملة.
    # التشابه بيتقاس على النافذة دي بس — على الصفحة كلها بيطلع صفر دايمًا لأن الصفحة
    # أكبر بمرات من الجملة.
    ws_cmp = max(0, m.b - m.a)
    we_cmp = min(len(pc), ws_cmp + len(cc))
    ws = ppos[ws_cmp] if ws_cmp < len(ppos) else 0
    we = (ppos[we_cmp - 1] + 1) if 0 < we_cmp <= len(ppos) else len(page_text)
    win_orig = page_text[ws:we]
    win_cmp = pc[ws_cmp:we_cmp]
    share = difflib.SequenceMatcher(None, cc, win_cmp, autojunk=False).ratio()

    if share < 0.85:
        return {'verdict': 'no_support',
                'why': 'مفيش تطابق حرفي، والتشابه في أقرب نص %.1f%% بس — مفيش دعم في الصفحة'
                       % (100 * share),
                'similarity_pct': round(100 * share, 1),
                'nearest': win_orig, 'nearest_offset': ws}

    cn, wn = numbers(cc), numbers(win_cmp)
    if cn and wn and cn != wn:
        return {'verdict': 'number_mismatch',
                'why': 'أقرب تطابق يختلف في الأرقام — ده رفض مش تقريب',
                'claim_numbers': cn, 'source_numbers': wn,
                'nearest': win_orig, 'nearest_offset': ws,
                'similarity_pct': round(100 * share, 1)}
    cu, wu = units(cc), units(win_cmp)
    if cu != wu:
        return {'verdict': 'unit_mismatch',
                'why': 'نفس الرقم بوحدة مختلفة — ده رفض',
                'claim_units': cu, 'source_units': wu,
                'nearest': win_orig, 'nearest_offset': ws,
                'similarity_pct': round(100 * share, 1)}

    # ٩٩.٥٪+ = مطابقة بعد توحيد المسافات/شكل الأرقام. أقل من كده = **قريبة مش حرفية**،
    # ومش مدعومة: جملة ٩٢٪ ممكن تكون جملة تانية خالص بنفس الكلمات الأساسية.
    if share >= 0.995:
        return {'verdict': 'supported', 'offset': ws, 'quote': win_orig,
                'sentence_no': page_text[:ws].count('.') + 1,
                'matched_after_normalizing': True,
                'context': page_text[max(0, ws - 90):we + 90],
                'similarity_pct': round(100 * share, 1)}

    return {'verdict': 'near_match',
            'why': 'قريبة مش حرفية — راجعها بنفسك. مش مدعومة.',
            'source_sentence': win_orig,
            'nearest_offset': ws,
            'similarity_pct': round(100 * share, 1),
            'diff': char_diff(c, win_orig)}


def char_diff(claim, source, limit=6):
    """الفرق بالحرف: اللي في الجملة مقابل اللي في المصدر، مقطع مقطع."""
    sm = difflib.SequenceMatcher(None, claim, source, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        out.append({'kind': tag,
                    'claim': claim[i1:i2],
                    'source': source[j1:j2]})
        if len(out) >= limit:
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url')
    ap.add_argument('--file', help='صفحة محفوظة على الجهاز (HTML أو نص)')
    ap.add_argument('--claim')
    ap.add_argument('--claims', help='ملف فيه جملة في كل سطر')
    ap.add_argument('--save-dir', default='/tmp/claim_check',
                    help='مكان حفظ نص الصفحة اللي اتقرا')
    ap.add_argument('--out', help='ملف JSON للمخرَج')
    a = ap.parse_args()

    claims = []
    if a.claim:
        claims.append(a.claim)
    if a.claims:
        claims += [l.strip() for l in open(a.claims, encoding='utf-8') if l.strip()]
    if not claims:
        print('محتاج --claim أو --claims', file=sys.stderr)
        return 2
    if not a.url and not a.file:
        print('محتاج --url أو --file', file=sys.stderr)
        return 2

    if a.file:
        raw = open(a.file, 'rb').read(MAX_BYTES)
        page = raw.decode('utf-8', 'replace')
        p = Text()
        p.feed(page)
        page_text = p.text()
        info = {'requested_url': None, 'final_url': 'file://' + os.path.abspath(a.file),
                'status': 200, 'content_type': 'text/html (local)', 'bytes': len(raw),
                'sha256': hashlib.sha256(raw).hexdigest(), 'path': os.path.abspath(a.file),
                'error': None}
    else:
        page_text, info = fetch(a.url)

    os.makedirs(a.save_dir, exist_ok=True)
    saved = None
    if page_text is not None:
        saved = os.path.join(a.save_dir, 'page_%s.txt' % (info['sha256'] or 'x')[:16])
        with open(saved, 'w', encoding='utf-8') as fh:
            fh.write(page_text)
        info['text_path'] = saved
        info['text_chars'] = len(page_text)

    out = {'source': info, 'claims': []}
    if page_text is None:
        for c in claims:
            out['claims'].append({'claim': c, 'verdict': 'source_unavailable',
                                  'why': info.get('error') or 'الصفحة مش بتحمّل'})
        print(json.dumps(out, ensure_ascii=False, indent=1))
        if a.out:
            json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('الصفحة مش بتحمّل — مفيش حكم على أي جملة.', file=sys.stderr)
        handoff.emit_gate('claims', {'page_fetched': False}, 0.0,
                          artifact=info.get('final_url') or '', status='blocked',
                          reasons=['الصفحة مش بتحمّل — مفيش حكم على أي جملة'])
        return 2

    for c in claims:
        r = find(page_text, c)
        r['claim'] = c
        out['claims'].append(r)

    ok = all(c['verdict'] == 'supported' for c in out['claims'])
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if a.out:
        json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # ملخص للمراجعة البشرية
    print('\n== الخلاصة ==', file=sys.stderr)
    for c in out['claims']:
        v = c['verdict']
        if v == 'supported':
            print('مدعومة · جملة %s في الصفحة · «%s»'
                  % (c.get('sentence_no'), (c.get('quote') or '')[:70]), file=sys.stderr)
        elif v == 'number_mismatch':
            print('مرفوضة (أرقام) · الجملة %s · المصدر %s'
                  % ('، '.join(c['claim_numbers']), '، '.join(c['source_numbers'])),
                  file=sys.stderr)
        else:
            print('مفيش دعم · %s' % c.get('why'), file=sys.stderr)
    print('الملف اللي اتقرا: %s · %s بايت · %s · sha256 %s'
          % (saved, info.get('bytes'), info.get('content_type'), (info.get('sha256') or '')[:16]),
          file=sys.stderr)
    handoff.emit_gate('claims',
                      {'page_fetched': True, 'every_claim_supported': ok},
                      1.0, artifact=saved or info.get('final_url') or '',
                      reasons=['جملة مش مدعومة: %s' % (c.get('claim') or '')[:80]
                               for c in out['claims'] if c['verdict'] != 'supported'])
    return 0 if ok else 3


if __name__ == '__main__':
    sys.exit(main())
