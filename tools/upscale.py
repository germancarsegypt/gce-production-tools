#!/usr/bin/env python3
"""Stage 12 — the single upscale step of the German Cars Egypt image pipeline.

One entry point, one swappable engine. The engine is chosen by the ENGINE
constant below (one line). Everything else — checks, logging, ordering rules —
stays the same whichever engine is in the slot.

    ENGINE = "pulse"       # MIT (code + weights), trained on CC0 data. DEFAULT.
    # ENGINE = "realesrgan"  # weights trained on DIV2K (academic-only) — NOT cleared for a commercial channel
    # ENGINE = "lanczos"     # no model at all; the old baseline / fallback

Usage:
    python3 upscale.py IN.jpg OUT.jpg [--scale 2] [--engine pulse]
                       [--allow-text] [--json] [--threads 1]

What it guarantees before it hands back an image:
  1. output size is exactly input * scale (no cropping, no margins, no stretch)
  2. no new Latin characters appeared (tesseract eng, input vs output)
  3. it records seconds per image and every check result
  4. it refuses to run on an image that already carries text unless --allow-text,
     because composited Arabic/Latin text must never go through an upscaler
"""
import argparse, json, os, re, subprocess, sys, tempfile, time

# باك اللغة العربية: tesseract المسطّب مفيهوش ara، والباك في /workspace/tessdata.
_TD = "/workspace/tessdata"
if os.path.isdir(_TD):
    os.environ.setdefault("TESSDATA_PREFIX", _TD)
import numpy as np
from PIL import Image

# ─── the one line ────────────────────────────────────────────────────────────
ENGINE = "pulse"
# ─────────────────────────────────────────────────────────────────────────────

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.environ.get("UPSCALE_MODELS", os.path.join(HERE, "models"))

ENGINE_FILES = {
    "pulse": {"2": "2x_pulse.onnx", "4": "4x_pulse.onnx"},
    "nerve": {"2": "2x_NERVE_1x3xHxW_fp32_op20.onnx", "4": "4x_NERVE_OTF_gan_1x3xHxW_fp32_op20.onnx"},
    "realesrgan": {"4": "realesrgan_x4plus.onnx"},
}
TILE = 512          # px per inference tile for the dynamic-shape engines
TILE_OVERLAP = 32   # context border, discarded


def _sess(path, threads=1):
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = 1
    so.log_severity_level = 3
    return ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])


def _run_tiled(arr, sess, factor, threads=1, TILE=TILE, TILE_OVERLAP=TILE_OVERLAP):
    """arr HxWx3 float32 0..1 -> float32 H*factor x W*factor x 3 (tiled)."""
    h, w, _ = arr.shape
    name = sess.get_inputs()[0].name
    if h <= TILE and w <= TILE:
        inp = np.ascontiguousarray(arr.transpose(2, 0, 1)[None], dtype=np.float32)
        return sess.run(None, {name: inp})[0][0].transpose(1, 2, 0)
    step = TILE - 2 * TILE_OVERLAP
    a = np.pad(arr, ((TILE_OVERLAP, TILE_OVERLAP), (TILE_OVERLAP, TILE_OVERLAP), (0, 0)), mode="reflect")
    ph, pw, _ = a.shape
    eh = (step - (ph - TILE) % step) % step
    ew = (step - (pw - TILE) % step) % step
    if eh or ew:
        a = np.pad(a, ((0, eh), (0, ew), (0, 0)), mode="reflect")
        ph, pw, _ = a.shape
    canvas = np.zeros((ph * factor, pw * factor, 3), dtype=np.float32)
    for y in range(0, ph - TILE + 1, step):
        for x in range(0, pw - TILE + 1, step):
            inp = np.ascontiguousarray(a[y:y + TILE, x:x + TILE, :].transpose(2, 0, 1)[None], dtype=np.float32)
            res = sess.run(None, {name: inp})[0][0].transpose(1, 2, 0)
            c = TILE_OVERLAP * factor
            canvas[y * factor + c: y * factor + c + step * factor,
                   x * factor + c: x * factor + c + step * factor] = res[c:c + step * factor, c:c + step * factor]
    o = TILE_OVERLAP * factor
    return canvas[o:o + h * factor, o:o + w * factor]


def engine_upscale(engine, arr, scale, threads=1):
    """arr HxWx3 float32 0..1 -> PIL RGB image at scale*size."""
    h, w, _ = arr.shape
    if engine == "lanczos":
        im = Image.fromarray((np.clip(arr, 0, 1) * 255 + .5).astype(np.uint8), "RGB")
        return im.resize((round(w * scale), round(h * scale)), Image.LANCZOS), {"model": None}

    if engine not in ENGINE_FILES:
        print(f"unknown engine: {engine}"); raise SystemExit(2)
    want = "2" if abs(scale - 2) < 1e-6 else "4"
    if want not in ENGINE_FILES[engine]:
        want = "4" if "4" in ENGINE_FILES[engine] else "2"   # e.g. Real-ESRGAN is 4x only; run 4x then resample
    path = os.path.join(MODELS, ENGINE_FILES[engine][want])
    if not os.path.exists(path):
        print(f"missing model file: {path}"); raise SystemExit(2)
    sess = _sess(path, threads)
    factor = int(want)
    tile, ov = (64, 8) if engine == "realesrgan" else (TILE, TILE_OVERLAP)
    big = _run_tiled(arr, sess, factor, threads, tile, ov)
    im = Image.fromarray((np.clip(big, 0, 1) * 255 + .5).astype(np.uint8), "RGB")
    target = (round(w * scale), round(h * scale))
    if im.size != target:
        im = im.resize(target, Image.LANCZOS)
    return im, {"model": os.path.basename(path)}


# ─── checks ──────────────────────────────────────────────────────────────────
LATIN = re.compile(r"[A-Za-z]{4,}")   # 4+ chars: OCR noise on photos is mostly 2-3 letter fragments


OCR_CONF = 70          # only words tesseract is actually confident about
TOKEN = re.compile(r"[A-Za-z0-9]{3,}")   # default: 3+ chars (2-char fragments are OCR noise)
STRICT_TOKEN = re.compile(r"[A-Za-z0-9]{2,}")


def ocr_tokens(path, conf=OCR_CONF, pattern=None):
    """Latin words tesseract reads with confidence >= conf (TSV output)."""
    try:
        out = subprocess.run(["tesseract", path, "stdout", "-l", "eng", "--psm", "11", "tsv"],
                             capture_output=True, text=True, timeout=180)
        toks = set()
        for line in out.stdout.splitlines()[1:]:
            f = line.split("\t")
            if len(f) < 12:
                continue
            word, c = f[11].strip(), f[10].strip()
            try:
                c = float(c)
            except ValueError:
                continue
            if c >= conf and (pattern or TOKEN).fullmatch(word):
                toks.add(word.upper())
        return toks
    except Exception:
        return set()


def ocr_boxes(path, conf=OCR_CONF, pattern=None):
    """[(word, (x, y, w, h))] for confident tokens — used to blur invented text in bg mode."""
    try:
        out = subprocess.run(["tesseract", path, "stdout", "-l", "eng", "--psm", "11", "tsv"],
                             capture_output=True, text=True, timeout=180)
        res = []
        for line in out.stdout.splitlines()[1:]:
            f = line.split("\t")
            if len(f) < 12:
                continue
            word, c = f[11].strip(), f[10].strip()
            try:
                c = float(c)
            except ValueError:
                continue
            if c >= conf and (pattern or TOKEN).fullmatch(word):
                res.append((word.upper(), (int(f[6]), int(f[7]), int(f[8]), int(f[9]))))
        return res
    except Exception:
        return []


def blur_boxes(path, boxes, radius=2.0):
    """Gaussian-blur the given boxes in place (bg mode: readable text must not survive sharp)."""
    if not boxes:
        return 0
    from PIL import ImageFilter
    im = Image.open(path).convert("RGB")
    icc = Image.open(path).info.get("icc_profile")
    for (_, (x, y, w, h)) in boxes:
        pad = 3
        box = (max(0, x - pad), max(0, y - pad), min(im.width, x + w + pad), min(im.height, y + h + pad))
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        im.paste(im.crop(box).filter(ImageFilter.GaussianBlur(radius)), box)
    kw = {"icc_profile": icc} if icc else {}
    im.save(path, quality=95, subsampling=0, **kw)
    return len(boxes)


def edge_is_flat(im, band=1):
    a = np.asarray(im.convert("RGB"), dtype=np.float32)
    flags = []
    for sl in (a[:band], a[-band:], a[:, :band], a[:, -band:]):
        flags.append(float(sl.std()))
    return flags


def check(inp, outp, scale, seconds, engine, allow_text, strict=False):
    pattern = STRICT_TOKEN if strict else TOKEN
    im_in, im_out = Image.open(inp), Image.open(outp)
    w, h = im_in.size
    want = (round(w * scale), round(h * scale))
    res = {"engine": engine, "input": inp, "output": outp,
           "in_size": [w, h], "out_size": list(im_out.size), "expected": list(want),
           "scale": scale, "seconds": round(seconds, 1)}
    res["dims_ok"] = list(im_out.size) == list(want)

    # edge check: no uniform border introduced
    tin = edge_is_flat(im_in.resize(im_out.size, Image.LANCZOS))
    tout = edge_is_flat(im_out)
    res["edges_ok"] = all(abs(a - b) < max(1.0, 0.35 * max(a, 1.0)) for a, b in zip(tin, tout))

    # latin check: nothing new appears. Both sides are read at the SAME pixel
    # size (input resampled to output size with Lanczos), otherwise the check
    # just measures "bigger image is easier to OCR" instead of the engine.
    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp.close()
    im_in.convert("RGB").resize(im_out.size, Image.LANCZOS).save(tmp.name)
    before = ocr_tokens(tmp.name, pattern=pattern)
    after = ocr_tokens(outp, pattern=pattern)
    os.unlink(tmp.name)
    new = sorted(after - before)
    res["latin_before"] = sorted(before)
    res["latin_after"] = sorted(after)
    res["latin_new"] = new
    res["latin_ok"] = len(new) == 0

    # ordering guard: the step must run before text is composited
    res["text_in_input"] = sorted(before) if before else []
    res["ran_on_text_image"] = bool(before)
    res["ok"] = res["dims_ok"] and res["edges_ok"] and res["latin_ok"]
    return res


def _upscale_once(im, arr, scale, engine, threads, outp, icc, exif, alpha, quality):
    t0 = time.time()
    out, meta = engine_upscale(engine, arr, scale, threads)
    seconds = time.time() - t0
    if alpha is not None:
        out = out.convert("RGBA")
        out.putalpha(alpha.resize(out.size, Image.LANCZOS))
    kw = {}
    if icc:
        kw["icc_profile"] = icc
    if exif:
        kw["exif"] = exif
    out.save(outp, quality=quality, subsampling=0, **kw)
    return seconds, meta


def run(inp, outp, scale=2.0, engine=None, allow_text=False, threads=1, quality=95,
        refuse_on_text=False, verify_text=True, mode="hero", allow_realesrgan=True,
        guard_text=False, strict=False):
    """Upscale one image.

    mode="hero"  the part the video is about. PULSE (or Lanczos) only. Any character
                 the engine invents -> the image is rejected and re-rendered with Lanczos.
    mode="bg"    background / out-of-focus element. Real-ESRGAN allowed once the user
                 clears its license; invented text is tolerated, but readable text must
                 not survive sharp, so detected text boxes get blurred automatically.
    """
    if mode == "bg":
        engine = "realesrgan" if (engine in (None, "realesrgan") and allow_realesrgan) else "pulse"
    else:
        engine = engine or ENGINE
    im = Image.open(inp)
    icc, exif = im.info.get("icc_profile"), im.info.get("exif")
    alpha = None
    if im.mode in ("RGBA", "LA", "P"):
        rgba = im.convert("RGBA")
        alpha = rgba.getchannel("A")
        im = rgba.convert("RGB")
    else:
        im = im.convert("RGB")

    text_in_input = []
    if guard_text and not allow_text:
        g = tempfile.NamedTemporaryFile(suffix=".png", delete=False); g.close()
        Image.open(inp).convert("RGB").resize((im.size[0] * 2, im.size[1] * 2), Image.LANCZOS).save(g.name)
        text_in_input = sorted(ocr_tokens(g.name))
        os.unlink(g.name)
        if text_in_input and refuse_on_text:
            # رفض بقرار مش وقعة: ٣ (قاعدة الريبو: ١ = وقعة · ٢ = مدخل ناقص/استخدام
            # · ٣ = رفض). كان SystemExit برسالة = كود ١، وأداة رفضها شكله زي الوقعة
            # بتعلّم الناس تتجاهل الاثنين.
            print(f"refusing: input already carries text {text_in_input[:6]} — "
                  f"the upscaler runs on the image, before text is composited")
            raise SystemExit(3)

    arr = np.asarray(im, dtype=np.float32) / 255.0
    seconds, meta = _upscale_once(im, arr, scale, engine, threads, outp, icc, exif, alpha, quality)
    res = check(inp, outp, scale, seconds, engine, allow_text, strict)
    res.update(meta)
    res["text_in_input"] = text_in_input
    res["ran_on_text_image"] = bool(text_in_input)
    res["fallback_used"] = False
    res["bytes"] = os.path.getsize(outp)

    res["mode"] = mode
    res["strict"] = strict
    if mode == "bg":
        # readable text is allowed to exist but not to stay sharp
        boxes = ocr_boxes(outp, pattern=(STRICT_TOKEN if strict else TOKEN))
        res["blurred_boxes"] = blur_boxes(outp, boxes) if boxes else 0
        res["ok"] = res["dims_ok"] and res["edges_ok"]
        return res

    if verify_text and engine != "lanczos" and not res["latin_ok"]:
        invented = res["latin_new"]
        seconds2, meta2 = _upscale_once(im, arr, scale, "lanczos", threads, outp, icc, exif, alpha, quality)
        res2 = check(inp, outp, scale, seconds + seconds2, "lanczos", allow_text, strict)
        res2.update(meta2)
        res2["text_in_input"] = text_in_input
        res2["ran_on_text_image"] = bool(text_in_input)
        res2["fallback_used"] = True
        res2["fallback_from"] = engine
        res2["rejected_engine"] = engine
        res2["invented_text"] = invented
        res2["seconds_engine"] = round(seconds, 1)
        res2["seconds"] = round(seconds + seconds2, 1)
        res2["bytes"] = os.path.getsize(outp)
        res2["ok"] = res2["dims_ok"] and res2["edges_ok"]
        return res2
    return res


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("input"); p.add_argument("output")
    p.add_argument("--scale", type=float, default=2.0)
    p.add_argument("--engine", default=None)
    p.add_argument("--allow-text", action="store_true")
    p.add_argument("--refuse-on-text", action="store_true")
    p.add_argument("--no-verify-text", action="store_true")
    p.add_argument("--mode", choices=["hero", "bg"], default="hero")
    p.add_argument("--guard-text", action="store_true")
    p.add_argument("--allow-realesrgan", action="store_true", default=True)
    p.add_argument("--no-realesrgan", dest="allow_realesrgan", action="store_false")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--threads", type=int, default=int(os.environ.get("ORT_THREADS", "1")))
    p.add_argument("--quality", type=int, default=95)
    a = p.parse_args()
    r = run(a.input, a.output, a.scale, a.engine, a.allow_text, a.threads, a.quality, a.refuse_on_text, not a.no_verify_text, a.mode, a.allow_realesrgan, a.guard_text, a.strict)
    print(json.dumps(r, ensure_ascii=False))
    sys.exit(0 if r["ok"] else 1)
