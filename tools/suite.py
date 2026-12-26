#!/usr/bin/env python3
"""سويت الأدوات — كل أداة بتتجرّب على شغلة صغيرة حقيقية، وكل يوم، من غير تدخل.

بيولّد مدخلات صغيرة (مقطع ٦ ثواني · صورة على أبيض · سطور · مصادر · حلقة تجريبية)،
وبيشغّل كل أداة على حاجة منها بمهلة، وبيكتب جدول: نجحت · خرجت بكود كذا · محتاجة إيه.

**مش بيعتبر «خرج بكود غير صفر» فشل.** أدوات كتير بتخرج ٣ أو ٤ وده حكمها الصح
(«الملف مش قابل للنشر»). الفشل الحقيقي هو traceback أو مهلة أو ملف مخرج ناقص.

Usage:
  python3 suite.py [--out DIR] [--only name,name] [--json]
"""
import argparse
import json
import os
import shutil
import subprocess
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


def build_manifest(clip, png, lines, src, d):
    """كل بند: (اسم، أمر، ملف مخرج لازم يكون موجود، وصف بالعربي)."""
    py = sys.executable
    T = os.path.join(HERE)
    o = os.path.join(d, 'out')
    os.makedirs(o, exist_ok=True)
    ep = os.path.join(REPO, 'queue', 'test1')
    qc_json = os.path.join(o, 'qc.json')

    def tool(name, *args):
        return [py, os.path.join(T, name)] + list(args)

    return [
        ('video_qc', tool('video_qc.py', '--dir', d, '--out', qc_json), qc_json,
         'فحص فيديو شامل'),
        ('audio_qc', tool('audio_qc.py', 'scan', '--in', d, '--out', os.path.join(o, 'aq.json')),
         os.path.join(o, 'aq.json'), 'قياس جودة الصوت'),
        ('audio_fix', tool('audio_fix.py', 'fix', '--in', d, '--out', os.path.join(o, 'af')),
         None, 'إصلاح الصوت بالجملة'),
        ('repair_batch', tool('repair_batch.py', 'scan', '--in', d, '--out', os.path.join(o, 'rb.json')),
         os.path.join(o, 'rb.json'), 'فحص إصلاح الدفعة'),
        ('motion_fix', tool('motion_fix.py', 'detect', '--in', d, '--out', os.path.join(o, 'mf.json')),
         os.path.join(o, 'mf.json'), 'قياس الحركة'),
        ('gate_freeze', tool('gate_freeze.py', d), None, 'بوابة التجمّد'),
        ('watermark_scan', tool('watermark_scan.py', '--in', d, '--out', os.path.join(o, 'wm.json')),
         os.path.join(o, 'wm.json'), 'فحص العلامة المائية'),
        ('archive_audit', tool('archive_audit.py', '--video', clip, '--out', os.path.join(o, 'aa.json')),
         os.path.join(o, 'aa.json'), 'تدقيق الأرشيف'),
        ('dedupe', tool('dedupe.py', '--in', d, '--out', os.path.join(o, 'dd.json')),
         None, 'فيديوات شبه مكررة'),
        ('image_card', tool('image_card.py', '--image', png, '--out', os.path.join(o, 'card.mp4'),
                            '--line', 'الطلمبة بتخر زيت', '--duration', '2'),
         os.path.join(o, 'card.mp4'), 'كارت متحرك من صورة'),
        ('caption_check', tool('caption_check.py', '--video', clip, '--expect', 'testsrc2', '--at', '1.0'),
         None, 'فحص الكابشن'),
        ('ocr_check', tool('ocr_check.py', '--video', os.path.join(o, 'card.mp4'),
                           '--expect', 'الطلمبة بتخر زيت', '--at', '1.0'), None, 'قراءة النص بالـOCR'),
        ('contact_sheet', tool('contact_sheet.py', '--in', d, '--out', os.path.join(o, 'sheet.pdf')),
         os.path.join(o, 'sheet.pdf'), 'ورقة مصغرات'),
        ('classify_images', tool('classify_images.py', '--in', d, '--out', os.path.join(o, 'cls.json')),
         None, 'تصنيف الصور'),
        ('sweep', tool('sweep.py', '--in', d, '--out', os.path.join(o, 'sw')), None,
         'سحبة كاملة + صفحة'),
        ('number_context', tool('number_context.py', '--lines', lines, '--sources', src,
                                '--out', os.path.join(o, 'nc.md')), os.path.join(o, 'nc.md'),
         'سياق الأرقام'),
        ('claim_check', tool('claim_check.py', '--file', lines, '--claims', lines), None,
         'فحص الادعاءات'),
        ('publish_pack', tool('publish_pack.py', '--episode', ep), None, 'مسودة النشر'),
        ('vo_durations', tool('vo_durations.py', '--vo', os.path.join(ep, 'vo')), None,
         'مدد الصوت'),
        ('latin_gate_selftest', tool('latin_gate_selftest.py'), None, 'بوابة اللاتيني (اختبارها)'),
        ('silence_cut', [py, os.path.join(REPO, 'pipeline', 'silence_cut.py'),
                         '--in', clip, '--out', os.path.join(o, 'cut.mp4')],
         os.path.join(o, 'cut.mp4'), 'قص السكوت'),
        ('render30', tool('render30.py', ep), os.path.join(o, 'test1_final.mp4'),
         'رندر الحلقة + بوابتا الفيديو والنص'),
        ('test_gate', [py, os.path.join(REPO, 'gates', 'test_gate.py')], None, 'بوابة الإملاء'),
        ('caption_spellcheck', [py, os.path.join(REPO, 'gates', 'caption_spellcheck.py'),
                                '--file', os.path.join(ep, 'cards.csv')], None, 'تدقيق الإملاء'),
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='/tmp/gce-suite')
    ap.add_argument('--only', default=None)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    d = a.out
    os.makedirs(d, exist_ok=True)
    clip, png, lines, src = fixtures(os.path.join(d, 'in'))
    items = build_manifest(clip, png, lines, src, d)
    only = {x.strip() for x in a.only.split(',')} if a.only else None
    rows = []
    for name, cmd, expect, desc in items:
        if only and name not in only:
            continue
        env = dict(os.environ)
        if name == 'render30':
            env['GCE_OUT'] = os.path.join(d, 'out')
        rc, out, secs = sh(cmd, cwd=REPO, timeout=240, env=env)
        missing = bool(expect) and not os.path.exists(expect)
        tail = [l for l in out.strip().splitlines() if l.strip()]
        tail = tail[-1][:110] if tail else ''
        if rc == 124:
            state = 'TIMEOUT'
        elif 'Traceback' in out:
            state = 'CRASH'
        elif missing:
            state = 'NO OUTPUT'
        elif rc in (0, 3, 4, 2):
            state = 'OK'
        else:
            state = 'exit %d' % rc
        rows.append({'tool': name, 'state': state, 'rc': rc, 'seconds': secs,
                     'about': desc, 'last': tail})
        print('%-22s %-9s rc=%-3s %5ss  %s' % (name, state, rc, secs, desc), flush=True)
    ok = [r for r in rows if r['state'] == 'OK']
    bad = [r for r in rows if r['state'] != 'OK']
    print('\n%d أداة · %d شغالة · %d محتاجة نظرة' % (len(rows), len(ok), len(bad)))
    for r in bad:
        print('  %-20s %-9s %s' % (r['tool'], r['state'], r['last']))
    rep = os.path.join(d, 'suite_report.json')
    json.dump({'rows': rows, 'ok': len(ok), 'bad': len(bad)}, open(rep, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('التقرير:', rep)
    return 0 if not bad else 3


if __name__ == '__main__':
    sys.exit(main())
