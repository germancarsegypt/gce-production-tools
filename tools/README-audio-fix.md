# audio_fix.py — bulk audio repair without touching the picture

Installed 2026-12-23. Needs ffmpeg/ffprobe only (no pip packages).

Target: integrated **-14 LUFS** (accepts -15..-13) and true peak **<= -1.0 dBTP**.

## Scan (triage)
    python3 /workspace/tools/audio_fix.py scan --in /path/folder --out /tmp/audio.json --workers 8

Per file: LUFS, true peak, duration, size, and issues `loudness_low`, `loudness_high`,
`peak_high`, `no_audio`, `measure_failed`.

## Fix (video stream copied, never re-encoded)
    python3 /workspace/tools/audio_fix.py fix --in /path/folder --out /path/fixed --workers 4
    python3 /workspace/tools/audio_fix.py fix --in one_video.mp4 --out /path/fixed   # single file

Writes `<name>_audiofix.mp4` + `<out>/audio_report.json`.

How it works: pass 1 measures with `loudnorm ... print_format=json`; pass 2 encodes audio only
(`-c:v copy -af loudnorm=...:linear=true -c:a aac 192k -ar 48000`). If the result is still outside
tolerance it applies a measured gain correction + `alimiter`. Every fixed file is re-measured and
marked `verified: true/false` in the report — nothing is reported fixed without a passing measurement.

## Measured 2026-12-23
- 11 real files from the pre-publish gateway: **10 needed fixing** (9 too quiet at -16.0..-17.1 LUFS,
  1 peak at -0.9 dBTP). 10/10 fixed and verified: -14.0..-15.0 LUFS, TP <= -1.0.
- Wall time 42 s for 355.6 s of video with 5 workers (~8x realtime aggregate); ~10-15 s for a 30 s short.
- Video untouched, proven: the video packet stream MD5 is identical before and after
  (`4b1a50a9...` on the test file), same fps/frames/resolution; file grew 16 KB (audio only).
- Edge cases: a -24.1 LUFS file and a +10.1 dBTP clipped file both corrected and verified;
  a file with no audio is skipped, not crashed.
- A clean file costs one decode and is skipped.

## Note
`-c:v copy` keeps the original encode, so this never introduces a second generation of video
compression. Do not chain it with a video re-encode; if the video also needs work, do that in the
same pass instead.
