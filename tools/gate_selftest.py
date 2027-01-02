"""كل بوابة لازم ترفض حاجة بايظة — مش بس تعدّي السليمة.

السويت بيشغّل كل أداة على مدخل سليم ويتأكد إنها مابتقعش. ده **مابيثبتش** إن
البوابة لسه بترفض: بوابة انقلبت لـ«دائماً تعدّي» هتعدّي السويت وهي ميتة.
الاختبار ده بيدّي كل بوابة **مدخل بايظ متعمّد** ويتأكد إنها بترفضه.

    python3 tools/gate_selftest.py
    python3 tools/gate_selftest.py --json

كود الخروج 0 = كل بوابة رفضت اللي المفروض ترفضه. 3 = بوابة بقت بتعدّي البايظ.
"""
import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import handoff  # noqa: E402
PY_ = sys.executable


def run(args, timeout=600):
    r = subprocess.run([PY_] + args, capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def _find(pattern):
    import glob
    hits = sorted(glob.glob(pattern))
    return hits[-1] if hits else None


FONT_CANDIDATES = (
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    '/usr/share/fonts/truetype/crosextra/Caladea-Bold.ttf',
    '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
)


def _font():
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            return f
    return None


def _mk_video(work, tag='fx', seconds=2.0, size='1080x1920'):
    """فيديو متولّد بالكود — مش ملف في الريبو ومش ملف في /tmp.

    **ليه:** أربع بوابات (`text_gate` · `video_qc.geometry` · `video_qc.low_fps` ·
    `smart_crop.card`) كانت بتاخد فيديو من `/tmp` أو من متغيّر بيئة. على جهاز فيه
    بقايا شغل قديمة بيشتغلوا ويعدّوا؛ على الـCI مفيش، فبيتعلموا «مش قادرة» —
    **يعني بوابات عمرها ما قاست حاجة على أي بيئة غير الجهاز اللي بنت عليه.**
    المدخل اللي بيتولّد بنفس الكود كل مرة هو الوحيد اللي بيقيس نفس الحاجة في كل مكان.
    """
    out = os.path.join(work, '%s.mp4' % tag)
    font = _font()
    vf = 'drawtext=text=TEST CARD 204:x=60:y=200:fontsize=64:fontcolor=white' if font else None
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
           '-i', 'color=c=0x101820:s=%s:d=%s:r=30' % (size, seconds)]
    if vf:
        cmd += ['-vf', vf.replace('drawtext=', 'drawtext=fontfile=%s:' % font, 1)]
    cmd += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', out]
    subprocess.run(cmd, check=True)
    return out


def _mk_card_png(work, tag='card'):
    """كارت متجمّع: نص كبير على خلفية — نفس اللي `smart_crop` بيصنّفه card."""
    out = os.path.join(work, '%s.png' % tag)
    font = _font()
    if font:
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                        '-i', 'color=c=0x0a0a0a:s=1080x1920:d=1', '-frames:v', '1',
                        '-vf', 'drawtext=fontfile=%s:text=W204:x=(w-tw)/2:y=(h-th)/2:'
                               'fontsize=96:fontcolor=white' % font, out], check=True)
    else:
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                        '-i', 'color=c=0x0a0a0a:s=1080x1920:d=1', '-frames:v', '1', out],
                       check=True)
    return out


def check_text_gate(work):
    """بوابة النص: عنوان غلط في cards.json لازم توقّف."""
    video = (os.environ.get('GCE_SELFTEST_VIDEO')
             or ('/tmp/pp2out2/pp2_final.mp4' if os.path.exists('/tmp/pp2out2/pp2_final.mp4') else None)
             or _find('/tmp/*/out/*_final.mp4') or _find('/tmp/*/*_final.mp4'))
    cards = (os.environ.get('GCE_SELFTEST_CARDS')
             or ('/tmp/pp2out2/pp2_cards.json' if os.path.exists('/tmp/pp2out2/pp2_cards.json') else None)
             or _find('/tmp/*/out/*_cards.json') or _find('/tmp/*/*_cards.json'))
    # `os.path.exists(None)` بيرمي TypeError مش بيرجع False — فبوابة من غير فيديو
    # كانت بتوقع بدل ما تقول «مفيش مدخل». الحارس بيسبق النداء.
    if not (video and cards and os.path.exists(video) and os.path.exists(cards)):
        return {'gate': 'text_gate', 'skipped': 'مفيش فيديو/كارتس للاختبار'}
    try:
        data = json.load(open(cards, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        return {'gate': 'text_gate', 'skipped': 'كارتس مش مقروءة (%s)' % str(e)[:80]}
    if not isinstance(data, list) or len(data) < 5:
        return {'gate': 'text_gate',
                'skipped': 'كارتس مش حلقة (%s سطر) — العنوان البايظ مش هيتقاس'
                           % (len(data) if isinstance(data, list) else type(data).__name__)}
    bad = os.path.join(work, 'bad_cards.json')
    data[0] = dict(data[0], title='عنوان مش موجود على الشاشة خالص')
    json.dump(data, open(bad, 'w', encoding='utf-8'), ensure_ascii=False)
    rc, out = run([os.path.join(HERE, 'text_gate.py'), '--video', video,
                   '--cards', bad, '--quiet'])
    return {'gate': 'text_gate', 'rejected': rc == 3, 'rc': rc,
            'why': 'عنوان مش على الشاشة' if rc == 3 else (out or '')[-200:]}


def check_geometry(work):
    """فحص المقاس: فريم بالمقاس الغلط لازم يتعلّم geometry."""
    video = (os.environ.get('GCE_SELFTEST_VIDEO')
             or ('/tmp/pp2out2/pp2_final.mp4' if os.path.exists('/tmp/pp2out2/pp2_final.mp4') else None)
             or _find('/tmp/*/out/*_final.mp4') or _find('/tmp/*/*_final.mp4'))
    if not video:
        # مدخل متولّد بالكود — مش معتمد على بقايا /tmp ولا على متغيّر بيئة.
        # **المقاس لازم يخالف المتوقع (1080x1920 تحت)**، وإلا البوابة مش هتلاقي
        # عيب وتعدّي — وده اللي حصل على الـCI أول مرة: ولّدت 1080x1920 وطلبت
        # نفس المقاس، فالبوابة «عدّت البايظ».
        video = _mk_video(work, 'geo', size='1920x1080')
    out = os.path.join(work, 'qc.json')
    rc, _ = run([os.path.join(HERE, 'video_qc.py'), '--file', video,
                 '--expect-size', '1080x1920', '--out', out, '--workers', '1'])
    flags = []
    if os.path.exists(out):
        try:
            flags = (json.load(open(out, encoding='utf-8'))[0].get('flags') or [])
        except Exception:
            flags = []
    return {'gate': 'video_qc.geometry', 'rejected': 'geometry' in flags, 'rc': rc,
            'flags': flags}


def check_low_fps(work):
    """فحص الـfps: ملف ١٢ فريم/ث لازم يتعلّم low_fps."""
    video = os.environ.get('GCE_SELFTEST_LOWFPS')
    if not video or not os.path.exists(video):
        video = os.path.join(work, 'lowfps.mp4')
        src = (os.environ.get('GCE_SELFTEST_VIDEO')
               or ('/tmp/pp2out2/pp2_final.mp4' if os.path.exists('/tmp/pp2out2/pp2_final.mp4') else None)
               or _find('/tmp/*/out/*_final.mp4') or _find('/tmp/*/*_final.mp4'))
        if not src:
            src = _mk_video(work, 'lowfps_src')
        # بنصنع العيب بنفسنا: نفس المحتوى بـ١٢ فريم/ث
        r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-r', '12',
                            '-c:v', 'libx264', '-crf', '23', '-an', video],
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(video):
            return {'gate': 'video_qc.low_fps', 'skipped': 'ffmpeg مش قادر يعمل العيب'}
    out = os.path.join(work, 'qc2.json')
    rc, _ = run([os.path.join(HERE, 'video_qc.py'), '--file', video,
                 '--expect-size', '1920x1080', '--out', out, '--workers', '1'])
    flags = []
    if os.path.exists(out):
        try:
            flags = (json.load(open(out, encoding='utf-8'))[0].get('flags') or [])
        except Exception:
            flags = []
    return {'gate': 'video_qc.low_fps', 'rejected': 'low_fps' in flags, 'rc': rc,
            'flags': flags}


def check_smart_crop_keeps_text(work):
    """كادر ذكي على كارت متجمّع: لازم يتعامل card ومش يتقص."""
    import smart_crop as SC
    img = os.environ.get('GCE_SELFTEST_CARD')
    if not img or not os.path.exists(img):
        img = ('/tmp/ep97b/g003.png' if os.path.exists('/tmp/ep97b/g003.png') else None) \
            or _find('/tmp/*/title_frames/*.png')
    if not img:
        # جرّبت أولّد كارت بالكود: `smart_crop` صنّفه `part` مش `card`
        # («الخلفية السادة ١٠٠٪») — فالتوليد مش بيعمل الكارت اللي البوابة بتقيسه.
        # «مش قادرة» أصدق من «مش بتفرّق».
        return {'gate': 'smart_crop.card', 'skipped': 'مفيش كارت متجمّع'}
    c = SC.classify(img)
    return {'gate': 'smart_crop.card', 'rejected': c['kind'] == 'card',
            'kind': c['kind'], 'why': c['why']}


def check_lexicon_paths(work):
    """مسار بيانات مكتوب بالإيد: لازم lexicon_selftest يرفضه.

    ده اختبار البوابة الساكنة نفسها: ناخد نسخة من المعجم، نزرع فيها سطر
    `D='/downloads/'` (نفس العيب اللي كان موجود)، والبوابة لازم تفشل وتسمّي
    الملف. لو عدّت، يبقى البوابة بتطبع كلام ومش بتحرس.
    """
    import shutil
    lex = os.path.join(HERE, os.pardir, 'lexicon')
    lex = os.path.abspath(lex)
    if not os.path.isdir(lex):
        return {'gate': 'lexicon_selftest', 'skipped': 'مفيش مجلد lexicon'}
    dest = os.path.join(work, 'lexbad')
    shutil.copytree(lex, dest, ignore=shutil.ignore_patterns('__pycache__'))
    victim = os.path.join(dest, 'build.py')
    txt = open(victim, encoding='utf-8').read()
    open(victim, 'w', encoding='utf-8').write("D='/downloads/'\n" + txt)
    rc, out = run([os.path.join(HERE, 'lexicon_selftest.py'), '--lexicon', dest])
    return {'gate': 'lexicon_selftest', 'rejected': rc == 3, 'rc': rc,
            'why': 'مسار مكتوب بالإيد اتكشف' if rc == 3 else (out or '')[-200:]}


def check_wer_gate(work):
    """بوابة WER: تفريغ غلط تمامًا لازم تعدّي الحد وتوقف بكود ٣.

    لو البوابة دي سايبة، أي رقم دقة بنطلع بيه ممكن يكون كذب — وهي الأساس اللي
    قرار الكابشن هيتاخد عليه.
    """
    pairs = os.path.join(work, 'wer_bad.json')
    json.dump([{'ref': 'الطلمبة بتخر زيت لما الكوعة تبوظ',
                'hyp': 'كلام مختلف خالص عن اللي اتقال'}],
              open(pairs, 'w', encoding='utf-8'), ensure_ascii=False)
    rc, out = run([os.path.join(HERE, 'wer.py'), '--pairs', pairs, '--max-wer', '0.2'])
    # المتوسط بيغرق السطر المتبدّل: ٩ سطور سليمة + سطر واحد غلط تمامًا = ١٠٪ متوسط،
    # وده بيعدّي أي حد. البوابة السطرية لازم تمسكه.
    mixed = os.path.join(work, 'wer_mixed.json')
    rows = [{'ref': 'الموتور بيسخن من الزيت', 'hyp': 'الموتور بيسخن من الزيت'}] * 9
    rows.append({'ref': 'الطلمبة بتخر زيت لما الكوعة تبوظ',
                 'hyp': 'اشتركوا في القناة واعملوا لايك'})
    json.dump(rows, open(mixed, 'w', encoding='utf-8'), ensure_ascii=False)
    rc_mean, _ = run([os.path.join(HERE, 'wer.py'), '--pairs', mixed, '--max-wer', '0.5'])
    rc_line, _ = run([os.path.join(HERE, 'wer.py'), '--pairs', mixed, '--max-line-wer', '0.8'])
    return {'gate': 'wer', 'rejected': rc == 3 and rc_mean == 0 and rc_line == 3,
            'rc': rc, 'mean_passes': rc_mean == 0, 'line_catches': rc_line == 3,
            'why': 'تفريغ غلط اتوقف · والمتوسط سايب السطر المتبدّل والبوابة السطرية ماسكاه'
                   if (rc == 3 and rc_mean == 0 and rc_line == 3) else (out or '')[-200:]}


def _synth_wav(path, freq=440, seconds=1):
    """wav حقيقي بـffmpeg — بدل ما نعتمد على صوت متسجّل في الريبو.

    الحلقة الحقيقية بتتولّد صوتها وقت التشغيل، فمفيش wav في الريبو. الفحص اللي
    بيعدّي بالسكيب مش بيحمي حاجة، فبنصنع الصوت هنا. (٣٠ ديسمبر)
    """
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'sine=frequency=%d:duration=%s' % (freq, seconds),
                    '-ar', '44100', '-ac', '1', path], capture_output=True, text=True)
    return os.path.exists(path)


def _test1_copy(work, name, n_wavs=2):
    """نسخة من queue/test1 بأصوات مصنوعة — للمحاكم اللي بتبني مانيفست."""
    src = os.path.abspath(os.path.join(HERE, os.pardir, 'queue', 'test1'))
    ep = os.path.join(work, name)
    shutil.copytree(src, ep, ignore=shutil.ignore_patterns('manifest.json', 'vo', '__pycache__'))
    vod = os.path.join(ep, 'vo')
    os.makedirs(vod, exist_ok=True)
    for i in range(1, n_wavs + 1):
        if not _synth_wav(os.path.join(vod, 'line_%03d.wav' % i), 300 + i):
            return None
    return ep


def check_verdict_reason(work):
    """حكم بلا سبب = عطل مسمّى، مش رفض. والرفض اللي بسبب يفضل رفض.

    الرفض اللي مابيقولش ليه بيتقري عطل، واللي بيقرا بيخمّن — وده أسوأ من الرفض
    نفسه، لأنه بيدرّب الناس على التخمين.
    """
    import tempfile as _tf
    sd = _tf.mkdtemp(dir=work)
    st = handoff.Stage('publish', sd)
    env = st.run(cycle_id='c1', item_id='i1', from_stage='render', to_stage='publish',
                 fn=lambda: {'status': 'blocked', 'checks': {'x': False}})
    silent_fails = (env.get('status') == 'failed'
                    and (env.get('checks') or {}).get('verdict_has_reason') is False
                    and 'حكم بلا سبب' in ((env.get('reasons') or [''])[0]))
    sd2 = _tf.mkdtemp(dir=work)
    st2 = handoff.Stage('publish', sd2)
    env2 = st2.run(cycle_id='c2', item_id='i1', from_stage='render', to_stage='publish',
                   fn=lambda: {'status': 'blocked', 'checks': {'x': False},
                               'reasons': ['سبب واضح']})
    reasoned_blocks = env2.get('status') == 'blocked'
    ok = silent_fails and reasoned_blocks
    return {'gate': 'verdict_reason', 'rejected': ok, 'silent_fails': silent_fails,
            'reasoned_blocks': reasoned_blocks,
            'why': 'رفض بلا سبب = عطل مسمّى · ورفض بسبب فضل رفض' if ok
                   else 'صامت=%s · مسبب=%s' % (silent_fails, reasoned_blocks)}


def check_inflight_stale(work):
    """صف `inflight` بلا صلاحية سجن — لازم يتعلّم stale ويتنفّذ، مش يقفل العنصر للأبد.

    أي عملية تموت في نصها (timeout · kill · رن بيتقطع) بتسيب `inflight`. من غير
    سقف زمني، العنصر بيتقفل للأبد وحاجز التكرار اللي المفروض يحمي بيبقى هو العطل.
    والصف الجديد (لسه جوه أقصى مدة دورة) لازم يفضل يقفل — ده اللي بيمنع التنفيذ
    المزدوج.
    """
    import datetime as _dt
    import tempfile as _tf
    sd = _tf.mkdtemp(dir=work)
    st = handoff.Stage('publish', sd)
    key = handoff.idem_key('cyc-old', 'it', 'publish')
    old = (_dt.datetime.now(_dt.timezone.utc)
           - _dt.timedelta(minutes=handoff.INFLIGHT_MAX_AGE_MIN + 30)
           ).replace(microsecond=0).isoformat()
    st.ledger.put(key, 'inflight', cycle_id='cyc-old', item_id='it', stage='publish', ts=old)
    ran = {'n': 0}

    def fn():
        ran['n'] += 1
        return {'status': 'ok', 'checks': {'x': True}}

    env_old = st.run(cycle_id='cyc-a', item_id='it', from_stage='render',
                     to_stage='publish', idempotency_key=key, fn=fn)
    stale_runs = env_old.get('status') == 'ok' and ran['n'] == 1 and bool(env_old.get('stale_inflight'))
    # صف جديد: لازم يقفل
    sd2 = _tf.mkdtemp(dir=work)
    st2 = handoff.Stage('publish', sd2)
    st2.ledger.put(key, 'inflight', cycle_id='cyc-now', item_id='it', stage='publish',
                   ts=_dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat())
    ran2 = {'n': 0}

    def fn2():
        ran2['n'] += 1
        return {'status': 'ok', 'checks': {'x': True}}

    env_new = st2.run(cycle_id='cyc-b', item_id='it', from_stage='render',
                      to_stage='publish', idempotency_key=key, fn=fn2)
    fresh_blocks = env_new.get('status') == 'blocked' and ran2['n'] == 0
    ok = stale_runs and fresh_blocks
    return {'gate': 'inflight_stale', 'rejected': ok,
            'stale_rerun': stale_runs, 'fresh_blocks': fresh_blocks,
            'why': 'قديم اتعلم stale واتنفّذ · والجديد قفل' if ok
                   else 'قديم=%s · جديد=%s' % (stale_runs, fresh_blocks)}


def check_vo_manifest(work):
    """بصمة الصوت: صوت متغيّر أو نص متغيّر لازم يوقف الريندر.

    ده العيب اللي ضيّع حلقات (صوت السطر اللي بعده). التحقق القديم كان
    durations.csv — من نفس المجلد، فبيطابق نفسه. البصمة جاية من نص السكربت،
    فمصدرها تالت.

    الصوت بيتولّد هنا بـffmpeg بدل ما يعتمد على wav متسجّل في الريبو: الحلقة
    الحقيقية بتتولّد صوتها وقت التشغيل، فمفيش wav في الريبو تعتمد عليه —
    والفحص اللي بيعدّي بالسكيب مابيحميش حاجة.
    """
    import shutil
    src = os.path.abspath(os.path.join(HERE, os.pardir, 'queue', 'test1'))
    if not os.path.isdir(src):
        return {'gate': 'vo_manifest', 'skipped': 'مفيش حلقة اختبار في queue/test1'}
    ep = os.path.join(work, 'epq')
    shutil.copytree(src, ep, ignore=shutil.ignore_patterns('manifest.json', 'vo', '__pycache__'))
    import lines_io
    lines = lines_io.read_lines(os.path.join(ep, 'lines.txt'))
    if not lines:
        return {'gate': 'vo_manifest', 'skipped': 'مفيش سطور في الحلقة'}
    vod = os.path.join(ep, 'vo')
    os.makedirs(vod, exist_ok=True)
    for n in range(1, len(lines) + 1):
        wav = os.path.join(vod, 'line_%03d.wav' % n)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                        'sine=frequency=%d:duration=1' % (300 + n), '-ar', '44100',
                        '-ac', '1', wav], capture_output=True, text=True)
        if not os.path.exists(wav):
            return {'gate': 'vo_manifest', 'skipped': 'ffmpeg مش موجود'}
    vm = os.path.join(HERE, 'vo_manifest.py')
    rc_build, out_build = run([vm, '--build', ep])
    if rc_build != 0:
        return {'gate': 'vo_manifest', 'rejected': False, 'rc': rc_build,
                'why': 'بناء المانيفست فشل: ' + (out_build or '')[-160:]}
    # ١) بايت واحد بيتغير في الصوت
    wav = sorted(f for f in os.listdir(vod) if f.endswith('.wav'))
    p = os.path.join(vod, wav[0])
    good = open(p, 'rb').read()
    b = bytearray(good)
    b[min(5000, len(b) - 1)] ^= 0xFF
    open(p, 'wb').write(b)
    rc_t, out_t = run([vm, '--verify', ep])
    tampered = rc_t == 4
    # ٢) نص السكربت بيتغير والمانيفست زي ما هو
    open(p, 'wb').write(good)
    lt = os.path.join(ep, 'lines.txt')
    raw = open(lt, encoding='utf-8').read()
    open(lt, 'w', encoding='utf-8').write(raw.rstrip('\n') + ' خالص\n')
    rc_s, out_s = run([vm, '--verify', ep])
    script_changed = rc_s == 4
    open(lt, 'w', encoding='utf-8').write(raw)
    # ٣) مانيفست مبني من cards.csv (مصدر تاني) لازم يترفض — لو عدّى، البوابة
    #    بتحكم على نص غير اللي السكربت بيقوله (حصلت في test1: سطر قصاد كارتّين).
    cards = os.path.join(ep, 'cards.csv')
    if os.path.exists(cards):
        open(cards, 'w', encoding='utf-8').write(
            'lines,kicker,title,sub,num,chip\n1,معلومة,عنوان مش من السكربت,,\n')
    mpath = os.path.join(vod, 'manifest.json')
    m = json.load(open(mpath, encoding='utf-8'))
    m['source'] = {'kind': 'cards', 'path': cards}
    json.dump(m, open(mpath, 'w', encoding='utf-8'), ensure_ascii=False)
    rc_c, out_c = run([vm, '--verify', ep])
    other_source = rc_c == 4
    return {'gate': 'vo_manifest',
            'rejected': tampered and script_changed and other_source,
            'tampered_wav': tampered, 'script_changed': script_changed,
            'other_source': other_source,
            'why': 'صوت متغيّر + نص متغيّر + مصدر تاني اتوقفوا'
                   if (tampered and script_changed and other_source)
                   else (out_t or out_s or out_c or '')[-160:]}


def check_vo_dupes(work):
    """صوت منسوخ من حلقة لحلقة: لازم الفحص يمسكه — بلا مفاتيح وبلا شبكة.

    المانيفست بيثبت إن الملفات ما اتغيّرتش بعد ما اتكتبت، ومش بيثبت إنها مش
    منسوخة من حلقة تانية. ده الفحص اللي بيمسك النسخ.
    """
    import shutil
    root = os.path.join(work, 'dupes')
    for ep in ('a', 'b'):
        os.makedirs(os.path.join(root, ep, 'vo'), exist_ok=True)
        if not _synth_wav(os.path.join(root, ep, 'vo', 'line_001.wav'), 300):
            return {'gate': 'vo_dupes', 'skipped': 'ffmpeg مش موجود'}
        open(os.path.join(root, ep, 'cards.csv'), 'w', encoding='utf-8').write(
            'lines,kicker,title,sub,num,chip\n1,معلومة,سطر,سطر,,\n')
    clean_rc, _ = run([os.path.join(HERE, 'vo_dupes.py'), '--root', root])
    # دلوقتي نغيّر بايت في نسخة b — المفروض تبقى نضيفة
    p = os.path.join(root, 'b', 'vo', 'line_001.wav')
    b = bytearray(open(p, 'rb').read())
    b[len(b) // 2] ^= 0xFF
    open(p, 'wb').write(b)
    dirty_rc, dirty_out = run([os.path.join(HERE, 'vo_dupes.py'), '--root', root])
    return {'gate': 'vo_dupes', 'rejected': clean_rc == 3 and dirty_rc == 0,
            'caught_copy': clean_rc == 3, 'clean_after_change': dirty_rc == 0,
            'why': 'نسخة متطابقة اتقفشت، والملف المتغيّر عدّى' if (clean_rc == 3 and dirty_rc == 0)
                   else (dirty_out or '')[-160:]}


def check_vo_zip(work):
    """زيب الصوت: مانيفست التوليد هو الحكم — وتلات حالات بايظة لازم تتقفل.

    (١) ملف اتغيّر بعد التوليد · (٢) بصمة مكررة جوه الحلقة ·
    (٣) مفيش مانيفست خالص — وده اللي «بوابة بتعدّي على معلومة ناقصة» بتعمله.

    الفيكستشر بيتبني من ملف حقيقي + نسخة متغيّرة منه بايت، لأن ملفات queue/test1
    الاتنين متطابقين (نفس الصوت) — وده هيعمل «بصمة مكررة» في الزيب السليم نفسه.
    """
    import hashlib
    import zipfile
    _zw = os.path.join(work, 'zipwav.wav')
    if not _synth_wav(_zw, 300):
        return {'gate': 'vo_zip', 'skipped': 'ffmpeg مش موجود'}
    a = open(_zw, 'rb').read()
    b = bytearray(a)
    b[len(b) // 2] ^= 0x5A
    blobs = {'line_001.wav': a, 'line_002.wav': bytes(b)}
    rows = ['line\tfile\tmd5\tsize\tdur\ttext']
    for i, (f, d) in enumerate(blobs.items(), 1):
        rows.append('%d\t%s\t%s\t%d\t2.0\tسطر تجربة %d' % (i, f, hashlib.md5(d).hexdigest(), len(d), i))
    # سطور كومنت بعد الجدول زي ما خط الإنتاج بيكتبها (# episode · # files · # total).
    # قبل كده كانت بتتقري صفوف بيانات، والعمود الغلط بياخد مكان «file» — الزيب
    # السليم الحقيقي (ep22) طلع «٥ مشاكل» بسببها. الاختبار بيثبت إنها بتتخطى.
    man = '\n'.join(rows) + '\n# episode\tep22\n# files\t2\n# total_duration_s\t4.0\n'
    tool = os.path.join(HERE, 'vo_zip.py')

    def make(name, mutate=None, manifest=man):
        p = os.path.join(work, name)
        with zipfile.ZipFile(p, 'w') as z:
            for f, data in blobs.items():
                if mutate and f == mutate:
                    bb = bytearray(data)
                    bb[len(bb) // 3] ^= 0xFF
                    data = bytes(bb)
                z.writestr(f, data)
            if manifest is not None:
                z.writestr('MANIFEST.tsv', manifest)
        return p

    good = make('good.zip')
    bad = make('bad.zip', mutate='line_001.wav')
    noman = make('noman.zip', manifest=None)
    dup_man = man.replace(hashlib.md5(blobs['line_002.wav']).hexdigest(),
                          hashlib.md5(blobs['line_001.wav']).hexdigest())
    dup = make('dup.zip', manifest=dup_man)

    rc_good, _ = run([tool, '--zip', good, '--quiet'])
    rc_bad, out_bad = run([tool, '--zip', bad])
    rc_noman, out_noman = run([tool, '--zip', noman])
    rc_dup, out_dup = run([tool, '--zip', dup])
    ok = (rc_good == 0 and rc_bad == 3 and rc_noman == 4 and rc_dup == 3)
    return {'gate': 'vo_zip', 'rejected': ok,
            'good': rc_good, 'tampered': rc_bad, 'no_manifest': rc_noman, 'duplicate': rc_dup,
            'why': 'سليم ٠ · متغيّر ٣ · بلا مانيفست ٤ · مكرر ٣' if ok
                   else (out_bad or out_noman or out_dup or '')[-200:]}


def check_secret_scan(work):
    """أسرار وبيانات شخصية: توكن مزيّف وإيميل لازم يتقفشوا، والعنصر النائب يعدّي.

    ده العيب اللي دخل النهاردة: الفحص كان موجود، ونتيجته اترمت. الاختبار بيثبت
    إن الفحص بيرجّع كود خروج فعلًا، وإن الاستثناءات محدودة (عناصر نائبة موثّقة).
    """
    tool = os.path.join(HERE, 'secret_scan.py')
    d = os.path.join(work, 'secrets')
    os.makedirs(d, exist_ok=True)
    fake = os.path.join(d, 'a_leak.md')
    open(fake, 'w', encoding='utf-8').write('token = ghp_' + 'A' * 36 + '\n')
    rc_tok, _ = run([tool, '--path', fake])
    os.remove(fake)
    mail = os.path.join(d, 'b_mail.md')
    # الإيميل بيتكوّن وقت التشغيل — لو مكتوب بالحرف هنا، الفحص بيمسك الملف ده نفسه
    # (وده اللي حصل أول مرة: الفحص وقف الكوميت على الفيكستشر بتاعه).
    addr = 'someone' + '.' + 'real' + '@' + 'gmail' + '.' + 'com'
    open(mail, 'w', encoding='utf-8').write('الحساب: %s\n' % addr)
    rc_mail, _ = run([tool, '--path', mail])
    os.remove(mail)
    ok = os.path.join(d, 'c_ok.md')
    open(ok, 'w', encoding='utf-8').write(
        'git push https://x-access-token@github.com/o/r.git\nرقم المثال 01234567890\n')
    rc_ok, out_ok = run([tool, '--path', ok])
    # GitHub noreply: بيعدّي (مش إيميل حد) — والإيميل الشخصي فوق لسه بيتقفش.
    nr = os.path.join(d, 'c2_noreply.yml')
    open(nr, 'w', encoding='utf-8').write(
        'git config user.email "maestro-bot@' + 'users.noreply.github.com"\n')
    rc_nr, _ = run([tool, '--path', nr])
    os.remove(nr)
    # كاشف التليفون: العشري لازم يعدّي، والرقم الحقيقي لازم يتقفش
    dec = os.path.join(d, 'd_decimal.json')
    open(dec, 'w', encoding='utf-8').write('"wer_named": 0.24806201550387597\n')
    rc_dec, _ = run([tool, '--path', dec])
    os.remove(dec)
    ph = os.path.join(d, 'e_phone.md')
    # الرقم بيتكوّن وقت التشغيل — مكتوب بالحرف هنا، الفحص بيمسك الملف ده نفسه
    num = '0101' + '2345678'
    open(ph, 'w', encoding='utf-8').write('كلمني على %s\n' % num)
    rc_ph, _ = run([tool, '--path', ph])
    os.remove(ph)
    # --allow-pii (النسخة الاحتياطية الخاصة): الإيميل بيعدّي، التوكن لأ.
    # الوضع ده مابيوسّعش الريبو العام — الافتراضي زي ما هو، والـCI بينادي بلا علم.
    ap_mail = os.path.join(d, 'f_pii_mail.md')
    open(ap_mail, 'w', encoding='utf-8').write('المصدر: %s\n' % addr)
    rc_pii_mail, _ = run([tool, '--path', ap_mail, '--allow-pii'])
    os.remove(ap_mail)
    ap_tok = os.path.join(d, 'g_pii_tok.md')
    open(ap_tok, 'w', encoding='utf-8').write('token = ghp_' + 'B' * 36 + '\n')
    rc_pii_tok, _ = run([tool, '--path', ap_tok, '--allow-pii'])
    os.remove(ap_tok)
    if rc_nr != 0:
        return {'gate': 'secret_scan', 'rejected': False,
                'why': 'عنوان GitHub noreply اتقفش — بيوقف CI على عنوان مش بتاع حد'}
    base_ok = (rc_tok == 3 and rc_mail == 3 and rc_ok == 0 and rc_dec == 0 and rc_ph == 3)
    pii_ok = (rc_pii_mail == 0 and rc_pii_tok == 3)
    return {'gate': 'secret_scan', 'rejected': base_ok and pii_ok,
            'token': rc_tok, 'email': rc_mail, 'placeholder': rc_ok,
            'decimal': rc_dec, 'phone': rc_ph,
            'pii_mail': rc_pii_mail, 'pii_token': rc_pii_tok,
            'why': 'توكن ٣ · إيميل ٣ · عنصر نائب ٠ · عشري ٠ · تليفون ٣ · '
                   'allow-pii: إيميل ٠ وتوكن ٣'
                   if (base_ok and pii_ok)
                   else (out_ok or '')[-160:]}


def check_gitignore_case(work):
    """`.gitignore`: قاعدة امتداد بحالة واحدة بتحمي حاجة مش موجودة.

    أرشيف ٣٠ ديسمبر كان فيه `*.jpg` والصور `.JPG` — ٩٠٠+ ملف عدّوا من تحت السطر،
    والسطر شكله شغال. الحالات هنا: الامتداد بحالة واحدة يرفض · بالحالتين يعدّي ·
    ملف غايب = «مش قادر» (٢) مش نجاح.
    """
    tool = os.path.join(HERE, 'gitignore_case_check.py')
    d = os.path.join(work, 'gitignore')
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, '.gitignore')
    open(f, 'w', encoding='utf-8').write('*.jpg\ncredentials*\n')
    rc_bad, out_bad = run([tool, '--file', f])
    open(f, 'w', encoding='utf-8').write('*.[jJ][pP][gG]\ncredentials*\nvoice_qc.json\n')
    rc_ok, out_ok = run([tool, '--file', f])
    os.remove(f)
    rc_missing, out_missing = run([tool, '--file', f])
    ok = (rc_bad == 3 and '*.[jJ][pP][gG]' in out_bad
          and rc_ok == 0 and rc_missing == 2 and 'MISSING_INPUT' in out_missing)
    return {'gate': 'gitignore_case', 'rejected': ok,
            'bad': rc_bad, 'good': rc_ok, 'missing': rc_missing,
            'why': 'بحالة واحدة ٣ · بالحالتين ٠ · ملف غايب ٢' if ok
                   else (out_bad or out_ok or out_missing)[-200:]}


def check_push_step(work):
    """خطوة دفع: rebase قبلها ومفيش continue-on-error عليها.

    `maestro-cycle.yml` كان بيدفع `docs/NEXT.md` كل ٣٠ دقيقة والخطوة عليها
    `continue-on-error: true` — دفعة فاشلة والـrun أخضر والملف يسكت. الحالات هنا:
    الخطوة البايظة ترفض بسببين مسمّيين · السليمة تعدّي · مجلد فاضي = ٢ مش ٠.
    """
    tool = os.path.join(HERE, 'push_step_check.py')
    d = os.path.join(work, 'wf_bad')
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, 'w.yml'), 'w', encoding='utf-8').write(
        'jobs:\n  a:\n    steps:\n'
        '      - name: دفع\n'
        '        continue-on-error: true\n'
        '        run: |\n'
        '          git commit -m x\n'
        '          git push\n')
    rc_bad, out_bad = run([tool, '--dir', d])
    ok_dir = os.path.join(work, 'wf_ok')
    os.makedirs(ok_dir, exist_ok=True)
    open(os.path.join(ok_dir, 'w.yml'), 'w', encoding='utf-8').write(
        'jobs:\n  a:\n    steps:\n'
        '      - name: دفع\n'
        '        run: |\n'
        '          git commit -m x\n'
        '          git pull --rebase\n'
        '          git push\n')
    rc_ok, out_ok = run([tool, '--dir', ok_dir])
    empty = os.path.join(work, 'wf_empty')
    os.makedirs(empty, exist_ok=True)
    rc_empty, out_empty = run([tool, '--dir', empty])
    named = ('continue-on-error' in out_bad) and ('pull --rebase' in out_bad)
    ok = (rc_bad == 3 and named and rc_ok == 0 and rc_empty == 2
          and 'MISSING_INPUT' in out_empty)
    return {'gate': 'push_step', 'rejected': ok,
            'bad': rc_bad, 'good': rc_ok, 'empty': rc_empty,
            'why': 'بايظ ٣ بسببين مسمّيين · سليم ٠ · فاضي ٢' if ok
                   else (out_bad or out_ok or out_empty)[-200:]}


def check_wer_script_attr(work):
    """إيصال WER لازم يكون مربوط ببصمة النص الحالي.

    قبل كده: الريندر يكتب إيصال، سطر يتعدّل بعده، والبوابة تعدّي — الرقم مقاس على
    نص مش اللي هيتنشر. الحالات: بصمة مطابقة → ٠ · النص اتغيّر → ٣ بسبب مسمّى ·
    إيصال بلا بصمة → ٣ · حلقة مش موجودة → ٣.
    """
    import json as _json
    sys.path.insert(0, HERE)
    import vo_manifest as VM
    ep = os.path.join(work, 'wer_ep')
    out = os.path.join(work, 'wer_out')
    os.makedirs(ep, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    lines = os.path.join(ep, 'lines.txt')
    open(lines, 'w', encoding='utf-8').write('السطر الأول.\nالسطر التاني.\n')
    sh, _l, err = VM.script_hash(ep)
    if err:
        return {'gate': 'wer_script_attr', 'rejected': False, 'why': 'مش قادر أبصم النص: %s' % err}
    rows = [{'card': i, 'ref': ['كلمة'] * 20, 'hyp': ['كلمة'] * 20, 'ref_words': 20,
             'errors': 2, 'wer': 0.1, 'dur': 2.0} for i in (1, 2)]
    rc_path = os.path.join(out, 'wer_ep_wer.json')

    def write(**over):
        d = {'ref_words': 40, 'errors': 4, 'wer': 0.1, 'script_sha256': sh,
             'episode': 'wer_ep', 'lines': 2, 'model': 'x', 'at': '2026-12-30T10:00:00',
             'rows': rows}
        d.update(over)
        _json.dump(d, open(rc_path, 'w', encoding='utf-8'), ensure_ascii=False)

    video = os.path.join(out, 'wer_ep_final.mp4')
    open(video, 'wb').write(b'')
    tool = os.path.join(HERE, os.pardir, 'gates', 'wer_receipt_gate.py')
    write()
    rc_ok, out_ok = run([tool, '--file', video, '--out', out, '--min-words', '10', '--ep', ep])
    open(lines, 'a', encoding='utf-8').write('سطر اتضاف بعد القياس.\n')
    rc_changed, out_changed = run([tool, '--file', video, '--out', out, '--min-words', '10', '--ep', ep])
    named = ('اتغيّر' in out_changed) and (sh[:12] in out_changed)
    write(script_sha256=None)
    rc_nosha, out_nosha = run([tool, '--file', video, '--out', out, '--min-words', '10', '--ep', ep])
    rc_noep, out_noep = run([tool, '--file', video, '--out', out, '--min-words', '10',
                             '--ep', os.path.join(work, 'nope')])
    ok = (rc_ok == 0 and rc_changed == 3 and named and rc_nosha == 3 and rc_noep == 3)
    return {'gate': 'wer_script_attr', 'rejected': ok,
            'clean': rc_ok, 'changed': rc_changed, 'no_sha': rc_nosha, 'no_ep': rc_noep,
            'why': 'نضيف ٠ · النص اتغيّر ٣ · بلا بصمة ٣ · حلقة غايبة ٣' if ok
                   else (out_changed or out_nosha or out_noep or out_ok)[-200:]}


def check_backup_restore(work):
    """النسخة الاحتياطية بتتحكم بالاسترجاع، مش بالملف اللي على الجهاز.

    الحالات: كلون سليم بأرقام صح → ٠ · رقم متوقع غلط → ٣ بالأرقام الاتنين ·
    أوبجكت تالف → ٣ · مسار مش كلون → ٣ · بلا مصدر → ٢.
    """
    import subprocess as _sp
    repo = os.path.join(work, 'bk_repo')
    os.makedirs(repo, exist_ok=True)
    env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.com',
               GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.com')
    _sp.run(['git', 'init', '-q'], cwd=repo, capture_output=True, env=env)
    for i, name in enumerate(('a.txt', 'b.txt', 'c.txt'), 1):
        open(os.path.join(repo, name), 'w', encoding='utf-8').write('x%d\n' % i)
        _sp.run(['git', 'add', name], cwd=repo, capture_output=True, env=env)
        _sp.run(['git', 'commit', '-q', '-m', 'c%d' % i], cwd=repo, capture_output=True, env=env)
    tool = os.path.join(HERE, 'backup_restore_check.py')
    rc_ok, out_ok = run([tool, '--dir', repo, '--expect-commits', '3', '--expect-files', '3'])
    rc_num, out_num = run([tool, '--dir', repo, '--expect-commits', '94'])
    # تلف حقيقي: أوبجكت نضيفه بايتات مش بايتاته
    objs = []
    for dp, _dn, fs in os.walk(os.path.join(repo, '.git', 'objects')):
        objs += [os.path.join(dp, f) for f in fs if len(f) == 38]
    corrupt = False
    if objs:
        os.chmod(objs[0], 0o644)  # الأوبجكتس بتتكتب للقراءة بس
        open(objs[0], 'wb').write(b'not a zlib object')
        rc_bad, out_bad = run([tool, '--dir', repo, '--expect-commits', '3', '--expect-files', '3'])
        corrupt = rc_bad == 3
    rc_no, out_no = run([tool, '--dir', os.path.join(work, 'nope_bk')])
    rc_none, out_none = run([tool])
    ok = (rc_ok == 0 and rc_num == 3 and '94' in out_num and corrupt
          and rc_no == 3 and rc_none == 2 and 'MISSING_INPUT' in out_none)
    return {'gate': 'backup_restore', 'rejected': ok,
            'clean': rc_ok, 'wrong_number': rc_num, 'corrupt': corrupt,
            'not_clone': rc_no, 'no_source': rc_none,
            'why': 'سليم ٠ · رقم غلط ٣ · تالف ٣ · مش كلون ٣ · بلا مصدر ٢' if ok
                   else (out_ok or out_num)[-200:]}


def check_voice_qc_door(work):
    """مفتاح فحص الصوت: قرار واحد، وباب واحد.

    نفس الشرط كان مكتوب تلات مرات بصيغ مختلفة (`render30` بيقرا المتغيّر والعلم،
    `lightning_run` المتغيّر بس). الباب اللي أوسع من التاني مش قرار — هو نسخة قديمة.
    الحالات: القيم المقبولة تتخطّى · قيمة غريبة **مش** إذن · ومفيش ملف تاني بيقرا
    المتغيّر بنفسه.
    """
    sys.path.insert(0, HERE)
    import voice_qc_switch as V
    cases = [
        ({}, [], False), ({'GCE_VOICE_QC': 'off'}, [], True),
        ({'GCE_VOICE_QC': '0'}, [], True), ({'GCE_VOICE_QC': 'no'}, [], True),
        ({'GCE_VOICE_QC': 'OFF'}, [], True), ({}, ['--no-voice-qc'], True),
        ({'GCE_VOICE_QC': 'on'}, [], False), ({'GCE_VOICE_QC': 'maybe'}, [], False),
        ({'GCE_VOICE_QC': ''}, [], False),
    ]
    table_ok = all(V.decision(argv, env)[0] is want for env, argv, want in cases)
    # باب واحد: مفيش ملف تاني بيقرا المتغيّر
    repo = os.path.dirname(HERE)
    readers = []
    for dp, dns, fs in os.walk(repo):
        dns[:] = [d for d in dns if d not in ('.git', '__pycache__', 'queue', 'queue_v6')]
        for f in fs:
            if not f.endswith('.py'):
                continue
            fp = os.path.join(dp, f)
            # المفتاح نفسه، والملف اللي بيفحص (اللي جواه نص البحث) — دول مش قارئين.
            # من غير الاستثناء ده الفحص بيمسك نفسه، وده ضجيج مش نتيجة.
            if os.path.abspath(fp) in (os.path.abspath(os.path.join(HERE, 'voice_qc_switch.py')),
                                       os.path.abspath(__file__)):
                continue
            try:
                txt = open(fp, encoding='utf-8', errors='replace').read()
            except OSError:
                continue
            if "environ.get('GCE_VOICE_QC'" in txt or 'environ.get("GCE_VOICE_QC"' in txt \
                    or "environ['GCE_VOICE_QC']" in txt:
                readers.append(os.path.relpath(fp, repo))
    single = not readers
    # والتخطّي بيتسجل: ملف دائم باسم الحلقة
    d = os.path.join(work, 'qcskip')
    p = V.record_skip(d, 'ep9', '--no-voice-qc', ['x'])
    recorded = os.path.isfile(p) and '--no-voice-qc' in open(p, encoding='utf-8').read()
    ok = table_ok and single and recorded
    return {'gate': 'voice_qc_door', 'rejected': ok,
            'table': table_ok, 'single_door': single, 'recorded': recorded,
            'readers': readers[:5],
            'why': '٩ حالات · باب واحد · التخطّي مسجّل' if ok
                   else 'قارئين تانيين: %s · جدول %s · تسجيل %s'
                        % (readers[:5] or 'مفيش', table_ok, recorded)}


def check_wer_skip_marker(work):
    """تخطّي فحص الصوت المسجّل بيقفل النشر، حتى لو فيه إيصال قديم.

    الريندر بيكتب `out/<ep>_wer_skipped.json` لما يتخطّى. إيصال قديم في نفس
    المجلد بيبان كأنه قياس للحلقة دي — والبوابة لازم تاخد التخطّي.
    """
    import json as _json
    sys.path.insert(0, HERE)
    import vo_manifest as VM
    out = os.path.join(work, 'skipout')
    ep = os.path.join(work, 'skipep')
    os.makedirs(out, exist_ok=True)
    os.makedirs(ep, exist_ok=True)
    open(os.path.join(ep, 'lines.txt'), 'w', encoding='utf-8').write('سطر.\nتاني.\n')
    sh, _l, _e = VM.script_hash(ep)
    vid = os.path.join(out, 'ep7_final.mp4')
    open(vid, 'wb').write(b'x')
    rc_path = os.path.join(out, 'ep7_wer.json')
    _json.dump({'episode': 'ep7', 'model': 'm', 'script_sha256': sh,
                'rows': [{'card': i, 'wer': 0.1, 'ref_words': 12, 'errors': 1}
                         for i in range(1, 51)]},
               open(rc_path, 'w', encoding='utf-8'))
    gate = os.path.join(HERE, os.pardir, 'gates', 'wer_receipt_gate.py')
    rc_clean, out_clean = run([gate, '--file', vid, '--out', out, '--min-words', '10', '--ep', ep])
    _json.dump({'episode': 'ep7', 'reason': '--no-voice-qc', 'at': '2026-12-30T20:00:00'},
               open(os.path.join(out, 'ep7_wer_skipped.json'), 'w', encoding='utf-8'))
    rc_skip, out_skip = run([gate, '--file', vid, '--out', out, '--min-words', '10', '--ep', ep])
    named = 'اتخطى' in out_skip and '--no-voice-qc' in out_skip
    ok = rc_clean == 0 and rc_skip == 3 and named
    return {'gate': 'wer_skip_marker', 'rejected': ok,
            'clean': rc_clean, 'skip': rc_skip,
            'why': 'بلا تخطّي ٠ · بتخطّي مسجّل ٣' if ok else (out_clean or out_skip)[-200:]}


def check_short_audio_wired(work):
    """مسار الشورت لازم يعدّي على فحص الصوت — والملفين جوّه الريبو.

    قبل كده `render_short.py` و`add_audio.py` كانوا على البوكس بس، و`add_audio`
    بيدمج الصوت من غير أي فحص: ١٢ شورت اتسلموا وصفر إيصالات في الأرشيف كله.

    الاختبار **سلوكي** مش نصّي: بينده `voice_qc()` بالظبط زي `main()` ما بينده،
    والمفتاح مقفول — لازم يرجّع False **ويكتب ملف التخطّي**. نسخة منزوع منها
    `if skip:` مابتكتبش الملف، فالفرق بيبان.
    """
    repo = os.path.dirname(HERE)
    real = os.path.join(repo, 'add_audio.py')
    short = os.path.join(repo, 'render_short.py')
    if not (os.path.isfile(real) and os.path.isfile(short)):
        return {'gate': 'short_audio_wired', 'rejected': False,
                'why': 'add_audio.py أو render_short.py مش في الريبو'}

    def probe(path, out_dir):
        code = ('import sys; sys.path.insert(0, %r); import add_audio as A; '
                'print("RESULT", A.voice_qc("/tmp/not_an_ep", "epx", %r))' % (repo, out_dir))
        env = dict(os.environ, GCE_VOICE_QC='off', GCE_ROOT='/nonexistent')
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                           timeout=120, env=env, cwd=repo)
        return r, os.path.join(out_dir, 'epx_wer_skipped.json')

    out1 = os.path.join(work, 'wired_ok')
    os.makedirs(out1, exist_ok=True)
    r1, marker = probe(real, out1)
    refuses = 'RESULT False' in (r1.stdout or '')
    recorded = os.path.isfile(marker) and '--no-voice-qc' in open(marker, encoding='utf-8').read() \
        or (os.path.isfile(marker) and 'GCE_VOICE_QC' in open(marker, encoding='utf-8').read())

    # سلبي: نسخة شيلنا منها فرع التخطّي — لازم تبقى مش مسجّلة
    out2 = os.path.join(work, 'wired_bad')
    os.makedirs(out2, exist_ok=True)
    broken = os.path.join(work, 'broken_mod', 'add_audio.py')
    os.makedirs(os.path.dirname(broken), exist_ok=True)
    src = open(real, encoding='utf-8').read()
    open(broken, 'w', encoding='utf-8').write(src.replace('    if skip:\n', '    if False:\n'))
    code = ('import sys; sys.path.insert(0, %r); import add_audio as A; '
            'print("RESULT", A.voice_qc("/tmp/not_an_ep", "epx", %r))' % (os.path.dirname(broken), out2))
    r2 = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                        timeout=120, env=dict(os.environ, GCE_VOICE_QC='off', GCE_ROOT='/nonexistent'),
                        cwd=os.path.dirname(broken))
    marker2 = os.path.join(out2, 'epx_wer_skipped.json')
    caught = not os.path.isfile(marker2)
    # وسلبي على المحتوى: حلقة صوتها ضجيج لازم تتوقف عند فحص «ده كلام؟» — قبل
    # التفريغ. من غير الربط ده، الضجيج بيوصل للدمج والسبب بيتسمّى «WER عالي».
    noise_ep = os.path.join(work, 'wired_noise')
    os.makedirs(os.path.join(noise_ep, 'vo'), exist_ok=True)
    open(os.path.join(noise_ep, 'lines.txt'), 'w', encoding='utf-8').write(
        'خفّوا الوزن بالألومنيوم.\n')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                    '-i', 'anoisesrc=color=white:duration=1.8:sample_rate=24000',
                    '-ac', '1', '-c:a', 'pcm_s16le',
                    os.path.join(noise_ep, 'vo', 'line_001.wav')], check=True)
    out3 = os.path.join(work, 'wired_noise_out')
    os.makedirs(out3, exist_ok=True)
    code3 = ('import sys; sys.path.insert(0, %r); import add_audio as A; '
             'print("RESULT", A.voice_qc(%r, "epn", %r))' % (repo, noise_ep, out3))
    env3 = dict(os.environ, GCE_ROOT='/nonexistent')
    env3.pop('GCE_VOICE_QC', None)
    r3 = subprocess.run([sys.executable, '-c', code3], capture_output=True, text=True,
                        timeout=180, env=env3, cwd=repo)
    noise_stopped = ('RESULT False' in (r3.stdout or '')
                     and 'مش كلام' in ((r3.stdout or '') + (r3.stderr or '')))
    # ومخرج ساكت: render_short لازم يرفضه ويحوّله .SILENT_REJECTED — مش تحذير.
    import importlib.util as _iu
    spec = _iu.spec_from_file_location('rs_probe', os.path.join(repo, 'render_short.py'))
    silent_ok = False
    try:
        RS = _iu.module_from_spec(spec)
        spec.loader.exec_module(RS)
        v = os.path.join(work, 'silent_probe.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                        '-i', 'testsrc=size=320x240:rate=10', '-t', '1', v], check=True)
        va = os.path.join(work, 'audio_probe.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                        '-i', 'testsrc=size=320x240:rate=10', '-f', 'lavfi',
                        '-i', 'sine=frequency=300:duration=1', '-shortest',
                        '-c:a', 'aac', va], check=True)
        silent_ok = (RS.has_audio(v) is False) and (RS.has_audio(va) is True)
    except Exception:
        silent_ok = False
    ok = refuses and recorded and caught and noise_stopped and silent_ok
    return {'gate': 'short_audio_wired', 'rejected': ok,
            'refuses': refuses, 'recorded': recorded, 'broken_caught': caught,
            'noise_stopped': noise_stopped, 'silent_check': silent_ok,
            'why': 'بيرفض ويكتب التخطّي · المنزوعة مابتكتبش · الضجيج بيتوقف · الساكت بيترفض' if ok
                   else 'رفض %s · تسجيل %s · البايظ %s · الضجيج %s'
                        % (refuses, recorded, caught, noise_stopped)}


def check_gates_inventory(work):
    """جرد البوكس مقابل الريبو: الدين بينقص مش بيطول، ومفيش بوابة تختفي بصمت.

    الحالات: ناقص = مكتوب في الدين → ٠ · ناقص ومش في الدين → ٣ · في الدين
    واتنقل → ٣ · مفيش جرد → ٢.
    """
    d = os.path.join(work, 'inv')
    gd = os.path.join(d, 'gates')
    os.makedirs(gd, exist_ok=True)
    open(os.path.join(gd, 'a.py'), 'w', encoding='utf-8').write('# a\n')
    man = os.path.join(d, 'manifest.csv')
    open(man, 'w', encoding='utf-8').write('name,sha256,lines\na.py,aaa,1\nb.py,bbb,1\n')
    debt = os.path.join(d, 'debt.txt')
    tool = os.path.join(HERE, 'gates_inventory.py')

    # كل الحالات بتاخد harness صريح — وإلا الأداة بتقرا harness الريبو الحقيقي،
    # اللي مش بيعرف 'a.py'، والنتيجة تفشل بسبب تاني غير اللي بنقيسه.
    base_harness = os.path.join(d, 'base_harness.py')
    with open(base_harness, 'w', encoding='utf-8') as f:
        f.write('X = "a.py"\n')

    def run_with(debt_text):
        with open(debt, 'w', encoding='utf-8') as f:
            f.write(debt_text)
        return run([tool, '--manifest', man, '--gates', gd, '--debt', debt,
                    '--harness', base_harness])

    rc_ok, out_ok = run_with('b.py\n')
    rc_new, out_new = run_with('')
    rc_cleared, out_cleared = run_with('b.py\nc.py\n')
    rc_missing, out_missing = run([tool, '--manifest', os.path.join(d, 'nope.csv'),
                                   '--gates', gd, '--debt', debt,
                                   '--harness', base_harness])
    # بوابة في الريبو ومذكورة في تعليق بس = مش متجرّبة → ٣
    # والدين لازم يرجّع لـ'b.py' الأول: الحالة اللي قبله سابت 'c.py' في الملف،
    # وده كان بيرجّع ٣ لسبب تاني — الاختبار كان بيقيس الشرط الغلط.
    with open(debt, 'w', encoding='utf-8') as f:
        f.write('b.py\n')
    harness = os.path.join(d, 'harness.py')
    def _w(txt):
        with open(harness, 'w', encoding='utf-8') as f:
            f.write(txt)
    _w('# a.py متجرّبة هنا\nprint(1)\n')
    rc_untested, out_untested = run([tool, '--manifest', man, '--gates', gd,
                                     '--debt', debt, '--harness', harness])
    _w('X = "a.py"\n')
    rc_tested, out_tested = run([tool, '--manifest', man, '--gates', gd,
                                 '--debt', debt, '--harness', harness])
    ok = (rc_ok == 0 and 'مطابق للدين' in out_ok
          and rc_new == 3 and 'مش في الدين' in out_new
          and rc_cleared == 3 and 'اتنقلت للريبو' in out_cleared
          and rc_missing == 2 and 'MISSING_INPUT' in out_missing
          and rc_untested == 3 and 'اختبارها السلبي' in out_untested and rc_tested == 0)
    return {'gate': 'gates_inventory', 'rejected': ok,
            'matched': rc_ok, 'new_missing': rc_new, 'cleared': rc_cleared, 'no_manifest': rc_missing,
            'why': 'مطابق ٠ · ناقص جديد ٣ · دين اتنقل ٣ · بلا جرد ٢ · غير متجرّبة ٣' if ok
                   else ('rc=%d/%d/%d/%d/%d/%d · %s'
                         % (rc_ok, rc_new, rc_cleared, rc_missing, rc_untested, rc_tested,
                            (out_untested or out_tested or out_new or out_ok)[-160:]))}


def check_gate_constants(work):
    """قايمة الأرقام الثابتة في البوابات: كل مقاس له سبب مكتوب أو يتحوّل لقياس.

    الحالات: مقاس بلا سبب → ٣ (strict) · مقاس بسبب → ٠ · تعبير نمطي مش ثابت
    رقمي · مفيش بوابات → ٢.
    """
    d = os.path.join(work, 'consts')
    gd = os.path.join(d, 'gates')
    os.makedirs(gd, exist_ok=True)
    with open(os.path.join(gd, 'g1.py'), 'w', encoding='utf-8') as f:
        f.write('import re\nW, H = 1080, 1920\nTIME_RE = re.compile(r"\d{2}:\d{2}")\n'
                'THRESH = 12\n')
    allow = os.path.join(d, 'allow.txt')
    tool = os.path.join(HERE, 'gate_constants_scan.py')
    with open(allow, 'w', encoding='utf-8') as f:
        f.write('')
    rc_bad, out_bad = run([tool, '--gates', gd, '--allow', allow, '--strict'])
    with open(allow, 'w', encoding='utf-8') as f:
        f.write('g1.py:W        # تخطيط معروف\ng1.py:H        # تخطيط معروف\n')
    rc_ok, out_ok = run([tool, '--gates', gd, '--allow', allow, '--strict'])
    empty = os.path.join(d, 'empty')
    os.makedirs(empty, exist_ok=True)
    rc_empty, out_empty = run([tool, '--gates', empty, '--allow', allow])
    regex_skipped = 'TIME_RE' not in out_bad
    ok = (rc_bad == 3 and 'بلا سبب' in out_bad and rc_ok == 0
          and rc_empty == 2 and 'MISSING_INPUT' in out_empty and regex_skipped)
    return {'gate': 'gate_constants', 'rejected': ok,
            'unexplained': rc_bad, 'explained': rc_ok, 'empty': rc_empty,
            'why': 'بلا سبب ٣ · بسبب ٠ · فاضي ٢ · التعبير النمطي مش ثابت' if ok
                   else (out_bad or out_ok or out_empty)[-200:]}


def check_timeline(work):
    """تايم لاين الماستر: سلوت أقصر من الصوت = سطر مقصوص. لازم يتقفش.

    الفيديو ممكن يبقى سليم في الصورة والصوت (video_qc بيعدّي) وسطر جوّاه ناقص —
    الصورة مابتقولش حاجة عن طول الكلام.

    الاختبار بيبني حلقته بنفسه (أسطر + واف + مانيفست) جوّه مجلد العمل. كان بيقف
    على `queue/test1` اللي مش في الريبو، فكان بيفضل «مش قادر» للأبد — والبوابة
    اللي مابيتقاسش اختبارها السلبي مش بوابة. الفحص بيقيس الشرط اللي بيسأل عنه:
    سلوت نص مدة الصوت يتقفش، وسلوت مطابق يعدّي.
    """
    ep = os.path.join(work, 'tl_ep')
    os.makedirs(os.path.join(ep, 'vo'), exist_ok=True)
    with open(os.path.join(ep, 'lines.txt'), 'w', encoding='utf-8') as f:
        f.write('الطلمبة بتخر زيت من الكوعة\nالموتور بيسخن في الزحمة\n')
    for i in (1, 2):
        wav = os.path.join(ep, 'vo', 'line_%03d.wav' % i)
        if not os.path.exists(wav):
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                            '-i', 'sine=frequency=300:duration=2.5', '-ar', '48000',
                            '-ac', '1', wav], check=True)
    b = subprocess.run([PY_, os.path.join(HERE, 'vo_manifest.py'), '--build', ep],
                       capture_output=True, text=True, timeout=180)
    if b.returncode != 0:
        return {'gate': 'timeline', 'rejected': False,
                'why': 'المانيفست ماتبناش: %s' % ((b.stdout or b.stderr or '')[-120:])}
    import vo_manifest as VM
    man = VM.verify(ep)[2]
    if not man or not man.get('lines'):
        return {'gate': 'timeline', 'rejected': False, 'why': 'مفيش مانيفست بعد البناء'}
    dur = float(man['lines'][0].get('dur') or 0)
    if dur <= 1.0:
        return {'gate': 'timeline', 'rejected': False, 'why': 'مدة الصوت قصيرة للاختبار'}
    video = os.path.join(work, 'tl.mp4')
    if not os.path.exists(video):
        _mkvideo(video, seconds=dur * 2 + 0.2, size='320x240')
    bad_cards = [{'card': 1, 'line': 1, 'start': 0.0, 'end': round(dur / 2, 2), 'title': 'س'}]
    good_cards = [{'card': 1, 'line': 1, 'start': 0.0, 'end': round(dur, 2), 'title': 'س'},
                  {'card': 2, 'line': 2, 'start': round(dur, 2), 'end': round(dur * 2, 2),
                   'title': 'ص'}]
    pb = os.path.join(work, 'tl_bad.json')
    pg = os.path.join(work, 'tl_good.json')
    json.dump(bad_cards, open(pb, 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump(good_cards, open(pg, 'w', encoding='utf-8'), ensure_ascii=False)
    gate = os.path.join(HERE, 'timeline_gate.py')
    r_bad = subprocess.run([PY_, gate, '--cards', pb, '--video', video, '--ep', ep],
                           capture_output=True, text=True, timeout=180)
    r_ok = subprocess.run([PY_, gate, '--cards', pg, '--video', video, '--ep', ep],
                          capture_output=True, text=True, timeout=180)
    caught = r_bad.returncode == 3 and 'اتقطع' in (r_bad.stdout or '')
    ok = caught and r_ok.returncode == 0
    return {'gate': 'timeline', 'rejected': ok, 'rc': r_bad.returncode,
            'why': 'مقصوص %d · مطابق %d' % (r_bad.returncode, r_ok.returncode)}


def check_wer_floor(work):
    """بوابة الأرضية: رقم من غير أرضية صالحة مابيعدّيش.

    الأرضية اللي بتتقاس على الصوت والموديل بتوعنا هي اللي بتخلي الرقم يعني حاجة.
    لو البوابة دي سايبة، أي أرضية قديمة أو لموديل تاني هتعدّي، والرقم يرجع يتقري
    في الفراغ — وده بالظبط اللي الأرضية اتعملت عشانه.
    """
    import datetime
    good_pairs = os.path.join(work, 'wf_ok.json')
    json.dump([{'ref': 'الطلمبة بتخر زيت لما الكوعة تبوظ',
                'hyp': 'الطلمبة بتخر زيت لما الكوعة تبوظ'}],
              open(good_pairs, 'w', encoding='utf-8'), ensure_ascii=False)
    bad_pairs = os.path.join(work, 'wf_bad.json')
    json.dump([{'ref': 'الطلمبة بتخر زيت لما الكوعة تبوظ',
                'hyp': 'كلام مختلف خالص عن اللي اتقال'}],
              open(bad_pairs, 'w', encoding='utf-8'), ensure_ascii=False)
    now = datetime.datetime.now().astimezone()
    base = {'tool': 'wer_calib', 'measured_at': now.isoformat(timespec='seconds'),
            'model': 'whisper-large-v3', 'lang': 'ar', 'backend': 'router',
            'tts': {'engine': 'edge', 'voice': 'ar-EG-ShakirNeural', 'rate': '+0%'},
            'script': {'path': 'x', 'sha256': 'deadbeef', 'lines_used': 12},
            'ref_words': 129, 'errors': 33, 'wer': 0.256,
            'errors_named': 32, 'wer_named': 0.248}

    def write(name, **kw):
        d = dict(base)
        d.update(kw)
        p = os.path.join(work, name)
        json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
        return p

    floor_ok = write('wf_floor.json')
    floor_old = write('wf_old.json', measured_at=(
        now - datetime.timedelta(days=90)).isoformat(timespec='seconds'))
    floor_model = write('wf_model.json', model='whisper-turbo')
    floor_hash = write('wf_nohash.json', script={'path': 'x'})
    floor_num = write('wf_nonum.json', wer_named=None)
    wer_py = os.path.join(HERE, 'wer.py')
    rc_ok = run([wer_py, '--pairs', good_pairs, '--floor', floor_ok])[0]
    rc_missing = run([wer_py, '--pairs', good_pairs, '--floor',
                      os.path.join(work, 'nope.json')])[0]
    rc_old = run([wer_py, '--pairs', good_pairs, '--floor', floor_old])[0]
    rc_model = run([wer_py, '--pairs', good_pairs, '--floor', floor_model])[0]
    rc_hash = run([wer_py, '--pairs', good_pairs, '--floor', floor_hash])[0]
    rc_num = run([wer_py, '--pairs', good_pairs, '--floor', floor_num])[0]
    rc_above = run([wer_py, '--pairs', bad_pairs, '--floor', floor_ok])[0]
    rejected = (rc_missing == 3 and rc_old == 3 and rc_model == 3 and rc_hash == 3
                and rc_num == 3 and rc_above == 3 and rc_ok == 0)
    return {'gate': 'wer_floor', 'rejected': rejected, 'rc': rc_above,
            'passes_clean': rc_ok == 0,
            'why': 'أرضية ناقصة/قديمة/لموديل تاني/من غير بصمة/من غير رقم اتقفلت · '
                   'والسليم عدّى' if rejected else
                   'واحدة عدّت: ناقصة=%s قديمة=%s موديل=%s بصمة=%s رقم=%s فوق=%s سليم=%s'
                   % (rc_missing, rc_old, rc_model, rc_hash, rc_num, rc_above, rc_ok)}


def check_hook_fails_loudly(work):
    """الـhook: عطل في الفحص ≠ سر في الكوميت — والفحص الناقص مابيعدّيش.

    السؤال اللي بيتاخد عليه القرار: واحد عمل clone ومفيش python3 (أو الفحص وقع)
    — الكوميت بيتقفل بسكوت، ولا بيقول السبب؟ الرسالة الغلط بتودّي الناس يدوّروا
    في المكان الغلط: «شيل السر» على عطل في الفحص.
    """
    import subprocess as sp
    src = os.path.join(os.path.dirname(HERE), '.githooks', 'pre-commit')
    scan = os.path.join(HERE, 'secret_scan.py')
    repo = os.path.join(work, 'hookrepo')
    os.makedirs(os.path.join(repo, '.githooks'), exist_ok=True)
    os.makedirs(os.path.join(repo, 'tools'), exist_ok=True)
    shutil.copy2(src, os.path.join(repo, '.githooks', 'pre-commit'))
    os.chmod(os.path.join(repo, '.githooks', 'pre-commit'), 0o755)
    shutil.copy2(scan, os.path.join(repo, 'tools', 'secret_scan.py'))
    env = {k: v for k, v in os.environ.items() if k != 'GIT_CONFIG_PARAMETERS'}

    def git(*args, path=None):
        e = dict(env)
        if path is not None:
            e['PATH'] = path
        return sp.run(['git'] + list(args), cwd=repo, capture_output=True, text=True, env=e)

    git('init', '-q')
    git('config', 'core.hooksPath', '.githooks')
    git('config', 'user.name', 't')
    # الإيميل بيتكوّن وقت التشغيل — مكتوب بالحرف، الفحص بيمسك الملف ده نفسه
    git('config', 'user.email', 't' + '@' + 'example' + '.' + 'invalid')
    # ١) مفيش python3 على الجهاز: لازم يوقف ويقول إن الأداة ناقصة
    fakebin = os.path.join(work, 'fakebin')
    os.makedirs(fakebin, exist_ok=True)
    g = shutil.which('git')
    if g:
        os.symlink(g, os.path.join(fakebin, 'git'))
    r1 = git('commit', '--allow-empty', '-m', 'x', path=fakebin)
    no_py = r1.returncode != 0 and 'python3' in (r1.stderr or '')
    # ٢) سر في الكوميت: لازم يوقف ويقول «سر»
    with open(os.path.join(repo, 'leak.md'), 'w', encoding='utf-8') as f:
        f.write('token = ghp_' + 'A' * 36 + '\n')
    git('add', 'leak.md')
    r2 = git('commit', '-m', 'x')
    leak = r2.returncode != 0 and 'سر' in (r2.stderr or '')
    # ٣) كوميت نضيف: لازم يعدّي
    git('reset', '-q')
    os.remove(os.path.join(repo, 'leak.md'))
    with open(os.path.join(repo, 'ok.md'), 'w', encoding='utf-8') as f:
        f.write('نص عادي\n')
    git('add', 'ok.md')
    r3 = git('commit', '-m', 'x')
    clean = r3.returncode == 0
    return {'gate': 'hook', 'rejected': no_py and leak and clean,
            'no_python': no_py, 'leak_blocked': leak, 'clean_passes': clean,
            'why': 'من غير python3 وقف وقال السبب · سر اتقفش · نضيف عدّى'
                   if (no_py and leak and clean) else
                   'no_python=%s leak=%s clean=%s %s' % (no_py, leak, clean,
                                                         (r1.stderr or '')[-120:])}


def check_image_res(work):
    """بوابة الصور: صورة مش كفاية للزووم تفشّل — مش تطبع رقم وتعدّي."""
    from PIL import Image
    d = os.path.join(work, 'smallimg')
    os.makedirs(d, exist_ok=True)
    Image.new('RGB', (400, 400), (20, 20, 20)).save(os.path.join(d, 'p1.png'))
    rc, out = run([os.path.join(HERE, 'image_res.py'), '--dir', d])
    rc_measure, _ = run([os.path.join(HERE, 'image_res.py'), '--dir', d, '--report-only'])
    return {'gate': 'image_res', 'rejected': rc == 3 and rc_measure == 0,
            'rc': rc, 'measure_passes': rc_measure == 0,
            'why': 'صورة ٤٠٠px اتوقفت · و--report-only قاس وعدّى'
                   if (rc == 3 and rc_measure == 0) else (out or '')[-160:]}


def check_watermark_unreadable(work):
    """فحص العلامة المائية: أداة الـOCR ناقصة = «مقروءش» مش «نضيف»."""
    import subprocess as sp
    from PIL import Image
    d = os.path.join(work, 'wm')
    os.makedirs(d, exist_ok=True)
    Image.new('RGB', (200, 200), (30, 30, 30)).save(os.path.join(d, 'p1.png'))
    fakebin = os.path.join(work, 'wmbin')
    os.makedirs(fakebin, exist_ok=True)
    py = shutil.which('python3') or sys.executable
    os.symlink(py, os.path.join(fakebin, 'python3'))
    env = dict(os.environ, PATH=fakebin)
    r = sp.run([sys.executable, os.path.join(HERE, 'watermark_scan.py'), '--in', d],
               capture_output=True, text=True, env=env, timeout=90)
    empty = os.path.join(work, 'wmempty')
    os.makedirs(empty, exist_ok=True)
    rc_empty, _ = run([os.path.join(HERE, 'watermark_scan.py'), '--in', empty])
    return {'gate': 'watermark', 'rejected': r.returncode == 3 and rc_empty == 2,
            'rc_no_ocr': r.returncode, 'rc_empty': rc_empty,
            'why': 'من غير tesseract وقف (مقروءش) · ومجلد فاضي وقف'
                   if (r.returncode == 3 and rc_empty == 2) else (r.stdout or '')[-160:]}


def check_audio_no_audio(work):
    """الصوت: ملف من غير صوت مش ملف نضيف — وكان مستثنى من العدّ."""
    clip = os.path.join(work, 'silent.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'testsrc2=size=320x240:rate=15:duration=2', '-an',
                    '-c:v', 'libx264', '-preset', 'ultrafast', clip],
                   capture_output=True, text=True)
    if not os.path.exists(clip):
        return {'gate': 'audio_qc', 'skipped': 'مفيش ffmpeg'}
    d = os.path.join(work, 'silentdir')
    os.makedirs(d, exist_ok=True)
    shutil.copy2(clip, os.path.join(d, 'silent.mp4'))
    out = os.path.join(work, 'aq.json')
    rc, txt = run([os.path.join(HERE, 'audio_qc.py'), 'scan', '--in', d, '--out', out])
    try:
        j = json.load(open(out, encoding='utf-8'))
    except Exception:
        return {'gate': 'audio_qc', 'rejected': False, 'why': (txt or '')[-160:]}
    flags = [f for r in j['results'] for f in (r.get('flags') or [])]
    counted = j['summary'].get('flagged', 0) >= 1 and j['summary'].get('hard', 0) >= 1
    return {'gate': 'audio_qc', 'rejected': 'no_audio' in flags and counted,
            'flags': flags, 'summary': j['summary'],
            'why': 'no_audio اتعدّ في الملخص (flagged+hard) مش استثناء'
                   if ('no_audio' in flags and counted) else (txt or '')[-160:]}


def check_claim_source(work):
    """المصدر: رد مش مفهوم (مفيش حالة HTTP) = فشل، مش «المصدر شغال».

    `status` كان بيفضل None/٠ لما سطر الحالة مايتحلّلش، والشرط `status >= 400`
    مابيمسكش الاتنين — فمصدر ميت كان بيعدّي ويوصل لمحمد كفيديو ليه مصدر.
    الاختبار بيدخل على نفس الفرع بمخرج curl مزيّف: جسم سليم وسطر حالة بايظ.
    """
    import subprocess as sp
    sys.path.insert(0, HERE)
    import claim_check as CC
    claims = os.path.join(work, 'claims.txt')
    open(claims, 'w', encoding='utf-8').write('الطلمبة بتخر زيت لما الكوعة تبوظ\n')
    real = sp.run

    class Fake:
        returncode = 0
        stdout = b'<html><body>\xd8\xb7\xd9\x84\xd9\x85\xd8\xa8\xd8\xa9</body></html>\nxyz text/html'

    def fake_run(*a, **k):
        return Fake()

    CC.subprocess.run = fake_run
    try:
        body, info = CC._curl('http://example.invalid/')
    finally:
        CC.subprocess.run = real
    unreadable = body is None and bool(info.get('error'))
    # ٢) ورد HTTP حقيقي بفشل (مضيف مش موجود) لازم يوقف برضه
    rc, out = run([os.path.join(HERE, 'claim_check.py'), '--url',
                   'http://127.0.0.1:9/nothing', '--claims', claims])
    no_input, _ = run([os.path.join(HERE, 'claim_check.py')])
    rejected = unreadable and rc == 2 and no_input == 2
    return {'gate': 'claim_check', 'rejected': rejected,
            'unreadable_status': unreadable, 'rc_dead_host': rc, 'rc_no_input': no_input,
            'why': 'سطر حالة بايظ وقف · مضيف ميت وقف · من غير مدخل وقف'
                   if rejected else 'unreadable=%s rc=%s no_input=%s %s'
                   % (unreadable, rc, no_input, (out or '')[-160:])}


def check_source_gate(work):
    """بوابة المصدر: سطر بلا مصدر مابينشرش، ورابط ميت بيفشّل، والـ403 مش رابط ميت.

    الفرق بين «الموقع بيرفض الأداة» و«الرابط ميت» هو الفرق بين بوابة بتوقف شغل
    سليم وبوابة بتقول الحقيقة: ٢ من ١٠ منشورين بيرجّعوا 403 (الموقع بيحجب البوت).
    """
    sys.path.insert(0, HERE)
    import source_gate as SG
    full = os.path.join(work, 'sg_full')
    os.makedirs(full, exist_ok=True)
    open(os.path.join(full, 'lines.txt'), 'w', encoding='utf-8').write('سطر أول\nسطر تاني\n')
    open(os.path.join(full, 'sources.csv'), 'w', encoding='utf-8').write(
        'line,kind,text,url,ar\n1,a,صفحة,https://example.com/a,سطر أول\n'
        '2,b,صفحة,https://example.com/b,سطر تاني\n')
    half = os.path.join(work, 'sg_half')
    os.makedirs(half, exist_ok=True)
    shutil.copy2(os.path.join(full, 'lines.txt'), os.path.join(half, 'lines.txt'))
    open(os.path.join(half, 'sources.csv'), 'w', encoding='utf-8').write(
        'line,kind,text,url,ar\n1,a,صفحة,https://example.com/a,سطر أول\n')
    none = os.path.join(work, 'sg_none')
    os.makedirs(none, exist_ok=True)
    shutil.copy2(os.path.join(full, 'lines.txt'), os.path.join(none, 'lines.txt'))
    empty = os.path.join(work, 'sg_empty')
    os.makedirs(empty, exist_ok=True)
    open(os.path.join(empty, 'lines.txt'), 'w', encoding='utf-8').write('')

    rc_ok, _ = run([os.path.join(HERE, 'source_gate.py'), '--ep', full])
    # تمثيل واحد للسطر: البوابة بتقارن بسطر lines.txt، مش بعمود text في
    # sources.csv. لو الاتنين اختلفوا واللي بيكتب قارن بالغلط، لازم البوابة
    # ترفض — وإلا اللي بيكتب بيعدّي والبوابة بتفشل بعد ما الشغل خلص (حصلت).
    rep = os.path.join(work, 'sg_rep')
    os.makedirs(rep, exist_ok=True)
    open(os.path.join(rep, 'lines.txt'), 'w', encoding='utf-8').write('ضغط الزيت ٢٠٠ بار\n')
    open(os.path.join(rep, 'sources.csv'), 'w', encoding='utf-8').write(
        'line,kind,text,url,ar\n'
        '1,a,oil pressure 200 bar,https://example.com/a,الضغط الهيدروليكي 200 بار\n')
    rc_rep, _ = run([os.path.join(HERE, 'source_gate.py'), '--ep', rep])
    # --verify-quote: صفحة مش بترد = الاقتباس مش متحقق = فشل (مش تعدّي بهدوء)
    deadq = os.path.join(work, 'sg_deadq')
    os.makedirs(deadq, exist_ok=True)
    open(os.path.join(deadq, 'lines.txt'), 'w', encoding='utf-8').write('ضغط الزيت ٢٠٠ بار\n')
    open(os.path.join(deadq, 'sources.csv'), 'w', encoding='utf-8').write(
        'line,kind,text,url,quote_en,ar\n'
        '1,a,صفحة,http://127.0.0.1:9/x,oil pressure 200 bar,ضغط الزيت ٢٠٠ بار\n')
    rc_vq, _ = run([os.path.join(HERE, 'source_gate.py'), '--ep', deadq,
                    '--verify-quote', '--quiet'], timeout=120)
    rc_half, _ = run([os.path.join(HERE, 'source_gate.py'), '--ep', half])
    rc_none, _ = run([os.path.join(HERE, 'source_gate.py'), '--ep', none])
    rc_empty, _ = run([os.path.join(HERE, 'source_gate.py'), '--ep', empty])

    # الحالة على الروابط: 403 من غير إثبات = موقوف (فشل) · 403 بإثبات = عدّى ·
    # 404 = رابط ميت (فشل). البوابة بتتحقق من وجود إثبات، مش من إن أداة جرت.
    proofdir = os.path.join(work, 'sg_proof')
    os.makedirs(proofdir, exist_ok=True)
    shutil.copy2(os.path.join(full, 'lines.txt'), os.path.join(proofdir, 'lines.txt'))
    open(os.path.join(proofdir, 'sources.csv'), 'w', encoding='utf-8').write(
        'line,kind,text,url,quote_en,ar,read_by,read_at\n'
        '1,a,صفحة,https://example.com/a,q,سطر أول,محمد,2026-12-28\n'
        '2,b,صفحة,https://example.com/b,q,سطر تاني,محمد,2026-12-28\n')
    real = SG.http_status
    argv = sys.argv
    try:
        SG.http_status = lambda url: (403, '')
        sys.argv = ['source_gate.py', '--ep', full, '--check-http', '--quiet']
        rc_blocked = SG.main()
        sys.argv = ['source_gate.py', '--ep', proofdir, '--check-http', '--quiet']
        rc_proven = SG.main()
        SG.http_status = lambda url: (404, '')
        sys.argv = ['source_gate.py', '--ep', full, '--check-http', '--quiet']
        rc_dead = SG.main()
    finally:
        SG.http_status = real
        sys.argv = argv
    rejected = (rc_ok == 0 and rc_half == 3 and rc_none == 3 and rc_empty == 3
                and rc_blocked == 3 and rc_proven == 0 and rc_dead == 3 and rc_vq == 3
                and rc_rep == 3)
    return {'gate': 'source', 'rejected': rejected, 'rc_ok': rc_ok, 'rc_half': rc_half,
            'rc_none': rc_none, 'rc_empty': rc_empty,
            'blocked_stopped': rc_blocked == 3, 'proven_passes': rc_proven == 0,
            'verify_quote_fails': rc_vq == 3,
            'line_representation': rc_rep == 3,
            'dead_fails': rc_dead == 3,
            'why': 'سطر بلا مصدر ٣ · بلا sources.csv ٣ · سطور فاضية ٣ · '
                   '403 من غير إثبات ٣ · 403 باقتباس عدّى · 404 وقف' if rejected
                   else 'ok=%s half=%s none=%s empty=%s blocked=%s proven=%s dead=%s'
                   % (rc_ok, rc_half, rc_none, rc_empty, rc_blocked, rc_proven, rc_dead)}


def _mkvideo(path, seconds=2, size='320x240'):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'testsrc2=size=%s:rate=15:duration=%d' % (size, seconds),
                    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=%d' % seconds,
                    '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac',
                    '-shortest', path], capture_output=True, text=True)
    return path if os.path.exists(path) else None


def check_caption_ocr(work):
    """أول ٣ ثواني: فيديو من غير الكابشن المتوقع لازم يفشّل — مش يطبع نسبة."""
    v = _mkvideo(os.path.join(work, 'plain.mp4'))
    if not v:
        return {'gate': 'caption/ocr', 'skipped': 'مفيش ffmpeg'}
    rc_cap, out_cap = run([os.path.join(HERE, 'caption_check.py'), '--video', v,
                           '--expect', 'الطلمبة بتخر زيت', '--at', '1.0'])
    rc_ocr, _ = run([os.path.join(HERE, 'ocr_check.py'), '--video', v,
                     '--expect', 'الطلمبة بتخر زيت', '--at', '1.0'])
    rc_none, _ = run([os.path.join(HERE, 'caption_check.py')])
    rejected = rc_cap != 0 and rc_ocr != 0 and rc_none != 0
    return {'gate': 'caption/ocr', 'rejected': rejected, 'rc_caption': rc_cap,
            'rc_ocr': rc_ocr, 'rc_no_input': rc_none,
            'why': 'كابشن غايب وقف · OCR غايب وقف · من غير مدخل وقف' if rejected
                   else (out_cap or '')[-160:]}


def check_card_verify(work):
    """صورة الكارت: عنوان مش على الفريم لازم يفشّل."""
    v = _mkvideo(os.path.join(work, 'cardless.mp4'))
    if not v:
        return {'gate': 'card_verify', 'skipped': 'مفيش ffmpeg'}
    rc, out = run([os.path.join(HERE, 'card_verify.py'), '--video', v,
                   '--at', '0.5', '--title', 'الطلمبة بتخر زيت'], timeout=300)
    rc_no, _ = run([os.path.join(HERE, 'card_verify.py'), '--video',
                    os.path.join(work, 'nope.mp4'), '--title', 'x'])
    return {'gate': 'card_verify', 'rejected': rc != 0 and rc_no != 0,
            'rc': rc, 'rc_missing_video': rc_no,
            'why': 'عنوان مش على الفريم وقف · وفيديو غايب وقف'
                   if (rc != 0 and rc_no != 0) else (out or '')[-160:]}


def check_vo_durations_levels(work):
    """المدة والمستوى: سطر قصير أو مستوى شارد يفشّل، مش يتطبع."""
    import wave
    import struct
    import math
    vo = os.path.join(work, 'vodur')
    os.makedirs(vo, exist_ok=True)

    def wav(path, seconds, amp):
        sr = 24000
        n = int(sr * seconds)
        with wave.open(path, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(b''.join(struct.pack('<h', int(32767 * amp * math.sin(
                2 * math.pi * 440 * i / sr))) for i in range(n)))

    wav(os.path.join(vo, 'ep_l01.wav'), 0.15, 0.5)   # قصير أوي
    wav(os.path.join(vo, 'ep_l02.wav'), 2.0, 0.5)
    rc_dur, out_dur = run([os.path.join(HERE, 'vo_durations.py'), '--vo', vo])
    empty = os.path.join(work, 'voempty')
    os.makedirs(empty, exist_ok=True)
    rc_empty, _ = run([os.path.join(HERE, 'vo_durations.py'), '--vo', empty])
    # المستوى: ملف عالي وملف واطي جدًا
    # vo_levels بيقرا <pack>/vo/*.wav
    lv = os.path.join(work, 'volevel')
    os.makedirs(os.path.join(lv, 'vo'), exist_ok=True)
    wav(os.path.join(lv, 'vo', 'a_l01.wav'), 1.0, 0.5)
    wav(os.path.join(lv, 'vo', 'a_l02.wav'), 1.0, 0.005)
    rc_lv, out_lv = run([os.path.join(HERE, 'vo_levels.py'), '--pack', lv])
    rc_lv_measure, _ = run([os.path.join(HERE, 'vo_levels.py'), '--pack', lv,
                            '--report-only'])
    rejected = (rc_dur == 3 and rc_empty != 0 and rc_lv == 3 and rc_lv_measure == 0)
    return {'gate': 'vo_durations/levels', 'rejected': rejected,
            'rc_short': rc_dur, 'rc_empty': rc_empty, 'rc_levels': rc_lv,
            'rc_measure': rc_lv_measure,
            'why': 'سطر ٠٫١٥ث وقف · مجلد فاضي وقف · مستوى شارد وقف · '
                   'و--report-only قاس' if rejected
                   else '%s | %s' % ((out_dur or '')[-100:], (out_lv or '')[-100:])}


def check_suite_state(work):
    """السلسلة نفسها: rc=2 («مفيش مدخل») كان بيتحسب نجاح زي rc=0.

    ده أخطر نوع: السلسلة تقول ٦٨/٦٨ والمرحلة مامشيتش. ٣/٤ = البوابة رفضت (شغل
    صح) — لكن ٢ = المرحلة ماعدّتش أصلًا، ولازم تبان.
    """
    sys.path.insert(0, HERE)
    import suite as SU
    cases = [(0, '', False, 'OK'), (3, '', False, 'OK'), (4, '', False, 'OK'),
             (2, 'مفيش ملفات', False, 'NO INPUT'), (124, '', False, 'TIMEOUT'),
             (1, 'Traceback (most recent call last)', False, 'CRASH'),
             (0, '', True, 'NO OUTPUT'), (5, '', False, 'exit 5')]
    wrong = []
    for rc, out, missing, want in cases:
        got = SU.stage_state(rc, out, missing)
        if got != want:
            wrong.append('rc=%s → %s (المتوقع %s)' % (rc, got, want))
    return {'gate': 'suite', 'rejected': not wrong, 'cases': len(cases),
            'why': '٨ حالات: ٢ = NO INPUT مش نجاح · ٣/٤ رفض = عدّى · الباقي صح'
                   if not wrong else ' · '.join(wrong)}


def check_suite_isolation(work):
    """السلسلة على مجلد فيه بقايا: لازم ترفض — قياس على صندوق مش نضيف مش قياس.

    حصل فعلًا: تشغيل مقطوع ساب بقايا في /tmp/suite41، والتشغيل اللي بعده طلّع
    `video_qc CRASH` و`silence_cut CRASH`، وبانوا كأنهم عيب في الأداتين. على مجلد
    نضيف الاتنين بيرجّعوا ٣ و٠ عادي.
    """
    d = os.path.join(work, 'dirty_suite')
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, 'old_result.json'), 'w', encoding='utf-8').write('{}')
    su = os.path.join(HERE, 'suite.py')
    rc_dirty, out = run([su, '--out', d, '--only', 'kicker_audit'])
    rc_reuse, _ = run([su, '--out', d, '--only', 'kicker_audit', '--reuse'], timeout=300)
    rc_fresh, _ = run([su, '--only', 'kicker_audit'], timeout=300)
    rejected = rc_dirty == 2 and rc_reuse == 0 and rc_fresh == 0
    return {'gate': 'suite_isolation', 'rejected': rejected,
            'rc_dirty': rc_dirty, 'rc_reuse': rc_reuse, 'rc_fresh': rc_fresh,
            'why': 'مجلد فيه بقايا اتوقف · --reuse كمّل · الافتراضي مجلد جديد وعدّى'
                   if rejected else 'dirty=%s reuse=%s fresh=%s %s'
                   % (rc_dirty, rc_reuse, rc_fresh, (out or '')[-140:])}


def check_exit_codes(work):
    """أدوات بتاخد قرار ومش بترجّعه: `main()` من غير `sys.exit` = خروج ٠ دايمًا.

    ست أدوات كانت بتنادي `main()` وتنسى `sys.exit`، فكل `return 2` جواها كان
    بيترمي. يعني السلسلة تشوفها «OK» وهي ماعدّتش على أي حاجة، وأي خطوة بتعتمد
    على كود خروجها مابتعرفش أبدًا إنها وقفت.
    """
    GONE = os.path.join(work, 'nope-xyz')
    cases = [
        ('motion_fix.py', ['--in', GONE, '--out', os.path.join(work, 'x1.json'), 'detect']),
        ('gate_freeze.py', [GONE, '--json', os.path.join(work, 'x2.json')]),
        ('repair_batch.py', ['--in', GONE, '--out', os.path.join(work, 'x3.json')]),
        ('classify_images.py', ['--in', GONE]),
        ('audio_fix.py', ['fix', '--in', GONE, '--out', os.path.join(work, 'x4')]),
        ('archive_audit.py', ['--video', GONE]),
    ]
    bad = []
    for tool, args in cases:
        rc, out = run([os.path.join(HERE, tool)] + args, timeout=120)
        if rc == 0:
            bad.append('%s رجع ٠ على مدخل مش موجود' % tool)
        elif rc == 1 or 'Traceback' in (out or ''):
            # أداة **وقعت** مش أداة **وقفت**: ١ = استثناء مش متعالج. الحالتين
            # مابيفرّقوش عند المستدعي، لكن الوقعة بتخبّي سبب حقيقي (import ناقص)
            # وبتعدّي الفحص كأنها رفض.
            bad.append('%s وقع (rc=1) بدل ما يرفض' % tool)
    # ونفس العيلة ستاتيكيًا: أداة بتستخدم sys من غير ما تستورده = وقعة مؤكدة
    import glob, re as _re
    for f in sorted(glob.glob(os.path.join(HERE, '*.py'))):
        src = open(f, encoding='utf-8').read()
        if _re.search(r'\bsys\.', src) and not _re.search(
                r'^\s*(import sys|import .*\bsys\b|from sys import)', src, _re.M):
            bad.append('%s بتستخدم sys من غير import' % os.path.basename(f))
    return {'gate': 'exit_codes', 'rejected': not bad, 'tools': len(cases),
            'why': '٦ أدوات وقفت على مدخل مش موجود · ومفيش أداة بتستخدم sys بلا import'
                   if not bad else ' · '.join(bad)}


def check_input_audit(work):
    """أداة قياس البوابات نفسها: لازم تفرّق أمر بيعدّي من أمر بيوقف.

    الأداة دي بتشغّل كل مرحلة في السلسلة على مدخل مش موجود وتشوف رجعت ٠ ولا لأ.
    لو هي نفسها بتعدّي كل حاجة، كل القياس اللي بنعمله بيها كذب.
    """
    tool = os.path.join(HERE, 'input_audit.py')
    rc_pass, _ = run([tool, '--probe', 'python3 -c pass'])
    rc_stop, _ = run([tool, '--probe', 'python3 -c import sys'])
    rejected = rc_pass == 3 and rc_stop == 0
    return {'gate': 'input_audit', 'rejected': rejected,
            'rc_passing_cmd': rc_pass, 'rc_stopping_cmd': rc_stop,
            'why': 'أمر بيرجع ٠ اتصاد (٣) · أمر بيوقف عدّى (٠)' if rejected
                   else 'pass=%s stop=%s' % (rc_pass, rc_stop)}


def check_worker_smoke(work):
    """فحص الدخان: راوتر مش بيرد لازم يفشّل، مش يعدّي بهدوء.

    الفحص ده هو اللي بيمسك متغيّر غير معرّف في مسار طلب — حاجة بوابة البناء
    مابتمسكهاش. لو هو نفسه بيعدّي على راوتر ميت، مالهوش لازمة.
    """
    tool = os.path.join(HERE, 'worker_smoke.py')
    rc_dead, out = run([tool, '--url', 'http://127.0.0.1:9', '--token', 'x',
                        '--timeout', '5'], timeout=120)
    rejected = rc_dead == 3
    return {'gate': 'worker_smoke', 'rejected': rejected, 'rc_dead': rc_dead,
            'why': 'راوتر ميت → ٣ (كل النداءات وقعت)' if rejected else (out or '')[-200:]}


def check_vo_rebless(work):
    """التبصيم بعد إعادة التوليد: سطر واحد بس، وبإثبات على نفس البايتات.

    إعادة التوليد بتحصل جوه فحص الصوت، فمن غير تبصيم السطر المصلَّح بيفضل موقّف
    الريندر، والطريق الوحيد `--force` اللي بيبصم كل السطور بلا إثبات. الفحص ده
    بيتأكد إن البوابة اتقفلت صح: سطر واحد، بإثبات، ومش حصانة دايمة.
    """
    import shutil, hashlib, json as _json
    ep = _test1_copy(work, 'rb_ep', 2)
    if not ep:
        return {'gate': 'vo_rebless', 'skipped': 'ffmpeg مش موجود'}
    vm = os.path.join(HERE, 'vo_manifest.py')
    rc_b, out_b = run([vm, '--build', ep])
    if rc_b != 0:
        return {'gate': 'vo_rebless', 'rejected': False, 'why': 'بناء المانيفست فشل: ' + (out_b or '')[-160:]}
    vo = os.path.join(ep, 'vo')
    wavs = sorted(f for f in os.listdir(vo) if f.endswith('.wav'))
    if len(wavs) < 2:
        return {'gate': 'vo_rebless', 'skipped': 'الحلقة فيها أقل من سطرين'}
    p1, p2 = os.path.join(vo, wavs[0]), os.path.join(vo, wavs[1])

    def sha(x):
        return hashlib.sha256(open(x, 'rb').read()).hexdigest()

    man = _json.load(open(os.path.join(vo, 'manifest.json'), encoding='utf-8'))
    sha2_before = sha(p2)
    # ١) إعادة توليد السطر الأول: نفس النص، بايتات جديدة
    tmp = os.path.join(work, 'regen.wav')
    # ffmpeg بيتنادى مباشرة: run() بيقدّم python3 على الأمر، فـrun(['ffmpeg',…]) بتفشل بصمت
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p1, '-ac', '1', '-ar', '24000',
                    '-c:a', 'pcm_s16le', tmp], capture_output=True, timeout=120)
    if not os.path.exists(tmp) or sha(tmp) == sha(p1):
        return {'gate': 'vo_rebless', 'rejected': False, 'why': 'مش قادر أحاكي إعادة توليد (ffmpeg)'}
    shutil.copy2(tmp, p1)
    rc_block, _ = run([vm, '--verify', ep])
    blocked_after_regen = rc_block == 4

    def proof(path, **kw):
        d = {'verified_by': 'gate_selftest', 'ts': '2026-12-29T14:00:00+0200',
             'file_sha256': sha(path), 'similarity': 0.97}
        d.update(kw)
        fp = os.path.join(work, 'proof_%d.json' % len(os.listdir(work)))
        _json.dump(d, open(fp, 'w', encoding='utf-8'), ensure_ascii=False)
        return fp

    # ٢) إثبات على بايتات سطر تاني = مرفوض
    rc_forge, _ = run([vm, '--rebless', ep, '--line', '1', '--proof', proof(p2)])
    forged_refused = rc_forge == 4
    # ٣) إثبات ناقص (بلا ts) = مرفوض
    fp_bad = os.path.join(work, 'proof_bad.json')
    _json.dump({'verified_by': 'gate_selftest', 'file_sha256': sha(p1)}, open(fp_bad, 'w', encoding='utf-8'))
    rc_bad, _ = run([vm, '--rebless', ep, '--line', '1', '--proof', fp_bad])
    incomplete_refused = rc_bad == 4
    # ٤) إثبات صح = السطر يتبصم والحلقة تعدّي
    rc_ok, out_ok = run([vm, '--rebless', ep, '--line', '1', '--proof', proof(p1)])
    rc_v, _ = run([vm, '--verify', ep])
    blessed_passes = rc_ok == 0 and rc_v == 0
    # ٥) السطر التاني ما اتلمسش
    man2 = _json.load(open(os.path.join(vo, 'manifest.json'), encoding='utf-8'))
    others_untouched = sha(p2) == sha2_before and all(
        e.get('sha256') == sha(os.path.join(vo, e['file'])) for e in man2['lines'])
    blessed_count = sum(1 for e in man2['lines'] if e.get('blessed'))
    # ٦) التبصيم مش حصانة: بايت جديد بعد التبصيم = وقفة تاني
    b = bytearray(open(p1, 'rb').read())
    b[min(4000, len(b) - 1)] ^= 0xFF
    open(p1, 'wb').write(b)
    rc_again, _ = run([vm, '--verify', ep])
    not_permanent = rc_again == 4
    # ٧) التوصيل: الدالة اللي voice_qc بيناديها بعد التفريغ لازم تبصم سطر اتفرّغ.
    #    الفحص على الدالة نفسها مش على CLI — عشان التوصيل ما ينفكش من غير ما حد ياخد باله.
    import importlib.util
    spec = importlib.util.spec_from_file_location('voice_qc_under_test', os.path.join(HERE, 'voice_qc.py'))
    vq = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vq)
    a = type('A', (), {})()
    a.ep_dir, a.vo_dir, a.model = ep, vo, 'gate_selftest'
    wired = vq.bless_passed(a, [{'n': 1, 'file': wavs[0], 'verdict': 'pass_after_retry',
                                 'similarity': 0.97, 'attempts': 2}]) == 1
    ok = all([blocked_after_regen, forged_refused, incomplete_refused, blessed_passes,
              others_untouched, blessed_count == 1, not_permanent, wired])
    return {'gate': 'vo_rebless', 'rejected': ok,
            'blocked_after_regen': blocked_after_regen, 'forged_refused': forged_refused,
            'incomplete_refused': incomplete_refused, 'blessed_passes': blessed_passes,
            'others_untouched': others_untouched, 'blessed_count': blessed_count,
            'not_permanent': not_permanent, 'wired_to_voice_qc': wired,
            'why': 'سطر واحد اتبصم بإثبات · إثبات على بايتات تانية مرفوض · والبصمة مش حصانة'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('blocked_after_regen', blocked_after_regen), ('forged_refused', forged_refused),
                       ('incomplete_refused', incomplete_refused), ('blessed_passes', blessed_passes),
                       ('others_untouched', others_untouched), ('blessed_count', blessed_count == 1),
                       ('not_permanent', not_permanent), ('wired_to_voice_qc', wired)] if not v)}


def check_vo_lines_source(work):
    """مصدر النص من ملف الأسطر (مسار `vo-shard`): العنوان مش سطر، والمصدر بيتقارن.

    الصوت في `vo-shard.yml` بيتولد من `lines_vo.txt` ومفيش `cards.csv` وقتها.
    لو المانيفست بنى بصمته من cards.csv، البصمة تبقى لنص تاني — والرحلة كلها
    بتتحقق من نفسها. الفحص ده بيثبت إن المصدر بيتكتب في المانيفست وبيتحقق منه.
    """
    import shutil, json as _json
    vm = os.path.join(HERE, 'vo_manifest.py')
    ep = os.path.join(work, 'ci_ep')
    os.makedirs(ep, exist_ok=True)
    for i in (1, 2, 3):
        if not _synth_wav(os.path.join(ep, 'ep41_l%02d.wav' % i), 300 + i):
            return {'gate': 'vo_lines_source', 'skipped': 'ffmpeg مش موجود'}
    lines = os.path.join(work, 'lines_vo.txt')
    with open(lines, 'w', encoding='utf-8') as f:
        f.write('== s41 مدخل\nالسطر الأول\nالسطر التاني\nالسطر التالت\n')
    rc_b, out_b = run([vm, '--build', ep, '--lines', lines, '--pattern', 'ep41_l{n:02d}.wav'])
    if rc_b != 0:
        return {'gate': 'vo_lines_source', 'rejected': False,
                'why': 'البناء من ملف الأسطر فشل: ' + (out_b or '')[-160:]}
    man = _json.load(open(os.path.join(ep, 'manifest.json'), encoding='utf-8'))
    header_skipped = len(man.get('lines') or []) == 3 and (man.get('source') or {}).get('kind') == 'lines'
    rc_v, _ = run([vm, '--verify', ep])
    verifies = rc_v == 0
    other = os.path.join(work, 'other_lines.txt')
    with open(other, 'w', encoding='utf-8') as f:
        f.write('سطر واحد\n')
    rc_o, _ = run([vm, '--verify', ep, '--lines', other])
    source_mismatch = rc_o == 4
    with open(lines, 'w', encoding='utf-8') as f:
        f.write('== s41 مدخل\nالسطر الأول\nالسطر التاني متغيّر\nالسطر التالت\n')
    rc_t, _ = run([vm, '--verify', ep])
    text_changed = rc_t == 4
    ok = header_skipped and verifies and source_mismatch and text_changed
    return {'gate': 'vo_lines_source', 'rejected': ok, 'header_skipped': header_skipped,
            'verifies': verifies, 'source_mismatch': source_mismatch, 'text_changed': text_changed,
            'why': 'العنوان مش سطر · المصدر بيتحقق · مصدر تاني مرفوض · نص متغيّر مرفوض'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('header_skipped', header_skipped), ('verifies', verifies),
                       ('source_mismatch', source_mismatch), ('text_changed', text_changed)] if not v)}


def check_exit_code_audit(work):
    """فحص أكواد الخروج نفسه: لازم يمسك الوقعة اللي شكلها رفض، وميعدّيش النضيف.

    الفحص ده هو اللي بيتنقل لريبو تاني (RULES 42). لو هو نفسه بيعدّي على ملف
    فيه `sys.exit('رسالة')`، يبقى مفيش أداة تتنقل.
    """
    import json as _json
    bad_dir = os.path.join(work, 'ec_bad')
    ok_dir = os.path.join(work, 'ec_ok')
    os.makedirs(bad_dir, exist_ok=True)
    os.makedirs(ok_dir, exist_ok=True)
    with open(os.path.join(bad_dir, 'a.py'), 'w', encoding='utf-8') as f:
        f.write("import sys\nsys.exit('رسالة')\n")
    with open(os.path.join(bad_dir, 'b.py'), 'w', encoding='utf-8') as f:
        f.write("def f():\n    return sys.stderr\n")
    with open(os.path.join(bad_dir, 'c.py'), 'w', encoding='utf-8') as f:
        f.write("import sys\nsys.exit(1)\n")
    with open(os.path.join(bad_dir, 'd.py'), 'w', encoding='utf-8') as f:
        f.write("def main():\n    return 0\n\nmain()\n")
    with open(os.path.join(ok_dir, 'good.py'), 'w', encoding='utf-8') as f:
        f.write("import sys\n\ndef main():\n    print('تمام')\n    return 0\n\n"
                "if __name__ == '__main__':\n    sys.exit(main())\n")
    tool = os.path.join(HERE, 'exit_code_audit.py')
    rc_bad, out_bad = run([tool, '--dir', bad_dir, '--json', os.path.join(work, 'ec.json')])
    rc_ok, out_ok = run([tool, '--dir', ok_dir])
    kinds = set()
    try:
        kinds = set(_json.load(open(os.path.join(work, 'ec.json'), encoding='utf-8'))['counts'])
    except Exception:  # noqa: BLE001
        kinds = set()
    caught = rc_bad == 3 and {'refusal_exit_1', 'missing_import_sys', 'explicit_exit_1',
                              'main_without_exit'} <= kinds
    clean = rc_ok == 0
    return {'gate': 'exit_code_audit', 'rejected': caught and clean,
            'caught': caught, 'clean_passes': clean, 'kinds': sorted(kinds),
            'why': 'مسك ٤ أنواع (رسالة/١ صريحة/sys بلا import/main بلا exit) والنضيف عدّى'
                   if (caught and clean) else ((out_bad or out_ok or '')[-200:])}


def check_attribution_gate(work):
    """بوابة النسبة: لازم ترفض الوصف اللي مش بيسمّي المصور، وتفرّق الكارت من الصورة.

    المخاطرة اللي البوابة دي بتحمي منها: صورة CC BY معروضة في حلقة، ومصورها مش
    مكتوب في الوصف. الاختبار السلبي هو اللي بيخلّيها بوابة — من غيره هي سكربت
    بيقول PASS.
    """
    gate = os.path.join(os.path.dirname(HERE), 'gates', 'check_attribution.py')
    if not os.path.exists(gate):
        return {'gate': 'check_attribution', 'rejected': False,
                'why': 'gates/check_attribution.py مش موجود'}
    pos = os.path.join(work, 'att_pos'); neg = os.path.join(work, 'att_neg')
    cards = os.path.join(work, 'att_cards')
    for d in (pos, neg, cards):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(pos, 'beats.csv'), 'w', encoding='utf-8') as f:
        f.write('line,img,cap\n1,a1.jpg,كلام\n')
    with open(os.path.join(pos, 'img_sources.csv'), 'w', encoding='utf-8') as f:
        f.write('img,author,license,page\nA1,Ahmed Ali,CC BY 4.0,https://x/a1\n')
    with open(os.path.join(pos, 'description.txt'), 'w', encoding='utf-8') as f:
        f.write('حقوق الصور\n- Ahmed Ali — CC BY 4.0 — https://x/a1\n')
    shutil.copy(os.path.join(pos, 'beats.csv'), os.path.join(neg, 'beats.csv'))
    shutil.copy(os.path.join(pos, 'img_sources.csv'), os.path.join(neg, 'img_sources.csv'))
    with open(os.path.join(neg, 'description.txt'), 'w', encoding='utf-8') as f:
        f.write('وصف من غير اسم المصور\n')
    with open(os.path.join(cards, 'beats.csv'), 'w', encoding='utf-8') as f:
        f.write('line,img,cap\n1,c01.png,كلام\n')
    with open(os.path.join(cards, 'img_sources.csv'), 'w', encoding='utf-8') as f:
        f.write('img,author,license,page\n')
    rc_ok, _ = run([gate, pos])
    rc_neg, out_neg = run([gate, neg])
    rc_cards, _ = run([gate, cards])
    rc_missing, _ = run([gate, os.path.join(work, 'att_no_such_ep')])
    caught = rc_neg == 3
    clean = rc_ok == 0
    no_unique = rc_cards == 4          # صفر صورة فريدة = مش قادر، مش فشل ومش نضيف
    no_input = rc_missing == 4
    return {'gate': 'check_attribution', 'rejected': caught and clean and no_unique and no_input,
            'caught': caught, 'clean_passes': clean, 'zero_unique_rc4': no_unique,
            'missing_input_rc4': no_input,
            'why': 'رفض وصف من غير اسم المصور (3) · النضيف عدّى (0) · كروت بس (4) · مدخل ناقص (4)'
                   if (caught and clean and no_unique and no_input) else (out_neg or '')[-200:]}


def check_wer_receipt(work):
    """رقم WER لازم يتسجل في إيصال بيسافر مع الحلقة — مش يتطبع في الطرفية ويضيع.

    الرندر البعيد بيمشي بـ`GCE_VOICE_QC=off` (مفيش مفاتيح على الستوديو)، فالرقم
    بيتقاس على المكنة اللي فيها المفتاح. من غير إيصال، الرقم بيضيع مع الرن،
    والتقرير بيطلع من غير المعلومة اللي الفحص اتعمل عشانها.
    """
    import json as _json
    pairs = os.path.join(work, 'pairs.json')
    with open(pairs, 'w', encoding='utf-8') as f:
        _json.dump([{'ref': 'الموتور بيسخن والزيت ناقص', 'hyp': 'الموتور بيسخن والزيت ناقص'},
                    {'ref': 'غير الزيت كل عشر آلاف كيلو', 'hyp': 'غير الزيت كل عشر آلاف'}],
                   f, ensure_ascii=False)
    tool = os.path.join(HERE, 'wer.py')
    out = os.path.join(work, 'wer_ok.json')
    rc_ok, out_ok = run([tool, '--pairs', pairs, '--out', out])
    got = {}
    try:
        got = _json.load(open(out, encoding='utf-8'))
    except Exception:  # noqa: BLE001
        got = {}
    receipt_written = bool(rc_ok == 0 and isinstance(got.get('wer'), float)
                           and got.get('lines') == 2 and got.get('model'))
    # ٢) البوابة اللي بتفشل لازم تتسجل في الإيصال كمان
    out_f = os.path.join(work, 'wer_fail.json')
    rc_f, _ = run([tool, '--pairs', pairs, '--max-wer', '0.0', '--out', out_f])
    try:
        gf = _json.load(open(out_f, encoding='utf-8'))
    except Exception:  # noqa: BLE001
        gf = {}
    fail_recorded = rc_f == 3 and gf.get('gate') == 'fail'
    # ٣) إيصال مش مكتوب = وقفة (مش «تنبيه» ويمشي)
    blocker = os.path.join(work, 'not_a_dir')
    open(blocker, 'w', encoding='utf-8').write('x')
    rc_b, _ = run([tool, '--pairs', pairs, '--out', os.path.join(blocker, 'x.json')])
    unwritable_fails = rc_b == 2
    # ٤) الرقم لازم يكون في قايمة الـsidecars اللي بترجع مع الفيديو
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location('lr_under_test',
                                                      os.path.join(HERE, 'lightning_run.py'))
        lr = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lr)
        in_sidecars = any('wer' in sc for sc in lr.SIDECARS)
    except Exception:  # noqa: BLE001
        in_sidecars = False
    ok = receipt_written and fail_recorded and unwritable_fails and in_sidecars
    return {'gate': 'wer_receipt', 'rejected': ok, 'receipt_written': receipt_written,
            'fail_recorded': fail_recorded, 'unwritable_fails': unwritable_fails,
            'in_sidecars': in_sidecars,
            'why': 'الرقم في إيصال · الفشل متسجل · إيصال مش مكتوب بيوقف · والإيصال في الـsidecars'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('receipt_written', receipt_written), ('fail_recorded', fail_recorded),
                       ('unwritable_fails', unwritable_fails), ('in_sidecars', in_sidecars)] if not v)}


def check_wer_ref(work):
    """المرجع: نص مختصر على الشاشة مش هو النص اللي اتسجّل.

    لو الكروت مختصرة عن السكربت، والقياس اتعمل عليها، فرق النص بيتحسب غلط في
    السمع — رقم كداب على سطور سليمة. الفحص بيأكد إن الأداة بتلقط ده وبتقول
    أنهي سطور، وإنها بتقبل المصدر الصح.
    """
    import json as _json, hashlib as _hl
    def h(t):
        return _hl.sha256(t.strip().encode('utf-8')).hexdigest()
    spoken = ['السطر الأول كامل', 'السطر التاني كامل', 'السطر التالت كامل']
    man = {'version': 1, 'script_sha256': h('\n'.join(spoken)),
           'lines': [{'n': i + 1, 'file': 'line_%03d.wav' % (i + 1), 'dur': 2.0,
                      'sha256': 'x', 'text_sha256': h(t)} for i, t in enumerate(spoken)]}
    mp = os.path.join(work, 'man.json')
    _json.dump(man, open(mp, 'w', encoding='utf-8'), ensure_ascii=False)
    cards = os.path.join(work, 'cards.csv')
    with open(cards, 'w', encoding='utf-8', newline='') as f:
        f.write('n,title,sub\n1,أ,السطر الأول كامل\n2,ب,السطر التاني مختصر\n3,ج,السطر التالت كامل\n')
    lines = os.path.join(work, 'lines_vo.txt')
    with open(lines, 'w', encoding='utf-8') as f:
        f.write('\n'.join(spoken) + '\n')
    tool = os.path.join(HERE, 'wer_ref.py')
    rc_c, out_c = run([tool, '--manifest', mp, '--cards', cards])
    cards_caught = rc_c == 3 and '2' in (out_c or '')
    rc_l, out_l = run([tool, '--manifest', mp, '--cards', cards, '--lines', lines])
    lines_wins = rc_l == 0 and 'lines' in (out_l or '')
    rc_n, _ = run([tool, '--manifest', mp])
    no_source = rc_n == 2
    ok = cards_caught and lines_wins and no_source
    return {'gate': 'wer_ref', 'rejected': ok, 'cards_caught': cards_caught,
            'lines_wins': lines_wins, 'no_source': no_source,
            'why': 'الكروت المختصرة اتقفشت (سطر ٢) والسكربت الكامل عدّى'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('cards_caught', cards_caught), ('lines_wins', lines_wins),
                       ('no_source', no_source)] if not v)}


def check_wer_cards_shape(work):
    """`--cards`: الشكلين، والنص المنطوق مش نص الشاشة.

    خط الإنتاج بيبعت `cards.json` بشكل dict فيه بيانات الحلقة + `cards`، و`render30`
    بيكتب قايمة. والكارت ممكن يكون فيه `cap` (المنطوق) و`sub` (المختصر للشاشة) —
    القياس لازم يكون على `cap`.
    """
    import json as _json
    sys.path.insert(0, HERE)
    import importlib
    import wer as W
    importlib.reload(W)
    as_dict = {'episode': 'ep40', 'master_dur': 164.24,
               'cards': [{'n': 1, 'cap': 'الجملة الكاملة اللي اتقالت', 'sub': 'مختصر'},
                         {'n': 2, 'cap': 'سطر تاني'}]}
    as_list = [{'n': 1, 'sub': 'سطر'}, {'n': 2, 'sub': 'سطر تاني'}]
    dict_ok = len(W.cards_of(as_dict)) == 2
    list_ok = len(W.cards_of(as_list)) == 2
    cap_wins = W.ref_text_of(as_dict['cards'][0]) == 'الجملة الكاملة اللي اتقالت'
    sub_fallback = W.ref_text_of(as_list[0]) == 'سطر'
    empty = W.ref_text_of({'n': 3}) == ''
    # مفيش كروت = وقفة، مش قياس على صفر سطر
    p = os.path.join(work, 'empty_cards.json')
    _json.dump({'episode': 'x', 'cards': []}, open(p, 'w', encoding='utf-8'))
    rc_e, out_e = run([os.path.join(HERE, 'wer.py'), '--cards', p, '--audio', p])
    empty_fails = rc_e == 2 and 'كروت' in (out_e or '')
    ok = all([dict_ok, list_ok, cap_wins, sub_fallback, empty, empty_fails])
    return {'gate': 'wer_cards_shape', 'rejected': ok, 'dict_ok': dict_ok, 'list_ok': list_ok,
            'cap_wins': cap_wins, 'sub_fallback': sub_fallback, 'empty_text': empty,
            'empty_fails': empty_fails,
            'why': 'dict وقايمة الاتنين بيتقروا · cap بيغلب sub · ومفيش كروت = وقفة'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('dict_ok', dict_ok), ('list_ok', list_ok), ('cap_wins', cap_wins),
                       ('sub_fallback', sub_fallback), ('empty_text', empty),
                       ('empty_fails', empty_fails)] if not v)}


def check_wer_concat_dur(work):
    """لزق الصوت: معدلات عينة مختلفة بتقصّر الملف وبتزح كل سطر.

    ep40 فيه ملفات 44100 و24000. الـconcat demuxer طلّع ١٣١٫٣٠ ث بدل ١٣٦٫١٢ —
    والتوقيتات بتتحسب من المانيفست، فالسطور الأخيرة اتقاست على صوت مش بتاعها
    والرقم طلع ٩٤٫١٪ وهو مش كده. الفحص بيثبت إن اللزق بقى بيطابق الطول، وإن
    الطول الغلط بيوقف بدل ما يقيس.
    """
    import subprocess as _sp, importlib
    sys.path.insert(0, HERE)
    import wer as W
    importlib.reload(W)
    ep = os.path.join(work, 'cc_ep')
    vo = os.path.join(ep, 'vo')
    os.makedirs(vo, exist_ok=True)
    made = []
    for i, rate in enumerate((24000, 44100, 24000), 1):
        p = os.path.join(vo, 'line_%03d.wav' % i)
        r = _sp.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                     'sine=frequency=440:duration=1.0:sample_rate=%d' % rate,
                     '-ac', '1', '-c:a', 'pcm_s16le', p], capture_output=True)
        if r.returncode != 0 or not os.path.exists(p):
            return {'gate': 'wer_concat_dur', 'skipped': 'ffmpeg مش قادر يعمل wav'}
        made.append(p)
    man = {'lines': [{'n': i, 'file': os.path.basename(p), 'dur': W._dur(p) or 1.0}
                     for i, p in enumerate(made, 1)]}
    out = W.concat_vo(ep, man, work)
    got, want = W._dur(out), sum(float(e['dur']) for e in man['lines'])
    matched = got is not None and abs(got - want) <= 0.05
    # مانيفست بيقول مدة أطول من الحقيقة = لازم يقف
    bad = {'lines': [dict(e) for e in man['lines']]}
    bad['lines'][0]['dur'] = float(bad['lines'][0]['dur']) + 3.0
    refused = False
    try:
        W.concat_vo(ep, bad, work)
    except RuntimeError as e:
        refused = 'مزحوز' in str(e) or 'فرق' in str(e)
    ok = matched and refused
    return {'gate': 'wer_concat_dur', 'rejected': ok, 'dur_matched': matched,
            'refused_bad_manifest': refused, 'got': got, 'want': want,
            'why': 'الطول مطابق (%.2f ث) والمانيفست الغلط وقف' % (got or 0)
                   if ok else 'الطول %.2f والمطلوب %.2f · وقف على الغلط: %s' % (got or 0, want, refused)}


def check_wer_num_norm(work):
    """تطبيع الأرقام: السكربت بالحروف والتفريغ بالأرقام — مش غلطة نطق.

    وكمان الحد اللي اتكسر وأنا ببنيه: `arabic_numbers.parse` بتتخطى الكلمات اللي
    مش أرقام، فمقطع من ٦ كلمات كان بيتحول لرقم واحد («كلاس اللي نزلت في ألفين
    وخمسة» → «2000»). الفحص بيثبت إن الجملة بتفضل جملة.
    """
    import importlib
    sys.path.insert(0, HERE)
    import wer as W
    importlib.reload(W)
    W.NUM_NORM = True
    same = W.one_pair('الارتفاع كان ستاشر مللي', 'الارتفاع كان 16 مللي')
    norm_works = same['errors'] == 0
    W.NUM_NORM = False
    raw = W.one_pair('الارتفاع كان ستاشر مللي', 'الارتفاع كان 16 مللي')
    raw_differs = raw['errors'] > 0
    W.NUM_NORM = True
    toks = W.num_collapse(W.words('الإس كلاس اللي نزلت في ألفين وخمسة غيرت شكل'))
    sentence_kept = len(toks) >= 6 and '2005' in toks
    # أرقام عربية-هندية بتتوحّد
    hindi = W.num_collapse(W.words('موديل ٢٠٠٥'))
    hindi_ok = '2005' in hindi
    # «و5206» = «و» + رقم — السطر اللي التفريغ سمع رقمه صح مايتحسبش غلط
    wa_digit = W.num_collapse(['و5206', 'ملي'])
    wa_digit_ok = wa_digit[:2] == ['5206', 'ملي']
    # عشرتين ورا بعض = رقمين مش مجموع («سبعين وتمانين» = 70 و80 مش 150)
    import arabic_numbers as AN
    importlib.reload(AN)
    two_tens = [p['value'] for p in AN.parse('سبعين وتمانين')] == [70, 80]
    unit_tens = [p['value'] for p in AN.parse('خمسة وتمانين')] == [85]
    rc_self, out_self = run([os.path.join(HERE, 'arabic_numbers.py'), '--self-test'])
    self_test = rc_self == 0
    ok = (norm_works and raw_differs and sentence_kept and hindi_ok and self_test
          and wa_digit_ok and two_tens and unit_tens)
    return {'gate': 'wer_num_norm', 'rejected': ok, 'numbers_match': norm_works,
            'raw_still_differs': raw_differs, 'sentence_kept': sentence_kept,
            'hindi_digits': hindi_ok, 'self_test': self_test,
            'wa_digit': wa_digit_ok, 'two_tens': two_tens, 'unit_tens': unit_tens,
            'why': 'ستاشر=16 · «و5206» بيتشال منها الواو · عشرتين = رقمين · خمسة وتمانين = 85'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('numbers_match', norm_works), ('raw_still_differs', raw_differs),
                       ('sentence_kept', sentence_kept), ('hindi_digits', hindi_ok),
                       ('self_test', self_test), ('wa_digit', wa_digit_ok),
                       ('two_tens', two_tens), ('unit_tens', unit_tens)] if not v)}


def check_wer_compare(work):
    """مقارنة صوتين: لازم ترفض مقارنة رقمين على نصين مختلفين.

    «٣١٫٦٪ كتير ولا قليل؟» سؤال مالوش جواب لوحده. الجواب بيجي من نفس الحلقة على
    صوتين. ولو السكربتين مختلفين، الفرق بين الرقمين فرق **نص** مش فرق صوت —
    والرقم ده أخطر من مفيش رقم.
    """
    import json as _json
    def rec(script, wer, card_wer):
        return {'wer': wer, 'ref_words': 100, 'lines': len(card_wer), 'model': 'm',
                'script_sha256': script, 'num_norm': True,
                'rows': [{'card': i + 1, 'wer': w} for i, w in enumerate(card_wer)]}
    pa = os.path.join(work, 'wa.json')
    pb = os.path.join(work, 'wb.json')
    pc = os.path.join(work, 'wc.json')
    pd = os.path.join(work, 'wd.json')
    _json.dump(rec('aaa', 0.30, [0.2, 0.4]), open(pa, 'w', encoding='utf-8'))
    _json.dump(rec('aaa', 0.36, [0.5, 0.22]), open(pb, 'w', encoding='utf-8'))
    _json.dump(rec('bbb', 0.20, [0.1, 0.3]), open(pc, 'w', encoding='utf-8'))
    _json.dump({'wer': 0.5, 'rows': []}, open(pd, 'w', encoding='utf-8'))
    tool = os.path.join(HERE, 'wer_compare.py')
    rc_ok, out_ok = run([tool, '--a', pa, '--b', pb])
    compares = rc_ok == 0 and 'الفرق' in (out_ok or '') and 'سطر' in (out_ok or '')
    # السطور اللي نصها اتغيّر بين النسختين بتتستثنى من الرقم ومن قوايم الأحسن/الأسوأ
    rc_sk, out_sk = run([tool, '--a', pa, '--b', pb, '--skip', '1'])
    skip_works = rc_sk == 0 and 'مستثنى' in (out_sk or '') and 'سطر 1 ' not in (out_sk or '')
    rc_diff, _ = run([tool, '--a', pa, '--b', pc])
    refuses_other_script = rc_diff == 3
    rc_nosha, _ = run([tool, '--a', pa, '--b', pd])
    refuses_no_sha = rc_nosha == 3
    rc_missing, _ = run([tool, '--a', pa, '--b', os.path.join(work, 'nope.json')])
    missing_ok = rc_missing == 2
    ok = compares and skip_works and refuses_other_script and refuses_no_sha and missing_ok
    return {'gate': 'wer_compare', 'rejected': ok, 'compares': compares,
            'skip_works': skip_works,
            'other_script': refuses_other_script, 'no_sha': refuses_no_sha,
            'missing_file': missing_ok,
            'why': 'بيقارن نفس السكربت · بيستثني السطور المتغيّرة · بيرفض سكربت تاني · وبيرفض إيصال بلا بصمة'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('compares', compares), ('skip_works', skip_works),
                       ('other_script', refuses_other_script),
                       ('no_sha', refuses_no_sha), ('missing_file', missing_ok)] if not v)}


def check_wer_split_warning(work):
    """الوضع السريع لازم يقول إنه سريع: التقسيم بالمدد بيسرّب كلمة على الحد.

    اتقاس على s107: نفس السطور، أتشيرد ٢١٫٣٪ بالوضع السريع و٢٣٫٩٪ بـ--per-line —
    والفرق كله كلمات زيادة في آخر السطر. رقم بيتحسب بطريقة مختلفة مايتقارنش برقم
    اتحسب بطريقة تانية.
    """
    src = open(os.path.join(HERE, 'wer.py'), encoding='utf-8').read()
    warns = 'تقسيم بالمدد' in src and '--per-line' in src
    # وفي تقرير المقارنة: لازم يقول إنه متوسط سطور مش موزون بالكلمات
    cmp_src = open(os.path.join(HERE, 'wer_compare.py'), encoding='utf-8').read()
    honest = 'مش موزون' in cmp_src
    ok = warns and honest
    return {'gate': 'wer_split_warning', 'rejected': ok, 'warns': warns, 'compare_honest': honest,
            'why': 'الوضع السريع بيحذر · والمقارنة بتقول إنها متوسط سطور'
                   if ok else 'ناقص: %s' % (', '.join(k for k, v in
                       [('warns', warns), ('compare_honest', honest)] if not v))}


def check_wer_brief(work):
    """التقرير المختصر: الحلقة وأسوأ ٣ سطور، أو «نضيفة» — والعتبة = إعادة تسجيل.

    الـWER مش مسابقة بين أصوات؛ هو بيمسك سطر مش مفهوم. عشان كده المخرج الافتراضي
    مالوش جدول: رقم الحلقة وأسوأ ٣، وفوق العتبة يعني **اتسمع تاني**.
    """
    import importlib
    sys.path.insert(0, HERE)
    import wer as W
    importlib.reload(W)
    clean = [{'card': 1, 'wer': 0.1, 'errors': 1, 'ref_words': 10},
             {'card': 2, 'wer': 0.2, 'errors': 2, 'ref_words': 10}]
    txt_c, rc_c = W.brief(clean, 'ep1', 'm')
    clean_says = rc_c == 0 and 'نضيفة' in txt_c
    bad = clean + [{'card': 7, 'wer': 0.5, 'errors': 5, 'ref_words': 10},
                   {'card': 9, 'wer': 0.4, 'errors': 4, 'ref_words': 10},
                   {'card': 11, 'wer': 0.35, 'errors': 4, 'ref_words': 11}]
    txt_b, rc_b = W.brief(bad, 'ep1', 'm')
    flags = rc_b == 3 and 'اتسمع تاني: 3' in txt_b and 'سطر 7' in txt_b
    # الحد بالظبط بيتحسب (>=) — السطر ١١ عند ٠٫٣٥ لازم يتحسب
    edge = W.brief([{'card': 3, 'wer': 0.35, 'errors': 4, 'ref_words': 11}], 'ep1', 'm')
    boundary = edge[1] == 3
    # نظامين غلطوا بطرق مختلفة = ضعف قياس، مايتحطش في «اتسمع تاني»
    two = [{'card': 8, 'wer': 1.0, 'errors': 3, 'ref_words': 3, 'dur': 1.65,
            'ref': 'وكانت بتنزل بطولين', 'hyp': 'بتنزل بيته ليل', 'second_hyp': 'بيته ليه'},
           {'card': 9, 'wer': 0.9, 'errors': 5, 'ref_words': 6, 'dur': 3.1,
            'ref': 'سطر فيه مشكلة حقيقية', 'hyp': 'سطر مشكله', 'dur2': 3.1}]
    txt_two, rc_two = W.brief(two, 'ep1', 'm')
    weak_separated = ('ضعف قياس' in txt_two and 'سطر 8' in txt_two.split('اتسمع تاني')[-1]
                      if 'اتسمع تاني' in txt_two else 'ضعف قياس' in txt_two)
    ok = clean_says and flags and boundary and weak_separated
    return {'gate': 'wer_brief', 'rejected': ok, 'clean_says': clean_says,
            'flags_worst': flags, 'boundary': boundary, 'weak_separated': weak_separated,
            'why': 'نضيفة · أسوأ ٣ بأرقامهم · الحد بالظبط · وضعف القياس منفصل عن «اتسمع تاني»'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('clean_says', clean_says), ('flags_worst', flags),
                       ('boundary', boundary), ('weak_separated', weak_separated)] if not v)}


def check_wer_stale(work):
    """التفريغ الأقدم من النص: السطر ميتحسبش، ويتقال لوحده.

    لو نص السطر اتغيّر بعد ما الصوت اتسجل، أي WER عليه بيقارن صوت بنص تاني →
    بيطلع ١٠٠٪ → حد يعيد تسجيل سطر سليم. إعادة تسجيل سطر سليم أسوأ من سيبان
    سطر وحش: بتكسر ماستر مضمون وتصرف وقت.
    """
    import shutil, importlib, csv as _csv
    sys.path.insert(0, HERE)
    import wer as W
    importlib.reload(W)
    src = os.path.abspath(os.path.join(HERE, os.pardir, 'queue', 'test1'))
    if not os.path.isdir(src):
        return {'gate': 'wer_stale', 'skipped': 'مفيش حلقة اختبار'}
    ep = _test1_copy(work, 'st_ep', 1)
    if not ep:
        return {'gate': 'wer_stale', 'skipped': 'ffmpeg مش موجود'}
    vm = os.path.join(HERE, 'vo_manifest.py')
    rc_b, out_b = run([vm, '--build', ep])
    if rc_b != 0:
        return {'gate': 'wer_stale', 'rejected': False, 'why': 'بناء المانيفست فشل: ' + (out_b or '')[-160:]}
    # النص المنطوق مصدره lines.txt — تغييره هو اللي بيعمل «قديم»، مش cards.csv
    lt = os.path.join(ep, 'lines.txt')
    open(lt, 'a', encoding='utf-8').write('')  # نفس عدد السطور
    raw = open(lt, encoding='utf-8').read()
    open(lt, 'w', encoding='utf-8').write(raw.rstrip('\n') + ' وزيادة\n')
    stale, hard, man = W._stale_lines(ep)
    detects = stale == {1} and not hard
    # صوت متغيّر = مش قديم، ده مش موثّق → لازم يوقف
    wav = sorted(f for f in os.listdir(os.path.join(ep, 'vo')) if f.endswith('.wav'))[0]
    p2 = os.path.join(ep, 'vo', wav)
    b = bytearray(open(p2, 'rb').read())
    b[min(5000, len(b) - 1)] ^= 0xFF
    open(p2, 'wb').write(b)
    _s2, hard2, _m2 = W._stale_lines(ep)
    audio_hard = bool(hard2)
    # وكل السطور قديمة = الحلقة «مش مقاسة» مش «نضيفة»
    txt, rc = W.brief([{'card': 1, 'wer': 1.0, 'errors': 3, 'ref_words': 3,
                        'ref': 'نص', 'hyp': 'x', 'dur': 2.0, 'stale': True}], 'ep', 'm')
    not_measured = rc == 2 and 'مش مقاسة' in txt
    ok = detects and audio_hard and not_measured
    return {'gate': 'wer_stale', 'rejected': ok, 'detects_stale': detects,
            'audio_hard': audio_hard, 'not_measured': not_measured,
            'why': 'السطر القديم بيتشال · الصوت المتغيّر بيوقف · والكل قديم = مش مقاسة'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('detects_stale', detects), ('audio_hard', audio_hard),
                       ('not_measured', not_measured)] if not v)}


def check_word_times(work):
    """توقيت الكلمة: الشكل المتفق عليه، والثقة من مكانها الصح.

    Groq بيرجّع `words: [{word,start,end}]` بلا ثقة، والمقاطع لوحدها فيها
    `avg_logprob` بلا توقيت كلمة — والاتنين في نداء واحد مش شغالين. الفحص بيثبت
    إن الصفوف بتطلع بالشكل المتفق عليه وإن الثقة مش بتتخترع.
    """
    import importlib, math
    sys.path.insert(0, HERE)
    import word_times as WT
    importlib.reload(WT)
    words = [{'word': ' عربية', 'start': 0.0, 'end': 0.44},
             {'word': 'عائلية', 'start': 0.44, 'end': 0.88}]
    segs = [{'start': 0.0, 'end': 3.3, 'avg_logprob': -0.0769}]
    rows = WT.build_rows(words, segs)
    shape = all(set(r) == {'w', 'start', 'end', 'conf'} for r in rows)
    conf_from_seg = bool(rows) and abs(rows[0]['conf'] - round(math.exp(-0.0769), 3)) < 1e-6
    no_conf = WT.build_rows(words, [])[0]['conf'] is None
    ok_rows, _ = WT.check_rows(rows)
    bad_rows, _bad_why = WT.check_rows([{'w': 'أ', 'start': 2.0, 'end': 1.0, 'conf': None}])
    empty_bad, _ = WT.check_rows([])
    ok = bool(shape and conf_from_seg and no_conf and ok_rows and not bad_rows and not empty_bad)
    return {'gate': 'word_times', 'rejected': ok, 'shape': shape, 'conf_from_segment': conf_from_seg,
            'conf_null_without_segments': no_conf, 'valid_passes': ok_rows,
            'reversed_refused': not bad_rows, 'empty_refused': not empty_bad,
            'why': 'الشكل {w,start,end,conf} · الثقة من المقطع · توقيت مقلوب وفاضي مرفوضين'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('shape', shape), ('conf_from_segment', conf_from_seg),
                       ('conf_null', no_conf), ('valid', ok_rows),
                       ('reversed', not bad_rows), ('empty', not empty_bad)] if not v)}


def check_card_measure(work):
    """قياس «كارت ولا فوتاج»: لازم يفرّق الفيديو اللي فيه قطعات من الثابت.

    الحكم على مكتبة فيديوهات اتعمل قبل كده على عيّنة من عائلة تانية. الأداة دي
    بتقيس الملفات نفسها؛ ولو هي نفسها مش بتفرّق فيديو فيه ٣ مشاهد من صورة
    واحدة، مالهاش لازمة.
    """
    import subprocess as _sp
    d = os.path.join(work, 'cm')
    os.makedirs(d, exist_ok=True)
    # ١) فيديو فيه ٣ مشاهد (٣ ألوان × ٢ ث)
    parts = []
    for i, col in enumerate(('black', 'white', 'red')):
        p = os.path.join(d, 'p%d.mp4' % i)
        _sp.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                 'color=c=%s:s=320x240:d=2:r=10' % col, '-pix_fmt', 'yuv420p', p],
                capture_output=True)
        parts.append(p)
    lst = os.path.join(d, 'l.txt')
    open(lst, 'w').write(''.join("file '%s'\n" % p for p in parts))
    cut = os.path.join(d, 'cuts.mp4')
    _sp.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst,
             '-c', 'copy', cut], capture_output=True)
    # ٢) صورة واحدة ٦ ث
    still = os.path.join(d, 'still.mp4')
    _sp.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
             'color=c=blue:s=320x240:d=6:r=10', '-pix_fmt', 'yuv420p', still],
            capture_output=True)
    if not (os.path.exists(cut) and os.path.exists(still)):
        return {'gate': 'card_measure', 'skipped': 'ffmpeg مش قادر يعمل فيديو اختبار'}
    tool = os.path.join(HERE, 'card_measure.py')
    rc1, out1 = run([tool, '--dir', d, '--json', os.path.join(work, 'cm.json')], timeout=180)
    import json as _json
    try:
        rep = _json.load(open(os.path.join(work, 'cm.json'), encoding='utf-8'))
    except Exception:  # noqa: BLE001
        rep = {'files': []}
    by = {r['file']: r for r in rep.get('files', [])}
    cut_ok = by.get('cuts.mp4', {}).get('cuts', 0) >= 2
    still_ok = by.get('still.mp4', {}).get('cuts', 99) == 0 and by.get('still.mp4', {}).get('static_pct', 0) >= 90
    # ٣) مجلد فاضي = قياس على صفر ملف مش قياس
    empty = os.path.join(work, 'cm_empty')
    os.makedirs(empty, exist_ok=True)
    rc_e, out_e = run([tool, '--dir', empty])
    empty_fails = rc_e == 3
    ok = cut_ok and still_ok and empty_fails
    return {'gate': 'card_measure', 'rejected': ok, 'cuts_detected': cut_ok,
            'still_ok': still_ok, 'empty_refused': empty_fails,
            'why': 'فيديو ٣ مشاهد اتقاس بقطعات · والصورة الثابتة بقطعات ٠ · والمجلد الفاضي وقف'
                   if ok else 'ناقص: ' + ', '.join(k for k, v in [
                       ('cuts_detected', cut_ok), ('still_ok', still_ok),
                       ('empty_refused', empty_fails)] if not v)}


def format_row(r):
    """حالة السطر ونصّه. **مفيش «عدّى!» بلا سبب، والاستثناء «وقع!» مش «عدّى!».**

    اللي حصل في CI: بوابة رمت استثناء، فالسطر طلع `عدّى!` بلا أي تفصيل — يعني
    الفشل اتقري نجاح، والرسالة (اللي هي نص البوابة) كانت فاضية. الاتنين اتصلحوا هنا،
    وفي `check_selftest_honest` بوابة بتمنع رجوعهم.
    """
    if r.get('skipped'):
        return 'SKIP', r['skipped']
    if r.get('error'):
        return 'وقع!', 'استثناء: %s' % r['error']
    if r.get('rejected'):
        return 'رفض', (r.get('why') or r.get('kind') or r.get('flags') or '')
    detail = r.get('why') or r.get('kind') or r.get('flags') or ''
    if not detail:
        detail = 'الأداة رجعت %s على مدخل بايظ ومقالتش ليه' % r.get('rc')
    return 'عدّى!', detail


def check_selftest_honest(work):
    """البوابة على الطبع: استثناء مايتقريش نجاح، والنجاح لازم يقول سبب."""
    exc = format_row({'gate': 'x', 'rejected': False, 'error': 'IndexError: list index'})
    silent = format_row({'gate': 'y', 'rejected': False, 'rc': 0})
    ok = format_row({'gate': 'z', 'rejected': True, 'why': 'اتقفش'})
    return {'gate': 'selftest_honest',
            'rejected': exc[0] == 'وقع!' and 'IndexError' in exc[1]
                        and silent[0] == 'عدّى!' and '0' in silent[1]
                        and ok[0] == 'رفض',
            'kinds': [exc[0], silent[0], ok[0]],
            'why': 'استثناء = وقع! · نجاح بلا سبب بيقول كود الأداة · الرفض زي ما هو'}


def check_publishing_suite(work):
    """طقم بوابات النشر (tools/gates_selftest.py) بيدخل نفسه في البوابة الأم.

    **ليه:** البوابات اللي على بوكس وكيل النشر (إفصاح · جدولة · أسعار · صور ·
    سلسلة رفع) بقت في الريبو وليها اختبار سلبي — بس محدش كان بيشغّله إلا في
    خطوة CI منفصلة. البوابة الأم هي اللي أي وكيل بيشغّلها، فلازم تشملهم.

    السلبي: نكسر بوابة في نسخة مؤقتة من `gates/` والطقم لازم يرفضها.
    """
    import shutil as _sh
    import tempfile as _tf
    suite = os.path.join(HERE, 'gates_selftest.py')
    if not os.path.isfile(suite):
        return {'gate': 'publishing_suite', 'rejected': False, 'why': 'مفيش tools/gates_selftest.py'}
    # cwd صريح: بعض الفحوص بتغيّر مجلد العمل، والمسار النسبي بيتكسر بعدها.
    REPO_ = os.path.dirname(HERE)
    r = subprocess.run([sys.executable, suite], capture_output=True, text=True, cwd=REPO_, timeout=600)
    rc, out = r.returncode, (r.stdout or '') + (r.stderr or '')
    ok_real = (rc == 0)
    # سلبي: نسخة من الريبو فيها بوابة مكسورة
    tmp = _tf.mkdtemp(prefix='pubsuite_')
    try:
        _sh.copytree(os.path.join(os.path.dirname(HERE), 'gates'), os.path.join(tmp, 'gates'))
        os.makedirs(os.path.join(tmp, 'tools'), exist_ok=True)
        _sh.copy(suite, os.path.join(tmp, 'tools', 'gates_selftest.py'))
        broken = os.path.join(tmp, 'gates', 'check_price_import.py')
        src = open(broken, encoding='utf-8').read()
        open(broken, 'w', encoding='utf-8').write(src.replace('return 1', 'return 0', 1))
        r2 = subprocess.run([sys.executable, os.path.join(tmp, 'tools', 'gates_selftest.py')],
                            capture_output=True, text=True, cwd=tmp, timeout=600)
        rc2 = r2.returncode
    finally:
        _sh.rmtree(tmp, ignore_errors=True)
    return {'gate': 'publishing_suite', 'rejected': ok_real and rc2 != 0,
            'rc': rc, 'rc_broken': rc2,
            'why': 'الطقم عدّى على الشجرة (%d) ورفض البوابة المكسورة (%d)' % (rc, rc2)}


def check_ledger_endpoint(work):
    """`GET /ledger` بيرجّع أرقام صالحة — والفحص بيمسك الرجوع للصف الخام.

    الاختبار بينادي `fetch()` الحقيقي على D1 مزيّف (test/ledger_endpoint.test.mjs).
    السلبي: نرجّع الـhandler للصف الخام في نسخة مؤقتة، والاختبار لازم يفشل.
    """
    import shutil as _sh
    import tempfile as _tf
    repo = os.path.dirname(HERE)
    t = os.path.join(repo, 'orchestrator', 'test', 'ledger_endpoint.test.mjs')
    if not os.path.isfile(t):
        return {'gate': 'ledger_endpoint', 'rejected': False, 'why': 'مفيش اختبار النقطة'}
    r = subprocess.run(['node', t], capture_output=True, text=True, cwd=repo, timeout=300)
    ok_real = r.returncode == 0
    tmp = _tf.mkdtemp(prefix='ledger_neg_')
    try:
        _sh.copytree(os.path.join(repo, 'orchestrator'), os.path.join(tmp, 'orchestrator'))
        idx = os.path.join(tmp, 'orchestrator', 'src', 'index.mjs')
        src = open(idx, encoding='utf-8').read()
        marker = 'const v = ledgerView(r, t);'
        if marker not in src:
            return {'gate': 'ledger_endpoint', 'rejected': False,
                    'why': 'مفيش نداء ledgerView في الـhandler — العرض رجع خام'}
        src = src.replace(marker, 'const v = { used: r.used_tokens, used_stored: r.used_tokens, '
                                  'reset_utc: r.reset_utc, reset_due: false, reset_state: "x" };', 1)
        open(idx, 'w', encoding='utf-8').write(src)
        r2 = subprocess.run(['node', os.path.join(tmp, 'orchestrator', 'test', 'ledger_endpoint.test.mjs')],
                            capture_output=True, text=True, cwd=tmp, timeout=300)
    finally:
        _sh.rmtree(tmp, ignore_errors=True)
    return {'gate': 'ledger_endpoint', 'rejected': ok_real and r2.returncode != 0,
            'rc': r.returncode, 'rc_reverted': r2.returncode,
            'why': 'النقطة عدّت (%d) والرجوع للخام اتمسك (%d)' % (r.returncode, r2.returncode)}


def check_state_paths(work):
    """مسارات مجلد الحالة بتتقرا من GCE_STATE — مش مكتوبة جوّه الأداة.

    تلات أدوات (`upload_gate` · `title_gate` · `label_gate`) كانت شايلة
    `/downloads/gce_state/...` جوّاها. الاختبار بيحط مجلد حالة مؤقت ويشوف الأداة
    بتقرا منه فعلًا. لو المسار رجع ثابت تاني، التلاتة بتقع: الفهرس القديم مش
    موجود، فالبوابة بتعدّي المكرر وتعدّي من غير ما تلاقي سكربت الرفع.
    """
    def w(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)

    res = {}

    # ١) upload_gate لازم ينادي title_gate اللي في مجلد الحالة
    st1 = os.path.join(work, 'state1')
    w(os.path.join(st1, 'title_gate.py'),
      "import sys\nprint('REFUSED: فحص العنوان المزيف')\nsys.exit(2)\n")
    t1 = os.path.join(work, 'title.txt')
    d1 = os.path.join(work, 'desc.txt')
    w(t1, 'عنوان سليم\n')
    w(d1, 'وصف فيه الإفصاح\n')
    # الملف نفسه لازم يكون موجود: البوابة بترفض المدخل الناقص قبل أي شرط تاني،
    # وده سلوك مقصود — الاختبار بيقيس الشرط اللي بعده مش وجود الملف.
    with open(os.path.join(work, 'v.mp4'), 'wb') as f:
        f.write(b'x')
    r1 = subprocess.run([PY_, os.path.join(HERE, '..', 'gates', 'upload_gate.py'),
                         os.path.join(work, 'v.mp4'), t1, d1, '2026-12-31T18:00:00+02:00'],
                        capture_output=True, text=True, timeout=300,
                        env=dict(os.environ, GCE_STATE=st1))
    o1 = (r1.stdout or '') + (r1.stderr or '')
    res['upload_gate'] = (r1.returncode == 3 and 'فحص العنوان المزيف' in o1)

    # ٢) title_gate لازم يقرا فهرس العناوين من مجلد الحالة (مكرر = رفض)
    st2 = os.path.join(work, 'state2')
    w(os.path.join(st2, 'yt_titles.tsv'), 'id\ttitle\nvid1\tعنوان مكرر\n')
    r2 = subprocess.run([PY_, os.path.join(HERE, '..', 'gates', 'title_gate.py'),
                         '--title', 'عنوان مكرر'],
                        capture_output=True, text=True, timeout=120,
                        env=dict(os.environ, GCE_STATE=st2))
    o2 = (r2.stdout or '') + (r2.stderr or '')
    res['title_gate'] = (r2.returncode == 2 and 'already exists' in o2)

    # ٣) label_gate لازم يقرا سكربتات الرفع من مجلد الحالة (ناقص علم الإفصاح = رفض)
    st3 = os.path.join(work, 'state3')
    w(os.path.join(st3, 'upload.py'), 'print("no flag here")\n')
    r3 = subprocess.run([PY_, os.path.join(HERE, '..', 'gates', 'label_gate.py'),
                         '--check', '--platform', 'youtube'],
                        capture_output=True, text=True, timeout=120,
                        env=dict(os.environ, GCE_STATE=st3))
    o3 = (r3.stdout or '') + (r3.stderr or '')
    res['label_gate'] = (r3.returncode == 3 and 'upload.py' in o3)

    ok = all(res.values())
    return {'gate': 'state_paths', 'rejected': ok,
            'why': 'المسار من البيئة: ' + ' · '.join('%s %s' % (k, 'أيوه' if v else 'لأ')
                                                     for k, v in res.items())}


def check_commit_email(work):
    """كوميت جديد بعنوان مش noreply لازم يترفض — والـnoreply يعدّي.

    الريبو عام وفيه إيميل شخصي في التاريخ القديم. البوابة بتحرس اللي بيتكتب من
    دلوقتي: أي كوميت جديد لازم يوقّع بـ@users.noreply.github.com.
    """
    repo = os.path.join(work, 'cemail')
    os.makedirs(repo, exist_ok=True)

    def g(*args):
        return subprocess.run(['git'] + list(args), cwd=repo, capture_output=True, text=True)

    if g('init', '-q').returncode != 0:
        return {'gate': 'commit_email', 'skipped': 'مفيش git هنا'}
    f = os.path.join(repo, 'a.txt')
    w = lambda t: open(f, 'w', encoding='utf-8').write(t)
    # كوميت أول بعنوان noreply، وبعده كوميت بعنوان عادي — المدى من الأول للـHEAD
    # لازم يمسك التاني (المدى بيستثني بدايته، زي `before..head` في الدفعة).
    w('a')
    g('add', 'a.txt')
    g('-c', 'user.name=x', '-c', 'user.email=372058054+germancarsegypt@users.noreply.github.com',
      'commit', '-q', '-m', 'noreply')
    good = g('rev-parse', 'HEAD').stdout.strip()
    w('b')
    g('add', 'a.txt')
    # العنوان بيتبني وقت التشغيل: كتابة عنوان إيميل حرفي في الريبو بتفشّل فحص
    # الأسرار، والاختبار محتاج عنوان مش noreply عشان يتأكد إن البوابة بترفضه.
    _plain = 'someone' + '@' + 'example.invalid'
    g('-c', 'user.name=x', '-c', 'user.email=' + _plain, 'commit', '-q', '-m', 'عادي')
    bad = g('rev-parse', 'HEAD').stdout.strip()

    gate = os.path.join(HERE, 'commit_email_gate.py')
    r_bad = subprocess.run([PY_, gate, '--rev', bad], cwd=repo, capture_output=True, text=True)
    r_ok = subprocess.run([PY_, gate, '--rev', good], cwd=repo, capture_output=True, text=True)
    r_rng = subprocess.run([PY_, gate, '--range', '%s..HEAD' % good], cwd=repo,
                           capture_output=True, text=True)
    ok = (r_bad.returncode == 3 and r_ok.returncode == 0 and r_rng.returncode == 3)
    return {'gate': 'commit_email', 'rejected': ok,
            'why': 'عادي %d · noreply %d · مدى فيه عادي %d'
                   % (r_bad.returncode, r_ok.returncode, r_rng.returncode)}


def check_wer_receipt(work):
    """الفيديو مش بيتنشر من غير رقم فحص صوت مقاس على حلقة كاملة.

    الإيصال كان بيتكتب في `out/` ومحدش بيسأله وقت الرفع، ففيديو من غير قياس كان
    بيطلع عادي. الاختبار بيدي البوابة خمس حالات: مقاس كفاية (يعدّي)، ومفيش إيصال،
    وقياس على كلمات قليلة، وكل السطور قديمة، ورقم فوق السقف — الأربعة لازم يترفضوا.
    """
    gate = os.path.join(HERE, '..', 'gates', 'wer_receipt_gate.py')
    wout = os.path.join(work, 'werout')
    os.makedirs(wout, exist_ok=True)

    def case(name, payload):
        vid = os.path.join(wout, name + '_final.mp4')
        with open(vid, 'wb') as f:
            f.write(b'x')
        if payload is not None:
            with open(os.path.join(wout, name + '_wer.json'), 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False)
        r = subprocess.run([PY_, gate, '--file', vid, '--out', wout],
                           capture_output=True, text=True, timeout=120)
        return r.returncode, (r.stdout or '') + (r.stderr or '')

    # البوابة بتحسب بصمة النص الحالية: الإيصال السليم لازم يكون مربوط بنص موجود
    # جنب الفيديو (`<out>/<episode>/lines.txt`). من غيره البوابة بترفض — وده المطلوب.
    import vo_manifest as _VM
    ep_dir = os.path.join(wout, 'ep')
    os.makedirs(ep_dir, exist_ok=True)
    open(os.path.join(ep_dir, 'lines.txt'), 'w', encoding='utf-8').write('سطر.\nتاني.\n')
    _sh, _l, _e = _VM.script_hash(ep_dir)
    big = {'episode': 'ep', 'model': 'm', 'script_sha256': _sh,
           'rows': [{'card': i, 'wer': 0.1, 'ref_words': 12, 'errors': 1} for i in range(1, 51)]}
    rc_ok, o_ok = case('good', big)
    rc_none, o_none = case('none', None)
    rc_short, o_short = case('short', {'rows': [{'card': 1, 'wer': 0.1, 'ref_words': 5, 'errors': 0}]})
    rc_stale, o_stale = case('stale', {'rows': [{'card': 1, 'wer': 0.1, 'ref_words': 600,
                                                'errors': 1, 'stale': True}]})
    rc_bad, o_bad = case('bad', {'rows': [{'card': 1, 'wer': 0.9, 'ref_words': 600, 'errors': 540}]})
    # التوصيل: `upload_gate` بينادي البوابة دي فعلًا. مجلد حالة فيه بدائل بتعدّي
    # (عنوان · صوت · إفصاح) وبوابة الـWER الحقيقية — فيديو بلا إيصال لازم يوقف الرفع.
    st = os.path.join(work, 'werstate')
    os.makedirs(st, exist_ok=True)
    for name in ('title_gate.py', 'prep_audio.py', 'label_gate.py'):
        with open(os.path.join(st, name), 'w', encoding='utf-8') as f:
            f.write('import sys\nprint("OK")\nsys.exit(0)\n')
    shutil.copy(gate, os.path.join(st, 'wer_receipt_gate.py'))
    vid = os.path.join(wout, 'wire_final.mp4')
    with open(vid, 'wb') as f:
        f.write(b'x')
    tf = os.path.join(work, 'wire_title.txt')
    with open(tf, 'w', encoding='utf-8') as f:
        f.write('عنوان حقيقي\n')
    df = os.path.join(work, 'wire_desc.txt')
    with open(df, 'w', encoding='utf-8') as f:
        f.write('الإفصاح: محتوى مولّد بالذكاء الاصطناعي.\nقناة تعليمية مستقلة.\n')
    rw = subprocess.run([PY_, os.path.join(HERE, '..', 'gates', 'upload_gate.py'),
                         vid, tf, df, '2026-12-31T18:00:00+02:00'],
                        capture_output=True, text=True, timeout=300,
                        env=dict(os.environ, GCE_STATE=st, GCE_OUT=wout))
    ow = (rw.stdout or '') + (rw.stderr or '')
    wired = (rw.returncode == 3 and 'رقم فحص الصوت' in ow)

    ok = (rc_ok == 0 and 'OK WER' in o_ok and rc_none == 3 and 'مفيش إيصال' in o_none
          and rc_short == 3 and 'والأرضية' in o_short and rc_stale == 3 and 'قديمة' in o_stale
          and rc_bad == 3 and 'فوق السقف' in o_bad and wired)
    return {'gate': 'wer_receipt', 'rejected': ok,
            'why': 'كامل %d · مفيش %d · قليل %d · قديم %d · فوق السقف %d · توصيل الرفع %d'
                   % (rc_ok, rc_none, rc_short, rc_stale, rc_bad, rw.returncode)}


def check_prepublish(work):
    """باب واحد للنشر: `tools/upload.py` كان بيرفع من غير أي شرط.

    البوابات كلها كانت على `gates/upload_gate.py`، والمسار التاني (الـAPI) كان
    بيوصل ليوتيوب من غير عنوان ولا إفصاح ولا شرط صوت ولا رقم WER. الاختبار بيثبت
    إن الشروط بترفض من البابين، وإن البوابة بتشتغل قبل ما الأداة تلمس المفاتيح.
    """
    gate = os.path.join(HERE, '..', 'gates', 'prepublish_gate.py')
    wout = os.path.join(work, 'ppout')
    os.makedirs(wout, exist_ok=True)
    vid = os.path.join(wout, 'ep9_final.mp4')
    with open(vid, 'wb') as f:
        f.write(b'x')
    desc_ok = 'الإفصاح: محتوى مولّد بالذكاء الاصطناعي، الصور والصوت.\nقناة تعليمية مستقلة.\n'
    df = os.path.join(work, 'pp_desc.txt')
    with open(df, 'w', encoding='utf-8') as f:
        f.write(desc_ok)
    df_bad = os.path.join(work, 'pp_desc_bad.txt')
    with open(df_bad, 'w', encoding='utf-8') as f:
        f.write('قناة تعليمية مستقلة بلا سطر إفصاح.\n')
    # مجلد حالة: عنوان وإفصاح وصوت حقيقيين، والصوت/العلم بدائل بتعدّي — عشان
    # نوصل لشرط رقم الصوت بدل ما نقف عند أول شرط في التسلسل.
    st = os.path.join(work, 'ppstate')
    os.makedirs(st, exist_ok=True)
    for name in ('prep_audio.py', 'label_gate.py'):
        with open(os.path.join(st, name), 'w', encoding='utf-8') as f:
            f.write('import sys\nprint("OK")\nsys.exit(0)\n')
    for name in ('title_gate.py', 'wer_receipt_gate.py'):
        shutil.copy(os.path.join(HERE, '..', 'gates', name), os.path.join(st, name))
    env = dict(os.environ, GCE_OUT=wout, GCE_STATE=st)

    def pp(desc_file):
        r = subprocess.run([PY_, gate, '--file', vid, '--title', 'عنوان حقيقي',
                            '--desc-file', desc_file],
                           capture_output=True, text=True, timeout=300, env=env)
        return r.returncode, (r.stdout or '') + (r.stderr or '')

    rc_norec, o_norec = pp(df)          # مفيش إيصال WER
    rc_nodisc, o_nodisc = pp(df_bad)    # مفيش إفصاح

    # بلا وقت نشر: gate1 (٣٤ فحص) مايقدرش يشتغل — البوابة بتطلب الوقت بدل ما
    # تتخطاه بصمت. لازم إيصال WER سليم عشان نوصل للشرط ده.
    import vo_manifest as _VM2
    ep9 = os.path.join(wout, 'ep9')
    os.makedirs(ep9, exist_ok=True)
    open(os.path.join(ep9, 'lines.txt'), 'w', encoding='utf-8').write('سطر.\nتاني.\n')
    _sh9, _l9, _e9 = _VM2.script_hash(ep9)
    with open(os.path.join(wout, 'ep9_wer.json'), 'w', encoding='utf-8') as f:
        json.dump({'episode': 'ep9', 'model': 'm', 'script_sha256': _sh9,
                   'rows': [{'card': i, 'wer': 0.1, 'ref_words': 12, 'errors': 1}
                            for i in range(1, 51)]}, f)
    rc_notime, o_notime = pp(df)

    # الباب التاني: tools/upload.py لازم يرفض قبل ما يشوف المفاتيح. مسار مفاتيح
    # مش موجود — لو الأداة وصلت له، هتقول «مفيش مفاتيح» بدل رفض الشرط.
    up = os.path.join(HERE, 'upload.py')
    r_up = subprocess.run([PY_, up, '--file', vid, '--title', 'عنوان حقيقي',
                           '--description', desc_ok, '--creds', os.path.join(work, 'nope.json')],
                          capture_output=True, text=True, timeout=300, env=env)
    o_up = (r_up.stdout or '') + (r_up.stderr or '')
    wired = (r_up.returncode == 3 and 'الرفع متوقف' in o_up and 'مفاتيح' not in o_up)

    ok = (rc_norec == 3 and 'رقم فحص الصوت' in o_norec
          and rc_nodisc == 3 and 'الإفصاح' in o_nodisc
          and rc_notime == 3 and 'وقت نشر' in o_notime and wired)
    return {'gate': 'prepublish', 'rejected': ok,
            'why': 'مفيش إيصال %d · مفيش إفصاح %d · بلا وقت نشر %d · الباب التاني %d'
                   % (rc_norec, rc_nodisc, rc_notime, r_up.returncode)}


def check_ci_swallow(work):
    """فحص في الـCI ونتيجته بتترمى = مش فحص.

    الووركفلوز كان فيها `video_qc.py ... || true` و`continue-on-error` على خطوات
    فحص — الخط يبقى أخضر والفحص ماشتغلش. البوابة بتقرا الووركفلو وترفض، والاختبار
    بيديها ملف بيبلع وملف نضيف.
    """
    gate = os.path.join(HERE, 'ci_swallow_audit.py')
    bad_dir = os.path.join(work, 'wf_bad')
    ok_dir = os.path.join(work, 'wf_ok')
    os.makedirs(bad_dir, exist_ok=True)
    os.makedirs(ok_dir, exist_ok=True)
    with open(os.path.join(bad_dir, 'w.yml'), 'w', encoding='utf-8') as f:
        f.write('jobs:\n  qc:\n    steps:\n      - name: افحص\n        run: |\n'
                '          python3 tools/video_qc.py --file a.mp4 || true\n')
    with open(os.path.join(ok_dir, 'w.yml'), 'w', encoding='utf-8') as f:
        f.write('jobs:\n  qc:\n    steps:\n      - name: افحص\n        run: |\n'
                '          python3 tools/video_qc.py --file a.mp4\n')
    r_bad = subprocess.run([PY_, gate, '--dir', bad_dir], capture_output=True, text=True, timeout=120)
    r_ok = subprocess.run([PY_, gate, '--dir', ok_dir], capture_output=True, text=True, timeout=120)
    os.makedirs(os.path.join(work, 'wf_none'), exist_ok=True)
    r_empty = subprocess.run([PY_, gate, '--dir', os.path.join(work, 'wf_none')],
                             capture_output=True, text=True, timeout=120)
    # مجلد فاضي = مفيش مدخل، مش نجاح (كود ٣ مش ٠)
    ok = (r_bad.returncode == 3 and 'video_qc' in (r_bad.stdout or '')
          and r_ok.returncode == 0 and r_empty.returncode == 3)
    return {'gate': 'ci_swallow', 'rejected': ok,
            'why': 'بيبلع %d · نضيف %d · فاضي %d'
                   % (r_bad.returncode, r_ok.returncode, r_empty.returncode)}


def check_slot_record(work):
    """السجل اللي بيفضل فاضي = حارس بيعدّي على لا شيء.

    `slots.json` كان `days: {}` ومحدش بيكتب فيه، والحارس الليلي كان بيقول «مفيش
    جدول متغذّي» ويعدّي. الاختبار: السجل بيكتب، الحارس بيقبل بعد الكتابة، التكرار
    مابيكررش، وقت مش في القايمة بيترفض، والسقف اليومي بيتقيس على الشكل الجديد.
    """
    import shutil as _sh
    rec = os.path.join(HERE, 'slot_record.py')
    gate = os.path.join(HERE, 'sched_gate.py')
    src = os.path.join(HERE, '..', 'schedule', 'slots.json')
    path = os.path.join(work, 'slots.json')
    _sh.copy(src, path)
    day = '2027-03-04'

    def rec_(slot, platform='youtube', date=day):
        r = subprocess.run([PY_, rec, '--path', path, '--date', date, '--slot', slot,
                            '--platform', platform], capture_output=True, text=True, timeout=120)
        return r.returncode, (r.stdout or '') + (r.stderr or '')

    def gate_(date=day):
        r = subprocess.run([PY_, gate, '--path', path, '--require-day', '--date', date, '--json'],
                           capture_output=True, text=True, timeout=120)
        try:
            d = json.loads(r.stdout)
        except Exception:
            d = {}
        return r.returncode, d

    rc_before, d_before = gate_()          # قبل التسجيل: لازم يرفض
    rc_rec, _ = rec_('21:00')
    rc_after, d_after = gate_()            # بعده: لازم يقبل
    rc_dup, o_dup = rec_('21:00')          # التكرار مابيكررش
    with open(path, encoding='utf-8') as f:
        n_times = len(((json.load(f).get('days') or {}).get(day) or {}).get('youtube') or [])
    rc_bad, o_bad = rec_('23:45')          # وقت مش من القايمة

    # السقف: السجل بيمنع التكرار، فالسقف بيتقاس على الشكل اللي بيتكتب في الملف
    # مباشرةً (٤ أوقات تيكتوك في يوم) — وده اللي بيخلّي القاموس أفضل من القايمة:
    # القايمة المسطحة مش بتقول المنصة أصلاً.
    with open(path, encoding='utf-8') as f:
        _d = json.load(f)
    _d['days'][day] = {'youtube': ['21:00'],
                       'tiktok': ['09:00', '09:00', '13:00', '21:00']}
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(_d, f, ensure_ascii=False)
    rc_over, d_over = gate_()
    reasons = ' '.join((d_over.get('envelope') or {}).get('reasons') or [])

    ok = (rc_before == 3 and rc_rec == 0 and rc_after == 0 and rc_dup == 0
          and n_times == 1 and rc_bad == 3 and rc_over == 3 and 'السقف' in reasons)
    return {'gate': 'slot_record', 'rejected': ok,
            'why': 'قبل %d · بعد %d · تكرار %d (سطر %d) · وقت غلط %d · سقف %d'
                   % (rc_before, rc_after, rc_dup, n_times, rc_bad, rc_over)}


def check_slot_alert(work):
    """تنبيه واحد بيفضل واحد: مابيفتحش issue كل يوم، وبيتقفل لوحده.

    الحارس بقى بيفشل كل يوم لحد ما حد يسجّل يوم. لو كل فشل بيفتح issue جديد،
    الصندوق بيتملي بنفس الشكوى والناس بتتعلم تتجاهلها. الاختبار بيحط `gh` مزيّف
    على الـPATH وبيشوف النداءات: إنشاء مرة واحدة · تعديل في مكانه بعد كده ·
    إغلاق لما يتسجل يوم.
    """
    stub_dir = os.path.join(work, 'ghstub')
    os.makedirs(stub_dir, exist_ok=True)
    calls = os.path.join(work, 'gh_calls.log')
    stub = os.path.join(stub_dir, 'gh')
    with open(stub, 'w', encoding='utf-8') as f:
        f.write('#!/bin/sh\necho "$@" >> "%s"\n' % calls)
        f.write('case "$1 $2" in\n')
        f.write('  "issue list") echo "${STUB_LIST:-[]}" ;;\n')
        f.write('  "issue view") echo "{\\"body\\": \\"${STUB_BODY:-}\\"}" ;;\n')
        f.write('  *) echo ok ;;\n')
        f.write('esac\n')
    os.chmod(stub, 0o755)
    tool = os.path.join(HERE, 'slot_alert.py')

    def run_alert(mode, day, extra_env=None):
        env = dict(os.environ, PATH=stub_dir + os.pathsep + os.environ.get('PATH', ''),
                   GH_TOKEN='stub', **(extra_env or {}))
        if os.path.exists(calls):
            os.remove(calls)
        r = subprocess.run([PY_, tool, mode, '--day', day, '--empty', '09:00',
                            '--reasons', 'اليوم مالوش سلوت'], capture_output=True,
                           text=True, timeout=120, env=env)
        log = open(calls, encoding='utf-8').read() if os.path.exists(calls) else ''
        return r.returncode, log, (r.stdout or '') + (r.stderr or '')

    rc_new, log_new, _ = run_alert('fire', '2026-12-31')
    rc_edit, log_edit, _ = run_alert('fire', '2027-01-01',
                                     {'STUB_LIST': '[{"number": 7, "title": "سلوتس فاضية"}]',
                                      'STUB_BODY': 'آخر مرة اشتغل: 2026-12-31'})
    rc_clear, log_clear, _ = run_alert('clear', '2027-01-02',
                                       {'STUB_LIST': '[{"number": 7, "title": "سلوتس فاضية"}]'})
    # تنبيه تاني من نفس العيلة (العنوان القديم فيه التاريخ) لازم يتقفل لوحده،
    # وغير العيلة (issue تاني) مايتلمسش.
    rc_dupe, log_dupe, _ = run_alert('fire', '2027-01-04', {
        'STUB_LIST': '[{"number": 7, "title": "سلوتس فاضية"},'
                     ' {"number": 3, "title": "سلوتس فاضية: 2026-12-31"},'
                     ' {"number": 2, "title": "مكتبة قطع"}]',
        'STUB_BODY': 'آخر مرة اشتغل: 2026-12-31'})
    rc_notok = subprocess.run([PY_, tool, 'fire', '--day', '2027-01-03'],
                              capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, PATH=stub_dir + os.pathsep + os.environ.get('PATH', ''),
                                       GH_TOKEN='')).returncode

    ok = (rc_new == 0 and 'issue create' in log_new
          and rc_edit == 0 and 'issue edit 7' in log_edit and 'issue create' not in log_edit
          and rc_clear == 0 and 'issue close 7' in log_clear
          and rc_dupe == 0 and 'issue close 3' in log_dupe and 'issue close 2' not in log_dupe
          and 'issue close 7' not in log_dupe
          and rc_notok == 3)
    return {'gate': 'slot_alert', 'rejected': ok,
            'why': 'إنشاء %d · تعديل %d · إغلاق %d · مكرر اتقفل %d · بلا توكن %d'
                   % (rc_new, rc_edit, rc_clear, rc_dupe, rc_notok)}


def check_rule_refs(work):
    """قاعدة بتسمّي أداة مش موجودة = قاعدة مش متطبقة، وبتتقري كأنها متطبقة.

    الاختبار: مستند بيسمّي أداة مش موجودة يترفض · استثناء مكتوب بسبب يعدّي ·
    استثناء مابقاش ليه لزوم (الأداة موجودة) يترفض · مستند فاضي يترفض.
    """
    gate = os.path.join(HERE, 'rule_refs_check.py')
    root = os.path.join(work, 'rr')
    os.makedirs(os.path.join(root, 'tools'), exist_ok=True)
    doc = os.path.join(root, 'RULES.md')
    allow = os.path.join(root, 'allow.txt')

    def run_():
        r = subprocess.run([PY_, gate, '--doc', doc, '--allow', allow, '--root', root],
                           capture_output=True, text=True, timeout=120)
        return r.returncode, (r.stdout or '') + (r.stderr or '')

    with open(doc, 'w', encoding='utf-8') as f:
        f.write('1. القاعدة بتستخدم `ghost_tool.py` و`real_tool.py`.\n')
    with open(os.path.join(root, 'tools', 'real_tool.py'), 'w') as f:
        f.write('# exists\n')
    open(allow, 'w').close()
    rc_missing, o_missing = run_()

    with open(allow, 'w', encoding='utf-8') as f:
        f.write('ghost_tool.py  # في خط الإنتاج\n')
    rc_allowed, o_allowed = run_()

    with open(allow, 'w', encoding='utf-8') as f:
        f.write('ghost_tool.py  # في خط الإنتاج\nreal_tool.py  # مابقاش ليه لزوم\n')
    rc_stale, o_stale = run_()

    with open(doc, 'w', encoding='utf-8') as f:
        f.write('مفيش أدوات هنا.\n')
    rc_empty, _ = run_()

    ok = (rc_missing == 3 and 'ghost_tool.py' in o_missing
          and rc_allowed == 0 and 'مستثنى' in o_allowed
          and rc_stale == 3 and 'مابقاش ليه لزوم' in o_stale
          and rc_empty == 3)
    return {'gate': 'rule_refs', 'rejected': ok,
            'why': 'ناقصة %d · مستثناة %d · استثناء بايت %d · مستند فاضي %d'
                   % (rc_missing, rc_allowed, rc_stale, rc_empty)}


def check_maestro_skip(work):
    """قسم بيتخطّى من غير ما يعدّ تخطّيه = تشغيل أخضر ماعملش حاجة.

    `claims` كان القسم الوحيد اللي بيعدّ تخطّيه؛ الباقي كان بيسيب ملاحظة وسطر
    الحلقة يقول «تمام». الاختبار بيقيس الحارس (`ensure_evidence`) والعدّاد
    (`mark_skipped`) على الوحدة نفسها.
    """
    sys.path.insert(0, HERE)
    try:
        import maestro as M
    except Exception as e:  # noqa: BLE001
        return {'gate': 'maestro_skip', 'skipped': 'maestro مش مقروء: %s' % str(e)[:80]}

    no_evidence = M.ensure_evidence({'status': 'ok'})
    with_checks = M.ensure_evidence({'status': 'ok', 'checks': {'x': True}})
    with_skip = M.ensure_evidence({'status': 'ok', 'skipped': 1})
    blocked = M.ensure_evidence({'status': 'blocked', 'reasons': ['س']})
    counted = M.mark_skipped({'status': 'ok'}, 'سبب أول')
    counted2 = M.mark_skipped(counted, 'سبب تاني')

    ok = (no_evidence['status'] == 'blocked' and 'مفيش دليل' in (no_evidence.get('reasons') or [''])[0]
          and with_checks['status'] == 'ok' and with_skip['status'] == 'ok'
          and blocked['status'] == 'blocked'
          and counted2['skipped'] == 2 and len(counted2['skipped_why']) == 2)
    return {'gate': 'maestro_skip', 'rejected': ok,
            'why': 'بلا دليل %s · بفحص %s · بتخطّي %s · عدّاد %d'
                   % (no_evidence['status'], with_checks['status'], with_skip['status'],
                      counted2['skipped'])}


def check_ci_step_timeout(work):
    """خطوة تنزيل من غير سقف زمني = التعليق بياخد وقت الـjob كله.

    الاختبار: ووركفلو فيه pip install بلا timeout يترفض · نفسه بسقف يعدّي ·
    مجلد فاضي يترفض (مفيش مدخل مش نجاح).
    """
    gate = os.path.join(HERE, 'ci_step_timeout.py')
    bad_dir = os.path.join(work, 'to_bad')
    ok_dir = os.path.join(work, 'to_ok')
    empty_dir = os.path.join(work, 'to_empty')
    for d in (bad_dir, ok_dir, empty_dir):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(bad_dir, 'w.yml'), 'w', encoding='utf-8') as f:
        f.write('jobs:\n  a:\n    steps:\n      - name: سطّب\n        run: |\n'
                '          python3 -m pip install -q numpy\n')
    with open(os.path.join(ok_dir, 'w.yml'), 'w', encoding='utf-8') as f:
        f.write('jobs:\n  a:\n    steps:\n      - name: سطّب\n        timeout-minutes: 10\n'
                '        run: |\n          python3 -m pip install -q numpy\n')
    r_bad = subprocess.run([PY_, gate, '--dir', bad_dir], capture_output=True, text=True, timeout=120)
    r_ok = subprocess.run([PY_, gate, '--dir', ok_dir], capture_output=True, text=True, timeout=120)
    r_empty = subprocess.run([PY_, gate, '--dir', empty_dir], capture_output=True, text=True, timeout=120)
    ok = (r_bad.returncode == 3 and 'pip install' not in (r_bad.stdout or '')
          and 'من غير سقف' in (r_bad.stdout or '')
          and r_ok.returncode == 0 and r_empty.returncode == 3)
    return {'gate': 'ci_step_timeout', 'rejected': ok,
            'why': 'بلا سقف %d · بسقف %d · فاضي %d'
                   % (r_bad.returncode, r_ok.returncode, r_empty.returncode)}



def _mk_ep(work, name, files):
    """حلقة وهمية: مسار ملف → محتواه. كل اختبار بيبني حلقته، مفيش حلقة مشتركة."""
    ep = os.path.join(work, name)
    for rel, body in files.items():
        p = os.path.join(ep, rel)
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(body if isinstance(body, str) else json.dumps(body, ensure_ascii=False))
    os.makedirs(ep, exist_ok=True)
    return ep


def check_speech_rate(work):
    """معدل الكلام: السطر اللي مدته نص مدته لازم يترفض.

    الاختبار بيقيس الوسيط وMAD مش المتوسط: سطر واحد شارد في حلقة كل سطورها
    بنفس المعدل. الاختبار الأول للبوابة (بالمتوسط والانحراف) عدّى السطر ده
    لأن السطر الشارد بيكبّر الانحراف فيعدّي نفسه.
    """
    gate = os.path.join(HERE, '..', 'gates', 'check_speech_rate.py')
    body = '\n'.join(['كلمة كلمة كلمة كلمة'] * 5) + '\n'
    good = _mk_ep(work, 'sr_ok', {'lines_vo.txt': body,
                                  'vo/manifest.json': {'lines': [{'n': i, 'dur': 2.0} for i in range(1, 6)]}})
    bad = _mk_ep(work, 'sr_bad', {'lines_vo.txt': body,
                                  'vo/manifest.json': {'lines': [{'n': i, 'dur': (0.5 if i == 3 else 2.0)}
                                                                 for i in range(1, 6)]}})
    miss = _mk_ep(work, 'sr_miss', {'lines_vo.txt': body})
    r_ok = subprocess.run([PY_, gate, good], capture_output=True, text=True, timeout=120)
    r_bad = subprocess.run([PY_, gate, bad], capture_output=True, text=True, timeout=120)
    r_miss = subprocess.run([PY_, gate, miss], capture_output=True, text=True, timeout=120)
    ok = r_ok.returncode == 0 and r_bad.returncode == 3 and r_miss.returncode == 2
    return {'gate': 'speech_rate', 'rejected': ok,
            'why': 'سليم %d · شارد %d · بلا مانيفست %d'
                   % (r_ok.returncode, r_bad.returncode, r_miss.returncode)}


def check_wrap(work):
    """تقسيم الكابشن: كلمة يتيمة في سطر لازم تترفض."""
    gate = os.path.join(HERE, '..', 'gates', 'check_wrap.py')
    good = _mk_ep(work, 'wr_ok', {'text_boxes.json': {'cards': [{'gid': 'c1', 'kind': 'cap',
                                                                 'text': 'سطر سليم هنا'}]}})
    bad = _mk_ep(work, 'wr_bad', {'text_boxes.json': {'cards': [{'gid': 'c1', 'kind': 'cap',
                                                                'text': 'كلمة'}]}})
    miss = _mk_ep(work, 'wr_miss', {'README': 'مفيش صناديق'})
    r_ok = subprocess.run([PY_, gate, good], capture_output=True, text=True, timeout=120)
    r_bad = subprocess.run([PY_, gate, bad], capture_output=True, text=True, timeout=120)
    r_miss = subprocess.run([PY_, gate, miss], capture_output=True, text=True, timeout=120)
    ok = r_ok.returncode == 0 and r_bad.returncode == 3 and r_miss.returncode == 3
    return {'gate': 'wrap', 'rejected': ok,
            'why': 'سليم %d · كلمة يتيمة %d · بلا صناديق %d'
                   % (r_ok.returncode, r_bad.returncode, r_miss.returncode)}


def check_text_overlap(work):
    """نص على نص: صندوقين في نفس اللحظة على نفس المكان لازم يترفضوا."""
    gate = os.path.join(HERE, '..', 'gates', 'check_text_overlap.py')
    video = os.path.join(work, 'to.mp4')
    if not os.path.exists(video):
        _mkvideo(video, seconds=2, size='320x240')

    def boxes(box2):
        return {'w': 320, 'h': 240, 'safe': 19, 'cards': [
            {'gid': 'c1', 'kind': 'cap', 'text': 'أ', 'box': [30, 30, 150, 100],
             'frame': 'f1', 't0': 0.0, 't1': 1.0},
            {'gid': 'c2', 'kind': 'cap', 'text': 'ب', 'box': box2,
             'frame': 'f1', 't0': 0.5, 't1': 1.5}]}

    good = _mk_ep(work, 'to_ok', {'text_boxes.json': boxes([160, 30, 280, 100])})
    bad = _mk_ep(work, 'to_bad', {'text_boxes.json': boxes([100, 30, 220, 100])})
    r_ok = subprocess.run([PY_, gate, good, video], capture_output=True, text=True, timeout=180)
    r_bad = subprocess.run([PY_, gate, bad, video], capture_output=True, text=True, timeout=180)
    r_miss = subprocess.run([PY_, gate, good], capture_output=True, text=True, timeout=120)
    ok = (r_ok.returncode == 0 and 'PASS_DIMENSIONS_ONLY' in (r_ok.stdout or '')
          and r_bad.returncode == 3 and r_miss.returncode == 3)
    return {'gate': 'text_overlap', 'rejected': ok,
            'why': 'سليم %d · متراكب %d · بلا فيديو %d'
                   % (r_ok.returncode, r_bad.returncode, r_miss.returncode)}


def check_claims(work):
    """ادعاء بلا سند: اقتباس مش في الصفحة المسحوبة لازم يترفض (حيّ ومحفوظ)."""
    gate = os.path.join(HERE, '..', 'gates', 'check_claims.py')
    import hashlib
    import datetime
    ct = 'gid,text\nc1,الطلمبة بتخر زيت\n'
    cl_ok = 'gid,text,quote,url\nc1,الطلمبة بتخر زيت,الطلمبة بتخر زيت,https://example.com/x\n'
    cl_mis = 'gid,text,quote,url\nc1,كارت تاني خالص,الطلمبة بتخر زيت,https://example.com/x\n'
    quote_txt = 'الطلمبة بتخر زيت من الكوعة'
    now = datetime.datetime.now().astimezone().isoformat()

    def live(text):
        h = hashlib.sha256(text.encode()).hexdigest()[:16]
        return [{'url': 'https://example.com/x', 'file': 'p1.txt',
                 'sha256': h, 'fetched_at': now}]

    off_ok = _mk_ep(work, 'cl_off_ok', {'card_texts.csv': ct, 'claims.csv': cl_ok,
                                        'sources.txt': quote_txt})
    off_bad = _mk_ep(work, 'cl_off_bad', {'card_texts.csv': ct, 'claims.csv': cl_ok,
                                          'sources.txt': 'حاجة تانية خالص'})
    mis = _mk_ep(work, 'cl_mis', {'card_texts.csv': ct, 'claims.csv': cl_mis,
                                  'sources.txt': quote_txt})
    live_ok = _mk_ep(work, 'cl_live_ok', {'card_texts.csv': ct, 'claims.csv': cl_ok,
                                          'claims_live/p1.txt': quote_txt,
                                          'claims_live.json': live(quote_txt)})
    live_bad = _mk_ep(work, 'cl_live_bad', {'card_texts.csv': ct, 'claims.csv': cl_ok,
                                            'claims_live/p1.txt': 'صفحة مالهاش علاقة',
                                            'claims_live.json': live('صفحة مالهاش علاقة')})
    r = {}
    for k, ep, extra in (('off_ok', off_ok, ['--offline']), ('off_bad', off_bad, ['--offline']),
                         ('mis', mis, ['--offline']), ('live_ok', live_ok, []),
                         ('live_bad', live_bad, [])):
        r[k] = subprocess.run([PY_, gate, ep] + extra + ['--strict'],
                              capture_output=True, text=True, timeout=120).returncode
    ok = (r['off_ok'] == 0 and r['off_bad'] == 3 and r['mis'] == 1
          and r['live_ok'] == 0 and r['live_bad'] == 3)
    return {'gate': 'claims', 'rejected': ok,
            'why': 'محفوظ %d/%d · صف غلط %d · حيّ %d/%d'
                   % (r['off_ok'], r['off_bad'], r['mis'], r['live_ok'], r['live_bad'])}


def check_names(work):
    """اسم في السطر مش في التفريغ = نطق غلط، لازم يترفض."""
    gate = os.path.join(HERE, '..', 'gates', 'check_names.py')
    terms = os.path.join(work, 'terms_names.json')
    with open(terms, 'w', encoding='utf-8') as f:
        json.dump({'terms': ['بوجيه']}, f, ensure_ascii=False)
    good = _mk_ep(work, 'nm_ok', {'script.txt': '1|vo|بوجيه جديد والموتور صافي\n',
                                  'vo/transcripts.json': {'1': 'بوجيه جديد والموتور صافي'}})
    bad = _mk_ep(work, 'nm_bad', {'script.txt': '1|vo|بوجيه جديد والموتور صافي\n',
                                  'vo/transcripts.json': {'1': 'حاجة جديدة والموتور صافي'}})
    # الشكل الممنوع بيكسب التشابه: «الطرمبة» ممنوعة في القاموس وهي قريبة جدًا من
    # «الطلمبة» (تشابه عالي). القايمة المكتوبة هي الحكم، والتشابه تنبيه.
    forb = _mk_ep(work, 'nm_forb', {'script.txt': '1|vo|الردياتير بينشف المية\n',
                                    'terms.txt': 'BMW — BMW\n',
                                    'vo/transcripts.json': {'1': 'الرادياتير بينشف المية'}})
    r_ok = subprocess.run([PY_, gate, good, '--terms', terms, '--strict'],
                          capture_output=True, text=True, timeout=120)
    r_bad = subprocess.run([PY_, gate, bad, '--terms', terms, '--strict'],
                           capture_output=True, text=True, timeout=120)
    r_forb = subprocess.run([PY_, gate, forb, '--strict'],
                            capture_output=True, text=True, timeout=120)
    # شكل ممنوع بـblocking: false = تنبيه مش مانع. القاموس بيقول، والبوابة بتحترم.
    # ولازم يبان في التقرير: «اتشاف واتقرر» مش «اتفوّت».
    soft_terms = os.path.join(work, 'terms_soft.json')
    with open(soft_terms, 'w', encoding='utf-8') as f:
        json.dump({'terms': ['الردياتير'],
                   'forbidden': [{'wrong': 'الردياتر', 'right': 'الردياتير',
                                  'blocking': False}]}, f, ensure_ascii=False)
    soft = _mk_ep(work, 'nm_soft', {'script.txt': '1|vo|الردياتير بينشف المية\n',
                                    'vo/transcripts.json': {'1': 'الردياتر بينشف المية'}})
    r_soft = subprocess.run([PY_, gate, soft, '--terms', soft_terms, '--strict'],
                            capture_output=True, text=True, timeout=120)
    # سكربت نص عادي: سطر لكل جملة، من غير أرقام ومن غير |. البوابة كانت بتقول
    # «مفيش script.txt» والملف موجود — والخط صلّحها قبل كده ورجعت تاني.
    plain = _mk_ep(work, 'nm_plain', {'script.txt': 'الردياتير بينشف المية\nالموتور بيسخن\n',
                                      'terms.txt': 'BMW — BMW\n',
                                      'vo/transcripts.json': {'1': 'الردياتير بينشف المية',
                                                              '2': 'الموتور بيسخن'}})
    r_plain = subprocess.run([PY_, gate, plain, '--strict'],
                             capture_output=True, text=True, timeout=120)
    ok = (r_ok.returncode == 0 and r_bad.returncode == 1
          and r_forb.returncode == 1 and 'ممنوع' in (r_forb.stdout or '')
          and r_soft.returncode == 0 and 'تنبيه، مش مانع' in (r_soft.stdout or '')
          and r_plain.returncode == 0 and '2 سطر' in (r_plain.stdout or ''))
    return {'gate': 'names', 'rejected': ok,
            'why': 'سليم %d · اسم غلط %d · شكل ممنوع %d · تنبيه %d · نص عادي %d'
                   % (r_ok.returncode, r_bad.returncode, r_forb.returncode,
                      r_soft.returncode, r_plain.returncode)}


def check_lexicon_consistency(work):
    """القاموس المتولّد ومصدره: أول ما يختلفوا، البوابة بتقرا قاموس تاني.

    الاختبار: نسخة مطابقة تعدّي · مصطلح اتغيّر في الـCSV يترفض · ملف ناقص يترفض.
    """
    tool = os.path.join(HERE, 'lexicon_consistency.py')
    REPO_ = os.path.dirname(HERE)
    good = os.path.join(work, 'lx_ok')
    bad = os.path.join(work, 'lx_bad')
    empty = os.path.join(work, 'lx_empty')
    for d in (good, bad, empty):
        os.makedirs(os.path.join(d, 'lexicon'), exist_ok=True)
    import shutil as _sh
    for d in (good, bad):
        _sh.copy(os.path.join(REPO_, 'lexicon_ar.json'), os.path.join(d, 'lexicon_ar.json'))
        _sh.copy(os.path.join(REPO_, 'lexicon', 'terms_master.csv'),
                 os.path.join(d, 'lexicon', 'terms_master.csv'))
        _sh.copy(os.path.join(REPO_, 'lexicon', 'wrong_forms.csv'),
                 os.path.join(d, 'lexicon', 'wrong_forms.csv'))
    # البايظ: صف زيادة في الـCSV مش موجود في الـJSON
    p = os.path.join(bad, 'lexicon', 'terms_master.csv')
    src = open(p, encoding='utf-8').read()
    lines = src.splitlines()
    lines.insert(1, 'مصطلح مزيّف للاختبار,,,,,اختبار')
    open(p, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    r_ok = subprocess.run([PY_, tool], cwd=good, capture_output=True, text=True, timeout=120)
    r_bad = subprocess.run([PY_, tool], cwd=bad, capture_output=True, text=True, timeout=120)
    r_miss = subprocess.run([PY_, tool], cwd=empty, capture_output=True, text=True, timeout=120)
    ok = r_ok.returncode == 0 and r_bad.returncode == 3 and r_miss.returncode == 2
    return {'gate': 'lexicon_consistency', 'rejected': ok,
            'why': 'مطابق %d · فيه فرق %d · ناقص %d'
                   % (r_ok.returncode, r_bad.returncode, r_miss.returncode)}


def check_lexicon_build(work):
    """المولّد: يبني من المصدر، ويقف لو العمود اللي بيقرا منه ناقص.

    الاختبار: بناء مطابق يعدّي · صف بـblocking مش true/false يترفض (مش يفترض
    «مانع») · مصدر ناقص يترفض.
    """
    tool = os.path.join(HERE, 'lexicon_build.py')
    REPO_ = os.path.dirname(HERE)
    ok_dir = os.path.join(work, 'lb_ok')
    bad_dir = os.path.join(work, 'lb_bad')
    empty_dir = os.path.join(work, 'lb_empty')
    for d in (ok_dir, bad_dir):
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, 'terms_master.csv'), 'w', encoding='utf-8').write(
            'المصطلح,الشكل المشكّل,الحالة,ملاحظة,المعنى,English,المصدر\n'
            'الموتور,المُوتُور,مؤكد,ملاحظة,,,اختبار\n')
    open(os.path.join(ok_dir, 'wrong_forms.csv'), 'w', encoding='utf-8').write(
        'الشكل الغلط,الصح,blocking,ملاحظة,المصدر\nطرمبة,طلمبة,true,,اختبار\n')
    open(os.path.join(bad_dir, 'wrong_forms.csv'), 'w', encoding='utf-8').write(
        'الشكل الغلط,الصح,blocking,ملاحظة,المصدر\nطرمبة,طلمبة,,,اختبار\n')
    os.makedirs(empty_dir, exist_ok=True)
    out = os.path.join(work, 'lb_out.json')
    r_ok = subprocess.run([PY_, tool, '--lex-dir', ok_dir, '--out', out],
                          capture_output=True, text=True, timeout=120)
    r_chk = subprocess.run([PY_, tool, '--lex-dir', ok_dir, '--out', out, '--check'],
                           capture_output=True, text=True, timeout=120)
    r_bad = subprocess.run([PY_, tool, '--lex-dir', bad_dir, '--out', out],
                           capture_output=True, text=True, timeout=120)
    r_miss = subprocess.run([PY_, tool, '--lex-dir', empty_dir, '--out', out],
                            capture_output=True, text=True, timeout=120)
    ok = (r_ok.returncode == 0 and r_chk.returncode == 0
          and r_bad.returncode == 2 and 'blocking' in (r_bad.stdout or '')
          and r_miss.returncode == 2)
    return {'gate': 'lexicon_build', 'rejected': ok,
            'why': 'بناء %d · مطابق %d · blocking ناقص %d · مصدر ناقص %d'
                   % (r_ok.returncode, r_chk.returncode, r_bad.returncode, r_miss.returncode)}


def check_vo_audio(work):
    """صوت الـVO: ضجيج أبيض لازم يترفض، وكلام حقيقي لازم يعدّي.

    الحادثة: الراوتر رجّع ٤٧ ملف ضجيج من ٦١ بكود ٢٠٠. الفحص القديم (مدة>٠ ·
    ٢٤ كيلو · مونو · RMS≠٠) عدّاهم كلهم — الضجيج RMS بتاعه أعلى من الكلام.
    الاختبار بيقيس الاتنين: ضجيج يفشل، وكلام حقيقي من صوت القناة يعدّي.
    """
    gate = os.path.join(HERE, '..', 'gates', 'check_vo_audio.py')
    text = 'خفّوا الوزن بالألومنيوم.'
    import shutil as _sh
    noise = _mk_ep(work, 'va_noise', {'lines.txt': text + '\n'})
    os.makedirs(os.path.join(noise, 'vo'), exist_ok=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                    '-i', 'anoisesrc=color=white:duration=1.8:sample_rate=24000',
                    '-ac', '1', '-c:a', 'pcm_s16le',
                    os.path.join(noise, 'vo', 'line_001.wav')], check=True)
    tone = _mk_ep(work, 'va_tone', {'lines.txt': text + '\n'})
    os.makedirs(os.path.join(tone, 'vo'), exist_ok=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                    '-i', 'sine=frequency=220:duration=1.8:sample_rate=24000',
                    '-ac', '1', '-c:a', 'pcm_s16le',
                    os.path.join(tone, 'vo', 'line_001.wav')], check=True)
    # الكلام الحقيقي: `gates/fixtures/vo_speech.wav` **مش في الريبو** — كل *.wav في
    # .gitignore، وصوت القناة نفسه ممنوع يتحط في الريبو. يعني على نسخة نضيفة الفحص
    # ده كان بيوقع باستثناء، والملخّص كان بيحسبه «عدّت البايظ» — أخطر من إنه مايشتغلش.
    # دلوقتي بيقول «مش قادر على الكلام الحقيقي» وبيقول اللي قدر عليه، وما بيدّعيش.
    fx = os.path.join(HERE, '..', 'gates', 'fixtures', 'vo_speech.wav')
    if not os.path.exists(fx):
        r = {}
        for k, ep in (('noise', noise), ('tone', tone)):
            r[k] = subprocess.run([PY_, gate, ep], capture_output=True, text=True,
                                  timeout=300).returncode
        return {'gate': 'vo_audio',
                'skipped': 'مفيش gates/fixtures/vo_speech.wav (مش في الريبو · .gitignore) — '
                           'الضجيج %d · النغمة %d · الكلام الحقيقي مش قادر'
                           % (r['noise'], r['tone'])}
    good = _mk_ep(work, 'va_ok', {'lines.txt': text + '\n'})
    os.makedirs(os.path.join(good, 'vo'), exist_ok=True)
    _sh.copy(fx, os.path.join(good, 'vo', 'line_001.wav'))
    notext = _mk_ep(work, 'va_notext', {'README': 'مفيش نص'})
    os.makedirs(os.path.join(notext, 'vo'), exist_ok=True)
    _sh.copy(fx, os.path.join(notext, 'vo', 'line_001.wav'))
    r = {}
    for k, ep in (('ok', good), ('noise', noise), ('tone', tone), ('notext', notext)):
        r[k] = subprocess.run([PY_, gate, ep], capture_output=True, text=True,
                              timeout=300).returncode
    ok = r['ok'] == 0 and r['noise'] == 3 and r['tone'] == 3 and r['notext'] == 2
    return {'gate': 'vo_audio', 'rejected': ok,
            'why': 'كلام %d · ضجيج %d · نغمة %d · بلا نص %d'
                   % (r['ok'], r['noise'], r['tone'], r['notext'])}


def check_numbers_words(work):
    """الرقم الملفوظ في السطر = الرقم في numbers.csv — والصف اللي مش متقارن مش عدّى.

    الاختبار بيقيس أربع حالات: مطابق يعدّي · مختلف يفشل · حلقة فيها أرقام ومفيش
    numbers.csv تفشل (ep92) · حلقة بلا أرقام وبلا ملف تعدّي N/A.
    """
    gate = os.path.join(HERE, '..', 'gates', 'check_numbers_words.py')
    hdr = 'line,value,unit,claim,url,source\n'
    ok_ep = _mk_ep(work, 'nw_ok', {'lines_vo.txt': 'القوة كانت متين وخمسين حصان.\n',
                                   'numbers.csv': hdr + '1,٢٥٠,حصان,القوة كانت متين وخمسين حصان.,u,s\n'})
    bad_ep = _mk_ep(work, 'nw_bad', {'lines_vo.txt': 'القوة كانت متين وخمسين حصان.\n',
                                     'numbers.csv': hdr + '1,٢٨٠٠,حصان,القوة كانت متين وخمسين حصان.,u,s\n'})
    miss_ep = _mk_ep(work, 'nw_miss', {'lines_vo.txt': 'القوة كانت متين وخمسين حصان.\n'})
    none_ep = _mk_ep(work, 'nw_none', {'lines_vo.txt': 'الطلمبة بتخر زيت.\n'})
    r = {}
    for k, ep in (('ok', ok_ep), ('bad', bad_ep), ('miss', miss_ep), ('none', none_ep)):
        r[k] = subprocess.run([PY_, gate, ep], capture_output=True, text=True,
                              timeout=120).returncode
    ok = r['ok'] == 0 and r['bad'] == 3 and r['miss'] == 3 and r['none'] == 0
    return {'gate': 'numbers_words', 'rejected': ok,
            'why': 'مطابق %d · مختلف %d · أرقام بلا ملف %d · بلا أرقام %d'
                   % (r['ok'], r['bad'], r['miss'], r['none'])}


def check_numbers_source(work):
    """مصدر الأرقام: رقم على الكارت بلا سطر في sources.txt = رفض.

    الاختبار بيقيس المدخل الناقص (numbers.csv موجود · sources.txt مش موجود →
    مش قادر، كود ٣) — لأن ده الشرط اللي بيوقف البوابة قبل أي مقارنة.
    """
    gate = os.path.join(HERE, '..', 'gates', 'check_numbers_source.py')
    csv_hdr = 'line,value,unit,claim\n1,٢٥٠,حصان,القوة كانت متين وخمسين حصان.\n'
    ep = _mk_ep(work, 'ns_nosrc', {'lines_vo.txt': 'القوة كانت متين وخمسين حصان.\n',
                                   'numbers.csv': csv_hdr})
    r = subprocess.run([PY_, gate, ep], capture_output=True, text=True, timeout=120)
    out = (r.stdout or '') + (r.stderr or '')
    ok = r.returncode == 3 and 'sources.txt' in out

    # الحالة اللي البوابة اتعملت عشانها: المصدر موجود والرقم مش فيه.
    # قبل كده الاختبار كان بيقيس المدخل الناقص بس — يعني «مش قادر» كانت بتتحسب
    # «رفض»، والبوابة ممكن تكون بتعدّي أي رقم ومحدش يعرف.
    hit = _mk_ep(work, 'ns_hit', {'lines_vo.txt': 'القوة كانت متين وخمسين حصان.\n',
                                  'numbers.csv': csv_hdr, 'sources.txt': 'المحرك ٢٥٠ حصان حسب الورقة.\n'})
    miss = _mk_ep(work, 'ns_miss', {'lines_vo.txt': 'القوة كانت متين وخمسين حصان.\n',
                                    'numbers.csv': csv_hdr, 'sources.txt': 'المحرك ٢٨٠٠ لفة في الدقيقة.\n'})
    rh = subprocess.run([PY_, gate, hit, '--sources', os.path.join(hit, 'sources.txt')],
                        capture_output=True, text=True, timeout=120)
    rm = subprocess.run([PY_, gate, miss, '--sources', os.path.join(miss, 'sources.txt')],
                        capture_output=True, text=True, timeout=120)
    outm = (rm.stdout or '') + (rm.stderr or '')
    real = rh.returncode == 0 and rm.returncode == 3 and 'بلا سطر في المصدر' in outm
    return {'gate': 'numbers_source', 'rejected': ok and real,
            'why': 'rc=%d · %s · مدعوم %d · بلا مصدر %d'
                   % (r.returncode, out.strip().splitlines()[-1][:60] if out.strip() else '',
                      rh.returncode, rm.returncode)}


def check_text_parity(work):
    """الترقيم: ملفين بنفس العدد يعدّي · عددين مختلفين يفشل · سطر فاضي يفشل.

    الحلقة بتتنشر بصوت من ملف وترقيم من ملف تاني. اختلاف العدد = المشاهد بيشوف
    كارت وهو بيسمع سطر تاني، ومحدش بيلاحظ لأن كل ملف لوحده سليم.
    """
    gate = os.path.join(HERE, '..', 'gates', 'check_text_parity.py')
    ok_ep = _mk_ep(work, 'tp_ok', {'lines_vo.txt': 'سطر أول\nسطر تاني\n',
                                   'beats.csv': 'line,cap\n1,سطر أول\n2,سطر تاني\n'})
    # نفس العدد ونص مختلف — أخطر من العدد المختلف، لأن العدد المتساوي بيطمن.
    textdiff_ep = _mk_ep(work, 'tp_textdiff', {'lines_vo.txt': 'سطر أول\nسطر تاني\n',
                                               'beats.csv': 'line,cap\n1,سطر أول\n2,سطر مختلف\n'})
    bad_ep = _mk_ep(work, 'tp_bad', {'lines_vo.txt': 'سطر أول\nسطر تاني\n',
                                     'beats.csv': 'line,cap\n1,سطر أول\n2,سطر تاني\n3,سطر تالت\n'})
    blank_ep = _mk_ep(work, 'tp_blank', {'lines_vo.txt': 'سطر أول\n\nسطر تالت\n',
                                         'beats.csv': 'line,cap\n1,سطر أول\n2,سطر تالت\n'})
    empty_ep = _mk_ep(work, 'tp_empty', {'README': 'مفيش نص'})
    r = {}
    for k, ep in (('ok', ok_ep), ('bad', bad_ep), ('blank', blank_ep), ('empty', empty_ep),
                  ('textdiff', textdiff_ep)):
        r[k] = subprocess.run([PY_, gate, ep], capture_output=True, text=True,
                              timeout=120).returncode
    # والتوليد: beats.csv لوحده → lines_vo.txt ميكانيكيًا، وبعدها التطابق بيتقاس.
    # الملف المتولّد لازم يسجّل مصدره وبصمته، وإلا يبقى دليل مصنوع.
    gen_ep = _mk_ep(work, 'tp_gen', {'beats.csv': 'line,cap\n1,سطر أول\n2,سطر تاني\n'})
    r_gen = subprocess.run([PY_, gate, gen_ep, '--generate'], capture_output=True, text=True,
                           timeout=120)
    made = os.path.isfile(os.path.join(gen_ep, 'lines_vo.txt'))
    side = os.path.join(gen_ep, 'lines_vo.generated.json')
    recorded = os.path.isfile(side) and 'source_sha256' in open(side, encoding='utf-8').read()
    # ومصدر مش صالح للتوليد (مفيش عمود cap) مابيولّدش حاجة
    bad_src = _mk_ep(work, 'tp_genbad', {'beats.csv': 'line,x\n1,سطر\n'})
    subprocess.run([PY_, gate, bad_src, '--generate'], capture_output=True, text=True, timeout=120)
    refused = not os.path.isfile(os.path.join(bad_src, 'lines_vo.txt'))
    ok = (r['ok'] == 0 and r['bad'] == 3 and r['blank'] == 3 and r['empty'] == 2
          and r['textdiff'] == 3
          and r_gen.returncode == 0 and made and recorded and refused)
    return {'gate': 'text_parity', 'rejected': ok,
            'why': 'مطابق %d · عدد مختلف %d · نص مختلف %d · سطر فاضي %d · بلا نص %d · ولّد %s · سجّل %s · رفض المصدر البايظ %s'
                   % (r['ok'], r['bad'], r['textdiff'], r['blank'], r['empty'],
                      made, recorded, refused)}


def check_vo_manifest_chain(work):
    """سلسلة المانيفست: الصوت بيتاخد من المانيفست بس، ومفيش بحث بالاسم.

    الحادثة: `vo_path` كان بيدوّر على الواف بالاسم لو السطر مش في المانيفست —
    بيلاقي ملف سليم الاسم وغلط المحتوى ويمرّره للتركيب. الاختبار بيقيس التلاتة:
    سطر في المانيفست وبصمته صح يعدّي · بصمة مختلفة توقف · سطر مش في المانيفست
    يوقف (مش يدوّر بالاسم).
    """
    import hashlib
    import importlib.util as _iu
    import json as _json
    repo = os.path.dirname(HERE)
    spec = _iu.spec_from_file_location('aa_probe', os.path.join(repo, 'add_audio.py'))
    try:
        AA = _iu.module_from_spec(spec)
        spec.loader.exec_module(AA)
    except Exception as e:  # noqa: BLE001
        return {'gate': 'vo_manifest_chain', 'rejected': False, 'why': 'add_audio مش محمّل: %s' % str(e)[:80]}
    ep = os.path.join(work, 'vmc')
    os.makedirs(os.path.join(ep, 'vo'), exist_ok=True)
    wav = os.path.join(ep, 'vo', 'line_001.wav')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                    '-i', 'sine=frequency=300:duration=1', '-ar', '24000', '-ac', '1', wav],
                   check=True)
    good_sha = hashlib.sha256(open(wav, 'rb').read()).hexdigest()

    def write_manifest(sha):
        _json.dump({'lines': [{'n': 1, 'file': 'line_001.wav', 'sha256': sha}]},
                   open(os.path.join(ep, 'vo', 'manifest.json'), 'w', encoding='utf-8'))

    def refuses(fn):
        try:
            fn()
            return False
        except SystemExit:
            return True

    write_manifest(good_sha)
    ok_hit = AA.vo_path(ep, {'line': '1'}, 0) == wav
    write_manifest('0' * 64)
    sha_stops = refuses(lambda: AA.vo_path(ep, {'line': '1'}, 0))
    write_manifest(good_sha)
    # سطر ٢: ملف بالاسم موجود في المجلد، ومش في المانيفست — ممنوع ياخده
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                    '-i', 'sine=frequency=400:duration=1', '-ar', '24000', '-ac', '1',
                    os.path.join(ep, 'vo', 'line_002.wav')], check=True)
    name_stops = refuses(lambda: AA.vo_path(ep, {'line': '2'}, 1))
    no_man = os.path.join(work, 'vmc_noman')
    os.makedirs(os.path.join(no_man, 'vo'), exist_ok=True)
    noman_stops = refuses(lambda: AA.vo_path(no_man, {'line': '1'}, 0))
    ok = ok_hit and sha_stops and name_stops and noman_stops
    return {'gate': 'vo_manifest_chain', 'rejected': ok,
            'why': 'مانيفست %s · بصمة %s · اسم %s · بلا مانيفست %s'
                   % (ok_hit, sha_stops, name_stops, noman_stops)}


def check_dup_modules(work):
    """وحدة في مكانين: بلا إعلان → فشل · نسخة معلنة اختلفت عن أصلها → فشل · بعد --write → تعدّي.

    السبب: RULES 70 مكتوبة من زمان، والريبو كان فيه `card_styles.py` مرتين، واحد
    اتصلح والتاني لأ. القاعدة اللي مالهاش فحص بتتنسى — والفحص ده بيثبت إنه بيمسك
    التلات حالات مش بس السليمة.
    """
    root = os.path.join(work, 'dups')
    shutil.rmtree(root, ignore_errors=True)
    for d in ('a', 'b', 'tools'):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    src = os.path.join(root, 'a', 'mod.py')
    cp = os.path.join(root, 'b', 'mod.py')
    open(src, 'w', encoding='utf-8').write('X = 1\n')
    open(cp, 'w', encoding='utf-8').write('X = 2\n')
    tool = os.path.join(HERE, 'dup_modules.py')
    man = os.path.join(root, 'tools', 'DUP_GENERATED.txt')
    rc_undeclared, _ = run([tool, '--root', root, '--manifest', man])
    open(man, 'w', encoding='utf-8').write('b/mod.py | a/mod.py | اختبار\n')
    rc_diverged, _ = run([tool, '--root', root, '--manifest', man])
    rc_fix, _ = run([tool, '--root', root, '--manifest', man, '--write'])
    rc_clean, _ = run([tool, '--root', root, '--manifest', man])
    same_after = open(src, 'rb').read() == open(cp, 'rb').read()
    for d in ('a', 'b'):
        open(os.path.join(root, d, '__init__.py'), 'w', encoding='utf-8').write('')
    rc_init, _ = run([tool, '--root', root, '--manifest', man])
    # ملف نصي بنفس المحتوى في مكانين: نفس العيب، مش عيب بايثون بس.
    open(os.path.join(root, 'a', 'data.json'), 'w', encoding='utf-8').write('{"x": 1}\n')
    open(os.path.join(root, 'b', 'data.json'), 'w', encoding='utf-8').write('{"x": 1}\n')
    rc_txt, _ = run([tool, '--root', root, '--manifest', man])
    open(os.path.join(root, 'tools', 'DUP_GENERATED.txt'), 'a', encoding='utf-8').write(
        'b/data.json | a/data.json | اختبار\n')
    rc_txt_ok, _ = run([tool, '--root', root, '--manifest', man])
    ok = (rc_undeclared == 3 and rc_diverged == 3 and rc_fix == 0
          and rc_clean == 0 and same_after and rc_init == 0
          and rc_txt == 3 and rc_txt_ok == 0)
    return {'gate': 'dup_modules', 'rejected': ok,
            'why': 'بلا إعلان %d · اختلفت %d · --write %d · نضيف %d · مطابقة %s · __init__ %d · '
                   'نصي مكرر %d · نصي معلن %d'
                   % (rc_undeclared, rc_diverged, rc_fix, rc_clean, same_after, rc_init,
                      rc_txt, rc_txt_ok)}


def check_beats_unify(work):
    """توحيد شكل `beats.csv`: الشكل القديم يتكتب فيه الفاصل بنفس قيمته، والصفر يفضل صفر.

    السبب: `float(b.get("gap_after") or GAP)` بتخلي الغياب والصفر حاجة واحدة.
    التوحيد بيكتب القيمة اللي الكود بينفّذها، فالسلوك ما بيتغيّرش — والفحص لازم
    يثبت إنه ما بيتغيّرش، مش بس إن الأمر بيرجع 0.
    """
    tool = os.path.join(HERE, 'beats_unify.py')
    old = os.path.join(work, 'beats_old.csv')
    io2 = __import__('io')
    io2.open(old, 'w', encoding='utf-8').write(
        'line,dur_s,cap,gid\n1,2.0,اول,c01\n2,3.0,تاني,c02\n')
    rc_old, _ = run([tool, old])
    rc_write, _ = run([tool, old, '--write'])
    rc_after, _ = run([tool, old])
    rows = list(csv.DictReader(io2.open(old, encoding='utf-8-sig')))
    vals = [r.get('gap_after') for r in rows]
    cells_kept = ([r.get('cap') for r in rows] == ['اول', 'تاني']
                  and [r.get('dur_s') for r in rows] == ['2.0', '3.0'])
    zero = os.path.join(work, 'beats_zero.csv')
    io2.open(zero, 'w', encoding='utf-8').write(
        'line,dur_s,gap_after\n1,2.0,0\n2,3.0,0.60\n')
    rc_zero, _ = run([tool, zero])
    zrows = list(csv.DictReader(io2.open(zero, encoding='utf-8-sig')))
    zero_kept = (zrows[0].get('gap_after') or '').strip() in ('0', '0.0')
    empty = os.path.join(work, 'beats_empty.csv')
    io2.open(empty, 'w', encoding='utf-8').write(
        'line,dur_s,gap_after\n1,2.0,\n2,3.0,0.60\n')
    rc_empty, _ = run([tool, empty])
    ok = (rc_old == 3 and rc_write == 0 and rc_after == 0
          and vals == ['0.60', '0.60'] and cells_kept
          and rc_zero == 0 and zero_kept and rc_empty == 3)
    return {'gate': 'beats_unify', 'rejected': ok,
            'why': 'قديم %d · كتابة %d · بعدها %d · القيم %s · باقي الخلايا %s · '
                   'صفر %d/%s · فاضي %d'
                   % (rc_old, rc_write, rc_after, vals, cells_kept,
                      rc_zero, zero_kept, rc_empty)}


def check_timing_constants(work):
    """ثوابت التوقيت في كود الرندر: بلا سطر → فشل · دين بلا OPEN_DEBT → فشل · إعلان ميت → فشل.

    السبب: RULES 85 مكتوبة، والرندررز التلاتة كان فيهم `GAP` بـ0.6 و0.6 و0.8
    ومحدش واخد باله — لأن مفيش فحص. والفحص لازم يمسك **الرجوع الصامت**
    (`b.get("gap_after") or GAP`) مش الثابت لوحده، لأن ده اللي بيحوّل الصفر لغياب.
    """
    tool = os.path.join(HERE, 'check_timing_constants.py')
    root = os.path.join(work, 'timing')
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(root)
    io2 = __import__('io')
    io2.open(os.path.join(root, 'rnd.py'), 'w', encoding='utf-8').write(
        'GAP = 0.6\nLEAD, TAIL = 0.4, 0.4\n'
        'def f(b):\n    return float(b.get("gap_after") or GAP)\n')
    allow = os.path.join(root, 'ALLOW.txt')
    rc_none, _ = run([tool, '--root', root, '--allow', allow, '--renderer', 'rnd.py'])
    keys = ['rnd.py:GAP', 'rnd.py:LEAD', 'rnd.py:TAIL', 'rnd.py:@gap_after']
    io2.open(allow, 'w', encoding='utf-8').write(
        ''.join('%s | debt | يتصلح — OPEN_DEBT\n' % k for k in keys))
    rc_full, _ = run([tool, '--root', root, '--allow', allow, '--renderer', 'rnd.py'])
    io2.open(allow, 'w', encoding='utf-8').write(
        ''.join('%s | debt | يتصلح — OPEN_DEBT\n' % k for k in keys[:3]))
    rc_part, _ = run([tool, '--root', root, '--allow', allow, '--renderer', 'rnd.py'])
    io2.open(allow, 'w', encoding='utf-8').write(
        ''.join('%s | debt | يتصلح — OPEN_DEBT\n' % k for k in keys)
        + 'rnd.py:GAP | debt | بلا إشارة\n')
    rc_nodebt, _ = run([tool, '--root', root, '--allow', allow, '--renderer', 'rnd.py'])
    io2.open(allow, 'w', encoding='utf-8').write(
        ''.join('%s | debt | يتصلح — OPEN_DEBT\n' % k for k in keys)
        + 'rnd.py:DEAD | justified | ثابت اتشال\n')
    rc_dead, _ = run([tool, '--root', root, '--allow', allow, '--renderer', 'rnd.py'])
    io2.open(allow, 'w', encoding='utf-8').write(
        ''.join('%s | debt | يتصلح — OPEN_DEBT\n' % k for k in keys))
    rc_back, _ = run([tool, '--root', root, '--allow', allow, '--renderer', 'rnd.py'])
    ok = (rc_none == 3 and rc_full == 0 and rc_part == 3
          and rc_nodebt == 3 and rc_dead == 3 and rc_back == 0)
    return {'gate': 'timing_constants', 'rejected': ok,
            'why': 'بلا سطر %d · مسجل %d · ناقص %d · دين بلا إشارة %d · إعلان ميت %d · رجع %d'
                   % (rc_none, rc_full, rc_part, rc_nodebt, rc_dead, rc_back)}


def check_gate_wiring(work):
    """بوابة مكتوبة ومحدش بينادي عليها: المسموح ثابت، والزيادة بتفشل.

    السبب: شجرة الإنتاج فيها ٩ بوابات قايمة مش مسمّاة في gate_all — تقرير أخضر
    وهو مش بيفحصها. الفحص بيمنع الرقم يكبر، مش بيدّعي إنه صفر.
    """
    tool = os.path.join(HERE, 'check_gate_wiring.py')
    root = os.path.join(work, 'wiring')
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(os.path.join(root, 'gates'))
    io2 = __import__('io')
    io2.open(os.path.join(root, 'gate_all.py'), 'w', encoding='utf-8').write(
        'RUN = ["check_a.py"]\n')
    for name in ('check_a', 'check_b'):
        io2.open(os.path.join(root, 'gates', name + '.py'), 'w', encoding='utf-8').write(
            'import sys\nif __name__ == "__main__":\n    sys.exit(0)\n')
    io2.open(os.path.join(root, 'gates', 'lib.py'), 'w', encoding='utf-8').write('X = 1\n')
    base = os.path.join(root, 'BASE.txt')
    rc_none, _ = run([tool, '--tree', root, '--baseline', base])
    rc_w, _ = run([tool, '--tree', root, '--baseline', base, '--write-baseline',
                   '--why', 'واحد غير موصول في الاختبار'])
    rc_ok, _ = run([tool, '--tree', root, '--baseline', base])
    io2.open(os.path.join(root, 'gates', 'check_c.py'), 'w', encoding='utf-8').write(
        'import sys\nif __name__ == "__main__":\n    sys.exit(0)\n')
    rc_grow, _ = run([tool, '--tree', root, '--baseline', base])
    rc_nowhy, _ = run([tool, '--tree', root, '--baseline', base, '--write-baseline'])
    ok = (rc_none == 3 and rc_w == 0 and rc_ok == 0 and rc_grow == 3 and rc_nowhy == 1)
    return {'gate': 'gate_wiring', 'rejected': ok,
            'why': 'بلا مسموح %d · تسجيل %d · مطابق %d · زيادة %d · بلا سبب %d'
                   % (rc_none, rc_w, rc_ok, rc_grow, rc_nowhy)}


def check_captions(work):
    """بوابة الكابشن: نضيف → ٠ · شكل مانع → ٣ · بلا كابشنات → ٤ (مش ٠).

    المتقاس قبل ما تتوصل: على ٢١ كابشن حقيقي صفر مانع، وبشكل مانع محقون بتمسك.
    و`--strict` ممنوع — بيصرخ على الكلام السليم (rc=1 على النضيف).
    """
    tool = os.path.join(HERE, '..', 'gates', 'check_captions.py')
    ep = os.path.join(work, 'caps_ep')
    shutil.rmtree(ep, ignore_errors=True)
    os.makedirs(ep)
    io2 = __import__('io')
    io2.open(os.path.join(ep, 'cards.csv'), 'w', encoding='utf-8').write(
        'n,title,sub\n1,عربية عائلية بتحرق الطريق.,\n2,والجيل ده قلّل السلندر.,\n')
    rc_ok, _ = run([tool, ep])
    io2.open(os.path.join(ep, 'cards.csv'), 'w', encoding='utf-8').write(
        'n,title,sub\n1,عربية عائلية بتحرق الطريق.,\n2,والجيل ده قلّل الطرمبة.,\n')
    rc_bad, _ = run([tool, ep])
    empty = os.path.join(work, 'caps_empty')
    shutil.rmtree(empty, ignore_errors=True)
    os.makedirs(empty)
    rc_none, _ = run([tool, empty])
    ok = rc_ok == 0 and rc_bad == 3 and rc_none == 4
    return {'gate': 'captions', 'rejected': ok,
            'why': 'نضيف %d · شكل مانع %d · بلا كابشنات %d' % (rc_ok, rc_bad, rc_none)}


def check_empty_input(work):
    """بوابة بتعدّي على مجلد فاضي: المسموح ثابت، والزيادة بتفشل.

    السبب: ٤ بوابات في شجرة الإنتاج بترجع ٠ على مجلد فاضي — «N/A» و«PASS: مفيش
    bed.csv». المدخل الناقص فشل مش إعفاء، والبوابة اللي بتعدّي على فاضي بتحمي
    صفر وتقول تمام.
    """
    tool = os.path.join(HERE, 'check_empty_input.py')
    root = os.path.join(work, 'emptyin')
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(os.path.join(root, 'gates'))
    io2 = __import__('io')
    io2.open(os.path.join(root, 'gates', 'passes.py'), 'w', encoding='utf-8').write(
        'import sys\nsys.exit(0)\n')
    io2.open(os.path.join(root, 'gates', 'fails.py'), 'w', encoding='utf-8').write(
        'import sys\nsys.exit(3)\n')
    allow = os.path.join(root, 'ALLOW.txt')
    base = os.path.join(root, 'BASE.txt')
    io2.open(allow, 'w', encoding='utf-8').write('')
    rc_none, _ = run([tool, '--tree', root, '--allow', allow, '--baseline', base])
    rc_w, _ = run([tool, '--tree', root, '--allow', allow, '--baseline', base,
                   '--write-baseline', '--why', 'واحد بيعدي على فاضي في الاختبار'])
    rc_ok, _ = run([tool, '--tree', root, '--allow', allow, '--baseline', base])
    io2.open(os.path.join(root, 'gates', 'passes2.py'), 'w', encoding='utf-8').write(
        'import sys\nsys.exit(0)\n')
    rc_grow, _ = run([tool, '--tree', root, '--allow', allow, '--baseline', base])
    io2.open(allow, 'w', encoding='utf-8').write('passes2.py | اداة مش بوابة\n')
    rc_allow, _ = run([tool, '--tree', root, '--allow', allow, '--baseline', base])
    ok = (rc_none == 3 and rc_w == 0 and rc_ok == 0 and rc_grow == 3 and rc_allow == 0)
    return {'gate': 'empty_input', 'rejected': ok,
            'why': 'بلا مسموح %d · تسجيل %d · مطابق %d · زيادة %d · باستثناء %d'
                   % (rc_none, rc_w, rc_ok, rc_grow, rc_allow)}


CHECKS = [check_text_gate, check_selftest_honest, check_geometry, check_low_fps, check_smart_crop_keeps_text,
          check_lexicon_paths, check_wer_gate, check_vo_manifest, check_vo_rebless, check_vo_lines_source, check_vo_dupes,
          check_vo_zip, check_secret_scan, check_gitignore_case, check_push_step,
          check_wer_script_attr, check_backup_restore,
          check_voice_qc_door, check_wer_skip_marker, check_short_audio_wired,
          check_gates_inventory, check_gate_constants, check_timeline,
          check_wer_floor,
          check_hook_fails_loudly,
          check_image_res, check_watermark_unreadable, check_audio_no_audio,
          check_claim_source,
          check_source_gate,
          check_caption_ocr, check_card_verify, check_vo_durations_levels,
          check_suite_state,
          check_suite_isolation,
          check_exit_codes, check_exit_code_audit, check_attribution_gate, check_wer_receipt, check_wer_ref, check_wer_cards_shape, check_wer_concat_dur, check_wer_num_norm, check_wer_compare, check_wer_split_warning, check_wer_brief, check_wer_stale, check_word_times, check_card_measure,
          check_verdict_reason, check_inflight_stale, check_input_audit,
          check_worker_smoke, check_publishing_suite, check_ledger_endpoint, check_state_paths, check_commit_email, check_wer_receipt, check_prepublish, check_ci_swallow, check_slot_record, check_slot_alert, check_rule_refs, check_maestro_skip, check_ci_step_timeout,
          check_speech_rate, check_wrap, check_text_overlap, check_claims, check_names,
          check_lexicon_consistency, check_lexicon_build, check_vo_audio, check_numbers_words, check_numbers_source, check_text_parity, check_vo_manifest_chain, check_dup_modules, check_beats_unify, check_timing_constants, check_gate_wiring, check_captions, check_empty_input]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    sys.path.insert(0, HERE)
    work = tempfile.mkdtemp(prefix='gatesel_')
    rows = []
    try:
        for fn in CHECKS:
            try:
                rows.append(fn(work))
            except Exception as e:
                rows.append({'gate': fn.__name__, 'rejected': False, 'error': str(e)[:200]})
    finally:
        shutil.rmtree(work, ignore_errors=True)

    bad = [r for r in rows if not r.get('skipped') and not r.get('rejected')]
    if a.json:
        print(json.dumps({'checks': rows, 'failed': len(bad)}, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            st, detail = format_row(r)
            print('  %-22s %-5s %s' % (r['gate'], st, detail))
        skips = [r for r in rows if r.get('skipped')]
        line = ('%d بوابة · %d رفضت البايظ · %d عدّت البايظ'
                % (len(rows), len(rows) - len(bad) - len(skips), len(bad)))
        if skips:
            line += ' · %d مش قادرة تشتغل هنا (مدخل ناقص)' % len(skips)
        print(line)
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
