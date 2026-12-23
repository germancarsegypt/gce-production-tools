#!/usr/bin/env python3
"""Bulk audio repair for videos: measure loudness/true-peak, fix to broadcast target,
verify the result. The video stream is copied, never re-encoded.

Targets (default): integrated -14 LUFS (+/-1), true peak <= -1.0 dBTP.

Usage:
  python3 audio_fix.py scan --in DIR --out report.json [--workers 8]
  python3 audio_fix.py fix  --in DIR --out OUTDIR [--workers 4] [--lufs -14] [--tp -1.5]
"""
import argparse, json, os, re, subprocess, time
from concurrent.futures import ProcessPoolExecutor, as_completed

VIDEO_EXT = {'.mp4', '.mov', '.mkv', '.m4v', '.webm'}
LUFS_TOL = 1.0
TP_LIMIT = -1.0


def run(cmd, timeout=3600):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def has_audio(path):
    rc, out, _ = run(['ffprobe', '-v', 'error', '-select_streams', 'a',
                      '-show_entries', 'stream=index', '-of', 'csv=p=0', path], timeout=120)
    return rc == 0 and bool(out.strip())


def measure(path):
    """Integrated LUFS + true peak (dBTP) via ebur128."""
    rc, out, err = run(['ffmpeg', '-v', 'info', '-nostats', '-i', path,
                        '-af', 'ebur128=peak=true', '-f', 'null', '-'], timeout=3600)
    I = TP = None
    for line in err.splitlines():
        s = line.strip()
        if s.startswith('I:') and 'LUFS' in s:
            m = re.search(r'I:\s*(-?\d+(?:\.\d+)?)', s)
            if m: I = float(m.group(1))
        if s.startswith('Peak:') and 'dBFS' in s:
            m = re.search(r'Peak:\s*(-?\d+(?:\.\d+)?)', s)
            if m: TP = float(m.group(1))
    return I, TP


def loudnorm_measure(path, lufs, tp):
    rc, out, err = run(['ffmpeg', '-v', 'info', '-nostats', '-i', path,
                        '-af', f'loudnorm=I={lufs}:TP={tp}:LRA=11:print_format=json',
                        '-f', 'null', '-'], timeout=3600)
    m = re.findall(r'\{[^{}]*"input_i"[^{}]*\}', err, re.S)
    if not m:
        return None
    try:
        return json.loads(m[-1])
    except Exception:
        return None


def in_range(I, TP, lufs):
    if I is None or TP is None:
        return False
    return abs(I - lufs) <= LUFS_TOL and TP <= TP_LIMIT


def analyse(path, lufs=-14):
    t0 = time.time()
    rec = {'file': path, 'name': os.path.basename(path)}
    rc, out, _ = run(['ffprobe', '-v', 'error', '-print_format', 'json',
                      '-show_format', '-show_streams', path], timeout=120)
    if rc != 0:
        rec['error'] = 'probe failed'
        return rec
    info = json.loads(out)
    rec['duration'] = float(info['format'].get('duration') or 0)
    rec['size_mb'] = round(int(info['format'].get('size') or 0) / 1e6, 2)
    if not has_audio(path):
        rec['issues'] = ['no_audio']
        rec['lufs'] = None
        rec['true_peak'] = None
        rec['scan_seconds'] = round(time.time() - t0, 1)
        return rec
    I, TP = measure(path)
    rec['lufs'] = I
    rec['true_peak'] = TP
    issues = []
    if I is None:
        issues.append('measure_failed')
    else:
        if abs(I - lufs) > LUFS_TOL:
            issues.append('loudness_low' if I < lufs else 'loudness_high')
        if TP is not None and TP > TP_LIMIT:
            issues.append('peak_high')
    rec['issues'] = issues
    rec['scan_seconds'] = round(time.time() - t0, 1)
    return rec


def fix_one(args):
    path, outdir, lufs, tp, crf_audio_kbps = args
    t0 = time.time()
    # single measurement pass: loudnorm's own report gives the "before" numbers,
    # so a clean file costs exactly one decode.
    rec = {'file': path, 'name': os.path.basename(path)}
    rc, out, _ = run(['ffprobe', '-v', 'error', '-print_format', 'json',
                      '-show_format', path], timeout=120)
    if rc != 0:
        rec['error'] = 'probe failed'
        return rec
    fmt = json.loads(out)['format']
    rec['duration'] = float(fmt.get('duration') or 0)
    rec['size_mb'] = round(int(fmt.get('size') or 0) / 1e6, 2)
    if not has_audio(path):
        rec['issues'] = ['no_audio']
        rec['action'] = 'skipped'
        return rec
    first = loudnorm_measure(path, lufs, tp)
    if not first:
        rec['error'] = 'loudnorm measure failed'
        return rec
    try:
        rec['lufs'] = float(first['input_i'])
        rec['true_peak'] = float(first['input_tp'])
    except Exception:
        rec['error'] = 'unparsable loudnorm report'
        return rec
    issues = []
    if abs(rec['lufs'] - lufs) > LUFS_TOL:
        issues.append('loudness_low' if rec['lufs'] < lufs else 'loudness_high')
    if rec['true_peak'] > TP_LIMIT:
        issues.append('peak_high')
    rec['issues'] = issues
    if not issues:
        rec['action'] = 'skipped_clean'
        rec['fix_seconds'] = round(time.time() - t0, 1)
        return rec
    os.makedirs(outdir, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(outdir, base + '_audiofix.mp4')
    attempts = []
    cur = path
    final = None
    for attempt in range(1, 3):
        meas = first if attempt == 1 else loudnorm_measure(cur, lufs, tp)
        if not meas:
            rec['error'] = 'loudnorm measure failed'
            return rec
        af = (f"loudnorm=I={lufs}:TP={tp}:LRA=11:"
              f"measured_I={meas['input_i']}:measured_LRA={meas['input_lra']}:"
              f"measured_TP={meas['input_tp']}:measured_thresh={meas['input_thresh']}:"
              f"offset={meas['target_offset']}:linear=true")
        cmd = ['ffmpeg', '-y', '-v', 'error', '-i', cur,
               '-c:v', 'copy', '-af', af,
               '-c:a', 'aac', '-b:a', f'{crf_audio_kbps}k', '-ar', '48000',
               '-movflags', '+faststart', out]
        rc, so, se = run(cmd)
        if rc != 0:
            rec['error'] = se.strip()[:300]
            return rec
        I2, TP2 = measure(out)
        attempts.append({'attempt': attempt, 'lufs': I2, 'true_peak': TP2})
        final = (I2, TP2)
        if in_range(I2, TP2, lufs):
            break
        # second pass: correct the residual gain directly
        if I2 is not None:
            gain = round(lufs - I2, 2)
            tmp = out + '.tmp.mp4'
            cmd = ['ffmpeg', '-y', '-v', 'error', '-i', out,
                   '-c:v', 'copy', '-af', f'volume={gain}dB,alimiter=limit=0.79:level=false',
                   '-c:a', 'aac', '-b:a', f'{crf_audio_kbps}k', '-ar', '48000',
                   '-movflags', '+faststart', tmp]
            rc, so, se = run(cmd)
            if rc == 0:
                os.replace(tmp, out)
                I3, TP3 = measure(out)
                attempts.append({'attempt': 'gain_correction', 'gain_db': gain,
                                 'lufs': I3, 'true_peak': TP3})
                final = (I3, TP3)
            break
    rec['action'] = 'fixed'
    rec['out'] = out
    rec['attempts'] = attempts
    rec['out_lufs'] = final[0] if final else None
    rec['out_true_peak'] = final[1] if final else None
    rec['verified'] = in_range(rec['out_lufs'], rec['out_true_peak'], lufs)
    rec['out_size_mb'] = round(os.path.getsize(out) / 1e6, 2) if os.path.exists(out) else None
    rec['fix_seconds'] = round(time.time() - t0, 1)
    rec['speed_x'] = round(rec['duration'] / rec['fix_seconds'], 1) if rec['fix_seconds'] else None
    return rec


def collect(inp):
    files = []
    if os.path.isfile(inp):
        files = [inp]
    else:
        for root, _, names in os.walk(inp):
            for n in names:
                if os.path.splitext(n)[1].lower() in VIDEO_EXT:
                    files.append(os.path.join(root, n))
    return sorted(files)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['scan', 'fix'])
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--out', dest='out', required=True)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--lufs', type=float, default=-14.0)
    ap.add_argument('--tp', type=float, default=-1.5)
    ap.add_argument('--bitrate', type=int, default=192)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    files = collect(a.inp)
    if a.limit:
        files = files[:a.limit]
    print(f'{len(files)} files', flush=True)
    t0 = time.time()
    results = []
    if a.mode == 'scan':
        with ProcessPoolExecutor(max_workers=a.workers) as ex:
            futs = {ex.submit(analyse, f, a.lufs): f for f in files}
            for i, fu in enumerate(as_completed(futs), 1):
                r = fu.result(); results.append(r)
                print(f'[{i}/{len(files)}] {r["name"]}: LUFS={r.get("lufs")} TP={r.get("true_peak")} -> {",".join(r.get("issues") or []) or "ok"}', flush=True)
    else:
        with ProcessPoolExecutor(max_workers=a.workers) as ex:
            futs = {ex.submit(fix_one, (f, a.out, a.lufs, a.tp, a.bitrate)): f for f in files}
            for i, fu in enumerate(as_completed(futs), 1):
                r = fu.result(); results.append(r)
                print(f'[{i}/{len(files)}] {r["name"]}: {r.get("action")} verified={r.get("verified")} LUFS={r.get("out_lufs")} TP={r.get("out_true_peak")}', flush=True)
    wall = round(time.time() - t0, 1)
    need = [r for r in results if r.get('issues') and 'no_audio' not in r['issues']]
    summary = {
        'mode': a.mode, 'files': len(files), 'wall_seconds': wall,
        'video_seconds': round(sum(r.get('duration') or 0 for r in results), 1),
        'needing_fix': len(need), 'no_audio': sum(1 for r in results if 'no_audio' in (r.get('issues') or [])),
        'issue_counts': {},
        'fixed': sum(1 for r in results if r.get('action') == 'fixed'),
        'verified_ok': sum(1 for r in results if r.get('verified')),
        'verified_fail': sum(1 for r in results if r.get('action') == 'fixed' and not r.get('verified')),
    }
    for r in results:
        for i in (r.get('issues') or []):
            summary['issue_counts'][i] = summary['issue_counts'].get(i, 0) + 1
    if a.mode == 'fix':
        fx = [r['fix_seconds'] for r in results if r.get('fix_seconds')]
        if fx:
            summary['fix_seconds_total'] = round(sum(fx), 1)
            summary['avg_speed_x'] = round(summary['video_seconds'] / sum(fx), 1)
    rp = a.out
    if a.mode == 'fix' and not a.out.lower().endswith('.json'):
        rp = os.path.join(a.out, 'audio_report.json')
    os.makedirs(os.path.dirname(os.path.abspath(rp)) or '.', exist_ok=True)
    with open(rp, 'w', encoding='utf-8') as f:
        json.dump({'summary': summary, 'files': results}, f, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
