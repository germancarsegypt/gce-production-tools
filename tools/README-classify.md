# classify_images.py — sort a library into usable vs not

## Why
"Clean" told us nothing. The library was counted as 185 usable images; the eye says most of them
are finished cards with a blurred photo behind a headline, which cannot serve as a product shot.
This tool splits the library on the only axis that matters for the pipeline:

- `product` — a real product photo on a plain background, usable as a source image
- `card`    — a finished card: headline over a heavily blurred/dark backdrop
- `graphic` — flat graphic or infographic, no product photo at all

## How it decides
Three cheap measurements on a 64x64 downscale plus the Laplacian variance of the greyscale:
- near-white pixel share (a studio product shot is mostly white)
- near-black pixel share (a full-bleed dark card)
- unique colour count (a flat graphic has very few)
- edge energy (a blurred backdrop has almost none)

## Accuracy
Hand-labelled 120 images from our own library by eye, then compared: **119/120 correct**.
The one miss is `_grad.png`, a flat gradient with no subject — reported as `graphic`, which is the
right answer for the pipeline even though my label was wrong.

## Use
```
python3 classify_images.py --in /workspace/imgzips --out /tmp/class.json
```
Prints the counts and writes every file with its features, so a borderline case can be re-checked
without re-measuring.
