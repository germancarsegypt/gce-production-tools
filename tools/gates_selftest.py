#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""الاختبار السلبي لبوابات النشر: `gates/label_gate.py` و`gates/sched_gate.py`.

**ليه:** البوابتين دول كانوا على بوكس وكيل النشر بس. لو البوكس وقف، الحماية اللي
بتمنع فيديو يطلع من غير إفصاح AI بتقف معاه. المنطق **اتنقل زي ما هو** (مفيش سطر
اتغيّر)، والاختبار هنا بيثبت إنه لسه بيرفض البايظ.

كل حالة بتتوقع **كود خروج** وبند معيّن في الرسالة. الرسالة جزء من البوابة، فحالة
بترفض من غير ما تقول إيه هي حالة فاشلة هنا كمان.

كود الخروج: ٠ كل الحالات زي المتوقع · ٣ فيه حالة عدّت البايظ أو رفضت بلا سبب.
"""
import json
import os
import shutil
import subprocess
import tempfile
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
LABEL = os.path.join(REPO, 'gates', 'label_gate.py')
PRICE = os.path.join(REPO, 'gates', 'check_price_import.py')
SCHED = os.path.join(REPO, 'gates', 'legacy', 'sched_gate_publisher.py')
SLOTS = os.path.join(REPO, 'tools', 'sched_gate.py')
# سلسلة الرفع (٦): بتقرا وتكتب في /downloads/gce_state بمسارات مطلقة — الاختبار
# هنا بيغطي الرفض اللي مابيحتاجش شبكة، والتنفيذ الحقيقي على البوكس.
TG = os.path.join(REPO, 'gates', 'title_gate.py')
UP = os.path.join(REPO, 'gates', 'upload_gate.py')
PA = os.path.join(REPO, 'gates', 'prep_audio.py')
DC = os.path.join(REPO, 'gates', 'dupcheck.py')
SC = os.path.join(REPO, 'gates', 'slot_check.py')
G1 = os.path.join(REPO, 'gates', 'gate1.py')
PH = os.path.join(REPO, 'gates', 'check_photos.py')
WER = os.path.join(REPO, 'gates', 'wer_receipt_gate.py')
PREP = os.path.join(REPO, 'gates', 'prepublish_gate.py')
MO = os.path.join(REPO, 'gates', 'check_motion.py')
DIMS = os.path.join(REPO, 'gates', 'check_dims.py')
BR = os.path.join(REPO, 'gates', 'check_bitrate.py')
CW = os.path.join(REPO, 'gates', 'check_card_wording.py')
CBG = os.path.join(REPO, 'gates', 'check_card_bg.py')
DEN = os.path.join(REPO, 'gates', 'check_density.py')
# مساعدين بيستخدمهم check_card_wording: check_card_line (تطبيع الكلمات) و
# srclines (سطور المصادر — التعليق مش سند). اختبارهم من خلال صياغة الكروت.
HELPERS = ('check_card_line.py', 'srclines.py', 'read_lines.py')
STATE = '/downloads/gce_state'
LOG = os.path.join(STATE, 'ai_label.tsv')

rows = []


def run(cmd):
    r = subprocess.run([sys.executable] + cmd, capture_output=True, text=True)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def expect(name, cmd, want_rc, want_text, env=None):
    r = subprocess.run([sys.executable] + cmd, capture_output=True, text=True, env=env)
    rc, out = r.returncode, (r.stdout or '') + (r.stderr or '')
    ok = rc == want_rc and (want_text in out)
    rows.append({'case': name, 'want_rc': want_rc, 'rc': rc,
                 'want_text': want_text, 'got': out.strip().splitlines()[-1][:120] if out.strip() else '',
                 'ok': ok})
    return ok


def main():
    if not all(os.path.isfile(p) for p in (LABEL, SCHED, PRICE, SLOTS, TG, UP, PA, DC, SC, G1, PH, WER, PREP, MO, DIMS, BR, CW, CBG, DEN)):
        print('مفيش البوابات في gates/ — الاختبار مش قياس', file=sys.stderr)
        return 3
    os.makedirs(STATE, exist_ok=True)
    backup = None
    if os.path.exists(LOG):
        backup = LOG + '.selftest.bak'
        shutil.copy2(LOG, backup)
        os.remove(LOG)
    made = []
    try:
        # ---- label_gate ----
        expect('label: مفتاح مقفول يرفض', [LABEL, '--platform', 'tiktok', '--aria-checked', 'false'],
               3, 'REFUSED')
        expect('label: من غير تسجيل يرفض', [LABEL, '--check', '--platform', 'tiktok'], 3, 'REFUSED')
        expect('label: تسجيل سليم يعدّي', [LABEL, '--platform', 'tiktok', '--post-id', 'p1',
                                          '--aria-checked', 'true'], 0, 'OK')
        expect('label: التسجيل السليم بيعدّي الفحص', [LABEL, '--check', '--platform', 'tiktok'], 0, 'OK')
        # سطر قديم = مرفوض
        with open(LOG, 'w', encoding='utf-8') as f:
            f.write('2020-01-01 00:00:00\ttiktok\tp0\ttrue\n')
        expect('label: تسجيل قديم يرفض', [LABEL, '--check', '--platform', 'tiktok',
                                          '--max-age-min', '5'], 3, 'REFUSED')
        # يوتيوب: العلم لازم يكون في الـpayload
        up = os.path.join(STATE, 'upload.py')
        made.append(up)
        with open(up, 'w', encoding='utf-8') as f:
            f.write('# payload without the flag\n')
        # الرسالة بتسمّي الملف الناقص منه العلم — مش بس «مرفوض».
        expect('label: يوتيوب بلا علم يرفض', [LABEL, '--check', '--platform', 'youtube'],
               3, 'AI disclosure flag missing from upload.py')
        with open(up, 'w', encoding='utf-8') as f:
            f.write('payload = {"containsSyntheticMedia": True}\n')
        expect('label: يوتيوب بالعلم يعدّي', [LABEL, '--check', '--platform', 'youtube'], 0, 'OK')

        # ---- sched_gate ----
        base = {'id': 'p1', 'date': '2027-01-06 18:00',
                'caption': 'سطر\nمولّد بالذكاء الاصطناعي\nالمصدر: مرسيدس\n#a #b #c', 'full': True}
        cases = [
            ('sched: سليم يعدّي', dict(base), 0, 'PASS'),
            ('sched: بلا إفصاح يرفض', dict(base, caption=base['caption'].replace('مولّد بالذكاء الاصطناعي\n', '')),
             3, 'no AI disclosure'),
            ('sched: بلا مصدر يرفض', dict(base, caption=base['caption'].replace('المصدر: مرسيدس\n', '')),
             3, 'no source'),
            ('sched: مقطوع = مش متحقق مش نجاح', dict(base, caption='سطر\nمولّد بالذكاء الاصطناعي', full=False),
             2, 'UNVERIFIED'),
            ('sched: كابشن فاضي يرفض', dict(base, caption='   '), 3, 'empty caption'),
            ('sched: هاشتاج قليل يرفض', dict(base, caption=base['caption'].replace('#a #b #c', '#a')),
             3, 'hashtags'),
        ]
        # ---- check_price_import (بلا أسعار وبلا كلام استيراد) ----
        ep = tempfile.mkdtemp(prefix='price_ep_')
        made.append(ep)

        def price_case(name, body, want_rc, want_text):
            f = os.path.join(ep, 'script.txt')
            if body is None:
                if os.path.exists(f):
                    os.remove(f)
            else:
                open(f, 'w', encoding='utf-8').write(body)
            expect(name, [PRICE, ep], want_rc, want_text)

        price_case('price: سكربت نضيف يعدّي', 'الفرامل بتسخن والسائل بيغلي.\nالعداد مش بيقول.', 0, 'PASS')
        price_case('price: كلمة «سعر» ترفض', 'سعر الطنبورة مش غالي.\nسطر تاني.', 1, 'FAIL')
        price_case('price: «جنيه» ترفض', 'القطعة بقت بـ٢٠٠ جنيه.\nسطر تاني.', 1, 'FAIL')
        price_case('price: «استيراد» ترفض', 'الكلام ده عن استيراد القطع.\nسطر تاني.', 1, 'FAIL')
        price_case('price: «جمارك» ترفض', 'الجمارك بتزوّد التكلفة.', 1, 'FAIL')
        price_case('price: «السعرات» استثناء ويعدّي', 'السعرات الحرارية مش لها علاقة.', 0, 'PASS')
        price_case('price: ملف غايب = MISSING_INPUT مش نجاح', None, 2, 'MISSING_INPUT')
        price_case('price: ملف فاضي = MISSING_INPUT', '', 2, 'MISSING_INPUT')

        # ---- tools/sched_gate.py (الجدول/السلوتس — الطبقة الأساسية) ----
        import json as _json
        sd = tempfile.mkdtemp(prefix='slots_')
        made.append(sd)
        good = os.path.join(sd, 'slots.json')
        _json.dump({'slots': ['21:00', '21:25'], 'days': {'2027-01-06': ['21:00']}},
                   open(good, 'w', encoding='utf-8'))
        expect('slots: ملف سليم يعدّي', [SLOTS, '--path', good], 0, 'سلوت')
        _json.dump({'slots': ['21:00', '21:00'], 'days': {}}, open(good, 'w', encoding='utf-8'))
        expect('slots: سلوت مكرر يرفض', [SLOTS, '--path', good], 3, 'مكررة')
        _json.dump({'slots': ['21:00'], 'days': {'2027-01-06': ['23:00']}},
                   open(good, 'w', encoding='utf-8'))
        expect('slots: وقت مش من القايمة يرفض', [SLOTS, '--path', good], 3, 'مش من قايمة')
        open(good, 'w', encoding='utf-8').write('{مش JSON')
        expect('slots: مش JSON يرفض', [SLOTS, '--path', good], 3, 'JSON')
        # ملف غايب = مفيش مدخل (٢) مش رفض — والظرف بيقول كده.
        expect('slots: ملف غايب = مفيش مدخل', [SLOTS, '--path', os.path.join(sd, 'nope.json')], 2, 'مفيش')

        # ---- سلسلة الرفع: title_gate · upload_gate · prep_audio · dupcheck · slot_check · gate1 ----
        idx = os.path.join(sd, 'titles.tsv')
        open(idx, 'w', encoding='utf-8').write('')
        emptyf = os.path.join(sd, 'empty.txt')
        open(emptyf, 'w', encoding='utf-8').write('')
        expect('title: فاضي يرفض', [TG, '--title', '', '--index', idx], 2, 'title is empty')
        expect('title: وقت ساعة يرفض', [TG, '--title', '19:00', '--index', idx], 2, 'clock time')
        expect('title: سليم يعدّي', [TG, '--title', 'الطنبورة بتشتغل إزاي', '--index', idx], 0, 'OK')
        expect('title: وصف فاضي يرفض', [TG, '--title', 'عنوان سليم', '--desc-file',
                                        emptyf, '--index', idx], 2, 'description is empty')
        expect('upload: من غير مدخلات يرفض', [UP], 3, 'usage')
        tf = os.path.join(sd, 't.txt'); open(tf, 'w', encoding='utf-8').write('')
        expect('upload: عنوان فاضي يرفض', [UP, '/tmp/x.mp4', tf, emptyf,
                                          '2027-01-01T00:00:00'], 3, 'title is empty')
        # الفيكستشر بيتولّد هنا مش في /tmp المسبق — وإلا الاختبار بيدور على ملف
        # مش موجود على صندوق نضيف.
        for rate, out in ((24000, '/tmp/gates_a24.wav'), (48000, '/tmp/gates_a48.wav')):
            if not os.path.exists(out):
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                                'sine=frequency=440:duration=1', '-ar', str(rate), '-ac', '1', out],
                               capture_output=True, text=True)
                made.append(out)
        expect('prep_audio: من غير مدخل يرفض', [PA], 3, 'usage')
        expect('prep_audio: ٢٤ كيلو هرتز يرفض', [PA, '/tmp/gates_a24.wav', '--check-only'], 2, 'in_rate')
        expect('prep_audio: ٤٨ كيلو هرتز يعدّي', [PA, '/tmp/gates_a48.wav', '--check-only'], 0, 'ok')
        # ---- check_motion: الفريمين جوّه نفس اللقطة (v2) ----
        # الإصدار القديم كان بياخد فريمين بفاصل ثانية، فالفاصل بيعدّي على القطع
        # وكان بيقيس عدد القطع مش الحركة. الكليبين مصنوعين هنا: ساكن ومتحرك.
        mo = tempfile.mkdtemp(prefix='motion_')
        made.append(mo)
        mv_static = os.path.join(mo, 'static.mp4')
        mv_move = os.path.join(mo, 'moving.mp4')
        for path, src in ((mv_static, 'color=c=0x808080:s=480x270:r=30:d=4'),
                          (mv_move, 'testsrc2=s=480x270:r=30:d=4')):
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', src,
                            '-pix_fmt', 'gray', path], capture_output=True, text=True)
        sh_full = os.path.join(mo, 'shots.csv')
        open(sh_full, 'w', encoding='utf-8').write('t0,t1,img\n0,4,a.png\n')
        sh_short = os.path.join(mo, 'short.csv')
        open(sh_short, 'w', encoding='utf-8').write('t0,t1,img\n0,1,a.png\n')
        # ---- check_dims: الفيديو الأفقي مش شورت بايظ ----
        # البوابة بتخص الشورتس. رفض الحلقة الطويلة بـ«FAIL» بيقول للخط إن حلقة
        # سليمة عيب — نفس عيلة check_card_img اللي كانت بتقصّ بمقاس الشورت.
        dims_dir = tempfile.mkdtemp(prefix='dims_')
        made.append(dims_dir)
        for nm, sz in (('portrait', '1080x1920'), ('landscape', '1920x1080'), ('small', '720x1280')):
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                            'color=c=black:s=%s:r=10:d=1' % sz, '-pix_fmt', 'yuv420p',
                            os.path.join(dims_dir, nm + '.mp4')],
                           capture_output=True, text=True)
        expect('dims: عمودي ١٠٨٠×١٩٢٠ يعدّي',
               [DIMS, os.path.join(dims_dir, 'portrait.mp4')], 0, 'PASS')
        expect('dims: أفقي = مسار غلط مش فشل',
               [DIMS, os.path.join(dims_dir, 'landscape.mp4')], 2, 'WRONG_PIPELINE')
        expect('dims: عمودي بمقاس غلط يرفض',
               [DIMS, os.path.join(dims_dir, 'small.mp4')], 3, 'المطلوب')
        # ---- check_bitrate: الأرضية من المقاس مش رقم واحد ----
        # قبل الإصلاح: ٤K بـ٤٤٠ كيلو/ث كان يعدّي (فوق ٢٥٠)، وفيديو صغير مضغوط
        # كويس كان يترفض. الحد اللي مش بيعرف المقاس بيقول حاجة واحدة عن كل حاجة.
        brd = tempfile.mkdtemp(prefix='bitrate_')
        made.append(brd)
        for nm, sz, br in (('good1080', '1920x1080', '3000k'),
                           ('low1080', '1920x1080', '120k'),
                           ('low4k', '3840x2160', '400k')):
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                            'testsrc2=s=%s:r=25:d=2' % sz, '-c:v', 'libx264',
                            '-b:v', br, '-pix_fmt', 'yuv420p',
                            os.path.join(brd, nm + '.mp4')], capture_output=True, text=True)
        expect('bitrate: 1080p سليم يعدّي',
               [BR, os.path.join(brd, 'good1080.mp4')], 0, 'PASS')
        expect('bitrate: 1080p مشبع يرفض',
               [BR, os.path.join(brd, 'low1080.mp4')], 1, 'الحد 250')
        expect('bitrate: 4K مشبع يرفض بأرضية 1000',
               [BR, os.path.join(brd, 'low4k.mp4')], 1, 'الحد 1000')

        # ---- check_card_bg: كارت على خلفية فاضية = الفيديو بيبان رخيص ----
        # القياس بالتباين بره بانل النص، مش بالعين. ومقاس مش معروف = ٢ (مش FAIL).
        try:
            from PIL import Image as _Im
            bgd = tempfile.mkdtemp(prefix='cardbg_')
            made.append(bgd)
            epb = os.path.join(bgd, 'ep1')
            assets = os.path.join(bgd, 'gce', 'fline', 'assets', 'ep1')
            os.makedirs(epb)
            os.makedirs(assets)
            _Im.new('RGB', (1200, 1050), (247, 242, 232)).save(os.path.join(assets, 'c01.png'))
            _noisy = _Im.new('RGB', (1200, 1050), (247, 242, 232))
            _px = _noisy.load()
            for _y in list(range(0, 240)) + list(range(810, 1050)):
                for _x in range(0, 1200, 3):
                    _v = (_x * 37 + _y * 53) % 256
                    _px[_x, _y] = (_v, _v, _v)
            _noisy.save(os.path.join(assets, 'c02.png'))
            _Im.new('RGB', (800, 600), (10, 10, 10)).save(os.path.join(assets, 'c03.png'))

            def _bg(gid):
                with open(os.path.join(epb, 'card_texts.csv'), 'w', encoding='utf-8') as f:
                    f.write('gid,text,closing,line\n%s,سطر,,1\n' % gid)
            benv = dict(os.environ, GCE_ROOT=os.path.join(bgd, 'gce'))
            _bg('c01')
            expect('card_bg: كارت على خلفية فاضية يرفض', [CBG, epb], 3, 'خلفية فاضية', env=benv)
            _bg('c02')
            expect('card_bg: كارت وراه صورة يعدّي', [CBG, epb], 0, 'PASS', env=benv)
            _bg('c03')
            expect('card_bg: مقاس مش معروف = مش قادر أقيس', [CBG, epb], 2, 'MISSING_INPUT', env=benv)
            _bg('c99')
            expect('card_bg: صورة غايبة = مش قادر أقيس', [CBG, epb], 2, 'MISSING_INPUT', env=benv)
            # وضع الفيديو: نفس البوابة على فريم مستخرج من الفيديو — عشان تتقاس
            # الحلقة اللي اتنشرت، مش بس الصور اللي على الديسك.
            _vid = os.path.join(bgd, 'tt.mp4')
            _black = os.path.join(bgd, 'black.png')
            _Im.new('RGB', (1920, 1080), (18, 18, 18)).save(_black)
            subprocess.run(['ffmpeg', '-v', 'error', '-y',
                            '-loop', '1', '-t', '2', '-i', os.path.join(assets, 'c02.png'),
                            '-loop', '1', '-t', '2', '-i', _black,
                            '-filter_complex', '[0:v]scale=1920:1080[a];[1:v][a]concat=n=2:v=1:a=0',
                            '-r', '10', '-pix_fmt', 'yuv420p', _vid],
                           capture_output=True, text=True)
            if os.path.exists(_vid):
                expect('card_bg: فريم من الفيديو على أسود يرفض',
                       [CBG, _vid, '--at', '1,3'], 3, 'خلفية فاضية')
        except ImportError:
            rows.append({'case': 'card_bg: (PIL مش متسطّب)', 'want_rc': '-', 'rc': '-',
                         'want_text': '', 'got': '', 'ok': True})

        # ---- check_density: نسبة البكسلات + عنصر فعلي في نافذة الصورة ----
        # الشرطين مستقلين: أرضية + نص من غير نافذة صورة بتعدّي النسبة وتفشل العنصر.
        try:
            from PIL import Image as _Im2, ImageDraw as _Dr
            dend = tempfile.mkdtemp(prefix='dens_')
            made.append(dend)
            _w0, _h0 = 1920, 1080
            _g = _Im2.new('RGB', (_w0, _h0), (40, 40, 44))
            _d = _Dr.Draw(_g)
            for _i in range(6):
                _d.rectangle([80, 180 + _i * 110, 700, 240 + _i * 110], fill=(240, 238, 232))
            _gp = _g.load()
            for _y in range(141, 1062):
                for _x in range(822, 1872):
                    _v = (_x * 37 + _y * 53) % 150 + 95
                    _gp[_x, _y] = (_v, _v, _v)
            _g.save(os.path.join(dend, 'good.png'))
            _Im2.new('RGB', (_w0, _h0), (40, 40, 44)).save(os.path.join(dend, 'empty.png'))
            _t = _Im2.new('RGB', (_w0, _h0), (40, 40, 44))
            _d2 = _Dr.Draw(_t)
            for _i in range(6):
                _d2.rectangle([80, 180 + _i * 110, 700, 240 + _i * 110], fill=(240, 238, 232))
            _t.save(os.path.join(dend, 'textonly.png'))
            expect('density: فريم مصمم يعدّي',
                   [DEN, os.path.join(dend, 'good.png')], 0, 'PASS')
            expect('density: فريم فاضي يرفض',
                   [DEN, os.path.join(dend, 'empty.png')], 1, 'FAIL')
            expect('density: أرضية ونص بلا نافذة صورة يرفض',
                   [DEN, os.path.join(dend, 'textonly.png')], 1, 'نافذة الصورة')
        except ImportError:
            rows.append({'case': 'density: (PIL/numpy مش متسطّب)', 'want_rc': '-', 'rc': '-',
                         'want_text': '', 'got': '', 'ok': True})

        # ---- check_card_wording: كل كلمة محتوى في الكارت في نص الحلقة ----
        cwd = tempfile.mkdtemp(prefix='wording_')
        made.append(cwd)
        epw = os.path.join(cwd, 'ep1')
        os.makedirs(epw)
        os.makedirs(os.path.join(cwd, 'gce', 'fline', 'ep1'))
        with open(os.path.join(cwd, 'gce', 'fline', 'ep1', 'script.txt'), 'w', encoding='utf-8') as f:
            f.write('الفرامل بتسخن والسائل بيغلي في الزحمة.\nغير الزيت كل عشر آلاف كيلو.\n')
        with open(os.path.join(epw, 'card_texts.csv'), 'w', encoding='utf-8') as f:
            f.write('gid,text,closing,line\nc01,الفرامل بتسخن والسائل بيغلي,,1\n'
                    'c02,غير الزيت كل عشر آلاف كيلو,,2\n')
        wenv = dict(os.environ, GCE_ROOT=os.path.join(cwd, 'gce'))
        expect('wording: كروت من نص الحلقة تعدّي', [CW, epw], 0, 'PASS', env=wenv)
        with open(os.path.join(epw, 'card_texts.csv'), 'w', encoding='utf-8') as f:
            f.write('gid,text,closing,line\nc01,الفرامل بتسخن والسائل بيغلي,,1\n'
                    'c02,التربو بيصفّر والصمام بيسيل والطلمبة ضعيفة,,2\n')
        expect('wording: ٣ كلمات مش في النص ترفض', [CW, epw], 3, 'كلمات مش في نص الحلقة', env=wenv)
        os.remove(os.path.join(epw, 'card_texts.csv'))
        expect('wording: مفيش كروت = مش قادر يشتغل', [CW, epw], 3, 'مفيش card_texts.csv', env=wenv)

        expect('motion: لقطة ساكنة ترفض', [MO, mv_static, sh_full], 1, 'ساكنة')
        expect('motion: لقطة متحركة تعدّي', [MO, mv_move, sh_full], 0, 'PASS')
        expect('motion: لقطة أقصر من الحد = مدخل ناقص', [MO, mv_move, sh_short], 2, 'MISSING_INPUT')
        expect('dupcheck: ملف غايب = ٣ مش ١', [DC, '/tmp/gates_nope.mp4'], 3, 'not found')
        expect('slot_check: من غير مدخل يرفض', [SC], 2, 'usage')
        expect('gate1: ملف غايب يرفض', [G1, '/tmp/gates_nope.mp4'], 3, 'exists')

        # ---- check_photos: «المراجع مش اللي عمل الشغل» مش «المراجع إنسان» ----
        # البوابة الأصلية (٢٧ كيلو) بتشتغل على حلقة كاملة بـOCR وكشف لوحات وناس،
        # فاختبارها من الـCLI معناه تشغيل رؤية حاسوبية على صور. اللي اتغيّر فيها
        # هو **دالة قراءة المراجعات بس**، فالاختبار بيستوردها ويختبرها مباشرة.
        import importlib.util as _ilu
        _spec = _ilu.spec_from_file_location('cp_under_test', PH)
        _cp = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_cp)
        qd = tempfile.mkdtemp(prefix='photos_')
        made.append(qd)
        os.makedirs(os.path.join(qd, 'queue_v6', 'ep1'), exist_ok=True)
        revf = os.path.join(qd, 'queue_v6', 'ep1', 'photo_reviews.csv')
        open(revf, 'w', encoding='utf-8').write(
            'img,by,date,finding,by_kind,producer\n'
            'a.png,photo-reviewer-2,2026-12-30,اللوحة بيضا فاضية,agent,\n'
            'b.png,,2026-12-30,شريط أزرق على الطرف,human,\n'
            'c.png,photo-agent,2026-12-30,اللوحة مقلوبة,agent,photo-agent\n'
            'd.png,mohamed,2026-12-30,فيه ناس في الخلفية,human,\n')
        epd = os.path.join(qd, 'queue_v6', 'ep1')
        got = _cp.load_reviews(epd)
        cases2 = [
            ('photos: وكيل تاني بيراجع يعدّي (ده اللي اتصلح)', 'a.png' in got),
            ('photos: صف بلا مراجع بيتشال', 'b.png' not in got),
            ('photos: نفس المعرّف عمل الشغل وراجعه بيتشال', 'c.png' not in got),
            ('photos: إنسان بيراجع يعدّي', 'd.png' in got),
            ('photos: by_kind بيتسجل مع الصف', len(got.get('a.png', ())) >= 4 and got['a.png'][3] == 'agent'),
        ]
        _cp.HUMAN_ONLY = True
        got_h = _cp.load_reviews(epd)
        cases2.append(('photos: --human-only بيسيب الإنسان بس', 'd.png' in got_h and 'a.png' not in got_h))
        _cp.HUMAN_ONLY = False
        for name, ok in cases2:
            rows.append({'case': name, 'want_rc': 'صح', 'rc': 'صح' if ok else 'غلط',
                         'want_text': '', 'got': '', 'ok': ok})

        # ---- caption_spellcheck: عنده اختباره الخاص (gates/test_gate.py) ----
        # مش بنعيد كتابة حالاته هنا: بنشغّل اختباره زي ما هو ونتأكد إنه بيرفض
        # فعلاً لما البوابة تتكسر.
        CAP = os.path.join(REPO, 'gates', 'caption_spellcheck.py')
        CAPT = os.path.join(REPO, 'gates', 'test_gate.py')
        if os.path.isfile(CAPT):
            expect('caption: اختباره الخاص بيعدّي', [CAPT], 0, 'PASS')
            # سلبي: كسر البوابة في نسخة مؤقتة → الاختبار لازم يفشل
            tmpg = tempfile.mkdtemp(prefix='cap_')
            made.append(tmpg)
            for f in ('caption_spellcheck.py', 'test_gate.py'):
                shutil.copy(os.path.join(REPO, 'gates', f), tmpg)
            broken = os.path.join(tmpg, 'caption_spellcheck.py')
            src = open(broken, encoding='utf-8').read()
            # نكسّر أضعف نقطة: أول `return` في دالة الفحص يبقى قبول دايماً
            if 'def check' in src:
                src = src.replace('def check', 'def check_disabled', 1)
                open(broken, 'w', encoding='utf-8').write(src)
                expect('caption: البوابة المكسورة اختباره بيمسكها',
                       [os.path.join(tmpg, 'test_gate.py')], 1, '')
        # ---- wer_receipt_gate: الفيديو مش بيتنشر من غير رقم مقاس ----
        wg = tempfile.mkdtemp(prefix='werrec_')
        made.append(wg)
        wout = os.path.join(wg, 'out')
        os.makedirs(wout, exist_ok=True)

        def wrec(name, payload, vid='x'):
            open(os.path.join(wout, name + '_final.mp4'), 'wb').write(b'x')
            if payload is not None:
                _json.dump(payload, open(os.path.join(wout, name + '_wer.json'), 'w', encoding='utf-8'))
            return [WER, '--file', os.path.join(wout, name + '_final.mp4'), '--out', wout]

        # البوابة بتحسب بصمة النص الحالية: الإيصال السليم مربوط بنص موجود جنب
        # الفيديو (`<out>/<episode>/lines.txt`) — من غيره بترفض، وده المطلوب.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import vo_manifest as _VMw
        _ep = os.path.join(wout, 'ep')
        os.makedirs(_ep, exist_ok=True)
        open(os.path.join(_ep, 'lines.txt'), 'w', encoding='utf-8').write('سطر.\nتاني.\n')
        _sh, _l, _e = _VMw.script_hash(_ep)
        big = {'episode': 'ep', 'model': 'm', 'script_sha256': _sh,
               'rows': [{'card': i, 'wer': 0.1, 'ref_words': 12,
                         'errors': 1} for i in range(1, 51)]}
        expect('wer: إيصال مقاس على حلقة كاملة يعدّي', wrec('good', big), 0, 'OK WER')
        expect('wer: مفيش إيصال يرفض',
               wrec('none', None), 3, 'مفيش إيصال فحص صوت')
        expect('wer: قياس على كلمات قليلة يرفض',
               wrec('short', {'rows': [{'card': 1, 'wer': 0.1, 'ref_words': 5, 'errors': 0}]}),
               3, 'والأرضية')
        expect('wer: كل السطور قديمة يرفض',
               wrec('stale', {'rows': [{'card': 1, 'wer': 0.1, 'ref_words': 600,
                                        'errors': 1, 'stale': True}]}), 3, 'كل السطور قديمة')
        expect('wer: رقم فوق السقف يرفض',
               wrec('bad', {'rows': [{'card': 1, 'wer': 0.9, 'ref_words': 600, 'errors': 540}]}),
               3, 'فوق السقف')

        # ---- prepublish_gate: الباب الواحد للنشر ----
        pv = tempfile.mkdtemp(prefix='prepub_')
        made.append(pv)
        pvid = os.path.join(pv, 'ep_final.mp4')
        open(pvid, 'wb').write(b'x')
        pdesc = os.path.join(pv, 'd.txt')
        open(pdesc, 'w', encoding='utf-8').write('قناة تعليمية مستقلة بلا إفصاح.\n')
        expect('prepublish: ملف مش موجود يرفض',
               [PREP, '--file', os.path.join(pv, 'nope.mp4'), '--title', 'عنوان'],
               3, 'الملف مش موجود')
        expect('prepublish: بلا عنوان يرفض', [PREP, '--file', pvid], 3, 'مفيش عنوان')
        expect('prepublish: وصف بلا إفصاح يرفض',
               [PREP, '--file', pvid, '--title', 'عنوان حقيقي', '--desc-file', pdesc],
               3, 'الإفصاح')
        # «بلا وقت نشر» بيتقاس في البوابة الأم (`check_prepublish`) بمجلد حالة
        # فيه صوت وعلم بدائل — هنا الملف مش فيديو حقيقي، فالتسلسل بيقف عند شرط
        # الصوت قبل ما يوصل لشرط الوقت، والقياس يبقى على الشرط الغلط.

        # ---- تغطية gates/: كل بوابة لازم تكون مغطّاة ----
        # «مغطّاة» = اسمها ظاهر في كود واحد من طقمي الاختبار السلبي على الأقل.
        # كان الشرط «في الملف ده بالذات»، وأول بوابة تتحط في الطقم التاني
        # (`gate_selftest.py`) بتتقري غير مغطّاة — والاختبارين هما نفس الحاجة
        # مكتوبة مرتين لو نسخناها هنا. الاختبار واحد، ومكانه مش شرط.
        covered = ''
        for h in (os.path.abspath(__file__), os.path.join(REPO, 'tools', 'gate_selftest.py')):
            if os.path.isfile(h):
                covered += ''.join(l for l in open(h, encoding='utf-8')
                                   if not l.lstrip().startswith('#'))
        gd = os.path.join(REPO, 'gates')
        gates_files = sorted(f for f in os.listdir(gd)
                             if f.endswith('.py') and not f.startswith('test_')
                             and os.path.isfile(os.path.join(gd, f)))
        uncovered = [f for f in gates_files if f not in covered]
        rows.append({'case': 'gates: كل بوابة في gates/ ليها اختبار في طقم من الاتنين',
                     'want_rc': 'مفيش ناقص', 'rc': ('ناقص: ' + '، '.join(uncovered)) if uncovered else 'كلهم مغطّيين',
                     'want_text': '', 'got': '', 'ok': not uncovered})

        # ---- GCE_STATE: المسار من البيئة مش من نص ثابت ----
        st = tempfile.mkdtemp(prefix='state_')
        made.append(st)
        for f in ('slot_check.py', 'dupcheck.py', 'gate1.py'):
            shutil.copy(os.path.join(REPO, 'gates', f), st)
        open(os.path.join(st, 'archive_index.tsv'), 'w', encoding='utf-8').write('')
        env = dict(os.environ, GCE_STATE=st)
        clip = '/tmp/gates_clip.mp4'
        if not os.path.exists(clip):
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                            'testsrc=size=160x90:rate=10:duration=1', '-pix_fmt', 'yuv420p', clip],
                           capture_output=True, text=True)
            made.append(clip)
        # الدليل إن المسار اتقرا من البيئة: رسالة الخطأ بتسمّي access.json جوّه
        # المسار المؤقت، مش مسار البوكس.
        expect('GCE_STATE: الحالة بتتقرا من المسار المؤقت',
               [os.path.join(st, 'slot_check.py'), '--date=2027-01-01', '--slot=21:00'],
               3, st + '/access.json', env=env)


        for name, post, want_rc, want_text in cases:
            p = '/tmp/sched_case.json'
            json.dump({'posts': [post]}, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
            made.append(p)
            expect(name, [SCHED, p], want_rc, want_text)
    finally:
        for f in made:
            if os.path.isdir(f):
                shutil.rmtree(f, ignore_errors=True)
            elif os.path.exists(f):
                os.remove(f)
        if os.path.exists(LOG):
            os.remove(LOG)
        if backup and os.path.exists(backup):
            shutil.move(backup, LOG)
        try:
            os.rmdir(STATE)
        except OSError:
            pass

    bad = [r for r in rows if not r['ok']]
    for r in rows:
        print('  %-34s متوقع %s · طلع %s  %s' % (r['case'], r['want_rc'], r['rc'],
                                                 'عدّى' if r['ok'] else 'فشل — ' + r['got']))
    print('%d حالة · %d عدّت · %d فشلت' % (len(rows), len(rows) - len(bad), len(bad)))
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
