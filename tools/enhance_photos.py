# -*- coding: utf-8 -*-
"""تحسين كل صورة فوتوغرافية قبل الرندر — خطوة إلزامية (قرار الأب ٣٠/١٢).

    python3 tools/enhance_photos.py <ep_dir> [--scale 2] [--dry]

- الكروت المرسومة (cNN.png) مش صور، ومابتتحسّنش.
- الصور بتتكبر بـ tools/upscale.py (PULSE ×2، ترخيص MIT) — مش لانشوز.
- بيتقاس قبل/بعد: الأبعاد + حدّة (تباين لابلاسيان)، ومعاها خط أساس
  لانشوز على نفس الحجم — عشان الرقم يبقى مقارنة مش إحساس.
- beats.csv بيتحدّث لمسار الصورة المحسّنة، والمانيفست في fline/assets/<ep>/enh/.
"""
import csv, hashlib, json, os, subprocess, sys
import cv2

ROOT = "/workspace/gce"
SCALE = 2
THREADS = "4"


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sharp(path):
    im = cv2.imread(path)
    if im is None:
        return None, None
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    return round(float(cv2.Laplacian(g, cv2.CV_64F).var()), 1), (im.shape[1], im.shape[0])


def lanczos_base(src, w, h):
    im = cv2.imread(src)
    big = cv2.resize(im, (w, h), interpolation=cv2.INTER_LANCZOS4)
    g = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY)
    return round(float(cv2.Laplacian(g, cv2.CV_64F).var()), 1)


def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: enhance_photos.py <ep_dir> [--scale N] [--dry]")
        return 2
    ep = a[0].rstrip("/")
    dry = "--dry" in a
    scale = SCALE
    if "--scale" in a:
        scale = int(a[a.index("--scale") + 1])
    name = os.path.basename(ep)
    assets = os.path.join(ROOT, "fline", "assets", name)
    outdir = os.path.join(assets, "enh")
    os.makedirs(outdir, exist_ok=True)
    mp = os.path.join(outdir, "manifest.json")
    man = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else {}

    bp = os.path.join(ep, "beats.csv")
    rows = list(csv.DictReader(open(bp, encoding="utf-8-sig")))
    cols = list(rows[0].keys())
    seen, report, changed = {}, [], 0
    for r in rows:
        p = (r.get("img") or "").strip()
        if not p or p.endswith(".png") and os.path.basename(p).startswith("c"):
            continue
        if p in seen:
            continue
        # صورة متحسّنة قبل كده (داخل مجلد enh أو باسم _xN) — مش مصدر، متتكبرش تاني
        if os.sep + "enh" + os.sep in p or os.path.splitext(os.path.basename(p))[0].endswith("_x%d" % scale):
            # لو الملف المحسّن نفسه اتمسح، بنعيد بناءه من المصدر المسجّل في المانيفست
            if not os.path.exists(p):
                _src = [k for k, v in man.items() if v.get("out") == p]
                if _src:
                    print("  ↻ %-24s محسّنة ناقصة — إعادة بناء من المصدر" % os.path.basename(p))
                    if not dry:
                        r_ = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "upscale.py"),
                                             _src[0], p, "--scale", str(scale), "--threads", THREADS],
                                            capture_output=True, text=True)
                        if r_.returncode != 0:
                            print("  FAIL إعادة البناء:", (r_.stderr or r_.stdout)[-160:])
                            return 3
            continue
        if not os.path.exists(p):
            print("  ! مش موجود:", p)
            continue
        seen[p] = 1
        base = os.path.splitext(os.path.basename(p))[0]
        dst = os.path.join(outdir, "%s_x%d.jpg" % (base, scale))
        src_sha = sha(p)
        ent = man.get(p) or {}
        if ent.get("src_sha256") == src_sha and os.path.exists(dst):
            print("  = %-24s محسّنة قبل كده" % os.path.basename(p))
            report.append(ent)
            continue
        if dry:
            print("  → %-24s هتتحسّن إلى %s" % (os.path.basename(p), dst))
            continue
        r_ = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "upscale.py"),
                             p, dst, "--scale", str(scale), "--threads", THREADS],
                            capture_output=True, text=True)
        if r_.returncode != 0:
            print("  FAIL %-24s %s" % (os.path.basename(p), (r_.stderr or r_.stdout)[-160:]))
            return 3
        try:
            info = json.loads([l for l in r_.stdout.splitlines() if l.startswith("{")][-1])
        except Exception:
            info = {}
        s_in, dim_in = sharp(p)
        s_out, dim_out = sharp(dst)
        s_lan = lanczos_base(p, dim_out[0], dim_out[1]) if dim_out else None
        ent = {"src": p, "src_sha256": src_sha, "out": dst, "engine": info.get("engine"),
               "model": info.get("model"), "scale": scale,
               "dims_in": dim_in, "dims_out": dim_out,
               "sharp_in": s_in, "sharp_out": s_out, "sharp_lanczos_same_size": s_lan,
               "seconds": info.get("seconds")}
        man[p] = ent
        report.append(ent)
        print("  ✓ %-24s %dx%d → %dx%d · حدّة %.1f → %.1f (لانشوز على نفس الحجم %.1f)"
              % (os.path.basename(p), dim_in[0], dim_in[1], dim_out[0], dim_out[1],
                 s_in or 0, s_out or 0, s_lan or 0))
    if not dry:
        json.dump(man, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        for r in rows:
            p = (r.get("img") or "").strip()
            e = man.get(p)
            if e and os.path.exists(e["out"]):
                r["img"] = e["out"]
                changed += 1
        if changed:
            with open(bp, "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=cols)
                w.writeheader()
                w.writerows(rows)
    print("== صور محسّنة: %d · سطور اتحدّثت: %d · المانيفست: %s"
          % (len(report), changed, os.path.relpath(mp, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
