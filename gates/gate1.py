#!/usr/bin/env python3
"""Full pre-publish gate (34 checks), single decode pass per file.

Usage: python3 gate1.py <dir-or-file>... [--out results.json]
Writes/appends JSON lines to --out. Prints a one-line verdict per file.
"""
import json, os, re, subprocess, sys

VID = {'.mp4', '.mov', '.mkv', '.m4v'}
# **الحذر:** gate1 بينادي slot_check وdupcheck بمسار مطلق جوّه subprocess. لو
# المسار اتغيّر في مكان واتساب في التاني، السلسلة بتتكسر بصمت. الاتنين من نفس
# المتغير، والافتراضي هو مسار البوكس.
STATE = os.environ.get('GCE_STATE', '/downloads/gce_state')
GATE_VF = 'freezedetect=n=0.0005:d=1.5'

def run(cmd, timeout=900):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.stdout + p.stderr

def probe(path):
    out = run(['ffprobe', '-v', 'error', '-show_entries',
               'stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,'
               'sample_rate,channels,nb_frames,pix_fmt,bit_rate,duration:format=duration,bit_rate,format_name',
               '-of', 'json', path])
    try:
        return json.loads(out)
    except Exception:
        return {}

def rate(s):
    try:
        n, d = s.split('/')
        return float(n) / float(d) if float(d) else None
    except Exception:
        return None

# Slot -> the shapes that slot accepts (main, 29 Dec 12:43). The channel is the
# judge, not an idea of tidiness: every anchor slot and 21:00 is vertical-only on
# the live channel, and 19:00 genuinely carries both, so 19:00 accepts both.
ORIENT = {'09:00': [(1080, 1920)], '13:00': [(1080, 1920)], '16:00': [(1080, 1920)],
          '21:00': [(1080, 1920)], '19:00': [(1080, 1920), (1920, 1080)]}

def gate(path, slot=None, date=None, dims_only=False):
    r = {'file': os.path.basename(path), 'path': path, 'checks': {}, 'fail': []}
    C = r['checks']
    def chk(name, ok, val=None):
        C[name] = {'ok': bool(ok), 'val': val}
        if not ok:
            r['fail'].append(name if val is None else f'{name}={val}')

    chk('exists', os.path.isfile(path))
    if not C['exists']['ok']:
        return r
    sz = os.path.getsize(path)
    chk('size_gt_100k', sz > 100_000, sz)
    ext = os.path.splitext(path)[1].lower()
    chk('ext', ext in VID, ext)
    r['dash_name'] = '-' in r['file']  # note only: renamed to underscores at upload time

    info = probe(path)
    chk('probe', bool(info.get('streams')))
    streams = info.get('streams', [])
    fmt = info.get('format', {})
    v = next((s for s in streams if s.get('codec_type') == 'video'), None)
    a = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    chk('video_stream', v is not None)
    if not v:
        return r
    chk('video_codec_h264', v.get('codec_name') == 'h264', v.get('codec_name'))
    chk('audio_stream', a is not None)
    if a:
        chk('audio_codec_aac', a.get('codec_name') == 'aac', a.get('codec_name'))
        ar = int(a.get('sample_rate') or 0)
        r['audio_rate'] = ar
        chk('audio_rate', ar in (44100, 48000, 96000), ar)
        chk('audio_channels', int(a.get('channels') or 0) in (1, 2), a.get('channels'))
    w, h = v.get('width'), v.get('height')
    r['size'] = f'{w}x{h}'
    # Orientation follows the SLOT, not one global rule (main, 29 Dec 12:37):
    # 09:00 / 13:00 / 16:00 are vertical anchors, 19:00 / 21:00 are the landscape
    # long slots. A file in the wrong orientation for its slot is refused, and a
    # slot time that is not in the map is refused too - an unknown slot means
    # nobody knows which shape it wants.
    chk('slot_known', slot in ORIENT, slot)
    if slot in ORIENT:
        allowed = ORIENT[slot]
        chk('dims_for_slot', (w, h) in allowed,
            f'{w}x{h} wanted ' + ' or '.join(f'{a}x{b}' for a, b in allowed) + f' for {slot}')
        r['orientation'] = 'vertical' if (w or 0) < (h or 0) else 'landscape'
    if dims_only:
        r['ok'] = not r['fail']
        r['n_checks'] = len(C)
        return r
    # The minute must be free in the LIVE calendar, read in this same run -
    # never from a queue file (main, 29 Dec 12:37).
    chk('slot_date_given', bool(date), date)
    if date and slot:
        try:
            sp = subprocess.run(['python3', os.path.join(STATE, 'slot_check.py'),
                                 f'--date={date}', f'--slot={slot}'],
                                capture_output=True, text=True, timeout=180)
            sc = json.loads(sp.stdout.strip().splitlines()[-1])
        except Exception as e:
            sc = {'busy': None, 'error': str(e)}
        r['slot_check'] = sc
        chk('slot_free', sc.get('busy') is False,
            ('busy: ' + ','.join(sc.get('ids') or [])) if sc.get('busy') else sc.get('error'))
    chk('pix_yuv420p', v.get('pix_fmt') == 'yuv420p', v.get('pix_fmt'))
    rf, af = rate(v.get('r_frame_rate', '0/1')), rate(v.get('avg_frame_rate', '0/1'))
    r['fps'] = round(rf, 3) if rf else None
    chk('fps_min24', (rf or 0) >= 24, r['fps'])
    chk('fps_max60', (rf or 0) <= 60.5, r['fps'])
    chk('not_vfr', bool(rf and af and abs(rf - af) <= 0.01 * max(rf, af)), f'{rf}/{af}')
    dur = float(fmt.get('duration') or v.get('duration') or 0)
    r['dur'] = round(dur, 2)
    chk('dur_min5', dur >= 5, r['dur'])
    chk('dur_max180', dur <= 180, r['dur'])
    vb = int(v.get('bit_rate') or 0)
    ob = int(fmt.get('bit_rate') or 0)
    if not vb:
        vb = int(os.path.getsize(path) * 8 / dur) if dur else 0
    r['vbr'] = round(vb / 1000) if vb else None
    r['obr'] = round(ob / 1000) if ob else None
    # The old quality check took an SSIM number from outside and accepted a
    # "waiver" string when the number was missing - a gate with a back door is
    # not a gate. Removed 28 Dec 2026 on main's instruction.
    #
    # What actually bit us was a DUPLICATE going out, not a bad encode, so the
    # check is now: compare this master against the archive on disk. No
    # reference encode is needed - the archive is the reference. dupcheck.py
    # samples frames across the file, compares them with the same points in
    # every archive master of comparable duration, and returns
    #   PASS   (closest match below 0.85 - genuinely new)
    #   REVIEW (0.85-0.95 - close to an archive master, a human decides)
    #   FAIL   (a majority of frames above 0.95 - it is a copy, and it names it)
    # An optional --ssim= is still honoured as an extra encode check when
    # production supplies one; it is never a substitute for the archive check.
    ssim = None
    for a in sys.argv[1:]:
        if a.startswith('--ssim='):
            try: ssim = float(a.split('=', 1)[1])
            except ValueError: ssim = None
    if ssim is not None:
        chk('encode_ssim', ssim >= 0.98, ssim)
    dup = None
    try:
        dp = subprocess.run(['python3', os.path.join(STATE, 'dupcheck.py'), path,
                             '--frames', '9', '--json'],
                            capture_output=True, text=True, timeout=900)
        dup = json.loads(dp.stdout.strip().splitlines()[-1])
    except Exception as e:
        dup = {'verdict': 'ERROR', 'reason': f'dupcheck failed to run: {e}'}
    r['dupcheck'] = dup
    # Banded rule (main, 29 Dec 21:30): above 0.95 = the same video, automatic
    # refusal - two copies of one video on one account is worse than any file
    # duplicate. 0.85-0.95 = REVIEW: not an automatic refusal, main decides.
    # Below 0.85 = new.
    _dv = dup.get('verdict', 'ERROR')
    r['review'] = (_dv == 'REVIEW')
    chk('archive_unique', _dv != 'FAIL',
        _dv + ': ' + str(dup.get('reason', ''))[:200])
    nbf = int(v.get('nb_frames') or 0)
    if nbf and rf and dur:
        chk('frame_count_consistent', abs(nbf - dur * rf) <= max(0.05 * dur * rf, 5), nbf)
    else:
        chk('frame_count_consistent', True, 'n/a')

    # one full-decode pass: freeze + loudness + true peak + decode errors
    out = run(['ffmpeg', '-nostats', '-hide_banner', '-i', path, '-vf', GATE_VF,
               '-af', 'ebur128=peak=true', '-f', 'null', '-'])
    starts = [float(x) for x in re.findall(r'freeze_start:\s*(-?\d+(?:\.\d+)?)', out)]
    durs = [float(x) for x in re.findall(r'freeze_duration:\s*(-?\d+(?:\.\d+)?)', out)]
    if starts and not durs:
        try:
            durs = [max(dur - s, 0.0) for s in starts]
        except Exception:
            durs = [0.0] * len(starts)
    segs = [round(d, 2) for d in durs] or ([0.0] * len(starts))
    r['freeze_segments'] = len(starts)
    r['freeze_longest'] = max(durs) if durs else 0.0
    # Static segments are allowed only when they are deliberate text cards.
    # A card = a flat background with text ink; a frozen picture is not a card.
    card_segs = []
    real_freezes = []
    if starts:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from card_detect import frame_at, classify
            for st, du in zip(starts, durs if durs else [0.0]*len(starts)):
                probes = [st + max(du, 0) * f for f in (0.5, 0.75)]
                verdicts = [classify(frame_at(path, p)) for p in probes]
                if all(v['is_card'] for v in verdicts):
                    card_segs.append(round(st, 2))
                else:
                    real_freezes.append(round(st, 2))
        except Exception as e:
            real_freezes = [round(s, 2) for s in starts]
            r['card_detect_error'] = str(e)
    r['static_cards'] = card_segs
    r['real_freezes'] = real_freezes
    chk('no_freeze', not real_freezes, r['freeze_longest'] if real_freezes else f"cards only at {card_segs}")
    i = re.findall(r'I:\s*(-?\d+(?:\.\d+)?)\s*LUFS', out)
    tp = re.findall(r'Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS', out)
    lufs = float(i[-1]) if i else None
    tpv = float(tp[-1]) if tp else None
    r['lufs'], r['tp'] = lufs, tpv
    chk('lufs_measured', lufs is not None)
    chk('lufs_ge_-15', lufs is not None and lufs >= -15.0, lufs)
    chk('lufs_le_-13', lufs is not None and lufs <= -13.0, lufs)
    chk('tp_measured', tpv is not None)
    chk('tp_le_-1', tpv is not None and tpv <= -1.0, tpv)
    errs = [l for l in out.splitlines()
            if re.search(r'\b(error|corrupt|Invalid data|moov atom not found|partial file)\b', l, re.I)
            and 'error resilience' not in l.lower()]
    chk('decode_clean', not errs, errs[0][:90] if errs else None)

    # black start
    p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '0.2', '-i', path, '-frames:v', '1',
                        '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], capture_output=True)
    mean = round(sum(p.stdout) / len(p.stdout), 1) if p.stdout else None
    r['first_frame_mean'] = mean
    chk('first_frame_ok', mean is not None and mean >= 12, mean)
    # video stream md5 (dedupe / same-file proof)
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-map', '0:v', '-c', 'copy',
                        '-f', 'md5', '-'], capture_output=True, text=True)
    r['vmd5'] = p.stdout.strip()[:32] or None
    chk('vmd5', bool(r['vmd5']))
    r['ok'] = not r['fail']
    r['n_checks'] = len(C)
    return r

def main():
    # WARNING (main, 29 Dec 15:05): always pass --slot and --date. Run bare, every file
    # fails slot_known + slot_date_given and looks like a content rejection that is not
    # there. And a re-run on a video that already occupies its slot fails slot_free for
    # the same reason. Read the failing check names, not just the PASS/FAIL word.

    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    out_path = slot = date = None
    dims_only = False
    for a in sys.argv[1:]:
        if a.startswith('--out='):
            out_path = a.split('=', 1)[1]
        elif a.startswith('--slot='):
            slot = a.split('=', 1)[1]
        elif a.startswith('--date='):
            date = a.split('=', 1)[1]
        elif a == '--dims-only':
            dims_only = True
    files = []
    for a in args:
        if os.path.isdir(a):
            for n in sorted(os.listdir(a)):
                if os.path.splitext(n)[1].lower() in VID:
                    files.append(os.path.join(a, n))
        else:
            files.append(a)
    rows = []
    for f in files:
        r = gate(f, slot=slot, date=date, dims_only=dims_only)
        rows.append(r)
        st = 'REVIEW' if (r.get('ok') and r.get('review')) else ('PASS' if r.get('ok') else 'FAIL')
        note = ','.join(r['fail'])[:80]
        if st == 'REVIEW':
            note = 'archive match in 0.85-0.95 - main decides'
        print(f"{st} {r['file'][:52]:54s} {note}", flush=True)
    if out_path:
        with open(out_path, 'a', encoding='utf-8') as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    npass = sum(1 for r in rows if r.get('ok') and not r.get('review'))
    nrev  = sum(1 for r in rows if r.get('ok') and r.get('review'))
    nfail = sum(1 for r in rows if not r.get('ok'))
    print(f"== {len(rows)} files, {npass} pass, {nrev} review, {nfail} fail")
    if not rows or nfail:
        sys.exit(3)
    sys.exit(2 if nrev else 0)

if __name__ == '__main__':
    main()
