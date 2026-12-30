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
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lines_io  # noqa: E402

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
    return t


def tokens_of(text):
    return [norm_token(m) for m in AR.findall(text or '')]


def numbers_of(text):
    return [m.translate(_EASTERN) for m in DIGITS.findall(text or '')]


def load_terms(path):
    """قايمة الأسماء الفنية (كلمة في كل سطر، بالتعريف وبدونه)."""
    if not path or not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as f:
        return {norm_token(l.strip()) for l in f if l.strip()}


# حروف جر وروابط: مش ادعاء. «على» في السطر مش معلومة لازم تكون في المصدر —
# البوابة كانت بتعدّها «اسم ناقص» لأنها موجودة في اللكسيكون جوه مصطلح مركّب.
# (٢٩/١٢ — s108: سطر 2 و7 اترفضوا على «علي» وهي حرف جر)
STOP = set("""علي على في من الي إلى عن مع بعد قبل بين حتي كل بعض غير لكن بس مش
و او أو ثم قد كان كانت يكون تكون هو هي هم انا انت احنا هذا هذه ذلك التي الذي
عند لدي فيه فيها منه منها عليه عليها اللي زي كده كدا""".split())


def compare(line, ar, terms):
    """(أرقام ناقصة، أسماء ناقصة) — اللي في السطر ومش في الصياغة العربية."""
    have_tok = set(tokens_of(ar))
    have_num = set(numbers_of(ar))
    miss_num = [n for n in numbers_of(line) if n not in have_num]
    miss_name = []
    for t in tokens_of(line):
        if t in STOP:
            continue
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
            raw = (r.get('line') or '').strip()
            nums = []
            for part in raw.replace('،', ',').split(','):
                part = part.strip()
                if '-' in part or '–' in part:
                    a_, b_ = re.split(r'[-–]', part, 1)
                    try:
                        nums.extend(range(int(a_), int(b_) + 1))
                    except ValueError:
                        pass
                else:
                    try:
                        nums.append(int(part))
                    except ValueError:
                        pass
            if not nums:
                continue
            for n in nums:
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


# بعض المواقع بتحجب المتصفحات المزيفة وتسمح للطلبات العادية (أرشيف مرسيدس:
# ٤٠٣ مع UA متصفح، ٢٠٠ مع UA عادي). بنجرّب السلم بالترتيب وناخد أول ٢٠٠.
_UAS = [
    'curl/8.5.0',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/120.0 Safari/537.36',
    'InstinctSourceGate/1.0 (+verification)',
]


def _pdf_to_text(raw):
    """نص PDF عبر pdftotext من الأنبوب. فاضي لو مش متاح أو فشل."""
    try:
        q = subprocess.run(['pdftotext', '-', '-'], input=raw,
                           capture_output=True, timeout=60)
        return (q.stdout or b'').decode('utf-8', 'replace')
    except Exception:
        return ''



def fetch_text(url, timeout=30, want_status=False):
    """نص الصفحة. فاضي لو مش موصول. مع want_status بيرجّع (نص, كود)."""
    last_code = 0
    for ua in _UAS:
        p = subprocess.run(['curl', '-sS', '-L', '--max-time', str(timeout),
                            '-A', ua, '-H', 'Accept: text/html,application/xhtml+xml',
                            '-H', 'Accept-Language: en-US,en;q=0.9',
                            '-w', '\n%{http_code}', url],
                           capture_output=True)
        # البايتات بتتفك بيد مش بـtext=True: صفحات PDF مش UTF-8 والانحلال
        # الصارم كان بيرمي UnicodeDecodeError ويوقّع البوابة (٢٩/١٢).
        out = (p.stdout or b'').decode('utf-8', 'replace')
        code = 0
        if '\n' in out:
            out, _, tail = out.rpartition('\n')
            try:
                code = int(tail.strip())
            except ValueError:
                code = 0
        if code == 200 and out.strip():
            if out.lstrip().startswith('%PDF'):
                raw = p.stdout or b''
                cut = raw.rfind(b'\n')
                if cut > 0 and raw[cut + 1:].strip().isdigit():
                    raw = raw[:cut]      # كود الحالة اللي curl بيحطه في الآخر
                out = _pdf_to_text(raw + b'\n') or out
            return (out, code) if want_status else out
        last_code = code or last_code
    return (('', last_code) if want_status else '')


def quote_in_page(quote, page_text):
    q = _norm_page(quote)
    if not q:
        return False
    return q in _norm_page(page_text)


def http_status(url):
    """(كود, سبب). ٠ = مش موصول. مش بنستخدم urllib لأن curl بيقول الحالة الحقيقية."""
    if not subprocess.run(['sh', '-c', 'command -v curl'], capture_output=True).returncode == 0:
        return 0, 'curl مش موجود'
    p = subprocess.run(['curl', '-sS', '-o', '/dev/null', '--max-time', '25', '-L',
                        '-A', 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
                              '(KHTML, like Gecko) Chrome/120.0 Safari/537.36',
                        '-w', '%{http_code}', url], capture_output=True, text=True)
    code = (p.stdout or '').strip()
    try:
        return int(code), ''
    except ValueError:
        return 0, (p.stderr or 'رد مش مفهوم')[:120]



# ── سرد مقابل ادعاء ────────────────────────────────────────────────────────────
# القاعدة (قرار الأب ٣٠/١٢): أي سطر فيه رقم · اسم موديل · سنة · وحدة = ادعاء،
# ومحتاج مصدر. سطر سرد/انتقال/سؤال مش بيقول حقيقة → مفيش مصدر مطلوب.
_NUM_WORDS = ("واحد","اتنين","تلاتة","أربعة","اربعة","خمسة","ستة","سبعة","تمانية",
              "تسعة","عشرة","عشرين","مية","مئة","ألف","الف","مليون","مليار","نص")
_UNITS = ("مللي","ملم","لتر","حصان","كيلو","مارك","بار","بوصة","سلندر","سنتيم",
          "طن","جرام","كيلوواط","أمبير","فولت","ساعة","ثانية","دقيقة")


def is_claim(text):
    """سطر ادعاء ولا سرد؟ مقيسة على الحروف، مش تقدير."""
    t = (text or "").strip()
    if not t:
        return False
    if re.search(r"[0-9٠-٩]", t):
        return True
    if re.search(r"[A-Za-z]{2,}", t):
        return True
    words = re.split(r"[\s،,.؟!·:؛]+", t)
    for w in words:
        if w in _NUM_WORDS or w in _UNITS:
            return True
    return False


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

    lp = os.path.join(a.ep, 'lines.txt')
    if not os.path.isfile(lp):
        print('MISSING_INPUT: lines.txt مش موجود في %s' % a.ep)
        return 2
    lines = lines_io.read_lines(lp)
    if not lines:
        print('lines.txt فاضي — الفحص ماعدّاش على سطر واحد')
        return 3
    rows, sp = read_sources(a.ep)
    if rows is None:
        print('مفيش sources.csv في %s — كل سطر مالوش مصدر' % a.ep)
        return 3

    # فحص التغطية: السطر مقابل الصياغة العربية
    terms_path = a.terms or os.path.join(HERE, 'terms_ar.txt')
    terms = load_terms(terms_path)
    no_ar, mismatch = [], []

    missing, nolink, extra = [], [], []
    narrative = []
    for n in range(1, len(lines) + 1):
        r = rows.get(n)
        if r is None:
            if not is_claim(lines[n - 1]):
                narrative.append(n)      # سرد/انتقال — مش محتاج مصدر
                continue
            missing.append(n)
        elif not URL_RE.match(r.get('url') or ''):
            nolink.append(n)
    extra = sorted(n for n in rows if n < 1 or n > len(lines))

    # مفيش قايمة مصطلحات = فحص الأسماء ماحصلش. بوابة بتعدّي على فحص مات = مش بوابة.
    if terms is None:
        print('قايمة المصطلحات مش موجودة (%s) — فحص الأسماء ماحصلش' % terms_path)
        return 3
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
            u = r['url']
            if u not in cache:
                cache[u] = fetch_text(u)
            if not cache[u].strip():
                # فحص ماقدرش ينفّذ مش فحص ناجح
                not_in_page.append((n, 'الصفحة مش بترد — الاقتباس مش متحقق'))
                continue
            if not quote_in_page(q, cache[u]):
                not_in_page.append((n, 'الاقتباس مش موجود في الصفحة'))

    bad = bool(missing or nolink or extra or dead or blocked or no_ar or mismatch
               or not_in_page)
    if not a.quiet:
        print('%d سطر · %d مصدر · ناقص %d · من غير رابط %d · مصدر لسطر مش موجود %d'
              % (len(lines), len(rows), len(missing), len(nolink), len(extra)))
        for n in missing:
            print('  سطر %-3d مالوش مصدر (ادعاء): %s' % (n, lines[n - 1][:60]))
        if narrative:
            print('  سرد بلا مصدر (مسموح): %s' % ', '.join(str(x) for x in narrative))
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
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
