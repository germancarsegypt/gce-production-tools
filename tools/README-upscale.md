# upscale.py — bring the image library up to 1080 px wide

Measured rule (2026-12-23): a gap of 2x or less is handled by Lanczos with no visible damage.
Above 2x is where a real super-resolution model would matter, so those files are left `pending_ai`.

## Scan
    python3 /workspace/tools/upscale.py scan --in DIR --out report.json [--target 1080]

## Run
    python3 /workspace/tools/upscale.py run --in DIR --out OUTDIR [--target 1080] [--workers 8] [--ai-model PATH]

Each file lands in one of three buckets: `skip_ok` (already >= target), `lanczos` (gap <= 2x),
`pending_ai` (gap > 2x, no model that beats Lanczos exists on this box yet).

## Measured on our library (parts_s166-s190 + cards_s166-s190, 202 images)
| bucket | count |
|---|---|
| skip_ok (already >= 1080) | 116 |
| lanczos (< 2x) | 62 |
| pending_ai (> 2x) | 24 |

Run, PNG output: 62 images in 28.2 s, 34.6 MB.
Run, **JPEG q92 output (current default): 62 images in 1.7 s, 8.8 MB** — 16x faster and 4x smaller,
because these images only ever go into video, so lossless buys nothing.

## One command, any folder (for another agent)
```
python3 /workspace/tools/upscale.py run --in /path/to/images --out /path/to/output --target 1080 --workers 8
```
Writes `<name>_x2.jpg` per upscaled file plus `<out>/upscale_report.json` with per-file width, factor,
action, output size and seconds. Files already at or above the target are reported and not rewritten.
`--ai-model /path/model.onnx` turns on the AI path for gaps above 2x; without it those files are
reported as `pending_ai` and left untouched.

## Why not AI yet
The 240 KB ONNX sub-pixel CNN scored 27.42 dB against Lanczos 27.57 dB on a real product photo
(visually a bit crisper text, no PSNR win). Real-ESRGAN class models are blocked: torchvision is broken
(`torchvision::nms`) and the ncnn-Vulkan binaries need a GPU. Nothing is claimed until a model beats
Lanczos on the same measurement.
