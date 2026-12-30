#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة واحدة قبل النشر: كل الشروط في تسلسل واحد، وأول شرط يفشل بيوقف.

main، ٣٠ ديسمبر: الرفع بقى له بابين — `gates/upload_gate.py` (بكل الشروط جوّاه)
و`tools/upload.py` (مسار الـAPI، **صفر شروط**). يعني كل بوابة اتبنت الأسبوع ده
كانت بتتحمي على باب واحد، والباب التاني مفتوح. الشروط مكانها هنا، والبابين
بينادوا المكان ده.

    prepublish_gate.py --file out/ep97_final.mp4 --title-file t.txt --desc-file d.txt \
        --publish-at 2026-12-28T21:00:00Z
    prepublish_gate.py --file ... --title "عنوان" --desc "وصف"     # بلا جدولة

التسلسل: عنوان/وصف (`title_gate`) · الإفصاح + عدم التبعية · شرط الصوت
(`prep_audio`) · علم الإفصاح (`label_gate`) · رقم فحص الصوت (`wer_receipt_gate`) ·
`gate1` (لو فيه وقت نشر).

كود الخروج: ٠ كله عدّى · ٣ شرط رفض · ٢ استخدام غلط. الرسالة بتقول الشرط اللي رفض
واللي محتاجه — مش «مرفوض» وبس.
"""
import argparse
import datetime
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# البوابات الشقيقة: مجلد الحالة لو متظبط (زي باقي سلسلة الرفع)، وإلا جانب البوابة.
SIB = os.environ.get('GCE_STATE', HERE)
PY_ = sys.executable
DISCLOSURE = 'الإفصاح'


def run(script, args, timeout=900):
    p = os.path.join(SIB, script)
    if not os.path.isfile(p):
        return 3, 'REFUSED: %s مش موجود في %s — البوابة مابتعدّيش على أداة ناقصة' % (script, SIB)
    r = subprocess.run([PY_, p] + args, capture_output=True, text=True, timeout=timeout)
    return r.returncode, ((r.stdout or '') + (r.stderr or '')).strip()


def refuse(msg):
    print('REFUSED: ' + msg)
    return 3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', required=True)
    ap.add_argument('--title', default='')
    ap.add_argument('--title-file', default='')
    ap.add_argument('--desc', default='')
    ap.add_argument('--desc-file', default='')
    ap.add_argument('--publish-at', dest='publish_at', default='')
    ap.add_argument('--review-ok', action='store_true',
                    help='قبول gate1 REVIEW بعد موافقة main')
    ap.add_argument('--allow-dup', action='store_true', help='عنوان مكرر بقصد (أرشيف)')
    a = ap.parse_args()

    if not os.path.isfile(a.file):
        return refuse('الملف مش موجود: %s' % a.file)
    if not (a.title or a.title_file):
        return refuse('مفيش عنوان (--title أو --title-file)')

    title = open(a.title_file, encoding='utf-8').read() if a.title_file else a.title
    if not title.strip():
        return refuse('العنوان فاضي (field: snippet.title) لـ%s' % os.path.basename(a.file))

    desc = open(a.desc_file, encoding='utf-8').read() if a.desc_file else a.desc

    # ١) العنوان والوصف
    tg_args = ['--title', title]
    if desc:
        # title_gate بياخد الوصف من ملف؛ بنكتبه مؤقتًا لو جاي كنص.
        if a.desc_file:
            tg_args += ['--desc-file', a.desc_file]
        else:
            import tempfile
            fd, tmp = tempfile.mkstemp(prefix='prepub_desc_', suffix='.txt')
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(desc)
            tg_args += ['--desc-file', tmp]
    if a.allow_dup:
        tg_args.append('--allow-dup')
    rc, out = run('title_gate.py', tg_args)
    print(out)
    if rc != 0:
        return refuse('عنوان/وصف: ' + (out.splitlines()[0] if out else 'title_gate رفض'))

    # ٢) الإفصاح وعدم التبعية — نص البيت بالحرف
    if DISCLOSURE not in desc:
        return refuse('الوصف ناقص سطر الإفصاح (الإفصاح: محتوى مولّد بالذكاء الاصطناعي، '
                      'الصور والصوت.) لـ%s' % os.path.basename(a.file))
    nonaff = ('قناة تعليمية' in desc) or ('القناة مستقلة' in desc and 'ليست تابعة' in desc)
    if not nonaff:
        return refuse('الوصف ناقص سطر عدم التبعية (قناة تعليمية … / القناة مستقلة وليست تابعة …)')

    # ٣) شرط الصوت
    rc, out = run('prep_audio.py', [a.file, '--check-only'])
    if rc == 2:
        return refuse('شرط الصوت (معدل العينة / true peak): %s' % (out or 'prep_audio رفض'))

    # ٤) علم الإفصاح
    rc, out = run('label_gate.py', ['--check', '--platform', 'youtube'])
    print(out)
    if rc != 0:
        return refuse('علم الإفصاح: ' + (out or 'label_gate رفض'))

    # ٥) رقم فحص الصوت
    rc, out = run('wer_receipt_gate.py', ['--file', a.file])
    print(out)
    if rc != 0:
        return refuse('رقم فحص الصوت: ' + (out or 'wer_receipt_gate رفض'))

    # ٦) gate1 — بيحتاج وقت نشر. من غيره بيفشل slot_known وslot_date_given
    # (وده مش رفض محتوى، ده فحص مش قادر يشتغل)، فالبوابة بتطلب الوقت بدل ما
    # تتخطى gate1 بصمت. `--privacy public` من غير وقت = ٣٤ فحص بيتخطّوا.
    if not a.publish_at:
        return refuse('مفيش وقت نشر (--publish-at) — من غيره gate1 (٣٤ فحص: المحتوى '
                      'والسلوت والأرشيف) مايقدرش يشتغل، والملف بيمشي من غيره')
    if a.publish_at:
        try:
            t = datetime.datetime.fromisoformat(a.publish_at.replace('Z', '+00:00'))
            t = t + datetime.timedelta(hours=2)
            slot, date = t.strftime('%H:%M'), t.strftime('%Y-%m-%d')
        except Exception:
            return refuse('publish_at مش وقت ISO مقروء: %r' % a.publish_at)
        rc, out = run('gate1.py', [a.file, '--slot=' + slot, '--date=' + date])
        if rc == 2 or (rc == 0 and 'REVIEW' in out):
            if not a.review_ok:
                return refuse('gate1 REVIEW (تطابق الأرشيف 0.85-0.95) — القرار لـmain، '
                              'و--review-ok بعد موافقته: %s' % out[-160:])
            print('REVIEW مقبول بموافقة main')
        elif rc != 0:
            return refuse('gate1 مش PASS: ' + out[-160:])
    else:
        print('gate1: متخطّى — مفيش وقت نشر (مفيش سلوت نتحقق منه)')

    print('OK prepublish: %s' % os.path.basename(a.file))
    return 0


if __name__ == '__main__':
    sys.exit(main())
