#!/usr/bin/env python3
"""Audio precondition for every upload (main, 29 Dec 20:48).

Two rules apply to EVERY path, not just the file being fixed:
  * sample rate >= 44100 (the b3 render line was exporting 24000 mono)
  * true peak <= -1.0 dBTP (the limiter was not doing its job anywhere)

prep_audio.py measures a file and, if either rule is broken, writes an
audio-only fix next to it: video stream copied byte for byte (-c:v copy),
audio re-exported at 48 kHz mono with loudnorm I=-14.1 TP=-1.5.

Usage: prep_audio.py <file> [--check-only]
Prints one line of JSON: {file, in_rate, in_tp, in_lufs, ok, fixed, out, out_rate, out_tp, out_lufs, md5}
Exit 0 when the file is already fine or a fix was written; 2 when it is broken and --check-only.
"""
import json, subprocess, sys, os, hashlib

def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0',
                          '-show_entries', 'stream=sample_rate,channels', '-of', 'json', path],
                         capture_output=True, text=True).stdout
    try:
        s = json.loads(out)['streams'][0]
        return int(s['sample_rate']), int(s['channels'])
    except Exception:
        return 0, 0

def loud(path):
    p = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path,
                        '-af', 'loudnorm=print_format=json', '-f', 'null', '-'],
                       capture_output=True, text=True)
    txt = p.stderr
    i = txt.rfind('{')
    try:
        d = json.loads(txt[i:txt.rfind('}') + 1])
        return float(d['input_i']), float(d['input_tp'])
    except Exception:
        return None, None

def md5(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def main():
    if len(sys.argv) < 2:
        print('usage: prep_audio.py <file> [--check-only]'); return 3
    path = sys.argv[1]
    check_only = '--check-only' in sys.argv
    rate, ch = probe(path)
    lufs, tp = loud(path)
    ok = rate >= 44100 and tp is not None and tp <= -1.0
    res = {'file': path, 'in_rate': rate, 'in_ch': ch, 'in_tp': tp, 'in_lufs': lufs, 'ok': ok}
    if ok:
        print(json.dumps(res, ensure_ascii=False)); return 0
    if check_only:
        print(json.dumps(res, ensure_ascii=False)); return 2
    base, ext = os.path.splitext(path)
    out = base + '-audiofix.mp4'
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', path,
           '-c:v', 'copy', '-af', 'loudnorm=I=-14.1:TP=-1.5:LRA=11',
           '-c:a', 'aac', '-ar', '48000', '-ac', '1', '-b:a', '160k', out]
    subprocess.run(cmd, check=True)
    r2, _ = probe(out)
    l2, t2 = loud(out)
    res.update({'fixed': True, 'out': out, 'out_rate': r2, 'out_tp': t2, 'out_lufs': l2, 'md5': md5(out)})
    print(json.dumps(res, ensure_ascii=False))
    return 0

if __name__ == '__main__':
    sys.exit(main())
