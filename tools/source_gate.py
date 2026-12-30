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
  * `--verify-quote`: **`quote_en` مش موجود في صفحة المصدر** → فشل. ده اللي بيقفل
    الحلقة: السطر ← الصياغة العربية ← الاقتباس ← الصفحة.
  * **مفيش عمود `ar`** (إعادة صياغة عربية للمصدر) → فشل: مفيش مقارنة.
  * **كل رقم وكل اسم فني في السطر لازم يظهر في `ar`** — «ضغط الزيت ٢٠٠ بار» على
    صياغة «الضغط الهيدروليكي ٢٠٠ بار» **بيفشل**، لأن «الزيت» مش في الصياغة.
    ده اللي بيمنع البوابة من إنها تقول «كل سطر له مصدر» وهي مش بتقارن الكلام.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lines_io  # noqa: E402
import handoff  # noqa: E402

BLOCKED = (401, 403, 429)
URL_RE = re.compile(r'^https?://', re.I)



# ---------------------------------------------------------------- المقارنة
# «السطر له مصدر» مش نفس «السطر مصدره بيقول كده». الشرط هنا: كل رقم وكل اسم فني
# في السطر لازم يظهر في **الصياغة العربية** اللي كاتبها اللي قرا المصدر. المقارنة
# عربي-بعربي، فمقارنة الكلمات بقت ممكنة من غير ترجمة ولا موديل.
AR = re.compile(r'[\u0621-\u064A]+')
DIGITS = re.compile(r'[0-9\u0660-\u0669]+')
_EASTERN = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def norm_token(t):
    """توحيد بسيط: تشكيل برّه، أ إ آ→ا، ى→ي، ة→ه، و«ال» التعريف بتتشال من الطرفين."""
    t = t.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي')
    t = t.replace('ة', 'ه').replace('ـ', '')
    t = re.sub(r'[\u064B-\u0652]', '', t)
    # «ال» التعريف: الدالة بتقول في الوصف إنها بتتشال، وكانت مش بتتشال فعلاً —
    # فـ«عزم المحرك» كان بيفشل قصاد «العزم». التشديد على الطرفين، فالمقارنة
    # عادلة. (٣٠ ديسمبر)
    if len(t) >= 4 and t.startswith('ال'):
        t = t[2:]
    return t


def tokens_of(text):
    return [norm_token(m) for m in AR.findall(text or '')]


def numbers_of(text):
    return [m.translate(_EASTERN) for m in DIGITS.findall(text or '')]


# كلمات وظيفية: بتتكرر في أي جملة، فمش «اسم فني». وجودها في القايمة بيخلّي
# الشرط «الصياغة لازم تحتوي كان» — فحص بيفشل على صياغة سليمة، وده مش بوابة.
STOP = {
    'كان', 'كانت', 'يكون', 'تكون', 'فيه', 'فيها', 'منه', 'منها', 'اللي', 'ده',
    'دي', 'من', 'علي', 'عن', 'في', 'هو', 'هي', 'ما', 'لا', 'مش', 'او', 'ان',
    'كل', 'بعد', 'قبل', 'بس', 'كده', 'كدا', 'لما', 'لو', 'عشان', 'علشان', 'زي',
    'برضه', 'تاني', 'كمان', 'هنا', 'هناك', 'جدا', 'بعض', 'عند', 'مع', 'حتي',
    'ثم', 'قد', 'لم', 'لن', 'هل', 'يا', 'دا', 'احنا', 'انا', 'انت',
}


def load_terms(path):
    """قايمة الأسماء الفنية (كلمة في كل سطر، بالتعريف وبدونه)."""
    if not path or not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as f:
        toks = {norm_token(l.strip()) for l in f if l.strip()}
    return {t for t in toks if t not in STOP}


def compare(line, ar, terms):
    """(أرقام ناقصة، أسماء ناقصة) — اللي في السطر ومش في الصياغة العربية."""
    have_tok = set(tokens_of(ar))
    have_num = set(numbers_of(ar))
    miss_num = [n for n in numbers_of(line) if n not in have_num]
    miss_name = []
    for t in tokens_of(line):
        if t in terms and t not in have_tok and t not in miss_name:
            miss_name.append(t)
    return miss_num, miss_name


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


PROOF_COLS = ('read_by', 'read_at')


def proof(row):
    """إثبات القراية: اقتباس مكتوب + مين قراه + إمتى.

    البوابة مابتقبلش «براوزر اشتغل» — بتقبل إن حد قرا المصدر وكتب منه. الفرق بين
    بوابة بتتحقق من وجود إثبات وبوابة بتقول إنها اشتغلت. الاقتباس اسمه `quote_en`
    (أو `quote` في الصفوف القديمة).
    """
    quote = (row.get('quote_en') or row.get('quote') or '').strip()
    return bool(quote) and all((row.get(c) or '').strip() for c in PROOF_COLS)



# ---------------------------------------------------------------- الصفحة نفسها
# التغطية بتقارن السطر بالصياغة العربية. السؤال الباقي: **هل الصياغة نفسها جاية
# من الصفحة؟** `--verify-quote` بينزّل الصفحة مرة لكل رابط وبيتأكد إن الاقتباس
# الحرفي (`quote_en`) موجود فيها. من غيره البوابة بتثق في اللي كتب الصف.
def _norm_page(t):
    t = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', t or '')
    t = re.sub(r'(?s)<[^>]+>', ' ', t)
    t = t.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"')
    t = t.replace('&#39;', "'").replace('&lt;', '<').replace('&gt;', '>')
    t = t.lower()
    t = re.sub(r'[\u064B-\u0652]', '', t)
    return re.sub(r'\s+', ' ', t).strip()


# مواقع بتحظر UA المتصفح وبتسمح لـcurl (mercedes-benz-publicarchive: 403 للمتصفح،
# 200 لـcurl). بنجرّب الاتنين — «مش قادر أوصل» مش «الرابط ميت».
UA_LIST = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
           '(KHTML, like Gecko) Chrome/120.0 Safari/537.36', 'curl/8.5.0')


def _curl(timeout, extra, url):
    for ua in UA_LIST:
        yield subprocess.run(['curl', '-sS', '-L', '--max-time', timeout, '-A', ua]
                             + list(extra) + [url], capture_output=True, text=True)


def fetch_text(url, timeout=30):
    """نص الصفحة. فاضي لو مش موصول.

    بيرفض جسم صفحة 401/403/429: جسم صفحة الحظر مش هو الصفحة، والقارئ اللي
    بيرجّعه على إنه نص الصفحة بيخلي التحقق يكذب.
    """
    for p in _curl(str(timeout), ['-w', '\n%{http_code}'], url):
        out = p.stdout or ''
        body, _, code = out.rpartition('\n')
        code = code.strip()
        if code in ('401', '403', '429'):
            continue
        if body.strip():
            return body
    return ''


def snapshot_for(ep, n):
    """نسخة محفوظة للمصدر: (نص، ميتا) أو (None, None).

    الميتا فيها url وhttp_status وfetched_at — عشان البوابة تفرّق بين «الرابط ميت»
    و«الجهاز ده مش قادر يوصل»، وتعلّم الصف verified_from_snapshot.
    """
    txt = os.path.join(ep, 'sources', '%d.txt' % n)
    html = os.path.join(ep, 'sources', '%d.html' % n)
    meta = os.path.join(ep, 'sources', '%d.json' % n)
    # التحقق على النص المنزوع (نفس تمثيل الاقتباس)؛ الخام للـhash بس.
    if not os.path.isfile(txt) and os.path.isfile(html):
        txt = html
    if not os.path.isfile(txt):
        return None, None
    d = {}
    if os.path.isfile(meta):
        try:
            with open(meta, encoding='utf-8') as fh:
                d = json.load(fh) or {}
        except ValueError:
            d = {}
    try:
        with open(txt, encoding='utf-8') as fh:
            return fh.read(), d
    except OSError:
        return None, None



def strip_html(raw):
    """نفس `maestro.strip_html` بالحرف — تمثيل واحد للطرفين، وإلا الاقتباس
    بيتقص من نص والتحقق بيحصل على نص تاني."""
    raw = re.sub(r'(?is)<(script|style|noscript)[^>]*>.*?</\1>', ' ', raw or '')
    text = re.sub(r'(?s)<[^>]+>', ' ', raw)
    return re.sub(r'\s+', ' ', text).strip()


def quote_in_page(quote, page_text):
    q = _norm_page(quote)
    if not q:
        return False
    return q in _norm_page(page_text)


def http_status(url):
    """(كود, سبب). ٠ = مش موصول. مش بنستخدم urllib لأن curl بيقول الحالة الحقيقية."""
    if not subprocess.run(['sh', '-c', 'command -v curl'], capture_output=True).returncode == 0:
        return 0, 'curl مش موجود'
    last = (0, 'مش موصول')
    for p in _curl('25', ['-o', '/dev/null', '-w', '%{http_code}'], url):
        code = (p.stdout or '').strip()
        try:
            n = int(code)
        except ValueError:
            last = (0, (p.stderr or 'رد مش مفهوم')[:120])
            continue
        if n in (401, 403, 429):
            last = (n, '')
            continue
        return n, ''
    return last


def main():
    ap = argparse.ArgumentParser(description='كل سطر له مصدر، وإلا مفيش نشر')
    ap.add_argument('--ep', required=True, help='مجلد الحلقة (فيه lines.txt وsources.csv)')
    ap.add_argument('--check-http', action='store_true', help='اتأكد إن كل رابط بيرد')
    ap.add_argument('--verify-quote', action='store_true',
                    help='نزّل الصفحة واتأكد إن quote_en موجود فيها (شبكة)')
    ap.add_argument('--terms', default='',
                    help='قايمة الأسماء الفنية (افتراضي: terms_ar.txt جنب السكربت)')
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args()

    def stop(reason):
        """رفض من غير ما الفحص يتم — الظرف بيقول كده، مش بيعدّي ساكت."""
        handoff.emit_gate('source', {'input_ready': False}, 0.0, artifact=a.ep,
                          status='blocked', reasons=[reason])
        return 3

    lp = os.path.join(a.ep, 'lines.txt')
    if not os.path.isfile(lp):
        print('مفيش lines.txt في %s — مفيش سطور يعني مفيش حكم' % a.ep)
        return stop('مفيش lines.txt في %s' % a.ep)
    lines = lines_io.read_lines(lp)
    if not lines:
        print('lines.txt فاضي — الفحص ماعدّاش على سطر واحد')
        return stop('lines.txt فاضي')
    rows, sp = read_sources(a.ep)
    if rows is None:
        print('مفيش sources.csv في %s — كل سطر مالوش مصدر' % a.ep)
        return stop('مفيش sources.csv في %s' % a.ep)

    # فحص التغطية: السطر مقابل الصياغة العربية
    terms_path = a.terms or os.path.join(HERE, 'terms_ar.txt')
    terms = load_terms(terms_path)
    no_ar, mismatch = [], []

    missing, nolink, extra = [], [], []
    for n in range(1, len(lines) + 1):
        r = rows.get(n)
        if r is None:
            missing.append(n)
        elif not URL_RE.match(r.get('url') or ''):
            nolink.append(n)
    extra = sorted(n for n in rows if n < 1 or n > len(lines))

    # مفيش قايمة مصطلحات = فحص الأسماء ماحصلش. بوابة بتعدّي على فحص مات = مش بوابة.
    if terms is None:
        print('قايمة المصطلحات مش موجودة (%s) — فحص الأسماء ماحصلش' % terms_path)
        return stop('قايمة المصطلحات مش موجودة (%s)' % terms_path)
    for n in range(1, len(lines) + 1):
        r = rows.get(n)
        if r is None:
            continue
        ar = (r.get('ar') or '').strip()
        if not ar:
            no_ar.append(n)
            continue
        mn, mi = compare(lines[n - 1], ar, terms)
        if mn or mi:
            mismatch.append((n, mn, mi))

    blocked, dead, proven = [], [], []
    not_in_page = []
    snap_verified = []   # (n, meta) — اتأكدنا من نسخة محفوظة، مش من الشبكة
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
            elif code == 0:
                # مش قادر أوصل ≠ رابط ميت. لو فيه نسخة محفوظة، بنتحقق منها.
                text, meta = snapshot_for(a.ep, n)
                if text is not None:
                    snap_verified.append((n, meta))
                else:
                    dead.append((n, code or why, r['url']))
            elif code < 200 or code >= 400:
                dead.append((n, code or why, r['url']))

    # المحجوب من غير إثبات = السطر مش جاهز للنشر. مش عدّاد ومش «نضيف».
    if a.verify_quote:
        cache = {}
        for n, r in sorted(rows.items()):
            if n < 1 or n > len(lines) or not URL_RE.match(r.get('url') or ''):
                continue
            q = (r.get('quote_en') or r.get('quote') or '').strip()
            if not q:
                not_in_page.append((n, 'مفيش quote_en — مفيش حاجة تتقارن بالصفحة'))
                continue
            # الصفوف اللي اتغطت في مسار الـ403 (محجوب + إثبات) مش محتاجة تحقّق صفحة
            if n in [b[0] for b in blocked] or n in [x[0] for x in proven]:
                continue
            want = (r.get('quote_sha256') or '').strip()
            snap = dict(snap_verified).get(n)
            if snap is not None:
                text, meta = snapshot_for(a.ep, n)
                if want and (meta or {}).get('text_sha256') and \
                        (meta or {}).get('text_sha256') != want:
                    not_in_page.append((n, 'النسخة المحفوظة مش هي اللي الاقتباس اتقص منها '
                                           '(hash مختلف)'))
                    continue
                if not quote_in_page(q, text or ''):
                    not_in_page.append((n, 'الاقتباس مش موجود في النسخة المحفوظة'))
                continue
            u = r['url']
            if u not in cache:
                raw_page = fetch_text(u)
                text = strip_html(raw_page)
                cache[u] = (text, hashlib.sha256(text.encode('utf-8')).hexdigest())
            page_text, live_sha = cache[u]
            if not page_text.strip():
                # فحص ماقدرش ينفّذ مش فحص ناجح
                not_in_page.append((n, 'الصفحة مش بترد — الاقتباس مش متحقق'))
                continue
            if not quote_in_page(q, page_text):
                # الاقتباس مش في الصفحة الحالية: لو موجود في النسخة المحفوظة يبقى
                # الصفحة اتغيرت بعد القراية — وده فشل، مش «متحقق من نسخة قديمة».
                old_text, old_meta = snapshot_for(a.ep, n)
                if old_text and quote_in_page(q, old_text):
                    not_in_page.append(
                        (n, 'الصفحة اتغيرت بعد القراية — الاقتباس في النسخة المحفوظة '
                            '(%s) بس مش في الحالية' % (old_meta or {}).get('fetched_at', '?')))
                else:
                    not_in_page.append((n, 'الاقتباس مش موجود في الصفحة'))
                continue
            # بصمة النص بتتسجل للمراجعة (مش شرط نجاح: curl وurllib بيرجّعوا بايتات
            # مختلفة لنفس الصفحة، فمقارنة البصمة بينهم بتفشل على صفحة سليمة).
            if want and live_sha != want:
                print('  سطر %-3d بصمة النص مختلفة عن وقت القراية (%s… ≠ %s…) — '
                      'الاقتباس اتأكد من الصفحة الحالية'
                      % (n, live_sha[:8], want[:8]))

    bad = bool(missing or nolink or extra or dead or blocked or no_ar or mismatch
               or not_in_page)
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
        for n, meta in snap_verified:
            print('  سطر %-3d متحقق من نسخة محفوظة (HTTP %s · %s) — مش من الشبكة'
                  % (n, meta.get('http_status', '?'), meta.get('fetched_at', '?')))
        for n, why, url in dead:
            print('  سطر %-3d رابط ميت (%s): %s' % (n, why, url[:70]))
        for n in no_ar:
            print('  سطر %-3d مفيش صياغة عربية للمصدر — مفيش مقارنة' % n)
        for n, why in not_in_page:
            print('  سطر %-3d %s' % (n, why))
        for n, mn, mi in mismatch:
            parts = []
            if mi:
                parts.append('أسماء مش في الصياغة: %s' % '، '.join(mi[:4]))
            if mn:
                parts.append('أرقام مش في الصياغة: %s' % '، '.join(mn[:4]))
            print('  سطر %-3d المصدر مش بيثبت السطر — %s' % (n, ' · '.join(parts)))
        if not bad:
            print('كل سطر له مصدر برابط شغال' if a.check_http else 'كل سطر له مصدر برابط')
    # الظرف: الفحوصات اللي اتنفّذت فعلاً بس. اللي محتاج شبكة مايتحسبش True
    # وهو ماشتغلش — «مش متفحص» مش «نضيف».
    checks = {
        'lines_present': bool(lines),
        'sources_file_present': True,
        'every_line_has_source': not missing,
        'every_source_has_url': not nolink,
        'no_source_row_for_missing_line': not extra,
        'ar_paraphrase_present': not no_ar,
        'line_covered_by_ar': not mismatch,
    }
    if a.check_http:
        checks['no_dead_links'] = not dead
        checks['no_blocked_without_proof'] = not blocked
    if a.verify_quote:
        checks['quotes_in_page'] = not not_in_page
    reasons = []
    for n, meta in snap_verified:
        reasons.append('سطر %d متحقق من نسخة محفوظة (%s) — verified_from_snapshot'
                       % (n, meta.get('fetched_at', '?')))
    for n in missing:
        reasons.append('سطر %d مالوش مصدر' % n)
    for n in nolink:
        reasons.append('سطر %d مصدره من غير رابط' % n)
    for n in extra:
        reasons.append('صف مصدر لسطر %d مش موجود في السكريبت' % n)
    for n, code, _u in blocked:
        reasons.append('سطر %d موقوف: المصدر بيرفض الأداة (HTTP %s)' % (n, code))
    for n, code, _u in dead:
        reasons.append('سطر %d رابط ميت (HTTP %s)' % (n, code))
    for n in no_ar:
        reasons.append('سطر %d مفيش صياغة عربية للمصدر' % n)
    for n, why in not_in_page:
        reasons.append('سطر %d %s' % (n, why))
    for n, _mn, _mi in mismatch:
        reasons.append('سطر %d المصدر مش بيثبت السطر' % n)
    handoff.emit_gate('source', checks, 1.0, artifact=a.ep, reasons=reasons)
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
