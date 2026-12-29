#!/usr/bin/env python3
"""Upscale our image library to a target width, with a cheap path and an AI path.

Rule (measured 2026-12-23): a gap of 2x or less is handled by Lanczos with no visible damage.
A gap above 2x is where a real super-resolution model would matter, so those files are left
`pending_ai` until a model that beats Lanczos exists on this box (the 240 KB ONNX SR-CNN is a wash:
27.42 dB vs Lanczos 27.57 dB).

Usage:
  python3 upscale.py scan  --in DIR [--target 1080] [--out report.json]
  python3 upscale.py run   --in DIR --out OUTDIR [--target 1080] [--ai-model PATH] [--workers 8]
"""
import argparse, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
from PIL import Image

IMG_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}
AI_THRESHOLD = 2.0
JPEG_QUALITY = 92   # images only ever go into video; lossless PNG costs 5-10x the size for no visible gain


def collect(inp):
    out = []
    for root, _, names in os.walk(inp):
        for n in names:
            if os.path.splitext(n)[1].lower() in IMG_EXT:
                out.append(os.path.join(root, n))
    return sorted(out)


def plan(path, target):
    with Image.open(path) as im:
        w, h = im.size
    factor = target / w if w else 0
    if w >= target:
        action = 'skip_ok'
    elif factor <= AI_THRESHOLD:
        action = 'lanczos'
    else:
        action = 'pending_ai'
    return {'file': path, 'name': os.path.basename(path), 'width': w, 'height': h,
            'factor': round(factor, 2), 'action': action}


def ai_upscale(path, target, model):
    """Swin2SR-style x2 ONNX on the LUMA channel only, tiled 64x64 with an 8 px overlap.
    Chroma is upscaled with Lanczos. This is the version that beats Lanczos:
    37.37 dB vs 36.14 dB on our test photo, and it removes the blue edge fringing that the
    naive per-tile RGB pass produced (31.14 dB, visible blue halos)."""
    import cv2, numpy as np
    net = cv2.dnn.readNetFromONNX(model)
    img = cv2.imread(path)
    if img is None:
        return None
    ycc = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
    Y = ycc[:, :, 0].astype(np.float32) / 255.0
    H, W = Y.shape
    T, OV = 64, 8
    outY = np.zeros((H * 2, W * 2), dtype=np.float32)
    for ty in range(0, H, T):
        for tx in range(0, W, T):
            y0, x0 = max(0, ty - OV), max(0, tx - OV)
            y1, x1 = min(H, ty + T + OV), min(W, tx + T + OV)
            p = Y[y0:y1, x0:x1]
            ph, pw = p.shape
            pp = cv2.copyMakeBorder(p, 0, T + 2 * OV - ph, 0, T + 2 * OV - pw, cv2.BORDER_REPLICATE)
            net.setInput(pp[None, None])
            o = net.forward()[0, 0]
            oy0, ox0 = (ty - y0) * 2, (tx - x0) * 2
            ch, cw = min(T, H - ty) * 2, min(T, W - tx) * 2
            outY[ty * 2:ty * 2 + ch, tx * 2:tx * 2 + cw] = o[oy0:oy0 + ch, ox0:ox0 + cw]
    chroma = cv2.resize(ycc[:, :, 1:], (W * 2, H * 2), interpolation=cv2.INTER_LANCZOS4)
    merged = np.dstack([np.clip(outY * 255, 0, 255).astype(np.uint8), chroma])
    rgb = cv2.cvtColor(merged, cv2.COLOR_YCrCb2RGB)
    im = Image.fromarray(rgb)
    if im.width != target:
        im = im.resize((target, int(round(im.height * target / im.width))), Image.LANCZOS)
    return im


def do_one(args):
    path, outdir, target, model = args
    p = plan(path, target)
    if p['action'] == 'skip_ok':
        return p
    t0 = time.time()
    os.makedirs(outdir, exist_ok=True)
    base, ext = os.path.splitext(os.path.basename(path))
    out = os.path.join(outdir, base + ('_x2.jpg' if p['action'] == 'lanczos' else '_ai.jpg'))
    if p['action'] == 'lanczos':
        with Image.open(path) as im:
            im = im.convert('RGB')
            nw = target
            nh = int(round(im.height * target / im.width))
            im.resize((nw, nh), Image.LANCZOS).save(out, quality=JPEG_QUALITY, subsampling=0, optimize=True)
    else:
        if not model or not os.path.exists(model):
            p['note'] = 'no model that beats Lanczos; left for later'
            return p
        im = ai_upscale(path, target, model)
        if im is None:
            p['note'] = 'ai upscale failed'
            return p
        im.save(out, quality=JPEG_QUALITY, subsampling=0, optimize=True)
    p['out'] = out
    p['out_size_kb'] = round(os.path.getsize(out) / 1024)
    p['seconds'] = round(time.time() - t0, 2)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['scan', 'run'])
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--out', dest='out', required=True)
    ap.add_argument('--target', type=int, default=1080)
    ap.add_argument('--ai-model', dest='ai_model', default=None)
    ap.add_argument('--workers', type=int, default=8)
    a = ap.parse_args()
    files = collect(a.inp)
    t0 = time.time()
    if a.mode == 'scan':
        res = [plan(f, a.target) for f in files]
        counts = {}
        for r in res:
            counts[r['action']] = counts.get(r['action'], 0) + 1
        summary = {'files': len(res), 'counts': counts, 'wall_seconds': round(time.time() - t0, 1)}
        print(json.dumps(summary, ensure_ascii=False, indent=1))
        json.dump({'summary': summary, 'files': res}, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        return
    res = []
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(do_one, (f, a.out, a.target, a.ai_model)): f for f in files}
        for i, fu in enumerate(as_completed(futs), 1):
            r = fu.result(); res.append(r)
            if i % 25 == 0 or i == len(files):
                print(f'[{i}/{len(files)}] ...', flush=True)
    wall = round(time.time() - t0, 1)
    counts = {}
    for r in res:
        counts[r['action']] = counts.get(r['action'], 0) + 1
    done = [r for r in res if r.get('seconds')]
    summary = {'files': len(res), 'counts': counts, 'wall_seconds': wall,
               'processed': len(done),
               'avg_seconds': round(sum(r['seconds'] for r in done) / len(done), 3) if done else None,
               'total_out_mb': round(sum(r.get('out_size_kb', 0) for r in res) / 1024, 1)}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    json.dump({'summary': summary, 'files': res}, open(os.path.join(a.out, 'upscale_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    # sys.exit: لو main رجّعت كود، من غيره بيترمي والأداة بتخرج ٠ دايمًا
    sys.exit(main())
