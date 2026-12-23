# repair_batch.py — bulk video audit + repair

Installed 2026-12-23. Python 3 + ffmpeg/ffprobe only (no pip packages beyond Pillow, which is present).

## Scan (triage the library, cheap)
    python3 /workspace/tools/repair_batch.py scan --in /path/to/folder --out /tmp/scan.json --workers 8
    # add --judder to also measure motion cadence (slower, decodes 240 frames per file)

Reports per file: fps (avg + nominal), VFR ratio, has_audio, LUFS + true peak, size, duration.
Issues flagged: `no_audio`, `fps_mismatch` (VFR), `vfr`, `loudness` (outside -20..-12 LUFS),
`clipping_risk` (TP > -0.5 dB), `fps_below_30` (< 23.5 fps), `judder_dupes`.

## Fix (writes copies, originals untouched)
    python3 /workspace/tools/repair_batch.py fix --in /path/to/folder --out /path/to/fixed \
        --workers 4 --force-fps 30 --crf 18 --lufs -14

Writes `<name>_fixed.mp4` per file plus `<out>/report.json`. Video: libx264 CRF 18, CFR at the
forced rate, yuv420p, faststart. Audio: single-pass loudnorm to -14 LUFS / -1.5 TP + aresample async.

## Measured (2026-12-23, this box, 3 real Drive episodes)
- scan + judder: 72.7 s of video in 8.7 s wall (3 workers) → ~8x realtime
- fix: 3 files, 72.7 s of video, 35.8 s wall (3 workers) → 1.1x realtime per file, ~3.3x with 3 workers
- 100 videos x 30 s ≈ 15 minutes with 3 workers
- output verified: 30/1 fps, frame content identical to source (mean abs diff 0.5/255 = encode noise)

## Known limits
- `minterpolate` (true motion interpolation) is far too slow: >118 s for a 16 s clip. Not usable at scale.
  Duplicating frames to reach 30 fps is safe only because this content is near-static (mean frame diff 0.14-0.39/255).
- The judder metric (`zero_frac`) under-reports duplicates on near-static content; treat it as a hint, not proof.
- Re-rendering from source at 30 fps is always better than post-conversion. This tool is for files whose source is gone.
