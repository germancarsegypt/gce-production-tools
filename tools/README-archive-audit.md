# archive_audit.py — find caption defects in videos we already published

## Why
`caption_check.py` needs the intended words. The archive does not have them, so this tool works
without a reference: it finds the caption in the frame, reads it back, and reports the text.

## How it works
For each video it samples frames, then looks at two strips: the upper quarter (headline block) and
the lower quarter (secondary caption). A strip is only read when its background is light, because
the channel card style puts the headline on a light block and live-action footage is dark there.
OCR on a dark strip reads the picture, not the text, and invents captions - that was the first
version's bug. Text is kept only when at least 85% of its letters are Arabic and it is at least
8 characters long. Across samples, the caption that keeps coming back is the one reported.

## Flags
`no_caption_block` — no light caption strip: footage video, nothing burned in
`garbage` — text found but not enough of it is Arabic to be a sentence
`thin` — fewer characters than a headline should have

## Measured
26 archive files in 38 s. 12 carry a caption block, 14 do not. OCR is good enough to tell you
*that* a caption exists and roughly what it says; it is not good enough to judge a single word
(it read "الفوتور" for "الموتور" and "مس الضبط" for "مش الضبط"). Any verdict on wording needs the
eye on the crop, which the tool leaves you with.

## Use
```
python3 archive_audit.py --list videos.txt --samples 3 --out audit.json
python3 archive_audit.py --video a.mp4 --video b.mp4
```
