#!/usr/bin/env python3
"""بوابة البِترِيت: الأرضية بتتحسب من عدد البكسلات، مش رقم واحد لكل المقاسات.

**العيب اللي اتصلح:** الحد كان **٢٥٠ كيلو/ث لكل ملف** مهما كان مقاسه. يعني
فيديو ٤K بـ٣٠٠ كيلو/ث كان **يعدّي** (وهو مشبع بالبلوكات)، وفيديو ٤٨٠p مضغوط
كويس بـ٢٠٠ كيلو/ث كان **يترفض** وهو سليم. الحد اللي مش بيعرف المقاس بيقول
حاجة واحدة عن كل حاجة.

**القاعدة:** الأرضية = max(٢٥٠, ٢٥٠ × (بكسلات ÷ ٢٠٧٣٦٠٠)) — ٢٠٧٣٦٠٠ = 1920×1080.
- 1080p → ٢٥٠ (زي ما كان)
- 4K → ~١٠٠٠
- 480p → ٢٥٠ (زي ما كان، مفيش توسيع)

    python3 gates/check_bitrate.py file.mp4 [file2.mp4 ...]
كود الخروج 1 لو الملف تحت الحد.
"""
import json
import subprocess
import sys

FLOOR_KBPS = 250          # حد الرفض عند 1080p (وبحد أدنى لأي مقاس)
PIXELS_1080 = 1920 * 1080
TARGET_KBPS = 4000        # الأرضية على 1080p
CEIL_KBPS = 12000         # السقف: فوقه = FAIL (حجم على الفاضي، مش جودة)


def probe(path):
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=bit_rate,width,height,r_frame_rate,nb_frames",
         "-show_entries", "format=bit_rate,duration,size",
         "-of", "json", path],
        capture_output=True, text=True)
    if p.returncode:
        return None
    try:
        return json.loads(p.stdout)
    except ValueError:
        return None


def measure(path):
    d = probe(path)
    if not d:
        return None, "تعذر قراءة الملف"
    st = (d.get("streams") or [{}])[0]
    fm = d.get("format") or {}
    dur = float(fm.get("duration") or 0) or 0.0
    size = float(fm.get("size") or 0) or 0.0
    vbr = float(st.get("bit_rate") or 0)
    if not vbr and dur and size:
        # احتياطي: إجمالي الملف ناقص تقدير الصوت
        vbr = (size * 8 / dur) - 160000
    if not vbr:
        return None, "مفيش قياس بِترِيت"
    kbps = vbr / 1000.0
    return {
        "kbps": kbps,
        "mbps": kbps / 1000.0,
        "w": st.get("width"),
        "h": st.get("height"),
        "dur": dur,
        "mb": size / 1e6,
    }, None


def main(paths):
    bad = 0
    for path in paths:
        m, err = measure(path)
        if err:
            print("FAIL %s — %s" % (path, err))
            bad += 1
            continue
        line = ("%s: %.0f كيلو/ث (%.2f ميجا/ث) · %dx%d · %.2f ث · %.1f ميجا"
                % (path.split("/")[-1], m["kbps"], m["mbps"], m["w"], m["h"],
                   m["dur"], m["mb"]))
        # الأرضية من المقاس: ٤K محتاج ٤ أضعاف 1080p، والـ480p مالوش أرضية أعلى
        # من ٢٥٠. max() مش قسمة — القاعدة دي بتشدّد بس ومابتوسّعش.
        px = (m.get("w") or 0) * (m.get("h") or 0)
        floor = FLOOR_KBPS
        if px > PIXELS_1080:
            floor = int(round(FLOOR_KBPS * px / float(PIXELS_1080)))
        if m["kbps"] < floor:
            print("FAIL بوابة البِترِيت — %s — الحد %d كيلو/ث (%dx%d)"
                  % (line, floor, m.get("w") or 0, m.get("h") or 0))
            bad += 1
        elif m["kbps"] < TARGET_KBPS:
            print("PASS (تحت الهدف %d كيلو/ث) — %s" % (TARGET_KBPS, line))
        elif m["kbps"] > CEIL_KBPS:
            print("FAIL بوابة البِترِيت — %s — فوق السقف %d كيلو/ث، أعد الترميز على ٨–١٠ ميجا"
                  % (line, CEIL_KBPS))
            bad += 1
        else:
            print("PASS — %s" % line)
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: check_bitrate.py file.mp4 [...]", file=sys.stderr); sys.exit(3)
    sys.exit(main(sys.argv[1:]))
