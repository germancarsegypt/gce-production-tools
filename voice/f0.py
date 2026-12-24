#!/usr/bin/env python3
"""Measure median F0, duration and words-per-minute for a speech WAV.
Usage: python3 f0.py FILE [WORDS]   (WORDS defaults to 21 = the approved sample line)
Method: 40 ms frames / 20 ms hop, energy gate, autocorrelation pitch search 70-200 Hz
(male band; the 70-350 band doubles the octave on deep voices, so the male band is the
reliable one for ranking male voices). Pauses: adaptive threshold = p85 level - 18 dB,
runs >= 0.15 s between the first and last 2 frames.
"""
import sys, wave, numpy as np

def load(p):
    w = wave.open(p); sr = w.getframerate(); n = w.getnframes()
    a = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    w.close(); return a, sr

def analyse(p, words=21):
    a, sr = load(p)
    dur = len(a) / sr
    fl, hop = int(0.04*sr), int(0.02*sr)
    f0 = []
    for i in range(0, len(a)-fl, hop):
        fr = a[i:i+fl]
        if np.sqrt((fr**2).mean()) < 0.02: continue
        fr = fr - fr.mean(); c = np.correlate(fr, fr, 'full')[fl-1:]
        lo, hi = int(sr/200), int(sr/70)
        if hi >= len(c): continue
        seg = c[lo:hi]
        if seg.max() <= 0: continue
        lag = lo + int(seg.argmax())
        if c[lag]/c[0] > 0.3: f0.append(sr/lag)
    db = 20*np.log10(np.array([np.sqrt((a[i:i+fl]**2).mean()) for i in range(0, len(a)-fl, hop)])+1e-9)
    voiced = db > (np.percentile(db, 85) - 18)
    runs, i = [], 0
    while i < len(voiced):
        if not voiced[i]:
            j = i
            while j < len(voiced) and not voiced[j]: j += 1
            L = (j-i)*hop/sr
            if L >= 0.15 and i > 2 and j < len(voiced)-2: runs.append(round(L, 2))
            i = j
        else: i += 1
    return {"file": p, "dur": round(dur, 2), "wpm": round(words/dur*60),
            "f0": round(float(np.median(f0)), 1) if f0 else None,
            "pauses": runs, "pause_median": round(float(np.median(runs)), 2) if runs else None,
            "pause_floor_db": round(float(np.percentile(db, 10)), 1)}

if __name__ == "__main__":
    import json
    p = sys.argv[1]; w = int(sys.argv[2]) if len(sys.argv) > 2 else 21
    print(json.dumps(analyse(p, w), ensure_ascii=False))
