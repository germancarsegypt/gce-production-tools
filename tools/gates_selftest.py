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
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
LABEL = os.path.join(REPO, 'gates', 'label_gate.py')
SCHED = os.path.join(REPO, 'gates', 'sched_gate.py')
STATE = '/downloads/gce_state'
LOG = os.path.join(STATE, 'ai_label.tsv')

rows = []


def run(cmd):
    r = subprocess.run([sys.executable] + cmd, capture_output=True, text=True)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def expect(name, cmd, want_rc, want_text):
    rc, out = run(cmd)
    ok = rc == want_rc and (want_text in out)
    rows.append({'case': name, 'want_rc': want_rc, 'rc': rc,
                 'want_text': want_text, 'got': out.strip().splitlines()[-1][:120] if out.strip() else '',
                 'ok': ok})
    return ok


def main():
    if not os.path.isfile(LABEL) or not os.path.isfile(SCHED):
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
        for name, post, want_rc, want_text in cases:
            p = '/tmp/sched_case.json'
            json.dump({'posts': [post]}, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
            made.append(p)
            expect(name, [SCHED, p], want_rc, want_text)
    finally:
        for f in made:
            if os.path.exists(f):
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
        print('  %-34s متوقع %d · طلع %d  %s' % (r['case'], r['want_rc'], r['rc'],
                                                 'عدّى' if r['ok'] else 'فشل — ' + r['got']))
    print('%d حالة · %d عدّت · %d فشلت' % (len(rows), len(rows) - len(bad), len(bad)))
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
