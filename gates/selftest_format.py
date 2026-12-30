#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار سلبي+إيجابي لبوابات الفورمة في نفس التشغيل.

    python3 gates/selftest_format.py

بيزرع حلقة وحشة وحلقة كويسة في /tmp ويتأكد إن كل بوابة بتفشل على الوحشة
وتعدّي على الكويسة. أي انحراف = فشل الاختبار نفسه.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

GOOD_SCRIPT = """بورش عملت مرسيدس؟؟
لأ، دي مرسيدس ٥٠٠ إي.
بس الموتور جاي من بورش.
"""
BAD_SCRIPT = """عربية شفتها ألف مرة في الشارع.
دي مرسيدس ١٩٠.
واتعملت في زمانها.
"""

GOOD_BEATS = ("line,dur_s,cap,img,gap_after\n"
              "1,1.4,بورش عملت مرسيدس؟,x.png,0.35\n"
              "2,1.6,لأ، دي مرسيدس ٥٠٠ إي.,x.png,0.35\n"
              "3,1.8,بس الموتور جاي من بورش.,x.png,0.6\n"
              + "".join("%d,3.0,سطر %d.,x.png,0.6\n" % (i, i) for i in range(4, 20)))
BAD_BEATS = """line,dur_s,cap,img
1,3.4,عربية شفتها ألف مرة,x.png
2,3.4,دي مرسيدس ١٩٠,x.png
3,3.0,واتعملت في زمانها,x.png
"""

SOURCES = """## مصدر
- "the engine was developed by Porsche" — https://example.org/x
"""

NUMBERS = """line,card,value,number,unit,source
3,c03,500,٥٠٠,نسخة,"the engine was developed by Porsche" — https://example.org/x
"""


def build(path, script, beats, with_assets=True):
    if os.path.isdir(path):
        shutil.rmtree(path)
    os.makedirs(path)
    open(os.path.join(path, "script.txt"), "w", encoding="utf-8").write(script)
    open(os.path.join(path, "beats.csv"), "w", encoding="utf-8").write(beats)
    open(os.path.join(path, "sources.txt"), "w", encoding="utf-8").write(SOURCES)
    open(os.path.join(path, "numbers.csv"), "w", encoding="utf-8").write(NUMBERS)
    if with_assets:
        a = os.path.join(path, "assets")
        os.makedirs(a, exist_ok=True)
        for i in range(4):
            open(os.path.join(a, "p%d.jpg" % i), "wb").write(b"\xff\xd8\xff\xd9")


def run(gate, ep):
    p = subprocess.run([sys.executable, os.path.join(HERE, gate), ep],
                       capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip().splitlines()


def _mkvideo(path, cuts):
    """فيديو اختبار: نفس الكادر أو ٣ كروت مختلفة."""
    import subprocess
    cols = ["black", "white", "red", "blue"] if cuts else ["black"]
    args = ["ffmpeg", "-v", "error", "-y"]
    for c in cols:
        args += ["-f", "lavfi", "-i", "color=c=%s:s=270x480:d=0.7" % c]
    n = len(cols)
    args += ["-filter_complex", "".join("[%d:v]" % i for i in range(n)) + "concat=n=%d:v=1:a=0[v]" % n,
             "-map", "[v]", "-r", "10", path]
    subprocess.run(args, check=True)


def main():
    good, bad = "/tmp/selftest_good", "/tmp/selftest_bad"
    build(good, GOOD_SCRIPT, GOOD_BEATS)
    build(bad, BAD_SCRIPT, BAD_BEATS)
    fails = []
    for gate in ("check_hook.py", "check_suitability.py"):
        rc_g, out_g = run(gate, good)
        rc_b, out_b = run(gate, bad)
        print("%-24s الكويسة rc=%d · الوحشة rc=%d" % (gate, rc_g, rc_b))
        if rc_g != 0:
            fails.append("%s رفضت الحلقة الكويسة (rc=%d)" % (gate, rc_g))
        if rc_b == 0:
            fails.append("%s عدّت الحلقة الوحشة (rc=0)" % gate)
    # مدخل غايب لازم يفشل كمان
    for gate in ("check_hook.py", "check_suitability.py"):
        rc, _ = run(gate, "/tmp/__no_such_ep__")
        print("%-24s مدخل غايب rc=%d" % (gate, rc))
        if rc == 0:
            fails.append("%s رجعت صفر على مدخل غايب" % gate)
    # الهوك البصري: فيديو بكروت مختلفة لازم يعدّي، وفيديو ساكن لازم يفشل
    _mkvideo("/tmp/selftest_cuts.mp4", True)
    _mkvideo("/tmp/selftest_static.mp4", False)
    rc_c, out_c = run("check_hook_visual.py", "/tmp/selftest_cuts.mp4")
    rc_s, out_s = run("check_hook_visual.py", "/tmp/selftest_static.mp4")
    print("%-24s كروت=%d · ساكن=%d" % ("check_hook_visual.py", rc_c, rc_s))
    if rc_c != 0:
        fails.append("check_hook_visual رفضت فيديو فيه ٣ أحداث بصرية")
    if rc_s == 0:
        fails.append("check_hook_visual عدّت فيديو ساكن")
    for f in fails:
        print("  FAIL:", f)
    print("RESULT:", "FAIL" if fails else "PASS")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
