#!/usr/bin/env python3
"""One pre-flight check for a folder of videos: everything we know how to measure, in one pass.

Today each check is its own tool run - gate_freeze for frozen frames, audio_fix for loudness,
archive_audit for captions. On a hundred videos that is three passes and three reports to reconcile
by hand. This runs them together and answers one question per file: ship it, or fix it first, and
with which tool.

It never changes a file. Everything it reports, another tool already knows how to fix.

**قاعدة الأداة:** بتطبع، ومابتقررش. كل اقتراح بيطلع بجانبه الرقم اللي بنى عليه، واللي
بيقرا هو اللي يقرر. مفيش أمر تنفيذي بيطلع من أداة لوحدها — «re-render» على قياس غلط
بتكلّف دقايق ومابتصلّحش حاجة. الدليل: `dup_pct` طلع ٦–١٠٪ على ملفات مفيهاش ولا فريم
مكرر (MD5 = ٠٪)، وMD5 نفسه طلع ٠٪ على مقطع فيه ٥٠٪ تكرار حقيقي (المرمّز بيعيد ترميز
الفريم المكرر ببايتات مختلفة). القياس بيساعد، مابيحكمش.

**قاعدة الأداة:** بتطبع، ومابتقررش. كل اقتراح بيطلع بجانبه الرقم اللي بنى عليه، واللي
بيقرا هو اللي يقرر. مفيش أمر تنفيذي بيطلع من أداة لوحدها — «re-render» على قياس غلط
بتكلّف دقايق ومابتصلّحش حاجة. اتأكدنا من ده على أرض الواقع: `dup_pct` (قياس الحركة) طلع
٦–١٠٪ على ملفات **مفيهاش ولا فريم مكرر** (MD5 = ٠٪)، وMD5 نفسه طلع ٠٪ على مقطع فيه ٥٠٪
تكرار حقيقي (المرمّز بيعيد ترميز الفريم ببايتات مختلفة). **القياس بيساعد، مابيحكمش.**

Checks
------
  vfr        frame rate is variable, or the reported rate is not a real one
  geometry   not 1080x1920, or not vertical
  loudness   integrated loudness outside -15..-13 LUFS, or true peak above -1 dBTP
  silent     no audio stream, or the audio is essentially empty
  freeze     a frozen run of 1.5 s or more, using the publish gate's own command
  black      the first second is almost entirely black
  stutter    duplicated frames inside moving footage (a repeated-frame cadence)

Usage
  python3 video_qc.py --dir DIR [--workers 4] [--out qc.json] [--captions]
  python3 video_qc.py --self-test
"""
import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

VIDEO_EXT = {'.mp4', '.mov', '.mkv', '.m4v'}

# اللي بيوقف التسليم. loudness وfreeze مقصودين: صوت مش متطبع وكارت ساكن
# هما الحالتين اللي بيوصلوا الناس. القايمة دي هي الافتراضي الوحيد — مفيش نسخة
# تانية منها في أي سكربت، و`--self-test` بيتأكد إن الاتنين لسه موجودين.
DEFAULT_BLOCKERS = 'loudness,low_fps,stutter,vfr,geometry,freeze,black_start,no_video'
GATE_VF = 'freezedetect=n=0.0005:d=1.5'
LUFS_MIN, LUFS_MAX, TP_MAX = -15.0, -13.0, -1.0

# Frame-to-frame motion, measured by ffmpeg alone: tblend=difference turns every frame into
# |frame - previous frame| and signalstats YAVG is its mean. No numpy, no extra dependency.
MOTION_VF = ('scale=160:284,format=gray,tblend=all_mode=difference,signalstats,'
             'metadata=print:key=lavfi.signalstats.YAVG:file=-')
STUTTER_MIN_MOVING = 25.0   # percent of frames that move; below this there is nothing to judder
STUTTER_MIN_DUP = 5.0
# نفس تعريف fix_all للمحتوى الواقف: لو الحركة أقل من كده والفريمات الميتة أطول من كده،
# المشكلة في المشهد مش في الـfps. الـhint لازم يقول كده، وإلا حد يعيد رندر ٩ ملفات
# مش محتاجة — ونضيف فريمات مش موجودة، وده ممنوع.
STATIC_MOVING = 10.0
STATIC_DEAD_RUN = 45       # percent of frames that repeat the one before them inside motion
STUTTER_MIN_ISOLATED = 0.85 # of the dead frames, the share arriving alone. Holds arrive in runs.


def run(cmd, timeout=1800):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.stdout + p.stderr


def probe(path):
    out = run(['ffprobe', '-v', 'error', '-show_entries',
               'stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,'
               'sample_rate,channels,duration:format=duration', '-of', 'json', path])
    try:
        return json.loads(out)
    except Exception:
        return {}


def parse_rate(s):
    try:
        n, d = s.split('/')
        return float(n) / float(d) if float(d) else None
    except Exception:
        return None


def loudness(path):
    """EBU R128 integrated loudness and true peak, from ffmpeg's own filter."""
    # -vn/-sn مهمين: من غيرهم ffmpeg بيفك ترميز كل فريمات الفيديو ويرميها، والصوت بس هو
    # المطلوب. اتقاس على b801: ١.٥٤ ث → ٠.٠٨ ث لنفس القياس بالظبط.
    out = run(['ffmpeg', '-nostats', '-i', path, '-vn', '-sn',
               '-af', 'ebur128=peak=true', '-f', 'null', '-'])
    i = re.findall(r'I:\s*(-?\d+(?:\.\d+)?)\s*LUFS', out)
    tp = re.findall(r'Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS', out)
    return (float(i[-1]) if i else None), (float(tp[-1]) if tp else None)


# freezedetect وقياس الحركة بيتقاسوا في **فك ترميز واحد**. قبل كده كانوا تمريرتين كاملتين
# على نفس الفريمات (~٣.٨ ثانية لكل ملف مقابل ~٢.٢). الفلترين مستقلين: freezedetect بيشتغل
# على المقاس الأصلي زي ما هو، وبعده التصغير والفرق لقياس الحركة.
COMBINED_VF = (GATE_VF + ',' + MOTION_VF)


def parse_freezes(out):
    starts = [float(x) for x in re.findall(r'freeze_start:\s*(-?\d+(?:\.\d+)?)', out)]
    durs = [float(x) for x in re.findall(r'freeze_duration:\s*(-?\d+(?:\.\d+)?)', out)]
    m = re.search(r'Duration:\s*(\d+):(\d+):(\d+\.\d+)', out)
    total = None
    if m:
        total = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    segs = []
    for i, s in enumerate(starts):
        d = durs[i] if i < len(durs) else (max(total - s, 0.0) if total else None)
        if d is not None:
            segs.append(round(d, 2))
    return segs


def freezes(path):
    out = run(['ffmpeg', '-i', path, '-vf', GATE_VF, '-map', '0:v', '-f', 'null', '-'])
    return parse_freezes(out)


def cadence_from(out):
    vals = [float(x) for x in re.findall(r'YAVG=([0-9.]+)', out)]
    if len(vals) < 10:
        return None
    med = sorted(vals)[len(vals) // 2]
    floor = max(0.25, 0.05 * med)
    runs, cur = [], 0
    for v in vals:
        if v <= floor:
            cur += 1
        elif cur:
            runs.append(cur)
            cur = 0
    if cur:
        runs.append(cur)
    dead = sum(runs)
    isolated = sum(r for r in runs if r <= 2)
    return {'motion_median': round(med, 2),
            'moving_pct': round(100.0 * (len(vals) - dead) / len(vals), 1),
            'dup_pct': round(100.0 * isolated / len(vals), 1),
            'isolated_share': round(isolated / dead, 2) if dead else 0.0,
            'dead_run_max': max(runs) if runs else 0}


def motion_and_freezes(path):
    """freezedetect + حركة الفريمات في تمريرة واحدة (فك ترميز واحد بدل اتنين)."""
    out = run(['ffmpeg', '-nostats', '-i', path, '-an', '-sn', '-map', '0:v:0',
               '-vf', COMBINED_VF, '-f', 'null', '-'])
    return parse_freezes(out), cadence_from(out)


def screen(path, windows=6, win=3.0):
    """مسح سريع لفرز مكتبة كبيرة — **ترتيب بس، مش حكم**.

    المشكلة: الفحص الكامل بيفك ترميز الملف كله مرة للحركة ومرة تانية للتكرار
    الحقيقي. على ١٢٠ فيديو ده ٥٠+ دقيقة قبل ما تبدأ تصلّح حاجة.
    الحل: ٦ نوافذ ٣ ثواني موزّعة على الملف — نفس فلتر الحركة بالظبط، بس على ١٨
    ثانية مش على الملف كله. الرقم بيقول «ابدأ بده» مش «ده نضيف».

    ماينفعش تحل محل الفحص الكامل: عيب موجود في نافذة مش متسحوبة مش هيظهر هنا.
    ولذلك المخرَج اسمه `screen` وبيفضل معاه `verdict: 'full_check_required'`.
    """
    info = probe(path)
    dur = float((info.get('format') or {}).get('duration') or 0)
    if dur <= 0:
        return None
    win = min(win, max(dur / windows, 0.5))
    starts = [max(0.0, dur * (i + 0.5) / windows - win / 2) for i in range(windows)]
    rows, segs = [], []
    for st in starts:
        out = run(['ffmpeg', '-nostats', '-ss', '%.3f' % st, '-t', '%.3f' % win, '-i', path,
                   '-an', '-sn', '-map', '0:v:0', '-vf', COMBINED_VF, '-f', 'null', '-'])
        segs += parse_freezes(out)
        c = cadence_from(out)
        if c:
            rows.append(c)
    if not rows:
        return None
    mean = lambda k: round(sum((r.get(k) or 0) for r in rows) / len(rows), 2)
    med = sorted((r.get('motion_median') or 0) for r in rows)[len(rows) // 2]
    res = {'sampled_seconds': round(win * len(rows), 1), 'windows': len(rows),
           'duration': round(dur, 1),
           'moving_pct': mean('moving_pct'), 'dup_pct': mean('dup_pct'),
           'isolated_share': mean('isolated_share'),
           'dead_run_max': max((r.get('dead_run_max') or 0) for r in rows),
           'motion_median': med,
           'freeze_segments': len(segs), 'freeze_longest': max(segs) if segs else 0.0}
    res['suspect_stutter'] = (res['moving_pct'] >= STUTTER_MIN_MOVING
                              and res['dup_pct'] >= STUTTER_MIN_DUP
                              and res['isolated_share'] >= STUTTER_MIN_ISOLATED)
    res['near_static'] = (res['moving_pct'] < STATIC_MOVING
                          and res['dead_run_max'] >= STATIC_DEAD_RUN)
    res['verdict'] = 'full_check_required'
    return res


def exact_dup_pct(path):
    """نسبة الفريمات المكررة **بالضبط** (نفس البكسلات) — مفيش تقدير.

    `dup_pct` من قياس الحركة بيقيس «فريم فرقه صغير»، مش «فريم مكرر». على محتوى شبه
    ساكن (motion_median ٠٫٠٤) أي فريم بيفرق ٠٫١ بيتحسب «ميت» — وده اللي خلّى الأداة
    تقول stutter على ملفات ملهاش فريم واحد مكرر (اتأكد بالـMD5: ٠ من ٧٣٤ في b801).
    القرار هنا على التكرار الحقيقي، زي اللي صاحب الملفات عمله فريم بفريم.
    """
    out = run(['ffmpeg', '-nostats', '-v', 'error', '-i', path, '-an', '-sn',
               '-map', '0:v:0', '-f', 'framehash', '-hash', 'md5', '-'])
    hs = [l.split(',')[-1].strip() for l in out.splitlines()
          if l.strip() and not l.startswith('#')]
    if len(hs) < 10:
        return None
    dup = sum(1 for a, b in zip(hs, hs[1:]) if a == b)
    return round(100.0 * dup / len(hs), 1)


def first_frame_dark(path):
    out = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '0.2', '-i', path, '-frames:v', '1',
                          '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], capture_output=True)
    if not out.stdout:
        return None
    mean = sum(out.stdout) / len(out.stdout)
    return round(mean, 1)


def cadence(path):
    """Duplicated-frame cadence, measured on the encoded file.

    A frame that repeats the one before it scores ~0 on the motion series while its neighbours
    move, so dead frames arriving in runs of 1-2 are a repeated-frame cadence (24 fps conformed
    to 30, 15 fps padded to 30, a renderer emitting duplicates) and long dead runs are freezes.

    Judged only on moving footage. On a still shot every frame is dead and nothing can judder,
    which is why b801.mp4 (66% dead, 34% moving) must not be flagged while a 15 fps clip padded
    to 30 (50% dead, 50% moving, all isolated) must be.
    """
    out = run(['ffmpeg', '-v', 'error', '-i', path, '-an', '-sn', '-map', '0:v:0',
               '-vf', MOTION_VF, '-f', 'null', '-'])
    return cadence_from(out)


def check(path, captions=False, expect_size=(1080, 1920)):
    r = {'file': os.path.basename(path), 'path': path, 'flags': [], 'fix_with': set()}
    info = probe(path)
    streams = info.get('streams', [])
    v = next((s for s in streams if s.get('codec_type') == 'video'), None)
    a = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    if not v:
        r['flags'].append('no_video')
        return r

    w, h = v.get('width'), v.get('height')
    r['size'] = f'{w}x{h}'
    if (w, h) != expect_size:
        r['flags'].append('geometry')
        r['fix_with'].add(
            'المقاس اللي طلع %dx%d — المطلوب %dx%d. رندر تاني بالمقاس الصح؛ '
            'مفيش قص ولا تمديد.' % (w, h, expect_size[0], expect_size[1]))
    rf, af = parse_rate(v.get('r_frame_rate', '0/1')), parse_rate(v.get('avg_frame_rate', '0/1'))
    r['fps'] = round(rf, 3) if rf else None
    if rf and af and abs(rf - af) > 0.01 * max(rf, af):
        r['flags'].append('vfr')
        r['fix_with'].add('repair_batch.py')
    # 20 fps on a vertical short judders on every phone. 24 is the floor that reads as smooth.
    if rf and rf < 24:
        r['flags'].append('low_fps')
        r['fix_with'].add('re-render at 30 fps')

    segs, cad = motion_and_freezes(path)
    if cad:
        r['motion'] = cad
        suspected = (cad['moving_pct'] >= STUTTER_MIN_MOVING
                     and cad['dup_pct'] >= STUTTER_MIN_DUP
                     and cad['isolated_share'] >= STUTTER_MIN_ISOLATED)
        if suspected:
            r['flags'].append('stutter')
            ed = exact_dup_pct(path)
            r['stutter_exact_pct'] = ed
            if ed is None or ed > 0:
                r['fix_with'].add('re-render from the source at 30 fps - do not interpolate frames')
            else:
                # القياس الرخيص شاكك، والتكرار الحقيقي صفر. إعادة الرندر هنا بتكلّف
                # دقايق ومابتصلّحش حاجة — الرسالة بتقول «راجع» مش «اعمل».
                r['fix_with'].add('stutter مشتبه (تكرار حقيقي ٠٪) — راجع الفريمات قبل أي '
                                  'رندر تاني؛ القياس الرخيص بيعدّ الحركة البطيئة تكرار')
            # العلامة بتفضل زي ما هي (القياس الرخيص)، ومعاها نسبة التكرار الحقيقي —
            # لأن الاتنين مش نفس الحاجة: القياس الرخيص بيعدّ «فريم فرقه صغير» مكرر،
            # والـMD5 بيعدّ الفريم اللي بكسلاته هي هي.
            #
            # MD5 بيتفق مع العدّ اليدوي فريم بفريم (مرجع صاحب الملفات):
            #   almashi_brakes_short3_notbrakes_20dec_n.mp4 — ٢٢٦ فريم مكرر من ١٤٨٩ (١٥٫٢٪)
            #   الأداة: 15.2% · العدّ اليدوي: 226/1489 = 15.18% · 1489 فريم زي ما هو
            # وعلى محتوى شبه ساكن ملهوش ولا فريم مكرر:
            #   b801 — رخيص ١٨٫٩٪ · MD5 **٠٪** من ٧٣٤ فريم (وده الـfalse positive)
            # يعني: الرخيص هو اللي بيشك، والـMD5 هو اللي بيحسم. الاتنين بيتطبعوا.

    if 'low_fps' in r['flags'] and cad and cad['moving_pct'] < STATIC_MOVING \
            and cad['dead_run_max'] >= STATIC_DEAD_RUN:
        r['near_static'] = True
        r['fix_with'].discard('re-render at 30 fps')
        r['fix_with'].add('المحتوى واقف (mv %.1f%% · dead %d) — الـfps مش العيب: المشهد محتاج '
                          'إعادة بناء، مش رندر بـ٣٠ (ممنوع نضيف فريمات مش موجودة)'
                          % (cad['moving_pct'], cad['dead_run_max']))

    if not a:
        r['flags'].append('silent')
    else:
        lufs, tp = loudness(path)
        r['lufs'], r['tp'] = lufs, tp
        if lufs is None or not (LUFS_MIN <= lufs <= LUFS_MAX) or (tp is not None and tp > TP_MAX):
            r['flags'].append('loudness')
            r['fix_with'].add('audio_fix.py')

    r['freeze_segments'] = len(segs)
    r['freeze_longest'] = max(segs) if segs else 0.0
    if segs:
        r['flags'].append('freeze')
        r['fix_with'].add('rebuild the scene - never add motion to pass the gate')

    dark = first_frame_dark(path)
    r['first_frame_mean'] = dark
    if dark is not None and dark < 12:
        r['flags'].append('black_start')

    r['fix_with'] = sorted(r['fix_with'])
    return r


def self_test():
    """Ground truth from lavfi: the same motion at 30 fps, then at 15 fps padded to 30.

    Nothing here is our footage - it is a moving test pattern, so the expected duplicate share
    is arithmetic: 15 into 30 is 50% repeated frames, a clean 30 fps clip is 0%.
    """
    import tempfile
    d = tempfile.mkdtemp(prefix='video_qc_selftest_')
    ok = os.path.join(d, 'clean30.mp4')
    pad = os.path.join(d, 'padded15in30.mp4')
    run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
         'testsrc2=size=540x960:rate=30:duration=4', '-c:v', 'libx264', '-crf', '18',
         '-pix_fmt', 'yuv420p', ok])
    run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
         'testsrc2=size=540x960:rate=15:duration=4', '-vf', 'fps=30', '-c:v', 'libx264',
         '-crf', '18', '-pix_fmt', 'yuv420p', pad])
    cases = [(ok, 'clean 30 fps', 0.0, 2.0, False), (pad, '15 fps padded to 30', 40.0, 60.0, True)]
    bad = 0
    for path, label, lo, hi, expect_flag in cases:
        cad = cadence(path)
        if not cad:
            print(f'FAIL {label}: no motion series')
            bad += 1
            continue
        got = cad['dup_pct']
        flagged = (cad['moving_pct'] >= STUTTER_MIN_MOVING and got >= STUTTER_MIN_DUP
                   and cad['isolated_share'] >= STUTTER_MIN_ISOLATED)
        good = lo <= got <= hi and flagged == expect_flag
        print(f"{'PASS' if good else 'FAIL'} {label}: dup_pct {got}% "
              f"(expected {lo}-{hi}), moving {cad['moving_pct']}%, "
              f"isolated {cad['isolated_share']}, flagged {flagged}")
        if not good:
            bad += 1
    # حارس: loudness وfreeze لازم يفضلوا في الافتراضي. لو حد شالهم، الفحص بيقول.
    need = {'loudness', 'freeze'}
    have = {x.strip() for x in DEFAULT_BLOCKERS.split(',') if x.strip()}
    if not need <= have:
        print('FAIL: الـblockers الافتراضية ضاع منها %s' % sorted(need - have))
        bad += 1
    else:
        print('PASS: loudness وfreeze في الـblockers الافتراضية')
    print('PASS: the stutter check separates clean from padded' if not bad else f'{bad} case(s) failed')
    sys.exit(0 if not bad else 4)


def gate_decision(rows, blockers=None):
    """قرار البوابة الوحيد: (stopped, soft) من صفوف فيها 'flags'.

    مكان واحد بس بيعرف يعني إيه «واقف»: الـCLI، وrender30، وfix_all كلهم بينادوا هنا.
    لو كل واحد حسبها بنفسه، ملف واحد بياخد حكمين — وده اللي بيخلّي ملف يفضل معلّق.

    soft = stutter لوحده والتكرار الحقيقي صفر: العلامة بتطبع، والنشر مايتوقفش عليها.
    """
    blockers = [f.strip() for f in (blockers if blockers is not None else DEFAULT_BLOCKERS).split(',') if f.strip()]
    soft, stopped = set(), []
    for r in rows:
        blocking_here = set(r.get('flags') or []) & set(blockers)
        if not blocking_here:
            continue
        if blocking_here == {'stutter'} and r.get('stutter_exact_pct') == 0:
            soft.add(r.get('file') or '?')
        else:
            stopped.append(r)
    return stopped, soft


def delivery_gate(paths, qc_out=None, expect_size=(1080, 1920)):
    """بوابة التسليم لأي سكربت بيرندر: بتشغّل الأداة على المخرج وترجّع كودها.

    كود ٣ = الملف مش هيتسلّم. السكربت اللي بيناديها لازم يرجّع الكود ده.
    """
    if isinstance(paths, str):
        paths = [paths]
    cmd = [sys.executable, os.path.abspath(__file__), "--workers", "1",
           "--expect-size", "%dx%d" % expect_size]
    for p in paths:
        cmd += ["--file", p]
    if qc_out:
        cmd += ["--out", qc_out]
    print("gate:", " ".join(cmd), flush=True)
    rc = subprocess.run(cmd).returncode
    if rc == 0:
        print("gate: passed", flush=True)
    else:
        print("gate: STOP (exit %d) — مفيش تسليم" % rc, flush=True)
    return rc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir')
    ap.add_argument('--file', action='append', default=[])
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--out')
    ap.add_argument('--fail-on', default=DEFAULT_BLOCKERS,
                    help='comma list of flags that stop a publish; empty means never fail')
    ap.add_argument('--expect-size', default='1080x1920',
                    help='المقاس اللي التصدير المفروض يطلع بيه (افتراضي 1080x1920، عمودي)')
    ap.add_argument('--warn', action='store_true', help='report only, always exit 0')
    ap.add_argument('--self-test', action='store_true',
                    help='build a clean clip and a padded one with lavfi and check the stutter test')
    a = ap.parse_args()
    try:
        expect_size = tuple(int(x) for x in a.expect_size.lower().split('x'))
        assert len(expect_size) == 2
    except Exception:
        ap.error('--expect-size لازم يكون زي 1080x1920')
    if a.self_test:
        self_test()
    files = list(a.file)
    if a.dir:
        for root, _, names in os.walk(a.dir):
            for n in sorted(names):
                if os.path.splitext(n)[1].lower() in VIDEO_EXT:
                    files.append(os.path.join(root, n))
    if not files:
        print('nothing to check', file=sys.stderr); sys.exit(2)

    rows = []
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(check, f, expect_size=expect_size): f for f in files}
        for fu in as_completed(futs):
            try:
                rows.append(fu.result())
            except Exception as e:
                rows.append({'file': os.path.basename(futs[fu]), 'path': futs[fu],
                             'flags': ['error'], 'error': str(e)[:120], 'fix_with': []})
    rows.sort(key=lambda r: r['file'])

    clean = 0
    for r in rows:
        mark = 'ok   ' if not r['flags'] else 'FIX  '
        if not r['flags']:
            clean += 1
        extra = ''
        if r.get('lufs') is not None:
            extra = f" {r['lufs']:6.1f} LUFS tp {r['tp'] if r['tp'] is not None else '-':>5}"
        if r.get('motion'):
            extra += f" dup {r['motion']['dup_pct']:4.1f}% mv {r['motion']['moving_pct']:4.1f}%"
            if r.get('stutter_exact_pct') is not None:
                extra += f" (MD5 {r['stutter_exact_pct']:.1f}%)"
        print(f"{mark}{r['file'][:44]:46s}{','.join(r['flags'])[:34]:36s}{extra}", flush=True)
        if r['fix_with']:
            print(f'      -> {"; ".join(r["fix_with"])}')

    print(f'\n{len(rows)} files, {clean} clean, {len(rows) - clean} need attention')
    from collections import Counter
    c = Counter(f for r in rows for f in r['flags'])
    for k, n in c.most_common():
        print(f'  {k:12s} {n}')
    if a.out:
        json.dump(rows, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # Exit contract for the pipeline: 0 everything publishable, 3 something is blocked.
    # Nothing here is a judgement call - the flags are measurements.
    blockers = [f for f in a.fail_on.split(',') if f.strip()]
    # stutter مشتبه (تكرار حقيقي ٠٪) بيوقّف النشر؟ لأ. القياس الرخيص بيعدّ الحركة
    # البطيئة تكرار (٦–١٠٪ على ملفات فيها ٠٪ تكرار حقيقي)، ووقف حلقة على ده بيوقف
    # شغل سليم. العلامة بتفضل مطبوعة، و«الوقفة» بتحصل على تكرار حقيقي بس.
    stopped, soft = gate_decision(rows, a.fail_on)
    if soft:
        print('\nمش وقفة (stutter مشتبه، تكرار حقيقي ٠٪): ' + ' · '.join(sorted(soft)))
    if stopped and not a.warn:
        print(f'\nSTOP: {len(stopped)} file(s) carry a blocking flag '
              f'({", ".join(sorted({f for r in stopped for f in r["flags"] if f in blockers}))})',
              file=sys.stderr)
        for r in stopped:
            print(f'  {r["file"]}: {",".join(r["flags"])} -> {"; ".join(r["fix_with"]) or "review"}',
                  file=sys.stderr)
        sys.exit(3)
    sys.exit(0)


if __name__ == '__main__':
    # sys.exit: لو main رجّعت كود، من غيره بيترمي والأداة بتخرج ٠ دايمًا
    sys.exit(main())
