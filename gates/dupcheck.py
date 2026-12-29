#!/usr/bin/env python3
"""Archive-duplicate gate for a new master.

Compares a master against every archived master on disk, using SSIM on frames
sampled at the same points in time. This needs no reference encode: the archive
IS the reference. It answers the question that actually bit us - "is this the
same video we already published?" - rather than "how much did the encode lose?".

Verdict rules (main, 28 Dec 2026):
  majority of frames > 0.95 AND at least 70% of them line up at the same
  absolute moment against one archive file             -> FAIL (it is a copy)
  A high median on its own is not enough: one shared template makes every
  episode look alike, and the real tell is synchronisation, not appearance.
  median in 0.85..0.95                                -> REVIEW (tell main)
  below 0.85                                          -> PASS (new)

Usage:
  python3 dupcheck.py <file> [--frames 10] [--dur-tol 3.0] [--json]
Exit codes: 0 PASS, 2 REVIEW, 3 FAIL, 1 error.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

STATE = os.environ.get('GCE_STATE', '/downloads/gce_state')
INDEX = os.path.join(STATE, 'archive_index.tsv')
ROOTS = ['/downloads']
VID = ('.mp4', '.mov', '.mkv', '.m4v')
FRAME_W = 320


def run(cmd, timeout=120):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return (p.stdout or '') + (p.stderr or '')


def probe_duration(path):
    out = run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
               '-of', 'default=nw=1:nk=1', path], timeout=60)
    try:
        return float(out.strip().splitlines()[0])
    except Exception:
        return None


def build_index():
    rows = []
    for root in ROOTS:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in ('__pycache__', 'node_modules', 'superseded')]
            for fn in filenames:
                if not fn.lower().endswith(VID):
                    continue
                p = os.path.join(dirpath, fn)
                try:
                    size = os.path.getsize(p)
                except OSError:
                    continue
                if size < 200_000:          # fragments and stubs are not masters
                    continue
                dur = probe_duration(p)
                if dur is None or dur < 5:
                    continue
                rows.append((p, dur, size))
    rows.sort()
    with open(INDEX, 'w', encoding='utf-8') as f:
        for p, dur, size in rows:
            f.write(f'{p}\t{dur:.3f}\t{size}\n')
    return rows


def load_index():
    if not os.path.isfile(INDEX):
        return build_index()
    rows = []
    with open(INDEX, encoding='utf-8') as f:
        for line in f:
            parts = line.rstrip('\n').split('\t')
            if len(parts) == 3:
                try:
                    rows.append((parts[0], float(parts[1]), int(parts[2])))
                except ValueError:
                    pass
    return rows


def sample_times(common_dur, n):
    """Absolute timestamps used for BOTH files, so two frames compared against
    each other really are the same moment in the video. A copy lines up in time;
    two different episodes that share one template do not."""
    return [common_dur * (i + 0.5) / n for i in range(n)]


def grab_frames(path, times, outdir, tag):
    out = []
    for i, t in enumerate(times):
        p = os.path.join(outdir, f'{tag}_{i:02d}.png')
        run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{t:.3f}', '-i', path,
             '-frames:v', '1', '-vf', f'scale={FRAME_W}:-2', '-y', p], timeout=60)
        if os.path.isfile(p) and os.path.getsize(p) > 0:
            out.append((t, p))
    return out


def ssim_pair(a, b):
    out = run(['ffmpeg', '-nostdin', '-v', 'info', '-i', a, '-i', b,
               '-lavfi', 'ssim', '-f', 'null', '-'], timeout=60)
    m = re.search(r'All:([0-9.]+)', out)
    return float(m.group(1)) if m else None



# ---- TEXT-FIRST DUPLICATE TEST (main, 29 Dec 10:40) -------------------------
# Frames measure the house template: every episode shares the same card, the same
# dark background and the same text position, so two unrelated episodes sit at
# 0.80-0.90. The content is in the speech. So the verdict is decided on the
# transcript, and the frame number is printed as an indicator only.
TEXT_CACHE = os.path.join(STATE, 'transcripts')
TEXT_FAIL = 0.6   # at or above this the two are the same episode
TEXT_PASS = 0.3   # below this the content is different

def _md5(path):
    import hashlib
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

def _has_audio(path):
    import subprocess
    try:
        p = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a',
                            '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', path],
                           capture_output=True, text=True, timeout=60)
        return 'audio' in p.stdout
    except Exception:
        return False

def transcript(path):
    """Cached transcript of a video's audio, or None when it carries no speech."""
    import os, subprocess, re
    if not _has_audio(path):
        return None
    os.makedirs(TEXT_CACHE, exist_ok=True)
    out = os.path.join(TEXT_CACHE, _md5(path) + '.txt')
    if os.path.exists(out):
        t = open(out, encoding='utf-8').read()
        return t or None
    wav = out + '.wav'
    try:
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', path, '-ac', '1', '-ar', '16000', wav],
                       check=True, timeout=600)
        from faster_whisper import WhisperModel
        m = WhisperModel('small', device='cpu', compute_type='int8')
        segs, _ = m.transcribe(wav, language='ar', vad_filter=True)
        txt = ' '.join(sg.text.strip() for sg in segs)
    except Exception as e:
        try: os.remove(wav)
        except OSError: pass
        return None
    try: os.remove(wav)
    except OSError: pass
    with open(out, 'w', encoding='utf-8') as f:
        f.write(txt)
    return txt or None

def text_similarity(a, b):
    """Jaccard over normalised Arabic words. None when either side has no speech."""
    import re
    ta, tb = transcript(a), transcript(b)
    if not ta or not tb:
        return None
    def words(t):
        t = re.sub(r'[^\u0600-\u06FF\s]', ' ', t)
        return {w for w in t.split() if len(w) > 1}
    wa, wb = words(ta), words(tb)
    if not wa or not wb:
        return None
    return len(wa & wb) / len(wa | wb)
# ---------------------------------------------------------------------------

def main(argv):
    if len(argv) < 2:
        print('usage: dupcheck.py <file> [--frames N] [--dur-tol S] [--json]')
        return 3
    path = argv[1]
    n = 10
    tol = 1.0
    as_json = '--json' in argv
    for i, a in enumerate(argv):
        if a == '--frames':
            n = int(argv[i + 1])
        if a == '--dur-tol':
            tol = float(argv[i + 1])
    if not os.path.isfile(path):
        print(f'error: {path} not found')
        return 3
    dur = probe_duration(path)
    if not dur:
        print(f'error: cannot read duration of {path}')
        return 3

    index = load_index()
    cands = [(p, d, s) for p, d, s in index
             if p != os.path.abspath(path) and abs(d - dur) <= tol]
    if not as_json:
        print(f'file: {os.path.basename(path)}  dur {dur:.3f}s  archive files {len(index)}  '
              f'duration-matches {len(cands)}')

    result = {'file': path, 'duration': dur, 'archive_size': len(index),
              'candidates': len(cands), 'matches': [], 'verdict': 'PASS', 'reason': ''}
    if not cands:
        result['reason'] = 'no archive file has a comparable duration'
        if as_json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print('PASS - no archive file has a comparable duration')
        return 0

    tmp = tempfile.mkdtemp(prefix='dupcheck-')
    times = sample_times(dur, n)
    mine = grab_frames(path, times, tmp, 'new')
    if len(mine) < 3:
        print('error: could not extract frames from the new master')
        return 3

    # Stage 1 - cheap screen on a third of the frames, so a 44 s master is not
    # compared frame by frame against every short in the archive.
    screen_n = max(3, n // 3)
    screen = []
    for cand, cdur, csize in cands:
        ct = [t for t in sample_times(min(dur, cdur), screen_n) if t < cdur - 0.1]
        theirs = grab_frames(cand, ct, tmp, 'arc')
        scores = []
        for (t, fa), (t2, fb) in zip(mine, theirs):
            v = ssim_pair(fa, fb)
            if v is not None:
                scores.append(v)
        for _, f in theirs:
            try:
                os.unlink(f)
            except OSError:
                pass
        if scores:
            scores.sort()
            screen.append((scores[len(scores) // 2], cand, cdur))
    screen.sort(reverse=True)

    # Stage 2 - full frame set on the three most similar candidates.
    best = None
    for screen_med, cand, cdur in screen[:3]:
        ct = [t for t in times if t < cdur - 0.1]
        theirs = grab_frames(cand, ct, tmp, 'arc')
        scores = []
        for (t, fa), (t2, fb) in zip(mine, theirs):
            v = ssim_pair(fa, fb)
            if v is not None:
                scores.append(v)
        for _, f in theirs:
            try:
                os.unlink(f)
            except OSError:
                pass
        if not scores:
            continue
        scores.sort()
        med = scores[len(scores) // 2]
        over = sum(1 for v in scores if v > 0.95)
        entry = {'archive_file': cand, 'median_ssim': round(med, 4),
                 'frames': len(scores), 'frames_over_0.95': over,
                 'share_over_0.95': round(over / len(scores), 3),
                 'same_moment_share': round(len(scores) / n, 3)}
        result['matches'].append(entry)
        if best is None or entry['share_over_0.95'] > best['share_over_0.95'] or (
                entry['share_over_0.95'] == best['share_over_0.95'] and med > best['median_ssim']):
            best = entry

    result['matches'].sort(key=lambda e: (-e['share_over_0.95'], -e['median_ssim']))
    result['matches'] = result['matches'][:5]

    # TEXT DECIDES, FRAMES ADVISE (main, 29 Dec 10:40)
    result['frame_indicator'] = None if not best else {
        'median_ssim': best['median_ssim'],
        'frames_over_0.95': best['frames_over_0.95'],
        'against': os.path.basename(best['archive_file'])}
    ts = None
    if best and (best['share_over_0.95'] >= 0.5 or best['median_ssim'] >= 0.85):
        # the closest frame match may be a silent copy of the same episode; try each
        # candidate in rank order until one has speech on both sides
        for cand in [best] + [m for m in result['matches'] if m is not best]:
            try:
                ts = text_similarity(path, cand['archive_file'])
            except Exception:
                ts = None
            if ts is not None:
                best = cand
                break
    result['text_similarity'] = None if ts is None else round(ts, 3)
    if ts is not None:
        if ts >= TEXT_FAIL:
            result['verdict'] = 'FAIL'
            result['reason'] = (f"text {ts:.3f} against {os.path.basename(best['archive_file'])} - "
                                f"same speech, same episode (frames {best['median_ssim']} is only the template)")
        elif ts < TEXT_PASS:
            result['verdict'] = 'PASS'
            result['reason'] = (f"text {ts:.3f} against {os.path.basename(best['archive_file'])} - "
                                f"different speech; frames {best['median_ssim']} is the shared template")
        else:
            result['verdict'] = 'REVIEW'
            result['reason'] = (f"text {ts:.3f} against {os.path.basename(best['archive_file'])} - "
                                f"between {TEXT_PASS} and {TEXT_FAIL}, read it yourself "
                                f"(frames {best['median_ssim']})")
    elif best and best['share_over_0.95'] >= 0.5 and best.get('same_moment_share', 0) >= 0.7:
        result['verdict'] = 'FAIL'
        result['reason'] = (f"copy of {os.path.basename(best['archive_file'])} - "
                            f"{best['frames_over_0.95']}/{best['frames']} frames above 0.95 "
                            f"and {int(best['same_moment_share'] * 100)}% of them line up at the same moment")
    elif best and best['median_ssim'] >= 0.85:
        result['verdict'] = 'REVIEW'
        result['reason'] = (f"median {best['median_ssim']} against "
                            f"{os.path.basename(best['archive_file'])} - close to an archive master, "
                            f"tell main instead of rejecting")
    else:
        result['verdict'] = 'PASS'
        result['reason'] = ('closest archive master is '
                            f"{best['median_ssim']} " + os.path.basename(best['archive_file'])
                            if best else 'no comparable frames')

    if as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"{result['verdict']} - {result['reason']}")
        for e in result['matches']:
            print(f"  {e['median_ssim']:.4f} median  {e['frames_over_0.95']}/{e['frames']} over .95  "
                  f"{os.path.basename(e['archive_file'])}")
    return 0 if result['verdict'] == 'PASS' else (2 if result['verdict'] == 'REVIEW' else 3)


if __name__ == '__main__':
    sys.exit(main(sys.argv))
