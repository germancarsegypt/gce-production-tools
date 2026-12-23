# image_card.py — still image to an animated Arabic card (the rebuild path for dead shots)

A dead shot is rebuilt, not decorated. This turns a still into a real 30 fps shot with camera motion
and burned-in Arabic text.

## Run
    python3 /workspace/tools/image_card.py --image shot.png --out card.mp4 \
        --line "البوجيه الأصلي" --line "نسبة الانضغاط 10.5:1" \
        --duration 4 --motion in --prescale 0.88 --bg '#F5F1E8'

Options: `--size 1080x1920`, `--fps 30`, `--zoom 1.10` (plain zoom only), `--prescale 0.88` (default),
`--bg` background colour, `--font-size 64`, `--crf 20`, `--text-file lines.txt` (one line per row).

## Pre-scale, and why it is the default
With `--prescale 0.88` the image starts at 88 % of the frame, centred on a solid background, and grows to
100 % over the clip. The frame ends on the **full image with zero crop**, while the motion is a real camera
move. `--prescale 0` falls back to a plain zoom, which crops about 5 % per side at 1.10.

## Text
Every line is wrapped in U+202B … U+202C before it goes into the ASS file, so mixed Arabic/Latin lines keep
the right word order (a bare canvas/libass line defaults to LTR paragraph order). Lines are centred, bottom
aligned, stacked at 74 % of the frame height, and pushed down by 1.35 x the font size per line.

## Measured 2026-12-23 (thumb_ep45_bal.png, 1080x1920, 4 s)
| build | wall | size | gate |
|---|---|---|---|
| plain zoom 1.10 | 7.6 s | 436 KB | PASS, 0 frozen segments |
| prescale 0.88 | 8.1 s | 418 KB | PASS, 0 frozen segments |

Output is verified by `gate_freeze.py` (the publish gate's own `freezedetect` command) before the tool
reports success, and the resolution/fps/frame count are read back from the file.
