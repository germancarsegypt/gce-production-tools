# -*- coding: utf-8 -*-
"""بناء حلقة واحدة من أولها لآخرها — مرحلة واحدة ورا التانية، بالترتيب الصح.

    python3 tools/build_episode.py <ep_dir> [--no-enhance] [--from audio|gates]

المراحل: تحسين الصور → رندر → صوت → بوابات.
الترتيب مش تفصيلة: الرندر بيكتب فيديو من غير صوت، والبوابات بتفشل على فيديو
سليم لو الصوت ما اتركبش (check_audio · check_av_sync). الحل مش إننا نتجاهل
الفشل، الحل إن المرحلة اللي ما اشتغلتش تتقال باسمها.

كل مرحلة بتطبع اسمها قبل ما تشتغل، والفشل بيقول المرحلة اللي وقعت —
عشان الفشل الحقيقي يبان مختلف عن مرحلة ما اشتغلتش.
"""
import os
import subprocess
import sys
import time

ROOT = "/workspace/gce"
PY = sys.executable


def stage(n, total, title):
    print("\n[%d/%d] %s — %s" % (n, total, title, time.strftime("%H:%M:%S")), flush=True)


def run(cmd, cwd=ROOT, timeout=900):
    t = time.time()
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or ""), time.time() - t


def tail(txt, n=6):
    lines = [l for l in txt.strip().splitlines() if l.strip()]
    return "\n".join(lines[-n:])


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print("الاستخدام: build_episode.py <ep_dir> [--no-enhance] [--from audio|gates]")
        return 2
    ep = a[0].rstrip("/")
    name = os.path.basename(ep)
    no_enh = "--no-enhance" in a
    start = a[a.index("--from") + 1] if "--from" in a else None
    stages = ["enhance", "render", "audio", "gates"]
    if no_enh:
        stages.remove("enhance")
    if start in stages:
        stages = stages[stages.index(start):]
    total = len(stages)

    for i, st in enumerate(stages, 1):
        if st == "enhance":
            stage(i, total, "تحسين الصور")
            rc, out, sec = run([PY, os.path.join(ROOT, "tools", "enhance_photos.py"), ep])
            if rc != 0:
                print(tail(out))
                print("FAIL: مرحلة تحسين الصور وقعت — الرندر مش هيبدأ")
                return 3
            print(tail(out, 3))
        elif st == "render":
            stage(i, total, "الرندر")
            env = dict(os.environ, GCE_OUT=ROOT)
            t = time.time()
            p = subprocess.run([PY, os.path.join(ROOT, "render_short.py"), ep],
                               cwd=ROOT, capture_output=True, text=True, env=env)
            out, sec = (p.stdout or "") + (p.stderr or ""), time.time() - t
            if p.returncode != 0:
                print(tail(out))
                print("FAIL: الرندر وقع")
                return 3
            print(tail(out, 2), "· %.1f ث" % sec)
        elif st == "audio":
            stage(i, total, "الصوت")
            rc, out, sec = run([PY, os.path.join(ROOT, "add_audio.py"), ep])
            print(tail(out, 2))
            if rc != 0:
                print("FAIL: تركيب الصوت وقع — البوابات مش هتشتغل على ماستر من غير صوت")
                return 3
        elif st == "gates":
            stage(i, total, "البوابات")
            vid = os.path.join(ROOT, "%s_short.mp4" % name)
            if not os.path.exists(vid):
                print("FAIL: مفيش ماستر %s — مرحلة الرندر ما اشتغلتش" % vid)
                return 3
            rc, out, sec = run([PY, os.path.join(ROOT, "gate_all.py"), ep, vid])
            print(tail(out, 5))
            if rc != 0:
                print("\n== المرحلة: بوابات — في فشل فوق. المراحل اللي قبلها عدّت.")
                return 3
    print("\n== %s: كل المراحل خلصت (%s)" % (name, " → ".join(stages)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
