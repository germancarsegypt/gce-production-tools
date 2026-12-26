# video_qc.py — one pre-flight pass over a folder of videos

Every check we know how to do, in one run, without touching a file. Today that is three separate
tools and three reports to reconcile by hand; on a hundred videos that is the part that gets
skipped.

## What it checks

| flag | meaning | fixed by |
|---|---|---|
| `low_fps` | under 24 fps. A vertical short at 20 fps judders on every phone. | re-render at 30 fps |
| `vfr` | frame rate is variable | `repair_batch.py` |
| `geometry` | not the export's own size (`--expect-size`, default 1080x1920) | re-render at the right size |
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

## تمريرتين فك ترميز بقوا واحدة + `-vn` على الصوت (٢٥ ديسمبر)

كل ملف كان بيتفك ترميزه **تلات مرات**: مرة لقياس الصوت، ومرة لـ`freezedetect`، ومرة لقياس
حركة الفريمات. الاتنين الأخيرين على نفس الفريمات بالظبط.

1. **قياس الصوت بقى `-vn -sn`.** من غيرهم ffmpeg بيفك ترميز كل فريمات الفيديو ويرميها.
   اتقاس على b801: **١.٥٤ ث → ٠.٠٨ ث** لنفس رقم LUFS بالظبط (-14.2) ونفس الذروة (-0.9).
2. **`freezedetect` وقياس الحركة في تمريرة واحدة** (`motion_and_freezes`): الفلترين
   مستقلين — `freezedetect` على المقاس الأصلي زي ما هو، وبعده التصغير والفرق لقياس الحركة.

| | قبل | بعد |
|---|---|---|
| `video_qc` على b801 | ٤.٦٦ ث | **٢.٥١ ث** |
| ١١ ملف من الأرشيف | ٥١.٥ ث | **٢٧.٣ ث** |
| `fix_all` للملف (٤ ملفات) | ١٨.٠ ث | **٧.٠ ث** |

**الأحكام ما اتغيّرتش:** ١١ ملف قارنت أعلامهم قبل وبعد — **صفر فرق**. و`--self-test` عدّى
(٣٠fps نضيف ٠٪ تكرار · ١٥fps مضروب لـ٣٠ = ٥٠.٤٪ وبيتعلّم عليه).

**الحصيلة التراكمية على السحبة:** ١٨.٠ ث/ملف → **٧.٠ ث/ملف (-٦١٪)**. على ١٠٠+ ملف:
~٣٠ دقيقة تبقى **~١٢ دقيقة**.

## Two export sizes, one rule

The channel ships two things, and they are not the same shape:

| line | size | evidence |
|---|---|---|
| episode (long-form) | **1920x1080** | `ep97_final.mp4` as published: 1920x1080, 25 fps, 123.6 s — passes this gate clean (-14.5 LUFS, tp -1.9) |
| short | **1080x1920** | the vertical library: 1,567 of 3,264 files are 1080x1920 |

So `geometry` is not "vertical or nothing" — it is "the size this export declared". `--expect-size`
defaults to the short's 1080x1920; `render30.py` passes its own `WxH` because an episode is
horizontal. Before that knob existed, the gate called every real episode wrong (1920x1080 vs a
hard-coded 1080x1920) — which is how a gate gets switched off with `--warn || true`.

## Delivery gate

`render30.py` runs this tool as its last step on the file it is about to hand over. Exit 3 there
means the export does not ship. `.github/workflows/episode.yml` runs it on `out/` and only uploads
the video artifact when it passes; the JSON/MD reports upload either way so a blocked build still
says why.
