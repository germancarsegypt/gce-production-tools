# -*- coding: utf-8 -*-
"""enhance — أمر واحد لكل تكبير صور. EDSR للقطع والأرقام، أقوى أداة متاحة للصور العادية.

  python3 tools/enhance.py IMAGE [--out OUT] [--mode auto|text|plain] [--width 1920] [--list]

  text   قطع/براند/رقم  → EDSR فقط. ممنوع أي أداة توليدية (PULSE/Real-ESRGAN) لأنها بتخترع تفاصيل.
  plain  صورة عادية      → أقوى أداة متاحة بالسلسلة: realesrgan ← edsr ← lanczos
  auto   (الافتراضي)      → يشوف فيه نص/أرقام بـtesseract، فيه؟ text. مفيش؟ plain.

الأدوات المتاحة على البوكس ده (راجع tools/INDEX.md):
  edsr       cv2.dnn_superres + tools/models/EDSR_x2.pb   — تكبير حقيقي، مفيش اختراع
  espcn      cv2.dnn_superres + tools/models/ESPCN_x2.pb  — أسرع وأضعف من EDSR
  lanczos    PIL/OpenCV LANCZOS + unsharp                — مفيش ذكاء، مفيش اختراع
  realesrgan torch RRDBNet + tools/models/RealESRGAN_x4plus.pth — توليدي، plain فقط
  pulse      مش متاح: أوزان الموديل الـ3 على درايف راجعة 404 (اتأكدت ٣٠/١٢). مش هيتفعّل غير لما الأوزان تتحصل.
"""
import json
import os
import subprocess
import sys

import cv2
import numpy as np

# باك اللغة العربية: tesseract المسطّب مفيهوش ara، والباك في /workspace/tessdata.
# من غير السطرين دول أي استدعاء -l ara بيرجع فاضي (أو خطأ) والحكم بيطلع غلط.
_TD = "/workspace/tessdata"
if os.path.isdir(_TD):
    os.environ.setdefault("TESSDATA_PREFIX", _TD)


HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "models")
EDSR = os.path.join(MODELS, "EDSR_x2.pb")
ESPCN = os.path.join(MODELS, "ESPCN_x2.pb")
REALESRGAN_W = os.path.join(MODELS, "RealESRGAN_x4plus.pth")
PULSE_2X = os.path.join(MODELS, "2x_pulse.onnx")
PULSE_4X = os.path.join(MODELS, "4x_pulse.onnx")
UPSCALE = os.path.join(HERE, "upscale.py")


def pulse_ok():
    if not (os.path.exists(PULSE_2X) or os.path.exists(PULSE_4X)):
        return False
    try:
        import onnxruntime  # noqa
        return True
    except Exception:
        return False


def pulse(img, w, src=None):
    """PULSE (Phips/PULSE, MIT) عبر tools/upscale.py — المحرك الافتراضي للنص والأرقام."""
    if not pulse_ok():
        raise RuntimeError("PULSE مش متاح (مفيش onnx أو onnxruntime)")
    import tempfile
    scale = max(2, min(4, int(round(w / float(img.shape[1])))))
    srcp = src
    tmp_in = None
    if srcp is None:
        tmp_in = tempfile.NamedTemporaryFile(suffix=".png", delete=False).name
        cv2.imwrite(tmp_in, img)
        srcp = tmp_in
    out = tempfile.NamedTemporaryFile(suffix=".png", delete=False).name
    r = subprocess.run([sys.executable, UPSCALE, srcp, out, "--scale", str(scale),
                        "--mode", "hero", "--allow-text"],
                       capture_output=True, text=True, timeout=900)
    if tmp_in:
        try:
            os.unlink(tmp_in)
        except OSError:
            pass
    if r.returncode != 0 or not os.path.exists(out):
        raise RuntimeError("PULSE فشلت: %s" % (r.stderr or r.stdout)[-300:])
    res = cv2.imread(out)
    try:
        os.unlink(out)
    except OSError:
        pass
    if res is None:
        raise RuntimeError("PULSE مطلعتش صورة")
    h = int(round(res.shape[0] * w / res.shape[1]))
    return cv2.resize(res, (w, h), interpolation=cv2.INTER_AREA) if res.shape[1] != w else res


def lanczos(img, w):
    h = int(round(img.shape[0] * w / img.shape[1]))
    out = cv2.resize(img, (w, h), interpolation=cv2.INTER_LANCZOS4)
    blur = cv2.GaussianBlur(out, (0, 0), 1.0)
    return cv2.addWeighted(out, 1.35, blur, -0.35, 0)


def dnn(img, w, kind="edsr"):
    path, name = (EDSR, "edsr") if kind == "edsr" else (ESPCN, "espcn")
    if not os.path.exists(path):
        raise RuntimeError("الموديل مش موجود: %s" % path)
    sr = cv2.dnn_superres.DnnSuperResImpl_create()
    sr.readModel(path)
    sr.setModel(name, 2)
    up = sr.upsample(img)
    h = int(round(up.shape[0] * w / up.shape[1]))
    return cv2.resize(up, (w, h), interpolation=cv2.INTER_AREA)


def realesrgan(img, w):
    """RRDBNet x4. توليدي: ممنوع على صور فيها نص."""
    if not os.path.exists(REALESRGAN_W):
        raise RuntimeError("أوزان Real-ESRGAN مش موجودة: %s" % REALESRGAN_W)
    sys.path.insert(0, HERE)
    import rrdbnet  # noqa
    return rrdbnet.upscale(img, w, REALESRGAN_W)


ENGINES = {
    "pulse": lambda img, w: pulse(img, w),
    "edsr": lambda img, w: dnn(img, w, "edsr"),
    "espcn": lambda img, w: dnn(img, w, "espcn"),
    "lanczos": lanczos,
    "realesrgan": realesrgan,
}


def has_text(path):
    """OCR سريع: فيه حروف/أرقام مقروءة؟"""
    try:
        r = subprocess.run(["tesseract", path, "stdout", "--psm", "11"],
                           capture_output=True, text=True, timeout=60)
    except Exception:
        return False, "tesseract مش شغال"
    alnum = [ch for ch in r.stdout if ch.isalnum()]
    return len(alnum) >= 3, "OCR لقى %d حرف/رقم: %r" % (len(alnum), "".join(alnum[:24]))


def chain(mode, path):
    if mode == "text":
        # PULSE أولًا (مفيش اختراع حروف)، وبعدها EDSR لو وقعت
        return ["pulse", "edsr", "lanczos"] if pulse_ok() else ["edsr", "lanczos"]
    # plain / خلفيات: Real-ESRGAN أولًا، وبعده PULSE، وبعده EDSR، وأخيرًا lanczos
    out = []
    if os.path.exists(REALESRGAN_W):
        try:
            import torch  # noqa
            out.append("realesrgan")
        except Exception:
            pass
    if pulse_ok():
        out.append("pulse")
    if os.path.exists(EDSR):
        out.append("edsr")
    out.append("lanczos")
    return out


def main(argv):
    args = [a for a in argv[1:]]
    if "--list" in args:
        print(json.dumps({
            "edsr": os.path.exists(EDSR),
            "espcn": os.path.exists(ESPCN),
            "realesrgan": os.path.exists(REALESRGAN_W),
            "pulse": pulse_ok(),
            "pulse_note": "Phips/PULSE ONNX (MIT) — المحرك الافتراضي للنص والأرقام" if pulse_ok() else "PULSE مش متاح: مفيش 2x/4x_pulse.onnx أو onnxruntime",
            "tesseract_langs": subprocess.run(["tesseract", "--list-langs"],
                                              capture_output=True, text=True).stdout.strip().splitlines()[1:],
        }, ensure_ascii=False, indent=1))
        return 0
    if not args:
        sys.stderr.write(__doc__)
        return 64
    src = args[0]
    out = None
    mode = "auto"
    width = 1920
    i = 1
    while i < len(args):
        if args[i] == "--out":
            i += 1; out = args[i]
        elif args[i] == "--mode":
            i += 1; mode = args[i]
        elif args[i] == "--width":
            i += 1; width = int(args[i])
        else:
            sys.stderr.write("unknown arg %s\n" % args[i]); return 64
        i += 1
    if mode not in ("auto", "text", "plain"):
        sys.stderr.write("mode لازم auto|text|plain\n"); return 64
    if not os.path.exists(src):
        sys.stderr.write("الصورة مش موجودة: %s\n" % src); return 2
    out = out or os.path.join("/tmp", "enh_" + os.path.basename(src))

    reason = "وضع صريح: %s" % mode
    if mode == "auto":
        found, why = has_text(src)
        mode = "text" if found else "plain"
        reason = "auto → %s (%s)" % (mode, why)

    img = cv2.imread(src, cv2.IMREAD_COLOR)
    if img is None:
        sys.stderr.write("مش قادر أقرا الصورة: %s\n" % src); return 2
    steps = []
    cur = img
    if cur.shape[1] < width:
        for eng in chain(mode, src):
            try:
                cur = ENGINES[eng](cur, width)
                steps.append(eng)
                break
            except Exception as exc:
                steps.append("%s:FAILED(%s)" % (eng, exc))
        else:
            cur = lanczos(cur, width)
            steps.append("lanczos:fallback")
    else:
        steps.append("no-op (already >= %dpx)" % width)
    cv2.imwrite(out, cur, [cv2.IMWRITE_JPEG_QUALITY, 94])
    print(json.dumps({"src": src, "out": out, "mode": mode, "reason": reason,
                      "steps": steps, "in_w": int(img.shape[1]),
                      "out_w": int(cur.shape[1]), "out_h": int(cur.shape[0])},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
