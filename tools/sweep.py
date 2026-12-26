#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""صفحة واحدة بعد السحبة: كل ملف وواقفه وخطوته الجاية — بدل ما تقرا ١٠٠ صف في JSON.

    python3 tools/sweep.py --in /downloads --out /workspace/fixed --jobs 1
    python3 tools/sweep.py --from-report /workspace/fixed/fix_all_report.json

الأداة دي **بتقرا وبتلخّص**، مش بتحكم. الحكم كله جاي من `fix_all` — نفس الأعلام ونفس
الإيصال. اللي بتعمله: تترجم كل حكم لسطر واحد بالعربي فيه **الخطوة الجاية بس**، وتجمع
المتشابه عشان القرار يتاخد مرة واحدة لكل نوع.

المخرَج: `sweep_report.md` جنب إيصال fix_all + نفس المحتوى على الشاشة.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# حكم fix_all -> (عنوان المجموعة، الخطوة الجاية)
VERDICT = {
    'clean': ('جاهز زي ما هو', 'مفيش شغل — ارفعه'),
    'fixed': ('اتصلّح', 'راجع المخرج وارفعه'),
    'fixed_but_static': ('المشهد واقف — اتصلّح صوته بس', 'يحتاج إعادة رندر من المصدر (مش ترميز)'),
    'near_static': ('المشهد واقف من الأصل', 'يحتاج إعادة رندر من المصدر (مش ترميز)'),
    'fixed_but_manual_left': ('اتصلّح جزئيًا', 'باقي حاجة يدوية'),
    'manual_only': ('محتاج بني آدم', 'مش بيتصلّح بترميز'),
    'not_publishable': ('مش قابل للنشر', 'شوف العيب اللي ماسك النشر'),
    'still_bad': ('لسه بايظ بعد الإصلاح', 'اتفرّج عليه — الإصلاح مكفّاش'),
    'error': ('فشل', 'شوف رسالة الخطأ'),
}

FLAG_AR = {
    'loudness': 'الجهارة',
    'vfr': 'معدل فريمات متغيّر',
    'low_fps': 'فريمات قليلة',
    'stutter': 'تقطيع (فريمات مكررة)',
    'freeze': 'فريز',
    'black_start': 'بداية سوداء',
    'silent': 'مفيش صوت',
    'no_video': 'مفيش فيديو',
    'geometry': 'مقاس مش رأسي',
    'static_content': 'محتوى واقف',
    'quiet': 'صوت واطي',
    'loud': 'صوت عالي',
    'hum50': 'همهمة ٥٠',
    'hum60': 'همهمة ٦٠',
    'clipped': 'قص في الصوت',
    'out_of_phase': 'طور مقلوب',
    'no_audio': 'مفيش صوت',
    'peaks_at_ceiling': 'الذروة على الآخر',
}


def ar(flags):
    return '، '.join(FLAG_AR.get(f, f) for f in flags) if flags else '—'


def row(r):
    v = r.get('verdict') or '?'
    group, step = VERDICT.get(v, ('غير معروف', 'شوف الإيصال'))
    flags = sorted(set(r.get('flags_before') or []))
    left = sorted(set(r.get('left') or []))
    after = sorted(set(r.get('flags_after') or []))
    tol = r.get('within_tolerance')
    if v == 'clean' and tol:
        step = 'مفيش شغل — الفرق %.1f dB داخل السماحية' % (tol.get('lufs') or 0 - 0)
        step = ('مفيش شغل — جهارة %.1f والذروة %.1f داخل السماحية (%.1f dB)'
                % (tol.get('lufs') or 0, tol.get('tp') or 0, tol.get('tol_db') or 0))
    elif v == 'fixed_but_manual_left' and after:
        step = 'باقي: ' + ar(after)
    elif v == 'still_bad' and left:
        step = 'لسه: ' + ar(left)
    elif v == 'manual_only' and flags:
        step = 'محتاج بني آدم: ' + ar(flags)
    elif v == 'not_publishable':
        step = 'ماسك النشر: ' + ar(r.get('audio_block') or flags)
    elif v == 'error':
        step = 'فشل: %s' % (r.get('error') or 'من غير رسالة')
    return {
        'file': r.get('file'),
        'verdict': v,
        'group': group,
        'step': step,
        'flags_before': ar(flags),
        'seconds': r.get('seconds'),
        'out': r.get('out'),
    }


def build_page(rep, src_note=''):
    rows = [row(r) for r in rep.get('results', [])]
    order = ['clean', 'fixed', 'fixed_but_static', 'near_static', 'fixed_but_manual_left',
             'manual_only', 'not_publishable', 'still_bad', 'error']
    groups = {}
    for r in rows:
        groups.setdefault(r['verdict'], []).append(r)

    L = ['# سحبة — %d ملف' % len(rows), '']
    if src_note:
        L += [src_note, '']
    # مجموع وقت الملفات من الإيصال نفسه — مش الحقل العام، لأنه ممكن يكون من سحبة
    # استكمال (ملفات متخطّاة) ومش بيمثل الشغل الحقيقي.
    per = [r.get('seconds') or 0 for r in rep.get('results', [])]
    if per:
        L.append('وقت الشغل: %.1f ثانية على %d ملف (%.1f ث للملف)'
                 % (sum(per), len(per), sum(per) / max(1, len(per))))
        L.append('')

    L.append('## الخلاصة')
    for v in order:
        if v in groups:
            g, step = VERDICT.get(v, ('?', '?'))
            L.append('- **%s** — %d ملف · الخطوة: %s' % (g, len(groups[v]), step))
    L.append('')

    for v in order:
        if v not in groups:
            continue
        g, step = VERDICT.get(v, ('?', '?'))
        L.append('## %s (%d)' % (g, len(groups[v])))
        L.append('')
        L.append('| الملف | الأعلام قبل | الخطوة الجاية | ث |')
        L.append('|---|---|---|---|')
        for r in sorted(groups[v], key=lambda x: x['file'] or ''):
            L.append('| %s | %s | %s | %s |'
                     % (r['file'], r['flags_before'], r['step'],
                        '' if r['seconds'] is None else '%.1f' % r['seconds']))
        L.append('')
    return '\n'.join(L) + '\n', rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--from-report', help='إيصال fix_all موجود — تلخيص بس، من غير سحبة')
    ap.add_argument('--in', dest='inp', help='مجلد الفيديوهات')
    ap.add_argument('--out', dest='out', help='مجلد المخرجات')
    ap.add_argument('--jobs', type=int, default=1)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--resume', action='store_true')
    ap.add_argument('--page', default=None, help='مكان صفحة الملخص (افتراضي: جنب الإيصال)')
    a = ap.parse_args()

    if a.from_report:
        rep_path = a.from_report
        rep = json.load(open(rep_path, encoding='utf-8'))
        note = 'ملخّص من إيصال موجود: `%s`' % os.path.basename(rep_path)
    else:
        if not a.inp or not a.out:
            print('محتاج --in و--out، أو --from-report', file=sys.stderr)
            return 2
        os.makedirs(a.out, exist_ok=True)
        rep_path = os.path.join(a.out, 'fix_all_report.json')
        cmd = [sys.executable, os.path.join(HERE, 'fix_all.py'),
               '--in', a.inp, '--out', a.out, '--report', rep_path, '--jobs', str(a.jobs)]
        if a.dry_run:
            cmd.append('--dry-run')
        if a.resume:
            cmd.append('--resume')
        print('• السحبة: %s' % ' '.join(cmd), flush=True)
        p = subprocess.run(cmd)
        # 3 من fix_all معناها «فيه ملفات مش قابلة للنشر» — الإيصال كامل، والملخّص هو
        # اللي بيقول كام وليه. اللي بيمنع الملخّص هو إن الإيصال نفسه مايتكتبش (1 أو 2).
        # قبل كده كان أي كود غير صفر بيوقف الملخّص، فأي سحبة فيها ملف وحش كانت
        # بترجع من غير تقرير.
        if p.returncode not in (0, 3):
            print('fix_all خرج بـ%d — مش هكمّل ملخّص على إيصال ناقص' % p.returncode,
                  file=sys.stderr)
            return p.returncode
        if not os.path.exists(rep_path):
            print('fix_all خلص من غير ما يكتب الإيصال %s' % rep_path, file=sys.stderr)
            return p.returncode or 1
        rep = json.load(open(rep_path, encoding='utf-8'))
        note = 'من `%s`' % os.path.basename(rep_path)

    page, rows = build_page(rep, note)
    page_path = a.page or os.path.join(os.path.dirname(os.path.abspath(rep_path)),
                                       'sweep_report.md')
    with open(page_path, 'w', encoding='utf-8') as fh:
        fh.write(page)
    print(page)
    print('الصفحة: %s' % page_path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
