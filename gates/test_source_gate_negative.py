#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار سلبي لبوابة المصدر — يشتغل لوحده، من غير باقي الريبو.

كل حالة بتجهّز مجلد حلقة مؤقت وبتشغّل `source_gate.py` عليه، وبتقارن كود الخروج
بالمتوقع. الاختبار **بيفشل** لو البوابة عدّت حاجة المفروض ترفضها.

    python3 test_source_gate_negative.py
    # كود الخروج: ٠ = كل الحالات صح · ١ = حالة واحدة على الأقل غلط
"""
import json
import os
import zlib
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, 'source_gate.py')
sys.path.insert(0, HERE)
import source_gate as SG  # noqa: E402

FAILS = []


def ep(name, lines, sources=None):
    """مجلد حلقة: lines.txt + sources.csv (أو من غيرها)."""
    d = os.path.join(tempfile.mkdtemp(prefix='sgtest-'), name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'lines.txt'), 'w', encoding='utf-8') as f:
        f.write(''.join(l + '\n' for l in lines))
    if sources is not None:
        with open(os.path.join(d, 'sources.csv'), 'w', encoding='utf-8') as f:
            f.write(sources)
    return d


def run(*args):
    p = subprocess.run([sys.executable, GATE] + list(args), capture_output=True, text=True)
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def check(label, got, want, out=''):
    ok = got == want
    print('  %-4s %-46s rc=%s (المتوقع %s)' % ('PASS' if ok else 'FAIL', label, got, want))
    if not ok:
        FAILS.append('%s → rc=%s بدل %s · %s' % (label, got, want, out.strip()[-160:]))


GOOD_HEADER = 'line,kind,text,url,quote_en,ar,read_by,read_at\n'
print('١) السليم لازم يعدّي')
d = ep('good', ['ضغط الزيت ٢٠٠ بار', 'المروحة بتشتغل على الفاضي'],
       GOOD_HEADER + '1,a,صفحة,https://example.com/a,oil pressure,ضغط الزيت ٢٠٠ بار,,\n'
                     '2,b,صفحة,https://example.com/b,fan runs,المروحة بتشتغل على الفاضي,,\n')
check('سطرين ولهم مصدرين', run('--ep', d, '--quiet')[0], 0)

print('٢) سطر من غير مصدر لازم يفشل')
d = ep('half', ['السطر الأول', 'السطر الثاني'],
       GOOD_HEADER + '1,a,صفحة,https://example.com/a,q,السطر الأول,,\n')
check('سطر ٢ مالوش صف', run('--ep', d, '--quiet')[0], 3)

print('٣) مصدر بلا رابط لازم يفشل')
d = ep('nolink', ['السطر الأول'], GOOD_HEADER + '1,a,صفحة,,q,السطر الأول,,\n')
check('رابط فاضي', run('--ep', d, '--quiet')[0], 3)

print('٤) مصدر لسطر مش موجود لازم يفشل')
d = ep('extra', ['السطر الأول'],
       GOOD_HEADER + '1,a,صفحة,https://example.com/a,q,السطر الأول,,\n'
                     '7,c,صفحة,https://example.com/c,q,السطر السابع,,\n')
check('صف لسطر ٧ والسكريبت سطر واحد', run('--ep', d, '--quiet')[0], 3)

print('٥) من غير sources.csv لازم يفشل')
d = ep('nosrc', ['السطر الأول'])
check('مفيش sources.csv', run('--ep', d, '--quiet')[0], 3)

print('٦) سطور فاضية لازم تفشل')
d = ep('empty', [])
check('lines.txt فاضي', run('--ep', d, '--quiet')[0], 3)

print('٧) --check-http: راوتر ميت = رابط ميت = فشل')
d = ep('dead', ['السطر الأول'],
       GOOD_HEADER + '1,a,صفحة,http://127.0.0.1:9/x,q,السطر الأول,,\n')
check('رابط ميت (404/مش موصول)', run('--ep', d, '--check-http', '--quiet')[0], 3)

print('٨) 403 من غير إثبات قراية = موقوف (فشل) · وبإثبات = عدّى')
real = SG.http_status
argv = sys.argv
d_proof = ep('proof', ['المؤشر بيطلع وينزل', 'المروحة بتشتغل على الفاضي'],
             GOOD_HEADER + '1,a,صفحة,https://example.com/a,q,المؤشر بيطلع وينزل,محمد,2026-12-29\n'
                           '2,b,صفحة,https://example.com/b,q,المروحة بتشتغل على الفاضي,محمد,2026-12-29\n')
d_noproof = ep('noproof', ['المؤشر بيطلع وينزل', 'المروحة بتشتغل على الفاضي'],
               'line,kind,text,url,ar\n1,a,صفحة,https://example.com/a,المؤشر بيطلع وينزل\n'
               '2,b,صفحة,https://example.com/b,المروحة بتشتغل على الفاضي\n')
try:
    SG.http_status = lambda url: (403, '')
    sys.argv = ['source_gate.py', '--ep', d_noproof, '--check-http', '--quiet']
    rc_noproof = SG.main()
    sys.argv = ['source_gate.py', '--ep', d_proof, '--check-http', '--quiet']
    rc_proof = SG.main()
finally:
    SG.http_status = real
    sys.argv = argv
check('403 من غير quote/read_by/read_at', rc_noproof, 3)
check('403 ومعاه إثبات قراية', rc_proof, 0)

print('٩) المقارنة: السطر لازم يكون مصدره بيثبته')
d = ep('cmp_ok', ['ضغط الزيت ٢٠٠ بار'],
       GOOD_HEADER + '1,a,صفحة,https://example.com/a,oil pressure,ضغط الزيت ٢٠٠ بار,,\n')
check('صياغة مطابقة', run('--ep', d, '--quiet')[0], 0)

d = ep('cmp_name', ['ضغط الزيت ٢٠٠ بار'],
       GOOD_HEADER + '1,a,صفحة,https://example.com/a,hydraulic pressure,الضغط الهيدروليكي ٢٠٠ بار,,\n')
check('اسم مختلف (الزيت مش في الصياغة)', run('--ep', d, '--quiet')[0], 3)

d = ep('cmp_num', ['ضغط الزيت ٢٠٠ بار'],
       GOOD_HEADER + '1,a,صفحة,https://example.com/a,oil pressure 250,ضغط الزيت ٢٥٠ بار,,\n')
check('رقم مختلف (٢٠٠ مقابل ٢٥٠)', run('--ep', d, '--quiet')[0], 3)

d = ep('cmp_noar', ['ضغط الزيت ٢٠٠ بار'],
       GOOD_HEADER + '1,a,صفحة,https://example.com/a,oil pressure 200 bar,,,\n')
check('مفيش صياغة عربية', run('--ep', d, '--quiet')[0], 3)

d = ep('cmp_noterms', ['ضغط الزيت ٢٠٠ بار'],
       GOOD_HEADER + '1,a,صفحة,https://example.com/a,q,ضغط الزيت ٢٠٠ بار,,\n')
check('قايمة مصطلحات مش موجودة', run('--ep', d, '--quiet', '--terms',
                                   os.path.join(HERE, 'nope.txt'))[0], 3)

print('١٠) --verify-quote: الاقتباس لازم يكون في الصفحة')
d_page = ep('page', ['ضغط الزيت ٢٠٠ بار'],
            GOOD_HEADER + '1,a,صفحة,https://example.com/a,hydraulic pressure 200 bar,ضغط الزيت ٢٠٠ بار,,\n')
d_noquote = ep('noquote', ['ضغط الزيت ٢٠٠ بار'],
               GOOD_HEADER + '1,a,صفحة,https://example.com/a,,ضغط الزيت ٢٠٠ بار,,\n')
real_fetch = SG.fetch_text
argv = sys.argv
PAGE = '<html><body><p>Hydraulic <b>pressure</b> 200 bar.</p></body></html>'
try:
    SG.fetch_text = lambda url, timeout=30: PAGE
    sys.argv = ['source_gate.py', '--ep', d_page, '--verify-quote', '--quiet']
    rc_in = SG.main()
    sys.argv = ['source_gate.py', '--ep', d_noquote, '--verify-quote', '--quiet']
    rc_noquote = SG.main()
    SG.fetch_text = lambda url, timeout=30: '<html><body>nothing here</body></html>'
    sys.argv = ['source_gate.py', '--ep', d_page, '--verify-quote', '--quiet']
    rc_notin = SG.main()
finally:
    SG.fetch_text = real_fetch
    sys.argv = argv
check('الاقتباس موجود في الصفحة', rc_in, 0)
check('مفيش quote_en', rc_noquote, 3)
check('الاقتباس مش في الصفحة', rc_notin, 3)

d_dead = ep('deadpage', ['ضغط الزيت ٢٠٠ بار'],
            GOOD_HEADER + '1,a,صفحة,http://127.0.0.1:9/x,oil pressure 200 bar,ضغط الزيت ٢٠٠ بار,,\n')
check('الصفحة مش بترد', run('--ep', d_dead, '--verify-quote', '--quiet')[0], 3)

print('١١) مصدر PDF: البوابة كانت بتقع على البايتات (UnicodeDecodeError)')
# الحادثة ٢٩/١٢: `curl` رجّع بايتات PDF، و`text=True` فكّها UTF-8 صارم فرمى
# استثناء ووقّع البوابة قبل ما تحكم. الاختبار بيحاكي نفس البايتات.


def _mk_pdf(text, path):
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    # ضغط Flate مقصود: بايتات مش UTF-8، ودي اللي كانت بتوقّع البوابة قبل الإصلاح
    stream = zlib.compress(("BT /F1 12 Tf 72 700 Td (%s) Tj ET" % text).encode('latin-1'))
    objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream)
                + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n" % (len(objs) + 1) + b"0000000000 65535 f \n"
    for o in offs:
        out += b"%010d 00000 n \n" % o
    out += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objs) + 1, xref))
    open(path, 'wb').write(bytes(out))
    return bytes(out)


PDF_TEXT = 'In principle, an oil change is only necessary when repairs are carried out.'
pdf_path = os.path.join(tempfile.mkdtemp(prefix='sgpdf-'), 'q.pdf')
pdf_bytes = _mk_pdf(PDF_TEXT, pdf_path)


class _FakeProc(object):
    def __init__(self, out):
        self.stdout = out
        self.stderr = b''
        self.returncode = 0


real_run = subprocess.run


def _fake_run(cmd, *a, **kw):
    # curl بس هو اللي بيتم تزييفه؛ pdftotext لازم يشتغل بجد
    if cmd and str(cmd[0]).endswith('curl'):
        return _FakeProc(pdf_bytes + b'\n200')
    return real_run(cmd, *a, **kw)


try:
    subprocess.run = _fake_run
    try:
        got = SG.fetch_text('https://example.com/x.pdf')
        crashed = ''
    except Exception as e:                                  # noqa: BLE001
        got, crashed = '', '%s: %s' % (type(e).__name__, e)
finally:
    subprocess.run = real_run

check('PDF مايوقعش البوابة', 1 if crashed else 0, 0, crashed)
check('نص PDF اتقرا', 1 if SG.quote_in_page(PDF_TEXT, got) else 0, 1, got[:120])
check('اقتباس مخلّق على نفس الـPDF مرفوض',
      1 if SG.quote_in_page('an oil change is never necessary', got) else 0, 0)

print()
if FAILS:
    print('%d حالة غلط:' % len(FAILS))
    for f in FAILS:
        print('  - %s' % f)
    sys.exit(3)

print('كل الحالات صح — البوابة بترفض اللي المفروض ترفضه')
