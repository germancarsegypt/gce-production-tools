# pipeline — Arabic captions for vertical video

`caption_ar.py` — video in, captioned video out (1080x1920, channel style: one gold word at a time).
  python3 caption_ar.py --video in.mp4 --out out.mp4 [--model small] [--size 130] [--marginv 420]
  Use `--segs-json file.json` to reuse a transcript instead of re-running whisper.

`ar_lex.py` + `lexicon_ar.json` — fixes Egyptian part names in ASR output
  (إربة -> القربة, ترومبت -> طرمبة, خراطين -> خراطيم). Applies with/without ال and و.

Measured on the channel voice (Achird, 10s, 29 words, this box = 1 core / 2 GB):
  tiny 82.8% WER | base 86.2% | small 44.8% | small + lexicon 34.5%, part names 3/3
  medium and large-v3-turbo are OOM-killed here (exit 137). Ceiling is `small`.
  hotwords help part names but hurt overall WER; the lexicon is the better lever.

TODO next round: fill lexicon_ar.json with the 58-name part dictionary from the archive.

## audio_humanize.py — **legacy، مش بيتستخدم**

اتنقل لـ`legacy/audio_humanize.py`. صاحب القناة سمع المقارنة واختار الصوت الأصلي غير المعالج.
الوصف القديم محفوظ هنا للمرجع بس:

### studio voice -> "someone in a room"

  python3 audio_humanize.py --in voice.wav --out voice_room.wav --wet 0.25 --rt60 0.30 --tone-db -64 --drift 0.02

Order matters: EQ + loudnorm run on the dry voice FIRST, then room + room tone are added.
Dynamic loudnorm after the mix lifts the room tone ~10 dB and kills the room feel (measured).

Presets measured on the channel voice (24 kHz mono):
  A  --wet 0.25 --rt60 0.30 --tone-db -64 --drift 0.02   tail +40 ms -50.9 dBFS, floor -65
  B  --wet 0.45 --rt60 0.50 --tone-db -58 --drift 0.04   tail +40 ms -39.5 dBFS, floor -59

Known broken here: ffmpeg `afir` (output RMS 0.004 vs input 0.114, corr -0.05) -> convolution is done in numpy.
auto-editor is unusable on this box (binary needs GLIBC 2.38, we have 2.35).
