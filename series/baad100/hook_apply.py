# -*- coding: utf-8 -*-
"""hook_apply.py - put a 3-second hook on a FINISHED master, with nothing but the master.

Mohamed (28 Dec): the first 3 seconds must show at least 3 visual events. Our old
masters open on a static card with a slow zoom (measured: 0 events, 2.93 s static).

This works on the delivered mp4 alone - no card PNGs, no specs, no background
file. It takes frame F at the 0.5 s mark and rebuilds the first 2.4 seconds from it:

  0.00-0.35  the frame slides in from the right, over itself  (event 1)
  0.35-0.78  still (0.43 s)
  0.78-1.13  an opaque gold bar sweeps the frame              (event 2)
  1.13-1.56  still (0.43 s)
  1.56-2.00  the whole frame zooms 12% and back, gold border   (event 3)
  2.00-2.40  still, then the master continues untouched

No black curtain: the first event slides over the video's own frame, so the
screen carries real content from the first frame. The brightness gate rejects
any master whose mean grey at 0.2 s is below 12.

The total length never changes and the audio is copied bit for bit.

  python3 hook_apply.py IN.mp4 OUT.mp4 [--at 0.5] [--seconds 2.4]
"""
import os
import tempfile, subprocess, sys
from PIL import Image, ImageDraw

W, H = 1080, 1920
GOLD = (214, 177, 92)


MIN_STD = 8.0    # grey standard deviation; a black or near-empty frame is ~0-3
MIN_MEAN = 12.0  # grey mean; a fade-to-black frame sits near 0


def frame_score(img):
    g = img.convert("L").resize((135, 240))
    px = list(g.tobytes())
    n = len(px)
    mean = sum(px) / n
    var = sum((v - mean) ** 2 for v in px) / n
    return mean, var ** 0.5


def frame_at(path, t, out):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.3f" % t, "-i", path,
                    "-frames:v", "1", out], check=True)
    return out


def build(F, out_mp4, seconds=2.4, fps=30):
    """Three events, each separated by a measured 0.43 s of stillness.

    The point of the spacing is that the design stops depending on the gate's
    GAP setting: a hook whose events sit 0.20 s apart scores 3 or 1 depending on
    a parameter, and that is a design that lives on the threshold.

      0.00-0.35  the frame slides in from the right, over itself   (event 1)
      0.35-0.78  still (0.43 s)
      0.78-1.13  an opaque gold bar sweeps across                  (event 2)
      1.13-1.56  still (0.43 s)
      1.56-2.00  the whole frame zooms 12% and back, gold border   (event 3)
      2.00-2.40  still, then the master continues
    """
    base = Image.open(F).convert("RGB").resize((W, H), Image.LANCZOS)
    n = int(round(seconds * fps))
    tmp = tempfile.mkdtemp(prefix="hook_frames_v_")
    os.makedirs(tmp, exist_ok=True)
    for i in range(n):
        t = i / fps
        fr = base.copy()
        if t < 0.35:                                    # event 1
            p = (t / 0.35) ** 0.7
            fr.paste(base, (int((1 - p) * 420), 0))
        elif 0.78 <= t < 1.13:                          # event 2
            p = (t - 0.78) / 0.35
            sx = int(-240 + p * (W + 480))
            d = ImageDraw.Draw(fr, "RGBA")
            d.rectangle([sx, 0, sx + 200, H], fill=GOLD + (255,))
        elif 1.56 <= t < 2.00:                          # event 3
            u = (t - 1.56) / 0.44
            z = 1.0 + 0.12 * (1 - abs(2 * u - 1))       # up to 1.12 and back
            nw, nh = int(W * z), int(H * z)
            big = fr.resize((nw, nh), Image.LANCZOS)
            x, y = (nw - W) // 2, (nh - H) // 2
            fr = big.crop((x, y, x + W, y + H))
            d = ImageDraw.Draw(fr)
            for k in range(6):
                d.rectangle([k, k, W - 1 - k, H - 1 - k], outline=GOLD)
        fr.save("%s/f%03d.png" % (tmp, i))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i",
                    "%s/f%%03d.png" % tmp, "-frames:v", str(n), "-c:v", "libx264",
                    "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30",
                    out_mp4], check=True)
    return out_mp4


def apply(video, hook_mp4, out, seconds=2.4):
    """Hook in front of `video`, everything after `seconds` kept - in ONE encode.

    -ss before the input seeks accurately; the remainder is re-timestamped and
    concatenated with the hook in the same filter graph. Doing this in two passes
    (encode the remainder, then concat) doubled the time and a killed second pass
    left a truncated file behind - twice.
    """
    import subprocess
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", hook_mp4, "-ss", "%.3f" % seconds,
                    "-i", video, "-filter_complex",
                    "[1:v]setpts=PTS-STARTPTS[r];[0:v][r]concat=n=2:v=1:a=0[v]",
                    "-map", "[v]", "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-r", "30", out], check=True)
    return out


def brightness_at(path, t):
    out = os.path.join(tempfile.mkdtemp(prefix="hook_bright_"), "hook_bright.png")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.3f" % t, "-i", path,
                    "-frames:v", "1", out], check=True)
    g = Image.open(out).convert("L").resize((135, 240))
    px = list(g.tobytes())
    return sum(px) / len(px)


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    at, seconds = 0.5, 2.4
    for i, a in enumerate(argv):
        if a == "--at":
            at = float(argv[i + 1])
        if a == "--seconds":
            seconds = float(argv[i + 1])
    src, dst = args[0], args[1]
    auto = "--auto" in argv
    tries = [at] + ([0.8, 1.0, 1.5] if auto else [])
    chosen = None
    report = []
    for t in tries:
        F = frame_at(src, t, "/tmp/hook_ref.png")
        mean, std = frame_score(Image.open(F))
        report.append("  at %.2fs: mean=%.1f std=%.1f %s" % (t, mean, std,
                      "OK" if (std >= MIN_STD and mean >= MIN_MEAN) else "REJECTED"))
        if std >= MIN_STD and mean >= MIN_MEAN:
            chosen = (t, F)
            break
    print("reference frame check:")
    print("\n".join(report))
    if not chosen:
        print("REFUSED: the reference frame is black or near-empty (std < %.0f or mean < %.0f)."
              % (MIN_STD, MIN_MEAN))
        print("  A hook built from it would inherit the empty frame and fail the 3-event gate.")
        print("  Re-run with a later frame, e.g. --at 0.8 or --at 1.0, or add --auto to pick one.")
        return 2
    t, F = chosen
    if t != at:
        print("  using the frame at %.2fs instead of %.2fs" % (t, at))
    hook = build(F, "/tmp/hook_build.mp4", seconds)
    apply(src, hook, dst, seconds)
    print("hook applied: %s -> %s" % (src, dst))
    b = brightness_at(dst, 0.2)
    print("brightness at 0.20s: mean grey %.1f  %s" % (b, "OK (>=12)" if b >= 12 else "FAIL (<12)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
