# video_qc.py — one pre-flight pass over a folder of videos

Every check we know how to do, in one run, without touching a file. Today that is three separate
tools and three reports to reconcile by hand; on a hundred videos that is the part that gets
skipped.

## What it checks

| flag | meaning | fixed by |
|---|---|---|
| `low_fps` | under 24 fps. A vertical short at 20 fps judders on every phone. | re-render at 30 fps |
| `vfr` | frame rate is variable | `repair_batch.py` |
| `geometry` | not 1080x1920 | re-render |
| `loudness` | outside -15..-13 LUFS, or true peak above -1 dBTP | `audio_fix.py` |
| `silent` | no audio stream | - |
| `freeze` | a frozen run of 1.5 s or more, using the publish gate's own command | rebuild the scene, never decorate it |
| `black_start` | the first frame is almost entirely black | - |
| `stutter` | duplicated frames inside moving footage: a repeated-frame cadence | re-render from the source at 30 fps, never interpolate |

Each row names the tool that fixes it. The tool never changes a file itself.

## Use
```
python3 video_qc.py --dir /path/to/videos --workers 4 --out qc.json
```

## Measured on the real corpus (11 files)
51 seconds with 4 workers, 4.6 s per file. 1 clean, 10 need attention: `loudness` 10, `low_fps` 9,
`stutter` 1.

The loudness numbers still confirm `audio_fix.py` works: the files it processed sit at -14.0 to
-14.2 LUFS and pass, the untouched ones sit at -16.0 to -22.0 and fail.

## The finding that matters
`gce_q57_short3_1080_16dec.mp4` is 30 fps, not variable, correct geometry, no freeze. It passed
every check we had. It carries **9.7% duplicated frames inside motion**: 163 of 1685 frames repeat
the frame before them, all arriving alone (max run 2). That is judder you can see on a phone, and
nothing in the pipeline could name it before this check. Its sibling `gce_q53_short1_v5` measures
0.6%, so this is one bad render, not a renderer setting.

The twelve 20 fps episodes measure 0.0% duplicated frames with dead runs of 166-350 frames: they
are still cards, not stutter. Their judder is the 20 fps output rate, which `low_fps` already
caught. `b801.mp4` is 34% moving with 19% dead frames but an isolated share of 0.29 and runs up to
4, so it reads as holds and is not flagged.

## How the stutter check decides
One extra ffmpeg pass, no numpy: `tblend=difference` turns each frame into |frame - previous| and
`signalstats YAVG` is its mean, so the motion series comes out of ffmpeg alone. A frame that
repeats the one before it scores ~0 while its neighbours move. Flagged when all three hold:
moving frames >= 25%, isolated dead frames >= 5% of the file, and >= 85% of dead frames arrive in
runs of 1-2. The third condition is what separates a padded cadence from a still shot.

## Verify the check itself
```
python3 video_qc.py --self-test
```
Builds a clean 30 fps test pattern and the same motion at 15 fps padded to 30 with lavfi, then
asserts the check separates them: 0.0% against 50.4%, in 2 seconds.

## Limit
The check reads the encoded file. It can tell a repeated-frame cadence from a hold, but not why the
frames repeat. For the 20 fps episodes the answer is the renderer, and no post-processing adds
frames that were never rendered.
