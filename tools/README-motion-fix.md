# motion_fix.py — frozen-video DIAGNOSTIC (measure only, never edits)

Changed 2026-12-23: **this tool no longer adds motion.** The light-band, dot and grain modes were removed.
They existed to satisfy the checker, not the viewer. If a file is genuinely dead, the answer is to rebuild
the shot, not to decorate a still frame.

## Run
    python3 /workspace/tools/motion_fix.py detect --in /path/folder --out /tmp/freeze.json --workers 8

Judge = the publish gate's own command, run verbatim by `gate_freeze.py`:
    ffmpeg -i <file> -vf freezedetect=n=0.0005:d=1.5 -map 0:v -f null -

## Verdicts
| verdict | meaning | what to do |
|---|---|---|
| `pass` | no frozen run at the gate's threshold | nothing |
| `borderline` | longest frozen run 1.5 s – 4 s | likely a threshold problem, not a dead video |
| `dead` | longest frozen run >= 4 s | rebuild the shot |

## Calibration data (2026-12-23)
- GCE-753: 9 frozen segments, longest 2.43 s → `borderline`.
- GCE-760: 9 frozen segments, longest 2.27 s → `borderline`.
- 11 gateway files + ep44 v4 + two 1080 shorts: 0 segments → `pass`.
- An earlier mean-diff detector of mine called those 11 files "93% static". That was an artifact of comparing
  consecutive downscaled frames, not a freeze. Only the gate command counts.

## Removed, with the numbers kept for the record
| what | gate | size cost | verdict |
|---|---|---|---|
| wide light band, 2.5 s pass | pass | 2.8x | rejected: changes ~65% of the frame, kills static-frame compression |
| soft dot 100 px, crf 20 | pass | 1.03x | rejected: same idea in a cheaper costume, still decoration |
| fine grain | pass | 5x – 35x | rejected: fakes the metric without giving the viewer motion |
