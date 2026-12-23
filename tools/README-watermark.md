# watermark_scan.py — flag library images that carry a product-brand mark

    python3 /workspace/tools/watermark_scan.py --in /path/images --out /tmp/wm.json --workers 8 \
        [--brands "extra,brand,names"]

Runs tesseract (eng + ara) over every image, normalises the text, and matches brand words.
Short marks of 4 characters or fewer (`ate`, `dro`, `zf`) only count as a whole word, otherwise they match
ordinary words like "water" or "plate" — that was a real false-positive source before the fix.

Output: a JSON report plus a one-line FLAG per hit, and a summary with the brands seen.

## Measured 2026-12-23 on 202 library images
- 202 images in **89 s** with 8 workers.
- **4 flagged**: `part_175.png` (BOSCH), `part_170.png`, `p170.jpg`, `s170_n0.jpg` (FEBI). All four verified
  by eye — the brand really is printed on the pack.
- The first pass without the word-boundary rule flagged 6, two of them false positives from the token "ate".

## Limit, stated plainly
OCR reads **printed brand text**, not graphic logos. A stylised logo with no legible text will not be caught.
This is a candidate list for a human, not a clearance certificate. If 22 images are known to carry marks and
OCR finds 4, the other 18 are logo-only or use a brand name not in the list — add the names with `--brands`
and re-run, or check those 18 by eye.
