# -*- coding: utf-8 -*-
"""Assemble an episode: cards timed by the voice segments, music bed under the voice."""
import json, os, subprocess, sys
import render as R

HERE = os.path.dirname(os.path.abspath(__file__))
# البيد مش في الزيب — لو مش موجود، السكربت لازم يقول كده مش يقع.
BED = os.path.join(HERE, "assets", "music", "bed-quiet-engine-60s.wav")


def dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "csv=p=0", p], capture_output=True, text=True).stdout.strip())


def main(spec_path, timings_path, out):
    spec = json.load(open(spec_path, encoding="utf-8"))
    tim = json.load(open(timings_path, encoding="utf-8"))
    segs = tim["segments"]
    segmap = spec.get("segmap") or [[i + 1] for i in range(len(spec["cards"]))]
    outdir = os.path.join("cards", spec["id"])
    os.makedirs(outdir, exist_ok=True)
    cards = R.build_cards(spec, outdir, strict=True)

    seg_dir = os.path.join("out", spec["id"] + "_seg")
    os.makedirs(seg_dir, exist_ok=True)
    parts, t = [], 0.0
    for i, png in enumerate(cards):
        if "pad" not in spec:
            raise SystemExit("%s: spec has no explicit 'pad' - add \"pad\": 0.0" % spec_path)
        d = sum(segs[j - 1]["dur"] for j in segmap[i]) + spec["pad"]
        seg = os.path.join(seg_dir, "v%02d.mp4" % (i + 1))
        inc = 0.030 / max(1.0, round(d * 30.0))   # reach 1.030 zoom at card end -> no static tail
        ok = False
        if os.path.exists(seg) and os.path.getsize(seg) > 20000:
            try:
                ok = abs(dur(seg) - d) < 0.06
            except Exception:
                ok = False
        if not ok:
            fr = max(2, int(round(d * 30)))
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30",
                            "-t", "%.3f" % d, "-i", png, "-vf",
                            f"scale=1188:2112,zoompan=z='min(1+0.030*on/{fr},1.030)':x='iw/2-(iw/zoom/2)':"
                            "y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30,format=yuv420p",
                            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-maxrate", "10M",
                            "-bufsize", "16M", "-r", "30", seg], check=True)
        if False:
            # hook intro: the first 3 s carry three visual events (Mohamed, 28 Dec)
            import hook
            hseg = os.path.join(seg_dir, "v01-hook.mp4")
            if not (os.path.exists(hseg) and abs(dur(hseg) - 3.0) < 0.1):
                hook.build(png, spec.get("bg") or "assets/bg02.jpg", hseg)
            rest = os.path.join(seg_dir, "v01-rest.mp4")
            rd = d - 3.0
            fr = max(2, int(round(rd * 30)))
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30",
                            "-t", "%.3f" % rd, "-i", png, "-vf",
                            "scale=1188:2112,zoompan=z='min(1+0.030*on/%d,1.030)':x='iw/2-(iw/zoom/2)':" % fr +
                            "y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30,format=yuv420p",
                            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-maxrate", "10M",
                            "-bufsize", "16M", "-r", "30", rest], check=True)
            parts.extend([hseg, rest])
            print("card %d  %.2fs (hook 3.0s + %.2fs)" % (i + 1, d, rd))
            t += d
            continue
        parts.append(seg)
        print("card %d  %.2fs" % (i + 1, d))
        t += d

    lst = os.path.join(seg_dir, "list.txt")
    with open(lst, "w", encoding="utf-8") as fh:
        for p in parts:
            fh.write("file '%s'\n" % os.path.abspath(p))

    # video only here; fix_audio.py mixes voice+bed and muxes (the single-pass
    # filter graph used to come back with an empty audio track)
    vd = sum(s["dur"] for s in segs) + spec["pad"] * len(cards)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c", "copy", out], check=True)
    # one hook design for both paths: build it from the finished video's own frame
    if os.environ.get("SKIP_HOOK") == "1":
        print("hook skipped (SKIP_HOOK=1)")
        print("VIDEO_TOTAL %.3f" % vd)
        return
    import hook_apply as _hook
    hk = os.path.join(seg_dir, "hook.mp4")
    if not (os.path.exists(hk) and abs(dur(hk) - 2.4) < 0.1):
        ref = _hook.frame_at(out, 0.5, os.path.join(seg_dir, "hook_ref.png"))
        from PIL import Image as _PILImage
        m, sd = _hook.frame_score(_PILImage.open(ref))
        if sd < _hook.MIN_STD or m < _hook.MIN_MEAN:
            raise SystemExit("hook: reference frame at 0.5s is black/empty (mean %.1f std %.1f)" % (m, sd))
        _hook.build(ref, hk)
    hkout = out.replace(".mp4", "-hook.mp4")
    _hook.apply(out, hk, hkout)
    os.replace(hkout, out)
    print("hook applied to first 3.0s")
    print("VIDEO_TOTAL %.3f" % vd)
    print("-> %s  %.2fs" % (out, dur(out)))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
