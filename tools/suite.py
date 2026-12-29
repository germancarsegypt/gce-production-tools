#!/usr/bin/env python3
"""السويت — سلسلة واحدة: مخرج كل أداة بيدخل على اللي بعدها، من غير أي خطوة موافقة.

مفيش هنا «شغّل الأداة دي على مدخل ثابت». كل مرحلة بتاخد مخرج المرحلة اللي قبلها:

  مقطع → تدقيق → علامة مائية → تكرار → حركة → فحص فيديو → تجمّد → إصلاح دفعة →
  قياس صوت → إصلاح كامل → إصلاح صوت → إعادة فحص → سحبة → كروت → ورقة مصغرات →
  تصنيف → فحص كارت → كابشن → OCR → بوابة نص → أرقام → ادعاءات → نشر (مسودة) →
  بوابات الإملاء → رندر الحلقة (ببوابتيه) → صوت → مدد → تفريغ → قاموس

المخرج الوحيد اللي مش أوتوماتيك هو النشر على القناة نفسها — ده بيمشي بقواعده.

كل مرحلة بتتسجل بـ: استهلكت إيه · طلّعت إيه · كام ثانية · خرجت بكود كام.
الفشل الحقيقي هو traceback أو مهلة أو مخرج ناقص — مش «خرج بكود غير صفر».

Usage:
  python3 suite.py [--out DIR] [--only stage,stage] [--json]
"""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def sh(cmd, cwd=None, timeout=180, env=None):
    t = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           env=env)
        return p.returncode, (p.stdout + p.stderr), round(time.time() - t, 1)
    except subprocess.TimeoutExpired:
        return 124, 'TIMEOUT', round(time.time() - t, 1)


def stage_state(rc, out, missing):
    """حالة المرحلة. الفرق المهم: rc=2 معناه «مفيش مدخل» — مش نجاح.

    قبل كده `rc in (0,2,3,4)` كله كان OK. يعني مرحلة رجعت ٢ لأن مدخلها ناقص
    كانت بتتحسب ناجحة، والسلسلة تقول ٦٨/٦٨ وهي مامشيتش. ٣/٤ = البوابة رفضت
    (ده شغل صح)، ٢ = المرحلة ماعدّتش أصلًا.
    """
    if rc == 124:
        return 'TIMEOUT'
    if 'Traceback' in (out or ''):
        return 'CRASH'
    if missing:
        return 'NO OUTPUT'
    if rc == 2:
        return 'NO INPUT'
    if rc in (0, 3, 4):
        return 'OK'
    return 'exit %d' % rc


def fixtures(d):
    """مدخلات صغيرة حقيقية — مش صور وهمية بالاسم."""
    os.makedirs(d, exist_ok=True)
    clip = os.path.join(d, 'clip.mp4')
    if not os.path.exists(clip):
        sh(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
            'testsrc2=size=540x960:rate=30:duration=6',
            '-f', 'lavfi', '-i', 'sine=frequency=440:duration=6',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23',
            '-c:a', 'aac', '-b:a', '128k', '-shortest', clip])
    png = os.path.join(d, 'part.png')
    if not os.path.exists(png):
        try:
            from PIL import Image, ImageDraw
            im = Image.new('RGB', (1080, 1350), (255, 255, 255))
            dr = ImageDraw.Draw(im)
            dr.ellipse([300, 350, 780, 1000], fill=(70, 72, 78))
            dr.rectangle([420, 900, 660, 1120], fill=(90, 92, 98))
            im.save(png)
        except Exception:
            pass
    lines = os.path.join(d, 'lines.txt')
    with open(lines, 'w', encoding='utf-8') as fh:
        fh.write('الطلمبة بتخر زيت لما الكوعة تبوظ\nالموتور بيسخن من الزيت\n')
    src = os.path.join(d, 'sources.csv')
    with open(src, 'w', encoding='utf-8') as fh:
        fh.write('url,label\nhttps://example.com,مرسيدس\n')
    return clip, png, lines, src


def chain(d, clip, png, lines, src):
    """مراحل السلسلة بالترتيب. كل واحدة بتاخد مخرج اللي قبلها."""
    py = sys.executable
    o = os.path.join(d, 'out')
    os.makedirs(o, exist_ok=True)
    ep = os.path.join(REPO, 'queue', 'test1')
    fixed = os.path.join(o, 'fixed')
    imgs = os.path.join(d, 'imgs')
    os.makedirs(imgs, exist_ok=True)
    if not os.path.exists(os.path.join(imgs, 'part.png')):
        shutil.copyfile(png, os.path.join(imgs, 'part.png'))
    card = os.path.join(o, 'card.mp4')
    final = os.path.join(o, 'test1_final.mp4')
    vo = os.path.join(o, 'vo')

    def t(name, *a):
        return [py, os.path.join(HERE, name)] + list(a)

    return [
        ('archive_audit', t('archive_audit.py', '--video', clip, '--out', o + '/aa.json'),
         clip, o + '/aa.json'),
        ('watermark_scan', t('watermark_scan.py', '--in', d, '--out', o + '/wm.json'),
         clip, o + '/wm.json'),
        ('dedupe', t('dedupe.py', '--in', d, '--out', o + '/dd.json'), clip, o + '/dd.json'),
        ('motion_fix', t('motion_fix.py', 'detect', '--in', d, '--out', o + '/mf.json'),
         clip, o + '/mf.json'),
        ('video_qc', t('video_qc.py', '--dir', d, '--out', o + '/qc.json'), clip, o + '/qc.json'),
        ('gate_freeze', t('gate_freeze.py', d), clip, None),
        ('repair_batch', t('repair_batch.py', 'scan', '--in', d, '--out', o + '/rb.json'),
         clip, o + '/rb.json'),
        ('audio_qc', t('audio_qc.py', 'scan', '--in', d, '--out', o + '/aq.json'),
         clip, o + '/aq.json'),
        ('fix_all', t('fix_all.py', '--in', d, '--out', fixed), clip, fixed),
        ('audio_fix', t('audio_fix.py', 'fix', '--in', d, '--out', o + '/af'), clip, o + '/af'),
        ('video_qc_fixed', t('video_qc.py', '--dir', fixed, '--out', o + '/qc_fixed.json'),
         fixed, o + '/qc_fixed.json'),
        ('sweep', t('sweep.py', '--from-report', os.path.join(fixed, 'fix_all_report.json'),
                    '--out', o + '/sw'), fixed, fixed + '/sweep_report.md'),
        ('contact_sheet', t('contact_sheet.py', '--in', imgs, '--out', o + '/sheet.pdf'),
         imgs, o + '/sheet.pdf'),
        ('classify_images', t('classify_images.py', '--in', imgs, '--out', o + '/cls.json'),
         imgs, o + '/cls.json'),
        ('image_card', t('image_card.py', '--image', png, '--out', card, '--line',
                         'الطلمبة بتخر زيت', '--duration', '2'), png, card),
        ('caption_check', t('caption_check.py', '--video', card, '--expect', 'الطلمبة', '--at', '1.0'),
         card, None),
        ('ocr_check', t('ocr_check.py', '--video', card, '--expect', 'الطلمبة بتخر زيت', '--at', '1.0'),
         card, None),
        ('caption_ar', [py, os.path.join(REPO, 'pipeline', 'caption_ar.py'),
                        '--video', clip, '--out', o + '/cap.mp4', '--no-spellcheck'],
         clip, o + '/cap.mp4'),
        ('silence_cut', [py, os.path.join(REPO, 'pipeline', 'silence_cut.py'),
                         '--in', clip, '--out', o + '/cut.mp4'], clip, o + '/cut.mp4'),
        # shards=1: السلسلة كلها على نفس المدخل. كان --shards 2، وvo_shard بياخد سطر
        # واحد بس من الاتنين، وبعدين voice_qc بيسأل عن الاتنين → «ناقص ١» كل مرة.
        # العيب في توصيل السلسلة مش في الأداة: نص الشغل بيدخل على اللي بعده.
        ('vo_shard', t('vo_shard.py', '--lines', lines, '--out', vo, '--shard', '0', '--shards', '1',
                       '--ep', 'test1'),
         lines, vo),
        ('vo_durations', t('vo_durations.py', '--vo', vo), vo, None),
        ('vo_levels', t('vo_levels.py', '--pack', ep), vo, None),
        ('image_res', t('image_res.py', '--dir', ep), ep, None),
        ('smart_crop', t('smart_crop.py', '--dir', ep), ep, None),
        # vo_shard بيكتب ep{ep}_l{nn}.wav — نفس الافتراضي بتاع voice_qc، فمابنمررش نمط.
        ('voice_qc', t('voice_qc.py', '--lines', lines, '--vo-dir', vo, '--ep', 'test1'), vo, None),
        # الفحص الصوتي متخطّى هنا بقصد: فيكستشر السويت (queue/test1) صوتُه متبدّل
        # بالعمد، والبوابة بتوقفه — وده اللي بيتأكد منه gate_selftest.
        ('render30', t('render30.py', ep, '--no-voice-qc'), ep, final),
        ('text_gate', t('text_gate.py', '--video', final, '--cards',
                        o + '/test1_cards.json', '--quiet'), final, None),
        ('timeline_gate', t('timeline_gate.py', '--cards', o + '/test1_cards.json',
                            '--video', final, '--ep', ep, '--quiet'), final, None),
        # عدّ الكروت اللي كيكرها بيضيع حسب الستايل — بيقرا cards.csv بس
        ('kicker_audit', t('kicker_audit.py', '--cards', os.path.join(ep, 'cards.csv')),
         None, None),
        ('number_context', t('number_context.py', '--lines', lines, '--sources', src,
                             '--out', o + '/nc.md'), lines, o + '/nc.md'),
        ('claim_check', t('claim_check.py', '--file', lines, '--claims', lines), lines, None),
        ('publish_pack', t('publish_pack.py', '--episode', ep), ep, None),
        # أوركسترا الموارد: نداء حقيقي لكل مورد. اللي مفتاحه مش موجود بيقول
        # «مش متسجل» مش «واقع»، والبدائل المحلية (edge-tts) بتفضل شغالة دايماً.
        ('providers', t('providers.py', '--health'), None, None),
        ('latin_gate_selftest', t('latin_gate_selftest.py'), None, None),
        # كل بوابة لازم ترفض البايظ. السويت لوحده بيثبت إن الأداة بتشتغل على
        # مدخل سليم — مش إن البوابة لسه بترفض. بوابة انقلبت لـ«تعدّي دايماً»
        # بتعدّي السويت وهي ميتة.
        ('gate_selftest', t('gate_selftest.py'), final, None),
        ('lexicon_selftest', t('lexicon_selftest.py'), None, None),
        ('wer', t('wer.py', '--pairs', os.path.join(HERE, 'fixtures', 'wer_selftest.json'),
                  '--max-wer', '0.95'), None, None),
        ('vo_manifest', t('vo_manifest.py', '--verify', os.path.join(HERE, os.pardir, 'queue', 'test1')), None, None),
        ('vo_dupes', t('vo_dupes.py', '--root', os.path.join(HERE, os.pardir, 'queue')), None, None),
        ('secret_scan', t('secret_scan.py', '--path', HERE, '--quiet'), None, None),
        ('test_gate', [py, os.path.join(REPO, 'gates', 'test_gate.py')], None, None),
        ('caption_spellcheck', [py, os.path.join(REPO, 'gates', 'caption_spellcheck.py'),
                                '--file', os.path.join(ep, 'cards.csv')], None, None),
    ]


LIB_TESTS = [
    ('lib_card_fonts', 'card_fonts', "import card_fonts as m; print(m.path_for('اختبار'), m.path_for('test'))"),
    ('lib_card_title', 'card_title', "import card_title as m; print(m.layout('الطلمبة بتخر زيت لما الكوعة تبوظ', True))"),
    ('lib_card_styles', 'card_styles', "import card_styles as m; print(m.draw('big','معلومة','الطلمبة بتخر زيت','','','',out='/tmp/_cs.png'))"),
    # الكارت اللي ليه كيكر ماياخدش ستايل بيسيبه: كان بيتحط keyword والكيكر يختفي
    # من الفيديو من غير ما حد يعرف، والبوابة تقول «OCR ضعيف».
    ('lib_card_kicker_kept', 'render30',
     "import render30 as m;"
     "cs=[{'kicker':'تحذير','title':'الموتور بيسخن','visual':'keyword'},"
     "{'kicker':'معلومة','title':'الطلمبة بتخر زيت','visual':'keyword'}];"
     "st=m.pick_styles(cs);"
     "assert all(s not in m.DROPS_KICKER for s in st), st; print(st)"),
    ('lib_card_words', 'card_words', "import card_words as m; print(m.draw_card('معلومة','الطلمبة بتخر زيت','','','',out='/tmp/_cw.png'))"),
    ('lib_measure_cache', 'measure_cache', "import measure_cache as m; print(m.stats())"),
    ('lib_ar_lex', 'pipeline', "import ar_lex as m; print(m.fix_word('الطلمبه', {}))"),
    ('lib_f0', 'voice', "import f0 as m; print([n for n in dir(m) if not n.startswith('_')][:5])"),
    ('lib_ct_card_styles', 'content-toolkit/card-templates', "import card_styles as m; print('ok')"),
    ('lib_ct_card_title', 'content-toolkit/card-templates', "import card_title as m; print('ok')"),
]

LEXICON_CHAIN = ['build.py', 'build_gaps.py', 'build_sheet.py', 'gaps.py', 'gaps2.py',
                 'locked.py', 'locked2.py', 'vow3.py', 'vow4.py', 'vow5.py', 'vow_add.py',
                 'build_production_lexicon.py', 'build2.py', 'build_master.py', 'master.py',
                 'wrong.py']


def make_demo_inputs():
    """مدخلات تجريبية للـ٤ سكربتات اللي بتقرا من /downloads بنفس الشكل اللي بتتوقعه.

    الملف الحقيقي لو موجود مابنلمسوش — بنكتب بس اللي ناقص.
    """
    import csv as _csv
    made = []
    try:
        os.makedirs('/downloads', exist_ok=True)
    except Exception:
        return made
    want = {
        'voice_lines_s166-s190.txt':
            '== s166 الطلمبة بتخر زيت\nالطلمبة بتخر زيت لما الكوعة تبوظ\n'
            '== s167 الموتور بيسخن\nالموتور بيسخن من الزيت\n',
        'oem-series-index.txt': 's001 — قطعة\n────────────────\n',
        'ep04_spec.csv': 'الطلمبة بتخر زيت\nالموتور بيسخن من الزيت\n',
        'ep05_spec.csv': 'الطلمبة بتخر زيت\n', 'ep06_spec.csv': 'الموتور بيسخن من الزيت\n',
        'ep07_spec.csv': 'الطلمبة بتخر زيت\n', 'ep23_spec.csv': 'الطلمبة بتخر زيت\n',
        'ep46_4lines_spec.csv': 'الموتور بيسخن من الزيت\n',
        'ep47_4lines_spec.csv': 'الطلمبة بتخر زيت\n',
        'ep23_lines.txt': 'الطلمبة بتخر زيت\n',
    }
    for fn, body in want.items():
        p = '/downloads/' + fn
        if not os.path.exists(p):
            try:
                with open(p, 'w', encoding='utf-8') as fh:
                    fh.write(body)
                made.append(fn)
            except Exception:
                pass
    for fn in ('fline_manifest_s01-s165.csv', 'fline_manifest_s166-s190.csv'):
        p = '/downloads/' + fn
        if not os.path.exists(p):
            try:
                with open(p, 'w', encoding='utf-8', newline='') as fh:
                    w = _csv.writer(fh)
                    w.writerow(['ep', 'sid', 'kind', 'a', 'b', 'c'])
                    w.writerow(['1', 's001', 'line', 'الطلمبة', 'بتخر', 'زيت'])
                    w.writerow(['2', 's166', 'line', 'الموتور', 'بيسخن', 'من الزيت'])
                made.append(fn)
            except Exception:
                pass
    return made


def lexicon_chain(d):
    """سكربتات القاموس كسلسلة واحدة — من نفس مجلدها، بالترتيب."""
    lx = os.path.join(REPO, 'lexicon')
    # الملف اللي ٤ سكربتات بتقراه مش في الريبو (مخرج شغل قديم). بنولّد نسخة تجريبية
    # بنفس الشكل في المكان اللي بيدوّروا فيه، والملف الحقيقي لو موجود بياخد الأولوية.
    make_demo_inputs()
    made = make_demo_inputs()
    rows = []
    for script in LEXICON_CHAIN:
        rc, out, secs = sh([sys.executable, script], cwd=lx, timeout=180)
        rows.append({'tool': 'lexicon/' + script, 'rc': rc, 'seconds': secs,
                     'ok': rc == 0 and 'Traceback' not in out})
        print('  %-32s rc=%-3s %5ss' % (script, rc, secs), flush=True)
    if made:
        print('  (مدخلات تجريبية اتولّدت: %s)' % ', '.join(made))
    return rows


def main():
    ap = argparse.ArgumentParser()
    # الافتراضي مجلد جديد كل مرة. مجلد ثابت معناه تشغيل مقطوع بيسيب بقايا،
    # والتشغيل اللي بعده بيقيس على حالة مش نضيفة — وحصل فعلًا: video_qc اتهرّس
    # في تشغيل تاني على /tmp/suite41 بسبب بقايا تشغيل مقطوع، وبان كأنه عيب في
    # الأداة. قياس على صندوق مش نضيف مش قياس.
    ap.add_argument('--out', default='', help='افتراضي: مجلد مؤقت جديد كل تشغيل')
    ap.add_argument('--reuse', action='store_true',
                    help='اشتغل في --out الموجود بالرغم من إن فيه نتايج قديمة')
    ap.add_argument('--only', default=None)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    d = a.out or tempfile.mkdtemp(prefix='gce-suite-')
    if a.out and os.path.isdir(d) and os.listdir(d) and not a.reuse:
        print('المجلد %s فيه نتايج تشغيل قديم — التشغيل فوقه بيدّي نتيجة مش صادقة. '
              'استخدم مجلد جديد، أو --reuse لو قاصد تكمل عليه.' % d, file=sys.stderr)
        return 2
    os.makedirs(d, exist_ok=True)
    print('مجلد التشغيل: %s' % d, flush=True)
    clip, png, lines, src = fixtures(os.path.join(d, 'in'))
    only = {x.strip() for x in a.only.split(',')} if a.only else None
    rows = []

    print('— السلسلة —', flush=True)
    for name, cmd, consumed, produced in chain(d, clip, png, lines, src):
        if only and name not in only:
            continue
        env = dict(os.environ)
        if name == 'render30':
            env['GCE_OUT'] = os.path.join(d, 'out')
        rc, out, secs = sh(cmd, cwd=REPO, timeout=300, env=env)
        missing = bool(produced) and not os.path.exists(produced)
        tail = [l for l in out.strip().splitlines() if l.strip()]
        tail = tail[-1][:100] if tail else ''
        state = stage_state(rc, out, missing)
        rows.append({'tool': name, 'state': state, 'rc': rc, 'seconds': secs,
                     'consumed': os.path.basename(consumed) if consumed else '',
                     'produced': os.path.basename(produced) if produced else '',
                     'last': tail})
        print('%-22s %-9s rc=%-3s %5ss  ← %-16s → %s' % (
            name, state, rc, secs,
            os.path.basename(consumed) if consumed else '—',
            os.path.basename(produced) if produced else '—'), flush=True)

    print('\n— المكتبات (كل واحدة بتتنادى على مدخل حقيقي) —', flush=True)
    for name, mod_dir, code in LIB_TESTS:
        if only and name not in only:
            continue
        # اسم موديول بسيط = موجود في tools/ نفسها. مسار فيه / = مجلد جوه الريبو.
        # لو الاسم مجلد جوه الريبو (pipeline · voice · content-toolkit/...) يبقى المسار ده،
        # وإلا الموديول في tools/ نفسها.
        cand = os.path.join(REPO, mod_dir)
        path = cand if os.path.isdir(cand) else HERE
        rc, out, secs = sh([sys.executable, '-c', 'import sys; sys.path.insert(0, %r)\n' % path + code],
                           cwd=REPO, timeout=120)
        ok = rc == 0 and 'Traceback' not in out
        rows.append({'tool': name, 'state': 'OK' if ok else 'CRASH', 'rc': rc,
                     'seconds': secs, 'consumed': mod_dir, 'produced': '',
                     'last': (out.strip().splitlines() or [''])[-1][:100]})
        print('%-22s %-9s rc=%-3s %5ss  %s' % (name, 'OK' if ok else 'CRASH', rc, secs,
                                               (out.strip().splitlines() or [''])[-1][:60]),
              flush=True)

    print('\n— سلسلة القاموس —', flush=True)
    if not only or 'lexicon' in only:
        for r in lexicon_chain(d):
            rows.append({'tool': r['tool'], 'state': 'OK' if r['ok'] else 'CRASH',
                         'rc': r['rc'], 'seconds': r['seconds'], 'consumed': 'lexicon/',
                         'produced': '', 'last': ''})

    ok = [r for r in rows if r['state'] == 'OK']
    bad = [r for r in rows if r['state'] != 'OK']
    print('\n%d أداة · %d شغالة · %d محتاجة نظرة' % (len(rows), len(ok), len(bad)))
    for r in bad:
        print('  %-24s %-9s %s' % (r['tool'], r['state'], r['last']))
    rep = os.path.join(d, 'suite_report.json')
    json.dump({'rows': rows, 'ok': len(ok), 'bad': len(bad)}, open(rep, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('التقرير:', rep)
    return 0 if not bad else 3


if __name__ == '__main__':
    sys.exit(main())
