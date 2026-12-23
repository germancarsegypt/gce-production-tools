# caption_check.py — read the Arabic captions back off the finished video

## Why
A caption can render as tofu boxes, as disconnected letters, or in reversed word order, and the
video still plays fine. Nobody notices until a viewer comments. This tool reads the pixels back
and compares them to the words we meant to write.

## How it works
Tesseract cannot read a 1080x1920 frame directly: the caption is a few hundred pixels wide and the
product photo beside it wrecks the layout analyser. So for each sampled frame it:
1. crops the caption band (default: the lower half of the frame),
2. enlarges it 3x,
3. builds three versions — plain grey, Otsu binarised, and a stroke mask that fills the letters'
   outlines and inverts them (captions are usually light letters with a dark stroke, which the
   other two versions lose),
4. OCRs each version at two page-segmentation modes,
5. keeps the best match for every expected line.

Arabic is folded before comparison: no diacritics, unified alef / ya / ta-marbuta, single spaces.

## Use
```
python3 caption_check.py --video card.mp4 --expect "فلتر الهوا المسدود" --expect "بيخنق الموتور"
python3 caption_check.py --video v.mp4 --expect "..." --at 1.0,3.0,5.0 --band 0.55,0.90
python3 caption_check.py --manifest batch.tsv          # video<TAB>expected line, one row per line
```
Exit 0 when every line is found, 2 when any is missing. `--min` is the similarity floor (default 0.60).

## Measured
- 10 real cards rendered by `image_card.py` from real library images, 20 caption lines:
  **20/20 read back, average similarity 0.90, 2.9 s per card.**
- Seeded defects, same batch: unshaped letters scored **0.171** (fail), reversed word order **0.50**
  (fail), a correct render **1.00** (pass). 13/13 verdicts correct, no false positives.

## What it does not do
It checks the words, not the legibility. A caption that is correct but too small, or sitting over a
busy part of the photo, passes. A one-letter typo also passes at these scores. Use it to catch
broken shaping, reversed text, missing text and wrong text — not as a proofreader.
