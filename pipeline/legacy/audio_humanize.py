#!/usr/bin/env python3
"""Make TTS voice sound like a person in a room, not a studio.

Chain: highpass + EQ + de-esser (ffmpeg) -> room convolution with a simulated RIR
(pyroomacoustics, MIT) -> pink room tone -> slow level drift -> loudnorm.

  python3 audio_humanize.py --in voice.wav --out voice_room.wav --wet 0.18 --tone-db -58 --drift 0.02

Notes from testing on this box (2026-12-22):
  - ffmpeg's `afir` filter is broken here (output RMS 0.004 vs input 0.114, corr -0.05),
    so the convolution is done in numpy instead.
  - wet=0 on afir also silences the stream; avoid it entirely.
"""
import argparse, subprocess, tempfile, os
import numpy as np
from scipy.io import wavfile
from scipy.signal import fftconvolve

def load(p):
    sr, x = wavfile.read(p)
    x = x.astype(np.float64)
    if x.ndim > 1:
        x = x.mean(1)
    return sr, x / 32768.0

def save(p, sr, x):
    wavfile.write(p, sr, (np.clip(x, -1, 1) * 32767).astype(np.int16))

def make_rir(sr, rt60=0.35, dims=(5.0, 4.0, 3.0), src=(1.5, 1.2, 1.5), mic=(2.2, 1.6, 1.5)):
    import pyroomacoustics as pra
    e_abs, order = pra.inverse_sabine(rt60, list(dims))
    room = pra.ShoeBox(list(dims), fs=sr, materials=pra.Material(e_abs), max_order=order)
    room.add_source(list(src))
    room.add_microphone_array(pra.MicrophoneArray(np.array([list(mic)]).T, sr))
    room.compute_rir()
    rir = room.rir[0][0]
    return rir / np.max(np.abs(rir))

def pink(n, sr, dbfs):
    w = np.random.default_rng(7).standard_normal(n)
    X = np.fft.rfft(w)
    f = np.fft.rfftfreq(n, 1 / sr)
    X[0] = 0
    X[1:] /= np.sqrt(f[1:])
    p = np.fft.irfft(X, n)
    p /= np.sqrt(np.mean(p ** 2)) + 1e-12
    return p * 10 ** (dbfs / 20)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--wet", type=float, default=0.18)
    ap.add_argument("--rt60", type=float, default=0.35)
    ap.add_argument("--tone-db", type=float, default=-58.0)
    ap.add_argument("--drift", type=float, default=0.02, help="slow level drift, fraction")
    ap.add_argument("--lufs", type=float, default=-16.0)
    a = ap.parse_args()

    tmp = tempfile.mkdtemp()
    pre = os.path.join(tmp, "pre.wav")
    # 1) tone shaping + loudness on the dry voice, so the room tone we add later stays at the level we set
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", a.inp,
                    "-af", "highpass=f=80,equalizer=f=200:width_type=q:w=0.8:g=-2,"
                           "equalizer=f=5000:width_type=q:w=1.2:g=-1,deesser=i=0.3,"
                           f"loudnorm=I={a.lufs}:TP=-2:LRA=11",
                    "-ac", "1", "-ar", "24000", pre], check=True)
    sr, dry = load(pre)
    # 2) room
    rir = make_rir(sr, a.rt60)
    wet = fftconvolve(dry, rir)[:len(dry) + int(0.35 * sr)]
    wet = wet / (np.max(np.abs(wet)) + 1e-12) * np.max(np.abs(dry))
    mix = np.concatenate([dry + a.wet * wet[:len(dry)], a.wet * wet[len(dry):]])
    # 3) slow level drift + room tone
    n = len(mix)
    t = np.arange(n) / sr
    if a.drift:
        mix *= 1 + a.drift * np.sin(2 * np.pi * t / 3.7)
    mix += pink(n, sr, a.tone_db)
    # 4) peak safety only (no dynamic normaliser, it would lift the room tone)
    peak = np.max(np.abs(mix))
    lim = 10 ** (-1.5 / 20)
    if peak > lim:
        mix *= lim / peak
    save(a.out, sr, mix)
    print("written", a.out, "| rt60 %.2fs wet %.2f tone %.0f dBFS drift %.3f" % (a.rt60, a.wet, a.tone_db, a.drift))

if __name__ == "__main__":
    main()
