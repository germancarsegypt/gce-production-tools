#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""إصلاح بالجملة بمسار واحد: قياس -> إصلاح اللي يتصلح -> إعادة قياس -> إيصال.

    python3 tools/fix_all.py --in /downloads --out /workspace/fixed --force-fps 30

القاعدة: الملف الأصلي مش بيتلمس. كل مخرج بيروح لـ--out، وكل ملف بيتقاس تاني بعد الإصلاح
عشان الإيصال يقول اتحل ولا لسه محتاج حد.

الأعلام اللي بتتحل لوحدها: vfr · loudness
الأعلام اللي محتاجة بني آدم: geometry · freeze · black_start · silent · no_video · low_fps

**ليه low_fps مش بيتصلح لوحده:** رفع الـfps بالتكرار بيحط فريمات مش موجودة في الأصل
عشان الفحص يعدّي — والمشاهد مش هيكسب حاجة. الحل الصح رندر تاني من المصدر بـ30.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio_fix as AF
import audio_qc as AQ
import repair_batch as RB
import video_qc as QC

RB.JUDDER_FLAG = False

# low_fps مش في AUTO بالقصد: "إصلاحه" بترميز جديد عند 30 fps معناه تكرار فريمات مش
# موجودة في الأصل — ده بالظبط اللي ممنوع. القرار الصح إعادة رندر من المصدر.
AUTO = {'vfr', 'loudness'}
MANUAL = {'geometry', 'freeze', 'black_start', 'silent', 'no_video', 'error', 'low_fps',
          'stutter'}

# مشهد واقف: الفريمات اللي بتتحرك أقل من ١٠٪ ومفيش حركة أطول من ~٢ ثانية. الفيديو ده
# مش "بيهنج" — ده هولد. قياس الـfps عليه مش هيفيده، والحل الوحيد إن المشهد نفسه يتحرك
# (إعادة رندر)، مش ترميز جديد. الفرق مهم عشان ما نصنّفش ١٠٠ ملف "بايتين" وهم واقفين.
NEAR_STATIC_MOVING = 10.0
NEAR_STATIC_DEAD_RUN = 45

# من audio_qc: اللي بيتصلّح لوحده (مستوى الصوت) واللي بيوقف النشر (عيب محتاج بني آدم)
# سماحية الصوت: ٠.٣ dB مش مسموعة، وهي في حدود تكرار قياس ebur128 نفسه. من غيرها
# ملف بـ-0.9 dBTP (الحد -1.0) بيتعمل له ترميز صوت + قياسين كاملين على ٠.١ dB.
LOUD_TOL = 0.3

AUDIO_AUTO = {'quiet', 'loud'}
AUDIO_BLOCK = {'hum50', 'hum60', 'clipped', 'out_of_phase'}



def video_signature(path):
    """بصمة المسار المرئي: لو ما اتغيّرتش، مساره اتنقل زي ما هو ومفيش داعي نعيد قياسه.

    الفرق بين ١٥ و٢١ ثانية للملف الواحد إننا بنعيد `video_qc` (فك ترميز كل الفريمات)
    تلات مرات على نفس الصورة: مرة قبل، ومرة قبل الصوت، ومرة بعد. لو الصورة ما اتلمستش
    (audio_fix بينقل المسار بـ-c:v copy)، القياس الأول هو الصحيح.
    """
    p = subprocess.run(
        ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
         '-show_entries', 'stream=codec_name,width,height,nb_frames,avg_frame_rate',
         '-of', 'json', path], capture_output=True, text=True)
    try:
        st = json.loads(p.stdout or '{}').get('streams') or [{}]
        st = st[0]
    except ValueError:
        return None
    return (st.get('codec_name'), st.get('width'), st.get('height'),
            st.get('nb_frames'), st.get('avg_frame_rate'))


def _finish(rec):
    """حكم واحد للسجل الواحد. قبل كده `publishable` كان بيتحسب من الصوت بس و
    `verdict` من كل حاجة — فسجل واحد كان بيقول «قابل للنشر» و«مش قابل للنشر» في
    نفس الوقت، واللي بيقرا الإيصال بيلاقي إجابتين."""
    rec['publishable'] = rec.get('verdict') in ('clean', 'fixed', 'fixed_but_static')
    return rec


def one(args, dry=False):
    path, outdir, force_fps, crf, lufs, tp, bitrate, expect_size = args
    name = os.path.basename(path)
    base = os.path.splitext(name)[0]
    t0 = time.time()
    rec = {'file': name, 'src': path, 'flags_before': [], 'flags_after': [],
           'passes': [], 'verdict': None, 'out': None}

    q0 = QC.check(path, expect_size=expect_size)
    rec['flags_before'] = q0.get('flags', [])
    rec['fps_before'] = q0.get('fps')
    rec['lufs_before'] = q0.get('lufs')
    m0 = q0.get('motion') or {}
    rec['motion'] = {k: m0.get(k) for k in ('moving_pct', 'dup_pct', 'dead_run_max')} if m0 else None
    # القياس الغالي (MD5 فريم بفريم) بيتحسب جوه QC.check، وكان بيضيع: التقرير
    # بيقول stutter من غير الرقم اللي بيحسم إذا كان حقيقي ولا لأ.
    rec['stutter_exact_pct'] = q0.get('stutter_exact_pct')
    rec['near_static'] = bool(m0) and (m0.get('moving_pct', 100) < NEAR_STATIC_MOVING
                                       and m0.get('dead_run_max', 0) >= NEAR_STATIC_DEAD_RUN)

    aq0 = AQ.analyse(path)
    rec['audio_before'] = aq0.get('flags', [])
    rec['lufs_qc'] = aq0.get('lufs')
    rec['true_peak'] = aq0.get('true_peak_dbtp')

    audio_block = AUDIO_BLOCK & set(rec['audio_before'])
    if audio_block:
        rec['audio_block'] = sorted(audio_block)

    # صوت بره الهدف بـ٠.١ dB: بنسجّله «داخل السماحية» — **بس لسه بنصلّحه**.
    # كان بيتخطى، والنتيجة إن video_qc يفضل شايفه «محتاج انتباه» للأبد: ملف بيتقال
    # عليه «نضيف» في إيصال fix_all و«مش نضيف» في الفحص. والإصلاح نفسه رخيص (نسخ
    # الفيديو + ترميز الصوت بس: ٠.٧ ثانية على ملف ٣.٥ ميجا)، فالتخطي كان بيوفر
    # أقل من ثانية ويسب ملف معلّق في كل سبر.
    if rec['flags_before'] == ['loudness'] and rec['lufs_qc'] is not None:
        lo = QC.LUFS_MIN - LOUD_TOL
        hi = QC.LUFS_MAX + LOUD_TOL
        tp_ok = rec['true_peak'] is None or rec['true_peak'] <= QC.TP_MAX + LOUD_TOL
        if lo <= rec['lufs_qc'] <= hi and tp_ok:
            rec['within_tolerance'] = {'lufs': rec['lufs_qc'], 'tp': rec['true_peak'],
                                       'tol_db': LOUD_TOL, 'fixed_anyway': True}

    if not rec['flags_before'] and not (AUDIO_AUTO | AUDIO_BLOCK) & set(rec['audio_before']):
        rec['verdict'] = 'clean'
        rec['seconds'] = round(time.time() - t0, 1)
        return _finish(rec)

    todo = AUTO & set(rec['flags_before'])
    manual = MANUAL & set(rec['flags_before'])
    rec['manual'] = sorted(manual)
    if not todo and not (AUDIO_AUTO & set(rec['audio_before'])):
        # مشهد 16:9 مش "عطل" - ده خام مش جاهز للنشر على قناة رأسية. الفرق مهم عشان
        # محدش يعدي على 100 ملف ويحسبهم بايظين.
        if 'geometry' in manual or audio_block:
            rec['verdict'] = 'not_publishable'
        elif rec['near_static'] and manual <= {'low_fps', 'freeze'}:
            # مفيش عيب ترميز هنا: المحتوى واقف. الـfps مش هو المشكلة، فمش هنقول "محتاج
            # إصلاح" ولا هنعدّيه كـ"نضيف" — بنسميه باسمه عشان التقرير يوجه للي محتاج رندر.
            rec['verdict'] = 'near_static'
            rec['manual'] = sorted(manual | {'static_content'})
        elif manual == {'stutter'} and rec.get('stutter_exact_pct') == 0.0:
            # نفس القاعدة اللي في المسار التاني، في نفس المكان من الحكم: القياس
            # الرخيص شاكك والتكرار الحقيقي (MD5 فريم بفريم) صفر. مفيش شغل لبني آدم،
            # والفلاج بيفضل مكتوب للشفافية. من غير كده نفس الملف كان بيطلع
            # «manual_only» هنا و«fixed» في المسار التاني — حكمين لملف واحد.
            rec['verdict'] = 'clean'
            rec['stutter_false_positive'] = True
            rec['note'] = ('stutter من القياس الرخيص، والتكرار الحقيقي ٠٪ — مش محتاج '
                           'مراجعة ولا رندر')
        else:
            rec['verdict'] = 'manual_only'
        rec['seconds'] = round(time.time() - t0, 1)
        return _finish(rec)

    # وضع المعاينة: الحكم من التحليل بس من غير أي تعديل أو كتابة
    if dry:
        rec['verdict'] = 'would_fix'
        rec['seconds'] = round(time.time() - t0, 1)
        return _finish(rec)

    tmp = os.path.join(outdir, '_pass')
    os.makedirs(tmp, exist_ok=True)
    cur = path

    # pass 1 - الفيديو الأول لو محتاج، لأنه هو اللي بيعيد ترميز الصورة (والصوت معاه).
    # vfr بس: معدل متغيّر بيبقى غلط تقني، وترميز بـfps ثابت بيصلحه من غير ما يضيف
    # محتوى. low_fps مش هنا بقصد — اللي بيحلّه رندر من المصدر، مش تكرار فريمات.
    if 'vfr' in todo:
        r = RB.fix_one((cur, tmp, crf, lufs, force_fps))
        rec['passes'].append({'tool': 'repair_batch', 'action': r.get('action'),
                              'seconds': r.get('encode_seconds'), 'error': r.get('error')})
        if r.get('out') and os.path.exists(r['out']):
            cur = r['out']
        else:
            rec['verdict'] = 'error'
            rec['error'] = r.get('error') or 'repair_batch produced no file'
            rec['seconds'] = round(time.time() - t0, 1)
            return _finish(rec)

    # pass 2 - الصوت لو لسه بره المدى (أو لو الفيديو مش محتاج لمسة أصلاً)
    video_touched = bool({'vfr', 'low_fps'} & todo)
    if video_touched:
        q1 = QC.check(cur, expect_size=expect_size)
        aq1 = AQ.analyse(cur)
    else:
        # الصورة ما اتلمستش لحد هنا: نفس الملف، فنفس القياس. إعادة القياس هنا كانت
        # بتاكل ~٦ ثواني لكل ملف من غير أي معلومة جديدة.
        q1 = q0
        aq1 = aq0
    if 'loudness' in q1.get('flags', []) or (AUDIO_AUTO & set(aq1.get('flags', []))):
        r = AF.fix_one((cur, tmp, lufs, tp, bitrate))
        rec['passes'].append({'tool': 'audio_fix', 'action': r.get('action'),
                              # audio_fix بيرجّع fix_seconds مش seconds — كان بيتكتب None
                              'seconds': r.get('seconds') or r.get('fix_seconds'),
                              'error': r.get('error')})
        cand = r.get('out')
        if not cand or not os.path.exists(cand):
            cand = None
            for f in os.listdir(tmp):
                if f.startswith(base) and f.endswith('.mp4'):
                    cand = os.path.join(tmp, f)
                    break
        if cand and os.path.exists(cand):
            cur = cand

    final = os.path.join(outdir, base + '_fixed.mp4')
    if os.path.abspath(cur) != os.path.abspath(final):
        if os.path.exists(final):
            os.remove(final)
        shutil.move(cur, final)
    rec['out'] = final

    aq2 = AQ.analyse(final)
    rec['lufs_after_qc'] = aq2.get('lufs')

    # التحقق: لو بصمة المسار المرئي زي ما هي، القياس الأول هو الصح. لو اختلفت (أي أداة
    # عادت ترميز الصورة)، بنرجع للقياس الكامل — التحقق مش بيتشال، بيتخطى لما ميبقاش له معنى.
    same_video = (not video_touched) and video_signature(final) == video_signature(path)
    if same_video:
        q2 = dict(q0)
        # أرقام الصوت لازم تيجي من قياس ما بعد الإصلاح، مش من قياس الأصل
        q2['lufs'] = aq2.get('lufs')
        q2['tp'] = aq2.get('true_peak_dbtp')
        q2['flags'] = [f for f in q0.get('flags', []) if f != 'loudness']
        if (aq2.get('lufs') is not None
                and not (QC.LUFS_MIN <= aq2['lufs'] <= QC.LUFS_MAX)):
            q2['flags'] = q2['flags'] + ['loudness']
        elif aq2.get('true_peak_dbtp') is not None and aq2['true_peak_dbtp'] > QC.TP_MAX:
            q2['flags'] = q2['flags'] + ['loudness']
        rec['verify'] = 'video stream untouched — قياس الصورة من الأصل'
    else:
        q2 = QC.check(final, expect_size=expect_size)
        rec['verify'] = 'full'
    rec['flags_after'] = q2.get('flags', [])
    rec['fps_after'] = q2.get('fps')
    rec['lufs_after'] = q2.get('lufs') if q2.get('lufs') is not None else aq2.get('lufs')
    rec['tp_after'] = q2.get('tp') if q2.get('tp') is not None else aq2.get('true_peak_dbtp')
    rec['audio_after'] = aq2.get('flags', [])
    block_after = AUDIO_BLOCK & set(rec['audio_after'])
    if block_after:
        rec['audio_block'] = sorted(block_after)

    # قرار البوابة — نفس الدالة اللي الـCLI وrender30 بيستخدموها، على نفس القياس
    # اللي فوق. مفيش قياس تاني ومفيش حكم تاني: ملف واحد ما ياخدش حكمين.
    q2.setdefault('file', os.path.basename(final))
    g_stopped, g_soft = QC.gate_decision([q2])
    rec['gate'] = 'stopped' if g_stopped else ('soft' if g_soft else 'pass')
    rec['gate_flags'] = sorted(set(q2.get('flags') or [])
                               & {x.strip() for x in QC.DEFAULT_BLOCKERS.split(',')})

    left = AUTO & set(rec['flags_after'])
    if block_after:
        rec['verdict'] = 'not_publishable'
        rec['left'] = sorted(left | set(rec['audio_after']))
    elif not left and not rec['flags_after']:
        rec['verdict'] = 'fixed'
    elif rec['near_static'] and set(rec['flags_after']) <= {'low_fps', 'freeze'}:
        rec['verdict'] = 'fixed_but_static'
    elif g_stopped:
        rec['verdict'] = 'not_publishable'
        rec['left'] = rec['gate_flags']
    elif not left and set(rec['flags_after']) == {'stutter'} and rec['stutter_exact_pct'] == 0.0:
        # القياس الرخيص شاكك، والـMD5 (فريم بفريم) قال صفر مكرر. مفيش شغل مطلوب
        # من البني آدم هنا: الفلاج بيفضل مكتوب للشفافية، والحكم بيقول «خلص».
        # في تقرير ١٠٠ ملف، «محتاج مراجعة» على قياس غلط بيدرّب الناس على تجاهل التقرير.
        rec['verdict'] = 'fixed'
        rec['stutter_false_positive'] = True
        rec['note'] = ('stutter من القياس الرخيص، والتكرار الحقيقي ٠٪ — مفيش فريم '
                       'مكرر، فمفيش حاجة تتعمل')
    elif not left:
        rec['verdict'] = 'fixed_but_manual_left'
    else:
        rec['verdict'] = 'still_bad'
        rec['left'] = sorted(left)
    rec['seconds'] = round(time.time() - t0, 1)
    return _finish(rec)


def collect(inp):
    if os.path.isfile(inp):
        return [inp]
    out = []
    for root, _, names in os.walk(inp):
        for n in names:
            if os.path.splitext(n)[1].lower() in {'.mp4', '.mov', '.mkv', '.m4v'}:
                out.append(os.path.join(root, n))
    return sorted(out)


def _screen(files, a):
    """فرز مكتبة كبيرة بالمسح السريع. ترتيب بس — الحكم للفحص الكامل.

    على ١٢٠ فيديو: الفحص الكامل بيفك ترميز كل ملف مرة للحركة ومرة للتكرار
    (~٣٥ ثانية للملف = ٧٠ دقيقة قبل ما تبدأ تصلّح). المسح بيفك ١٨ ثانية من كل
    ملف (~٣.٥ ثانية = ٧ دقايق) وبيطلع قايمة مرتّبة: المشتبه الأول.

    المسح **بيغلط في اتجاه واحد**: ممكن مايشوفش عيب في نافذة مش متسحوبة (اتأكد
    على q49 — المسح قال «مش مشتبه» والفحص الكامل لقى stutter). عشان كده المخرج
    اسمه `screen` وفيه `verdict: full_check_required`، ومافيش ملف بيتشال من
    الشغل بسببه.
    """
    t0 = time.time()
    rows, last = [], t0
    for i, f in enumerate(files):
        s = QC.screen(f)
        now = time.time()
        per, last = now - last, now
        if s is None:
            rows.append({'file': os.path.basename(f), 'src': f, 'error': 'screen failed'})
            continue
        s['file'] = os.path.basename(f)
        s['src'] = f
        rows.append(s)
        rank = ('مشتبه' if s.get('suspect_stutter') else
                'جمود' if s.get('freeze_segments') else
                'واقف' if s.get('near_static') else 'عادي')
        print('%3d/%d  %-8s %-40s mv %5.1f%% dup %4.1f%% iso %.2f dead %2d freeze %d  %.1fs'
              % (i + 1, len(files), rank, s['file'][:40], s.get('moving_pct') or 0,
                 s.get('dup_pct') or 0, s.get('isolated_share') or 0,
                 s.get('dead_run_max') or 0, s.get('freeze_segments') or 0,
                 per), flush=True)
    # الترتيب: المشتبه، ثم اللي فيه جمود، ثم الواقف (محتاج إعادة بناء مش إصلاح)، ثم الباقي
    def key(r):
        if r.get('error'):
            return (9, 0)
        if r.get('suspect_stutter'):
            return (0, -(r.get('dup_pct') or 0))
        if r.get('freeze_segments'):
            return (1, -(r.get('freeze_longest') or 0))
        if r.get('near_static'):
            return (3, -(r.get('dead_run_max') or 0))
        return (2, -(r.get('moving_pct') or 0))
    # التحقق الحقيقي: القياس الرخيص بيشك، والـMD5 بيحسم. بنشغّله على المشتبهين بس —
    # هو ده الرقم اللي بيقول كام ملف محتاج إعادة بناء فعلاً، وكام شكّ في الهوا.
    if a.verify_dup:
        for r in rows:
            if not r.get('suspect_stutter'):
                continue
            ed = QC.exact_dup_pct(r['src'])
            r['exact_dup_pct'] = ed
            r['real_judder'] = bool(ed)
            print('  تحقق %-38s رخيص dup %4.1f%% → حقيقي %s%%  %s'
                  % (r['file'][:38], r.get('dup_pct') or 0,
                     '—' if ed is None else ('%.1f' % ed),
                     'فيه فريم مكرر' if ed else 'مفيش ولا فريم'), flush=True)

    rows.sort(key=key)
    total = round(time.time() - t0, 1)
    counts = {}
    for r in rows:
        k = ('error' if r.get('error') else 'suspect_stutter' if r.get('suspect_stutter')
             else 'freeze' if r.get('freeze_segments') else 'near_static'
             if r.get('near_static') else 'plain')
        counts[k] = counts.get(k, 0) + 1
    if a.verify_dup:
        checked = [r for r in rows if r.get('exact_dup_pct') is not None]
        real = [r for r in checked if r.get('exact_dup_pct')]
        print('\nالتحقق: %d مشتبه · فيهم فريم مكرر حقيقي %d · شك في الهوا %d'
              % (len(checked), len(real), len(checked) - len(real)))
        if real:
            print('  محتاجين إعادة بناء فعلاً: %s' % ' · '.join(
                '%s (%s%%)' % (r['file'][:24], r['exact_dup_pct']) for r in real[:8]))
    print('\n%d ملف في %ss (%.1f ثانية للملف)  |  %s' % (
        len(rows), total, total / max(len(rows), 1),
        '  '.join('%s=%d' % kv for kv in sorted(counts.items()))))
    print('الترتيب: مشتبه ← جمود ← عادي ← واقف. الحكم النهائي للفحص الكامل.')
    out = a.report or os.path.join(a.out, 'screen.json')
    try:
        os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
        with open(out, 'w', encoding='utf-8') as fh:
            json.dump({'in': a.inp, 'files': len(rows), 'seconds': total,
                       'counts': counts, 'verdict': 'full_check_required',
                       'order': [r['src'] for r in rows], 'results': rows},
                      fh, ensure_ascii=False, indent=1)
        print('قايمة الترتيب:', out)
    except OSError as e:
        print('مش قادر أكتب القايمة:', e)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--out', dest='out', required=True)
    ap.add_argument('--force-fps', dest='force_fps', type=int, default=30)
    ap.add_argument('--crf', type=int, default=18)
    ap.add_argument('--lufs', type=float, default=-14.0)
    ap.add_argument('--tp', type=float, default=-1.5)
    ap.add_argument('--bitrate', type=int, default=192)
    ap.add_argument('--expect-size', dest='expect_size', default='1080x1920',
                    help='المقاس المتوقع: 1080x1920 للشورتس (افتراضي) · 1920x1080 للطويل. '
                         'من غيره كل حلقة طويلة بتتعلّم «geometry» وتتحسب مش قابلة للنشر')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--skip', type=int, default=0)
    ap.add_argument('--report', default=None)
    ap.add_argument('--dry-run', dest='dry_run', action='store_true')
    ap.add_argument('--resume', action='store_true')
    ap.add_argument('--screen', action='store_true',
                    help='مسح سريع (٦ نوافذ ٣ ثواني) لفرز مكتبة كبيرة: يرتّب الملفات '
                         'المشتبهة الأول، ومش بيصلّح ومش بيحكم. الفحص الكامل لسه هو '
                         'الحكم — المسح بيرتّب بس.')
    ap.add_argument('--verify-dup', dest='verify_dup', action='store_true',
                    help='مع --screen: قيس التكرار الحقيقي (MD5 فريم بفريم) للمشتبهين. '
                         'المسح بيقول «ابدأ بده»، والده بيقول «فيه فريم مكرر فعلاً ولا لأ».')
    ap.add_argument('--jobs', type=int, default=1,
                    help='عدد الملفات اللي بتتعالج في نفس الوقت (افتراضي 1). '
                         'القياس على Actions (٤ معالجات، ٨ مقاطع ٦٠ ثانية): '
                         '1 = 129 ثانية · 4 = 103 ثانية (-20%%). الفايدة أقل من '
                         'المتوقع لأن كل ffmpeg بياخد كوراته بنفسه — مفيش 4× هنا.')
    a = ap.parse_args()

    files = collect(a.inp)
    if a.skip:
        files = files[a.skip:]
    if a.limit:
        files = files[:a.limit]
    if not files:
        print('مفيش فيديو في', a.inp)
        return 0 if a.dry_run else 2

    if a.screen:
        return _screen(files, a)

    # استكمال: اقرأ التقرير القديم واعتبر الملفات اللي خلصت
    done_src = set()
    done_name = set()
    rp = a.report or os.path.join(a.out, 'fix_all_report.json')
    if a.resume and os.path.exists(rp):
        try:
            with open(rp, encoding='utf-8') as fh:
                old = json.load(fh)
            for oldr in old.get('results', []):
                # fixed_but_manual_left معناه إن الجزء الأوتوماتيك خلص — إعادة تشغيله
                # بتعيد ترميز الفيديو على الفاضي. فبتتحسب خلصت هي كمان.
                # 'skipped_resume' كحكم معناه إن الملف كان خلص في سحبة قبل كده —
                # الإيصالات القديمة كتبته بدل الحكم الأصلي، فبيتحسب خلص برضه.
                if oldr.get('skipped_resume') or oldr.get('verdict') in (
                        'fixed', 'clean', 'fixed_but_manual_left', 'skipped_resume',
                        'fixed_but_static', 'near_static'):
                    if oldr.get('src'):
                        done_src.add(os.path.abspath(oldr['src']))
                    if oldr.get('file'):
                        done_name.add(oldr['file'])
        except (OSError, ValueError):
            pass

    # نتايج الدفعات السابقة (لو بنكمل سحبة)
    prev = []
    prev_by_src = {}
    if a.resume and os.path.exists(rp):
        try:
            with open(rp, encoding='utf-8') as fh:
                prev = json.load(fh).get('results', [])
            prev_by_src = {os.path.abspath(r.get('src') or ''): r for r in prev}
        except (OSError, ValueError):
            prev = []

    if not a.dry_run:
        os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    recs = [None] * len(files)

    def _skip(f):
        # بناخد حكم الملف القديم زي ما هو ونعلم عليه skipped_resume. لو كتبنا الحكم
        # 'skipped_resume' بدل الأصلي، السحبة اللي بعدها مش هتلاقيه في قايمة "خلص"
        # فتعيد ترميزه من الأول — حصل فعلًا: ١١ ملف اتعادوا في الجولة التالتة.
        old = prev_by_src.get(os.path.abspath(f)) or {}
        r = dict(old) if old else {'file': os.path.basename(f), 'src': f,
                                   'flags_before': [], 'flags_after': [], 'passes': []}
        r['skipped_resume'] = True
        r.setdefault('verdict', 'fixed')
        return r

    def _flush():
        # كتابة الإيصال بعد كل ملف: السحبة على أرشيف كبير بتتقسم دفعات وبتتقفل
        # بالسقف الزمني، ومن غير الكتابة التدريجية بنخسر كل حاجة.
        if a.dry_run:
            return
        cur = [r for r in recs if r]
        fresh = {os.path.abspath(r.get('src') or '') for r in cur}
        done = [r for r in prev if os.path.abspath(r.get('src') or '') not in fresh] + cur
        counts = {}
        for r in done:
            counts[r['verdict']] = counts.get(r['verdict'], 0) + 1
        try:
            with open(rp, 'w', encoding='utf-8') as fh:
                json.dump({'in': a.inp, 'out': a.out, 'files': len(done),
                           'seconds': round(time.time() - t0, 1), 'counts': counts,
                           'results': done}, fh, ensure_ascii=False, indent=1)
        except OSError as e:
            # إيصال مش مكتوب = مفيش دليل على الشغل.
            print('تنبيه: ماقدرتش أكتب الإيصال: %s' % e, file=sys.stderr)

    def _line(i, r):
        ab = ','.join(r.get('audio_before') or [])
        mo = r.get('motion') or {}
        mm = ''
        if mo:
            mm = '  mv %.0f%% dup %.0f%% run %s' % (
                mo.get('moving_pct') or 0, mo.get('dup_pct') or 0, mo.get('dead_run_max'))
        print('%2d/%d  %-17s %-40s vid:%s audio:%s -> %s%s  %ss' % (
            i, len(files), r['verdict'], r['file'][:40],
            ','.join(r['flags_before']) or '-', ab or '-',
            ','.join(r['flags_after']) or '-', mm, r.get('seconds')), flush=True)

    # الملف اللي خلص في الرحلة السابقة بيتعدى بالكامل
    todo = []
    for i, f in enumerate(files):
        if a.resume and (os.path.abspath(f) in done_src or os.path.basename(f) in done_name):
            recs[i] = _skip(f)
        else:
            todo.append((i, f))

    _w, _h = (int(x) for x in a.expect_size.lower().split('x'))
    payload = [(f, a.out, a.force_fps, a.crf, a.lufs, a.tp, a.bitrate, (_w, _h))
               for _, f in todo]
    jobs = max(1, a.jobs)
    if jobs == 1 or len(todo) <= 1:
        for (i, _), args in zip(todo, payload):
            recs[i] = one(args, dry=a.dry_run)
            _line(i + 1, recs[i])
            _flush()
    else:
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            futs = {ex.submit(one, args, a.dry_run): i for (i, _), args in zip(todo, payload)}
            for fu in as_completed(futs):
                i = futs[fu]
                recs[i] = fu.result()
                _line(i + 1, recs[i])
                _flush()

    total = round(time.time() - t0, 1)
    if prev:
        fresh = {os.path.abspath(r.get('src') or '') for r in recs if r}
        recs = [r for r in prev if os.path.abspath(r.get('src') or '') not in fresh] + recs
    tmp = os.path.join(a.out, '_pass')
    # المعاينة مش بتلمس مجلد _pass المؤقت
    if not a.dry_run and os.path.isdir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)

    counts = {}
    for r in recs:
        counts[r['verdict']] = counts.get(r['verdict'], 0) + 1
    report = {'in': a.inp, 'out': a.out, 'files': len(recs), 'seconds': total,
              'counts': counts, 'results': recs}
    # المعاينة بتطبع الخطة بس ومش بتكتب أي تقرير
    if not a.dry_run:
        with open(rp, 'w', encoding='utf-8') as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)

    print('\n%d ملف في %ss  |  %s' % (len(recs), total,
          '  '.join('%s=%d' % kv for kv in sorted(counts.items()))))
    ns = [r for r in recs if r.get('near_static')]
    if ns:
        worst = sorted(ns, key=lambda r: (r['motion'] or {}).get('moving_pct') or 0)[:5]
        print('واقف (محتوى، مش ترميز): %d ملف. أهدأ ٥: %s' % (len(ns), '  '.join(
            '%s mv=%.0f%%' % (r['file'][:22], (r['motion'] or {}).get('moving_pct') or 0)
            for r in worst)))
    if a.dry_run:
        return 0
    print('الإيصال:', rp)
    bad = counts.get('still_bad', 0) + counts.get('error', 0) + counts.get('not_publishable', 0)
    if bad:
        gated = [r['file'] for r in recs if r.get('gate') == 'stopped']
        if gated:
            print('بوابة التسليم وقفت %d ملف: %s' % (len(gated), ' · '.join(gated[:5])), flush=True)
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
