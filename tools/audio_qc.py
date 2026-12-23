#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audio_qc.py — قياس جودة الصوت آليًا: LUFS، الذروة، التقطيع، نغمة الشبكة، أرضية الضجيج، الطور.

الهدف: نعرف الفيديو صالح للنشر من ناحية الصوت من غير ما حد يسمعه كله.

    python3 tools/audio_qc.py scan --in /downloads --out /workspace/audio_qc.json --workers 4
    python3 tools/audio_qc.py scan --in FILE.mp4
    python3 tools/audio_qc.py --self-test

القياس:
  I / TP / LRA  من ffmpeg ebur128 (نفس اللي audio_fix بيستخدمه، عشان الأرقام تتفق)
  clip          عدد العينات عند السقف + أطول رن متتالٍ (٣ عينات = تقطيع حقيقي)
  hum50/hum60   نغمة حادة عند تردد الشبكة: فوق جيرانها ١٢ dB، ومستواها فوق -55 dBFS،
                ومؤكدة بتوافقي (١٠٠ هرتز أو ١٥٠ هرتز). مش بالضرورة كهرباء — أي نغمة
                متولّدة عند التردد ده بتتflag، وده مطلوب: بتحرق هيدروم في الميكس.
  noise_floor   مستوى أهدى النوافذ وقت الوقفات (بيتقاس، مش بيتflag)
  phase         ارتباط L/R (سالب = الطور مقلوب)
  silence       نسبة النوافذ اللي تحت -٥٠ dBFS

الأعلام: clipped · peaks_at_ceiling · quiet · loud · silent · hum50 · hum60 ·
        out_of_phase · no_audio
أرضية الضجيج مش flag: صوت القناة متولّد نضيف، والقياس بيتطبع في التقرير للمقارنة بين الحلقات.
"""
import argparse
import json
import math
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

VIDEO_EXT = {'.mp4', '.mov', '.mkv', '.m4v', '.webm', '.avi'}
AUDIO_EXT = {'.mp3', '.wav', '.m4a', '.aac', '.flac', '.ogg', '.opus'}
SR = 48000
WIN = SR // 20          # 50 ms

CLIP_SAMPLE = 0.9995
CLIP_MIN_RUN = 3        # ٣ عينات متتالية على السقف = تقطيع حقيقي
TP_CEIL = -0.3          # true peak أعلى من كده = على السقف
HUM_OVER_DB = 12.0      # فرق فوق جيرانه
HUM_MIN_DBFS = -55.0    # أضعف من كده مش مسموع، مش مهم
HUM_HARM_DB = 6.0       # التوافقي (١٠٠ أو ١٥٠) لازم يبان
NOISE_WINDOW_DB = 20.0  # الوقفات = نوافذ أهدى من مستوى البرنامج بـ20 dB
PHASE_CORR = -0.1
SILENT_RATIO = 0.95
QUIET_LUFS = -20.0
LOUD_LUFS = -9.0


def run(cmd, timeout=1800):
    p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr.decode('utf-8', 'replace')


def probe(path):
    rc, out, err = run(['ffprobe', '-v', 'error', '-print_format', 'json',
                        '-show_format', '-show_streams', path], timeout=120)
    if rc != 0:
        return None, err.strip()[:300]
    return json.loads(out), None


def ebur128(path):
    rc, _, err = run(['ffmpeg', '-v', 'info', '-nostats', '-i', path,
                      '-af', 'ebur128=peak=true', '-f', 'null', '-'])
    I = TP = LRA = None
    for line in err.splitlines():
        s = line.strip()
        if s.startswith('I:') and 'LUFS' in s and I is None:
            try:
                I = float(s.split()[1])
            except Exception:
                pass
        if s.startswith('LRA:') and LRA is None:
            try:
                LRA = float(s.split()[1])
            except Exception:
                pass
        if s.startswith('Peak:') and 'dBFS' in s:
            try:
                TP = float(s.split()[1])
            except Exception:
                pass
    return I, TP, LRA


def pcm(path, channels=1):
    cmd = ['ffmpeg', '-v', 'error', '-vn', '-i', path, '-map', '0:a:0',
           '-ac', str(channels), '-ar', str(SR), '-f', 'f32le', '-']
    rc, out, err = run(cmd)
    if rc != 0 or not out:
        return None
    a = np.frombuffer(out, dtype='<f4')
    if channels > 1:
        a = a[:len(a) // channels * channels].reshape(-1, channels)
    return a


def db(x):
    return 20.0 * math.log10(max(float(x), 1e-12))


def loudest_window(mono, seconds=4):
    n = SR * seconds
    if len(mono) < SR:
        return None
    if len(mono) <= n:
        return mono
    sec = len(mono) // SR
    rms = np.array([np.sqrt(np.mean(mono[i * SR:(i + 1) * SR] ** 2)) for i in range(sec)])
    start = int(np.argmax(rms)) * SR
    return mono[start:start + n]


def tone_metric(mono, f0, windows=6):
    """نغمة ثابتة عند f0 (زي همّ الشبكة) — مش أي صوت واطي عابر.

    بيرجع dict: stable_frac, over_db (وسيط), level_db, h2_db, h3_db.
    الهمّ الكهربائي تردده ثابت تمامًا (٥٠.٠٠ هرتز) وعنده توافقيات فردية،
    فبنشترط: النغمة تبان في ٨٠٪ من النوافذ على نفس التردد ±١ هرتز،
    ومستواها فوق جيرانها ١٢ dB، وفيه توافقي (١٠٠ أو ١٥٠ هرتز).
    صوت موتور بيتحرك بين ٥٠ و٦٠ هرتز مش هيمر من الشرط ده.
    """
    n = SR * 4
    if len(mono) < n * 2:
        return None
    total = len(mono)
    starts = [int(total * i / (windows + 1)) for i in range(1, windows + 1)]
    overs, levels, h2s, h3s, hits = [], [], [], [], 0
    for st in starts:
        seg = mono[st:st + n]
        if len(seg) < n:
            continue
        w = np.hanning(n)
        X = np.abs(np.fft.rfft(seg * w))
        fr = np.fft.rfftfreq(n, 1.0 / SR)
        scale = np.sum(w) / 2.0

        def lvl(f, tol=1.0):
            m = (fr >= f - tol) & (fr <= f + tol)
            return db(X[m].max() / scale) if m.any() else -200.0

        def nbr(f, lo=2.0, hi=15.0):
            m = ((fr >= f - hi) & (fr <= f - lo)) | ((fr >= f + lo) & (fr <= f + hi))
            return db(np.median(X[m]) / scale) if m.any() else -200.0

        over = lvl(f0) - nbr(f0)
        lv = lvl(f0)
        overs.append(over); levels.append(lv)
        h2s.append(lvl(f0 * 2) - nbr(f0 * 2))
        h3s.append(lvl(f0 * 3) - nbr(f0 * 3))
        if over > HUM_OVER_DB and lv > HUM_MIN_DBFS:
            hits += 1
    if not overs:
        return None
    return {'stable_frac': round(hits / len(overs), 2),
            'over_db': round(float(np.median(overs)), 1),
            'level_db': round(float(np.median(levels)), 1),
            'h2_db': round(float(np.median(h2s)), 1),
            'h3_db': round(float(np.median(h3s)), 1)}


def analyse(path):
    t0 = time.time()
    rec = {'file': path, 'name': os.path.basename(path), 'flags': []}
    info, err = probe(path)
    if info is None:
        rec['error'] = err or 'probe failed'
        return rec
    a = next((s for s in info['streams'] if s['codec_type'] == 'audio'), None)
    if a is None:
        rec['flags'].append('no_audio')
        rec['ms'] = int((time.time() - t0) * 1000)
        return rec
    rec['channels'] = int(a.get('channels') or 0)
    rec['acodec'] = a.get('codec_name')
    rec['sample_rate'] = int(a.get('sample_rate') or 0)

    I, TP, LRA = ebur128(path)
    rec['lufs'] = I
    rec['true_peak_dbtp'] = TP
    rec['lra'] = LRA
    if TP is not None and TP > TP_CEIL:
        rec['flags'].append('peaks_at_ceiling')
    if I is not None and I < QUIET_LUFS:
        rec['flags'].append('quiet')
    if I is not None and I > LOUD_LUFS:
        rec['flags'].append('loud')

    # فك ترميز واحد: ستيريو لو المصدر ستيريو، والمالتي بيتحسب منه
    st = pcm(path, 2 if rec['channels'] >= 2 else 1)
    if st is None or st.size == 0:
        rec['error'] = 'decode failed'
        return rec
    mono = st.mean(axis=1) if st.ndim == 2 else st

    clipped = np.abs(mono) >= CLIP_SAMPLE
    n_clip = int(clipped.sum())
    longest = 0
    if n_clip:
        idx = np.flatnonzero(clipped)
        splits = np.split(idx, np.where(np.diff(idx) != 1)[0] + 1)
        longest = max(len(s) for s in splits)
    rec['clip_samples'] = n_clip
    rec['clip_longest_run'] = longest
    if longest >= CLIP_MIN_RUN:
        rec['flags'].append('clipped')

    nwin = mono.size // WIN
    if nwin >= 2:
        rms = np.sqrt(np.mean(mono[:nwin * WIN].reshape(nwin, WIN) ** 2, axis=1))
        rdb = 20 * np.log10(np.maximum(rms, 1e-9))
        program = float(np.percentile(rdb, 90))
        rec['program_dbfs'] = round(program, 1)
        rec['quiet_level_dbfs'] = round(float(np.percentile(rdb, 10)), 1)
        rec['silence_ratio'] = round(float(np.mean(rdb < -50)), 3)
        pauses = rdb[rdb < program - NOISE_WINDOW_DB]
        if pauses.size >= 3:
            rec['noise_floor_dbfs'] = round(float(np.median(pauses)), 1)
        else:
            rec['noise_floor_dbfs'] = None
        if rec['silence_ratio'] >= SILENT_RATIO:
            rec['flags'].append('silent')

    for mains, name in ((50.0, 'hum50'), (60.0, 'hum60')):
        m = tone_metric(mono, mains)
        if not m:
            continue
        rec[name + '_stable'] = m['stable_frac']
        rec[name + '_over_db'] = m['over_db']
        rec[name + '_h2_db'] = m['h2_db']
        rec[name + '_h3_db'] = m['h3_db']
        rec[name + '_dbfs'] = m['level_db']
        if (m['stable_frac'] >= 0.8 and m['over_db'] > HUM_OVER_DB
                and m['level_db'] > HUM_MIN_DBFS and max(m['h2_db'], m['h3_db']) > HUM_HARM_DB):
            rec['flags'].append(name)

    if rec['channels'] >= 2 and st.ndim == 2:
        if len(st) > SR // 2:
            L = st[:, 0].astype(np.float64)
            R = st[:, 1].astype(np.float64)
            if L.std() > 1e-6 and R.std() > 1e-6:
                c = float(np.corrcoef(L, R)[0, 1])
                rec['phase_corr'] = round(c, 3)
                if c < PHASE_CORR:
                    rec['flags'].append('out_of_phase')

    rec['ms'] = int((time.time() - t0) * 1000)
    return rec


def iter_files(inp):
    if os.path.isfile(inp):
        yield inp
        return
    for root, _, files in os.walk(inp):
        for f in sorted(files):
            if os.path.splitext(f)[1].lower() in (VIDEO_EXT | AUDIO_EXT):
                yield os.path.join(root, f)


def cmd_scan(args):
    files = list(iter_files(args.input))
    if not files:
        print('مفيش ملفات صوت/فيديو في المسار ده.', file=sys.stderr)
        return 2
    t0 = time.time()
    out = []
    if args.workers <= 1:
        for f in files:
            out.append(analyse(f))
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(analyse, f): f for f in files}
            for fu in as_completed(futs):
                out.append(fu.result())
    out.sort(key=lambda r: r['file'])
    wall = time.time() - t0
    flagged = [r for r in out if r.get('flags') and r['flags'] != ['no_audio']]
    summary = {'files': len(out), 'flagged': len(flagged), 'wall_s': round(wall, 1),
               'per_file_s': round(wall / max(len(out), 1), 2), 'by_flag': {}}
    for r in out:
        for f in r.get('flags', []):
            summary['by_flag'][f] = summary['by_flag'].get(f, 0) + 1
    report = {'summary': summary, 'results': out}
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
        print(f"{len(out)} ملف · {len(flagged)} فيهم علامة · {wall:.1f}s "
              f"({summary['per_file_s']}s/ملف) -> {args.out}")
    else:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    if args.verbose:
        for r in out:
            if r.get('flags'):
                print(f"  {r['name']}: {','.join(r['flags'])}  I={r.get('lufs')} "
                      f"TP={r.get('true_peak_dbtp')} NF={r.get('noise_floor_dbfs')} "
                      f"hum50={r.get('hum50_over_db')}")
    return 0


# ---------------------------------------------------------------- self-test
def _wav(path, sig, sr=SR):
    import wave
    sig = np.clip(sig, -1.0, 1.0)
    with wave.open(path, 'wb') as w:
        w.setnchannels(1 if sig.ndim == 1 else sig.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((sig * 32767).astype('<i2').tobytes())


def self_test():
    import tempfile
    ok = True
    t = np.arange(int(SR * 3)) / SR
    tmp = tempfile.mkdtemp()

    def check(name, sig, expect, forbid=(), metric=None):
        nonlocal ok
        p = os.path.join(tmp, name + '.wav')
        _wav(p, sig)
        r = analyse(p)
        got = set(r.get('flags', []))
        good = all(e in got for e in expect) and not any(f in got for f in forbid)
        if metric:
            key, op, val = metric
            v = r.get(key)
            m_ok = v is not None and ((op == '>' and v > val) or (op == '<' and v < val))
            good = good and m_ok
        print(f"  {'OK ' if good else 'FAIL'} {name}: flags={sorted(got)} expected={list(expect)}"
              + (f" {metric[0]}={r.get(metric[0])}" if metric else ''))
        if not good:
            ok = False
            print('       metrics:', {k: r.get(k) for k in
                  ('lufs', 'true_peak_dbtp', 'clip_longest_run', 'program_dbfs',
                   'quiet_level_dbfs', 'noise_floor_dbfs', 'hum50_over_db',
                   'hum50_h2_db', 'hum50_h3_db', 'phase_corr')})
        return r

    clean = 0.25 * np.sin(2 * np.pi * 440 * t)
    check('clean_440', clean, [], forbid=('clipped', 'hum50', 'hum60', 'silent'))

    clipped = np.clip(1.8 * np.sin(2 * np.pi * 300 * t), -1, 1)
    check('clipped_300', clipped, ['clipped', 'peaks_at_ceiling'])

    t12 = np.arange(int(SR * 12)) / SR          # الهمّ محتاج نوافذ كفاية عشان الثبات
    hum = 0.25 * np.sin(2 * np.pi * 440 * t12) + 0.02 * np.sin(2 * np.pi * 50 * t12) \
        + 0.012 * np.sin(2 * np.pi * 100 * t12) + 0.010 * np.sin(2 * np.pi * 150 * t12)
    check('hum_50', hum, ['hum50'], forbid=('hum60',))

    # صوت موتور متحرك بين ٥٠ و٦٠ هرتز: مش همّ، ممنوع يتflag
    sweep_f = 50 + 10 * (t12 / t12[-1])
    sweep = 0.25 * np.sin(2 * np.pi * 440 * t12) + 0.06 * np.sin(2 * np.pi * np.cumsum(sweep_f) / SR)
    check('engine_sweep_50_60', sweep, [], forbid=('hum50', 'hum60'))

    check('silence', np.zeros(int(SR * 2)), ['silent'])

    # نبضات + همس: أرضية الضجيج لازم تتقاس من الوقفات
    rng = np.random.default_rng(7)
    gate = (np.floor(t / 0.3) % 2 == 0).astype(float)
    hiss = 0.25 * gate * np.sin(2 * np.pi * 220 * t) + 0.012 * rng.standard_normal(t.size)
    check('pulsed_with_hiss', hiss, [], forbid=('hum50', 'clipped'),
          metric=('noise_floor_dbfs', '>', -45.0))

    import wave
    st = np.stack([clean, -clean], axis=1)
    p = os.path.join(tmp, 'out_of_phase.wav')
    with wave.open(p, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(st, -1, 1) * 32767).astype('<i2').tobytes())
    r = analyse(p)
    good = 'out_of_phase' in r.get('flags', [])
    print(f"  {'OK ' if good else 'FAIL'} out_of_phase: flags={sorted(r.get('flags', []))} "
          f"corr={r.get('phase_corr')}")
    ok = ok and good

    print('SELF-TEST', 'PASSED' if ok else 'FAILED')
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description='قياس جودة الصوت آليًا')
    ap.add_argument('--self-test', action='store_true')
    sub = ap.add_subparsers(dest='cmd')
    s = sub.add_parser('scan')
    s.add_argument('--in', dest='input', required=True)
    s.add_argument('--out', default=None)
    s.add_argument('--workers', type=int, default=4)
    s.add_argument('--verbose', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.cmd == 'scan':
        return cmd_scan(args)
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
