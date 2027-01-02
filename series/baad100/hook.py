# -*- coding: utf-8 -*-
"""Hook intro: the first 3 seconds of an episode must show at least 3 visual
events (Mohamed, 28 Dec). A slow zoom is not an event.

Three events, all inside the first card's own window so the audio is never
shifted:
  0.00-0.70  the card panel slides in from the right edge
  0.70-1.40  the illustration band slides in from the left edge
  1.40-2.00  a gold bar sweeps across the panel
  2.00-3.00  everything settles, then the episode continues as normal
"""
import os
import tempfile, subprocess
from PIL import Image, ImageDraw

W, H = 1080, 1920
GOLD = (214, 177, 92)


def _ease(t):
    return 1 - (1 - t) ** 3


def build(card_png, bg_png, out_mp4, seconds=3.0, fps=30, panel_box=(60, 330, 1020, 1310),
          band_box=(0, 1290, 1080, 1790)):
    card = Image.open(card_png).convert("RGB")
    bg = Image.open(bg_png).convert("RGB").resize((W, H), Image.LANCZOS)
    panel = card.crop(panel_box)
    band = card.crop(band_box)
    n = int(round(seconds * fps))
    tmp = tempfile.mkdtemp(prefix="hook_frames_")
    os.makedirs(tmp, exist_ok=True)
    for i in range(n):
        t = i / fps
        fr = bg.copy()
        # panel slide (0 -> 0.70)
        if t < 0.70:
            p = _ease(t / 0.70)
            x = int((1 - p) * W)
        else:
            x = 0
        fr.paste(panel, (panel_box[0] + x, panel_box[1]))
        # band slide (0.70 -> 1.40)
        if t < 0.70:
            bx = -W
        elif t < 1.40:
            p = _ease((t - 0.70) / 0.70)
            bx = int((1 - p) * -W)
        else:
            bx = 0
        fr.paste(band, (band_box[0] + bx, band_box[1]))
        # gold sweep (1.40 -> 2.00)
        if 1.40 <= t < 2.00:
            p = (t - 1.40) / 0.60
            sx = int(-80 + p * (W + 160))
            d = ImageDraw.Draw(fr, "RGBA")
            d.rectangle([sx, panel_box[1], sx + 70, panel_box[3]], fill=GOLD + (70,))
        fr.save("%s/f%03d.png" % (tmp, i))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i",
                    "%s/f%%03d.png" % tmp, "-frames:v", str(n), "-c:v", "libx264",
                    "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30",
                    out_mp4], check=True)
    return out_mp4


def apply(video, hook_mp4, out, seconds=3.0):
    """Replace the first `seconds` of `video` with the hook, keeping the total
    length and the audio untouched. Works for any first-card length, because the
    hook is not tied to a card boundary."""
    import subprocess
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", video, "-i", hook_mp4,
                    "-filter_complex",
                    "[1:v]trim=0:%.3f,setpts=PTS-STARTPTS[h];"
                    "[0:v]trim=start=%.3f,setpts=PTS-STARTPTS[r];"
                    "[h][r]concat=n=2:v=1:a=0[v]" % (seconds, seconds),
                    "-map", "[v]", "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-r", "30", out], check=True)
    return out
