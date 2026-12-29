#!/usr/bin/env python3
"""Batch video repair: judder/VFR normalisation + audio loudness fix.

Scan mode tells you which files are actually broken (cheap: decode only).
Repair mode writes fixed copies next to an output dir; originals are never touched.

Usage:
  python3 repair_batch.py scan  --in DIR [--out report.json] [--workers 8]
  python3 repair_batch.py fix   --in DIR --out OUTDIR [--workers 4] [--crf 18] [--lufs -14]
"""
import argparse, json, os, subprocess, sys, time, shutil
from concurrent.futures import ProcessPoolExecutor, as_completed

JUDDER_FLAG = False
VIDEO_EXT = {'.mp4', '.mov', '.mkv', '.m4v', '.webm', '.avi'}
STD_RATES = [23.976, 24, 25, 29.97, 30, 50, 59.94, 60]


def run(cmd, timeout=1800):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def probe(path):
    rc, out, err = run(['ffprobe', '-v', 'error', '-print_format', 'json',
                        '-show_format', '-show_streams', path], timeout=120)
    if rc != 0:
        return None, err.strip()[:400]
    return json.loads(out), None


def vfr_detect(path):
    """Returns (vfr_ratio, n_frames). 0.0 = constant frame rate."""
    rc, out, err = run(['ffmpeg', '-v', 'info', '-i', path, '-vf', 'vfrdet',
                        '-f', 'null', '-'], timeout=1800)
    txt = err
    for line in txt.splitlines():
        if 'VFR:' in line:
            try:
                part = line.split('VFR:')[1].split()[0]
                frames = line.split('(')[1].split(')')[0]
                n, d = frames.split('/')
                return float(part), int(n), int(d)
            except Exception:
                pass
    return None, None, None


def loudness(path):
    """Integrated LUFS + true peak via ebur128."""
    rc, out, err = run(['ffmpeg', '-v', 'info', '-i', path, '-af', 'ebur128=peak=true',
                        '-f', 'null', '-'], timeout=1800)
    I = TP = None
    for line in err.splitlines():
        s = line.strip()
        if s.startswith('I:') and 'LUFS' in s:
            try: I = float(s.split()[1])
            except Exception: pass
        if s.startswith('Peak:') and 'dBFS' in s:
            try: TP = float(s.split()[1])
            except Exception: pass
    return I, TP


def nearest_std(rate):
    return min(STD_RATES, key=lambda r: abs(r - rate))



def judder_metric(path, max_frames=240, width=160):
    """Frame-to-frame motion cadence. High zero_frac or high cv = judder risk."""
    import io, statistics
    from PIL import Image, ImageChops, ImageStat
    cmd = ['ffmpeg', '-v', 'error', '-i', path, '-frames:v', str(max_frames),
           '-vf', f'scale={width}:-2,format=gray', '-f', 'rawvideo', '-']
    p = subprocess.run(cmd, capture_output=True, timeout=1800)
    raw = p.stdout
    if not raw:
        return None
    # infer frame size from first frame: we asked for width x auto height; re-probe
    info, _ = probe(path)
    v = next((x for x in info['streams'] if x['codec_type'] == 'video'), None) if info else None
    if not v:
        return None
    h = int(round(width * int(v['height']) / int(v['width']) / 2) * 2)
    fsz = width * h
    n = len(raw) // fsz
    if n < 3:
        return None
    diffs = []
    prev = None
    for i in range(n):
        im = Image.frombytes('L', (width, h), raw[i*fsz:(i+1)*fsz])
        if prev is not None:
            diffs.append(ImageStat.Stat(ImageChops.difference(im, prev)).mean[0])
        prev = im
    mean = statistics.fmean(diffs) if diffs else 0.0
    if mean <= 0.01:
        return {'frames': n, 'mean_diff': 0.0, 'cv': None, 'zero_frac': None, 'note': 'static'}
    sd = statistics.pstdev(diffs)
    zero_frac = sum(1 for d in diffs if d < 0.2 * mean) / len(diffs)
    return {'frames': n, 'mean_diff': round(mean, 3), 'cv': round(sd / mean, 3),
            'zero_frac': round(zero_frac, 3)}

def analyse(path, judder=False):
    t0 = time.time()
    rec = {'file': path, 'name': os.path.basename(path), 'issues': []}
    info, err = probe(path)
    if info is None:
        rec['error'] = err or 'probe failed'
        return rec
    v = next((s for s in info['streams'] if s['codec_type'] == 'video'), None)
    a = next((s for s in info['streams'] if s['codec_type'] == 'audio'), None)
    if v is None:
        rec['error'] = 'no video stream'
        return rec
    rec['width'] = int(v.get('width') or 0)
    rec['height'] = int(v.get('height') or 0)
    rec['vcodec'] = v.get('codec_name')
    rec['duration'] = float(info['format'].get('duration') or 0)
    rec['size_mb'] = round(int(info['format'].get('size') or 0) / 1e6, 2)
    try:
        num, den = v.get('avg_frame_rate', '0/0').split('/')
        avg = float(num) / float(den) if float(den) else 0.0
    except Exception:
        avg = 0.0
    try:
        num, den = v.get('r_frame_rate', '0/0').split('/')
        nom = float(num) / float(den) if float(den) else 0.0
    except Exception:
        nom = 0.0
    rec['avg_fps'] = round(avg, 3)
    rec['nominal_fps'] = round(nom, 3)
    rec['has_audio'] = a is not None

    if not a:
        rec['issues'].append('no_audio')
    if avg and nom and abs(avg - nom) > 0.5:
        rec['issues'].append('fps_mismatch')
    if avg and avg < 23.5:
        rec['issues'].append('fps_below_30')

    vfr, n, d = vfr_detect(path)
    if vfr is not None:
        rec['vfr_ratio'] = round(vfr, 3)
        if vfr > 0.01:
            rec['issues'].append('vfr')

    if a is not None:
        I, TP = loudness(path)
        rec['lufs'] = I
        rec['true_peak'] = TP
        if I is not None and (I < -20 or I > -12):
            rec['issues'].append('loudness')
        if TP is not None and TP > -0.5:
            rec['issues'].append('clipping_risk')

    if judder:
        jm = judder_metric(path)
        if jm:
            rec['judder'] = jm
            if jm.get('zero_frac') is not None and jm['zero_frac'] > 0.25:
                rec['issues'].append('judder_dupes')
    rec['scan_seconds'] = round(time.time() - t0, 1)
    return rec


def fix_one(args):
    path, outdir, crf, lufs, force_fps = args
    rec = analyse(path)
    if rec.get('error'):
        return rec
    if not rec['issues']:
        rec['action'] = 'skipped_clean'
        return rec
    t0 = time.time()
    os.makedirs(outdir, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(outdir, base + '_fixed.mp4')
    target = force_fps or nearest_std(rec['avg_fps'] or rec['nominal_fps'] or 30)
    cmd = ['ffmpeg', '-y', '-v', 'error', '-i', path,
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', str(crf),
           '-r', str(target), '-fps_mode', 'cfr', '-pix_fmt', 'yuv420p']
    if rec['has_audio']:
        cmd += ['-af', f'loudnorm=I={lufs}:TP=-1.5:LRA=11,aresample=async=1',
                '-c:a', 'aac', '-b:a', '160k', '-ar', '48000']
    else:
        cmd += ['-an']
    cmd += ['-movflags', '+faststart', out]
    rc, so, se = run(cmd)
    rec['encode_seconds'] = round(time.time() - t0, 1)
    if rc != 0:
        rec['error'] = se.strip()[:400]
        return rec
    post = analyse(out)
    rec['action'] = 'fixed'
    rec['out'] = out
    rec['out_size_mb'] = post.get('size_mb')
    rec['out_fps'] = post.get('avg_fps')
    rec['out_lufs'] = post.get('lufs')
    rec['out_issues'] = post.get('issues')
    rec['speed_x'] = round(rec['duration'] / rec['encode_seconds'], 2) if rec['encode_seconds'] else None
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
    ap.add_argument('--crf', type=int, default=18)
    ap.add_argument('--lufs', type=float, default=-14)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--judder', action='store_true', help='measure motion cadence (slower)')
    ap.add_argument('--force-fps', dest='force_fps', type=int, default=0, help='force output fps (e.g. 30)')
    a = ap.parse_args()

    global JUDDER_FLAG
    JUDDER_FLAG = a.judder
    if a.force_fps == 0:
        a.force_fps = None
    files = collect(a.inp)

    if not files:
        print("مفيش ملفات في %s — الأداة ماعدّتش على حاجة" % a.inp)
        return 2
    if a.limit:
        files = files[:a.limit]
    print(f'{len(files)} video files', flush=True)
    t0 = time.time()
    results = []
    if a.mode == 'scan':
        with ProcessPoolExecutor(max_workers=a.workers) as ex:
            futs = {ex.submit(analyse, f, JUDDER_FLAG): f for f in files}
            for i, fu in enumerate(as_completed(futs), 1):
                r = fu.result(); results.append(r)
                print(f'[{i}/{len(files)}] {r["name"]}: {",".join(r.get("issues") or []) or "clean"}', flush=True)
    else:
        with ProcessPoolExecutor(max_workers=a.workers) as ex:
            futs = {ex.submit(fix_one, (f, a.out, a.crf, a.lufs, a.force_fps)): f for f in files}
            for i, fu in enumerate(as_completed(futs), 1):
                r = fu.result(); results.append(r)
                print(f'[{i}/{len(files)}] {r["name"]}: {r.get("action") or r.get("error")}', flush=True)

    wall = round(time.time() - t0, 1)
    need = [r for r in results if r.get('issues')]
    summary = {
        'mode': a.mode, 'files': len(files), 'wall_seconds': wall,
        'needing_repair': len(need),
        'issue_counts': {},
        'video_seconds': round(sum(r.get('duration') or 0 for r in results), 1),
        'fixed': sum(1 for r in results if r.get('action') == 'fixed'),
    }
    for r in results:
        for i in (r.get('issues') or []):
            summary['issue_counts'][i] = summary['issue_counts'].get(i, 0) + 1
    if a.mode == 'fix':
        enc = [r['encode_seconds'] for r in results if r.get('encode_seconds')]
        if enc:
            summary['encode_seconds_total'] = round(sum(enc), 1)
            summary['avg_speed_x'] = round(summary['video_seconds'] / sum(enc), 2)
    report_path = a.out
    if a.mode == 'fix' and not a.out.lower().endswith('.json'):
        report_path = os.path.join(a.out, 'report.json')
    os.makedirs(os.path.dirname(os.path.abspath(report_path)) or '.', exist_ok=True)
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump({'summary': summary, 'files': results}, f, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    # sys.exit مهم: من غيره كل return من main() بيترمي، والأداة بتخرج ٠
    # دايمًا — يعني كل قرار جواها مالوش أي أثر على اللي بيناديها.
    sys.exit(main())
