# -*- coding: utf-8 -*-
"""يركّب مسار الصوت على شورت اترندر من غير صوت — بنفس توقيتات render_short.py.

    python3 add_audio.py queue_v6/s100 [queue_v6/s93 ...]

التوقيت: LEAD 0.4 · GAP 0.6 · TAIL 0.4 — نفس ثوابت الرندرر.
الصوت: vo/<vo>.wav لكل سطر من beats.csv (العمود vo لو موجود، وإلا رقم السطر بـ2 خانات).
"""
import csv
import json
import os
import subprocess
import sys

# المسار بيتحدد من GCE_ROOT، والاستيراد بيتحمل فشله: الملف ده بقى جوّه الريبو،
# و`audio_norm` موجود على البوكس بس. الفشل بيظهر في main() برسالة، مش ImportError
# عند أول سطر — وإلا أي فحص في الريبو بيموت قبل ما يقول حاجة.
sys.path.insert(0, os.environ.get("GCE_ROOT") or "/workspace/gce")
try:
    from audio_norm import normalize, measure  # noqa: E402
except Exception:  # noqa: BLE001
    normalize = measure = None

LEAD, GAP, TAIL = 0.4, float(os.environ.get("GCE_GAP") or 0.6), 0.4
SR = 44100


def script_vo_map(ep):
    """خريطة سطر → ملف الواف من script.txt (صيغة line|vo|text).

    مصدر الحقيقة هو السكربت مش رقم السطر — لأن ترقيم الواف مش بالضرورة ترتيب السطور.
    """
    name = os.path.basename(ep.rstrip("/"))
    for p in ("/workspace/gce/fline/%s/script.txt" % name, os.path.join(ep, "script.txt")):
        if not os.path.exists(p):
            continue
        out = {}
        for ln in open(p, encoding="utf-8"):
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            parts = ln.split("|")
            if len(parts) >= 3 and parts[0].strip().isdigit():
                out[int(parts[0])] = parts[1].strip()
        if out:
            return out
    return {}


def manifest_map(ep):
    """خريطة المانيفست: رقم السطر → (اسم الملف، بصمته). المانيفست هو الحقيقة، مش اسم الملف."""
    p = os.path.join(ep, "vo", "manifest.json")
    if not os.path.exists(p):
        return {}
    try:
        m = json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}
    return {int(it["n"]): (it.get("file"), it.get("sha256")) for it in m.get("lines", []) if it.get("n")}


def _sha(path):
    import hashlib
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def vo_path(ep, b, i, vmap=None):
    d = os.path.join(ep, "vo")
    vmap = vmap or {}
    cands = []
    # ١) المانيفست الأول: بيمسك الإزاحة قبل ما الصوت يتركّب على الكارت الغلط
    man = manifest_map(ep)
    try:
        _ln = int((b.get("line") or str(i + 1)).strip())
    except ValueError:
        _ln = None
    if _ln and _ln in man and man[_ln][0]:
        f = os.path.join(d, man[_ln][0])
        if os.path.exists(f):
            want = man[_ln][1]
            if want and _sha(f) != want:
                raise SystemExit("الواف %s بصمته مش مطابقة للمانيفست — وقفت قبل التركيب" % f)
            return f
    v = (b.get("vo") or "").strip()
    if not v:
        v = (vmap.get(int(b["line"])) if str(b.get("line", "")).isdigit() else "") or ""
    if v:
        cands.append(os.path.join(d, v if v.endswith(".wav") else v + ".wav"))
    ln = (b.get("line") or str(i + 1)).strip()
    _nm = os.path.basename(ep.rstrip("/"))
    # الاسم الموحّد: ep<رقم الحلقة>_l<رقم السطر>.wav (نفس اللي render_v6 بيدوّر عليه)
    _num = "".join(ch for ch in _nm if ch.isdigit())
    cands += [os.path.join(d, "ep%s_l%02d.wav" % (_num, int(ln))),
              os.path.join(d, "%02d.wav" % int(ln)), os.path.join(d, "%s.wav" % ln),
              os.path.join(d, "%s_l%02d.wav" % (_nm, int(ln)))]
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def dur_of(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", p], capture_output=True, text=True)
    return float(r.stdout.strip())


def build(ep, out_wav):
    beats = list(csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")))
    n = len(beats)
    parts, missing = [], []
    vmap = script_vo_map(ep)
    for i, b in enumerate(beats):
        p = vo_path(ep, b, i, vmap)
        if not p:
            missing.append(b.get("line") or str(i + 1))
            p = None
        parts.append((b, p, i))
    if missing:
        print("!! سطور من غير واف:", ", ".join(missing))
        return None
    bad = []
    for i, (b, p, _) in enumerate(parts):
        d = dur_of(p)
        if abs(d - float(b["dur_s"])) > 0.15:
            bad.append("سطر %s: واف %s مدته %.2f والمتوقع %.2f"
                       % (b.get("line"), os.path.basename(p), d, float(b["dur_s"])))
    if bad:
        print("!! الصوت مش مطابق للسطور — الرندر موقوف:")
        for x in bad[:6]:
            print("   -", x)
        return None
    # نصدر كل واف + الصمت حوله لـwav موحّد ثم نجمعهم
    # مدة الافتتاحية: الصوت لازم يستنى نفس اللي الفيديو بيستناه
    _intro = 0.0
    try:
        _oj = json.load(open(os.path.join(ep, "opening.json"), encoding="utf-8"))
        _intro = float(_oj.get("secs") or 0.0)
    except Exception:
        _intro = 0.0
    segs = []
    for i, (b, p, _) in enumerate(parts):
        pre = (LEAD + _intro) if i == 0 else float(parts[i - 1][0].get("gap_after") or GAP)
        post = TAIL if i == n - 1 else 0.0
        segs.append((pre, p, post))
    inputs = []
    filters = []
    idx = 0
    for pre, p, post in segs:
        if pre > 0:
            inputs += ["-f", "lavfi", "-t", "%.3f" % pre, "-i", "anullsrc=r=%d:cl=mono" % SR]
            filters.append("[%d:a]" % idx); idx += 1
        inputs += ["-i", p]
        filters.append("[%d:a]" % idx); idx += 1
        if post > 0:
            inputs += ["-f", "lavfi", "-t", "%.3f" % post, "-i", "anullsrc=r=%d:cl=mono" % SR]
            filters.append("[%d:a]" % idx); idx += 1
    fc = "".join(filters) + "concat=n=%d:v=0:a=1[out]" % len(filters)
    cmd = ["ffmpeg", "-v", "error", "-y"] + inputs + [
        "-filter_complex", fc, "-map", "[out]",
        "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", out_wav]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("ffmpeg فشل:", (r.stderr or "")[-300:])
        return None
    return out_wav


I_LUFS, TP_DB = -14.0, -1.5
HERE = os.path.dirname(os.path.abspath(__file__))
# على البوكس كل الملفات في مجلد واحد؛ في الريبو `voice_qc_switch` و`wer.py` في
# tools/. الاتنين مسموحين، والمكان بيتضاف مرة واحدة بدل ما كل نداء يدوّر.
for _c in (HERE, os.path.join(HERE, "tools")):
    if os.path.isdir(_c) and _c not in sys.path:
        sys.path.insert(0, _c)


def wer_tool():
    """مكان wer.py: جنب الملف (البوكس) أو tools/ (الريبو) — مكانين معروفين."""
    for c in (os.path.join(HERE, "wer.py"), os.path.join(HERE, "tools", "wer.py")):
        if os.path.exists(c):
            return c
    return None


def voice_qc(ep, name, out_dir):
    """فحص الصوت قبل التركيب — مفيش إيصال = مفيش صوت = مفيش شورت.

    قبل كده المسار ده **ماكانش بيسأل** عن فحص الصوت خالص: بيقرا المانيفست
    ويتحقق من البصمة، ويدمج. يعني ١٢ شورت اتسلموا وصفر إيصالات في الأرشيف كله.
    """
    import voice_qc_switch as VQS
    skip, why = VQS.decision(sys.argv)
    if skip:
        try:
            mk = VQS.record_skip(out_dir, name, why, sys.argv)
        except Exception as e:  # noqa: BLE001
            print("%s: فحص الصوت متخطّى ومش قادر أسجّل التخطّي (%s) — مفيش دمج" % (name, e))
            return False
        print("%s: فحص الصوت متخطّى صراحةً (%s) · مسجّل في %s — مفيش دمج" % (name, why, mk))
        return False
    # فحص «ده كلام؟» قبل أي حاجة: رخيص، وبيمنع نص ساعة تفريغ على ملف ضجيج.
    # ٣١ ديسمبر: الراوتر رجّع ٤٧ ملف ضجيج من ٦١ — والمسار ده كان هيدمجهم ويسمّي
    # السبب «WER عالي» بدل «مفيش كلام».
    vo_gate = os.path.join(HERE, "gates", "check_vo_audio.py")
    if os.path.exists(vo_gate):
        g = subprocess.run([sys.executable, vo_gate, ep], capture_output=True, text=True)
        tail = ((g.stdout or "") + (g.stderr or "")).strip().splitlines()[-1:]
        if g.returncode != 0:
            print("%s: %s — مفيش دمج (%s)" % (name, "الصوت مش كلام" if g.returncode == 3
                                              else "فحص الصوت مش قادر يشتغل",
                                              " / ".join(tail)))
            return False
    else:
        print("%s: مش لاقي gates/check_vo_audio.py — مفيش دمج من غير فحص كلام" % name)
        return False
    tool = wer_tool()
    if not tool:
        print("%s: مش لاقي wer.py — مفيش دمج من غير فحص" % name)
        return False
    receipt = os.path.join(out_dir, "%s_wer.json" % name)
    r = subprocess.run([sys.executable, tool, "--ep", ep, "--out", receipt,
                        "--max-line-wer", os.environ.get("GCE_VOICE_QC_LINE_MAX", "0.8"),
                        "--max-wer", os.environ.get("GCE_VOICE_QC_MAX", "0.6")],
                       capture_output=True, text=True)
    tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-2:]
    print("%s: فحص الصوت %s — %s" % (name, "عدّى" if r.returncode == 0 else "رفض",
                                     " / ".join(tail)))
    if r.returncode != 0:
        return False
    if not os.path.exists(receipt):
        print("%s: الفحص عدّى والإيصال مش مكتوب — مفيش دمج" % name)
        return False
    return True


def mux(video, wav, out):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-i", wav,
                        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "160k", out],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("mux فشل:", (r.stderr or "")[-300:])
        return False
    return True


def main():
    if normalize is None or measure is None:
        print("مش لاقي audio_norm — شغّل من البوكس أو ظبّط GCE_ROOT", file=sys.stderr)
        return 2
    out_dir = os.environ.get("GCE_OUT", "/workspace/gce")
    for ep in sys.argv[1:]:
        ep = ep.rstrip("/")
        name = os.path.basename(ep)
        if not voice_qc(ep, name, out_dir):
            continue
        video = os.path.join("/workspace/gce", "%s_short.mp4" % name)
        if not os.path.exists(video):
            print(name, "مفيش فيديو:", video)
            continue
        wav = "/workspace/gce/_aud_%s.wav" % name
        if not build(ep, wav):
            print(name, "فشل بناء الصوت")
            continue
        nwav = "/workspace/gce/_nrm_%s.wav" % name
        # سقف الذروة بيتظبط على اللي الترميز بيطلعه: AAC بيطلع فوق الـWAV بحوالي ٠٫٦–٠٫٩ dB
        done = None
        for _tp in (-1.5, -2.1, -2.7):
            stats = normalize(wav, nwav, target_tp=_tp)
            if not stats:
                continue
            _vd, _ad = dur_of(video), dur_of(nwav)
            if abs(_vd - _ad) > 0.1:
                print("%s: رفض الدمج — فيديو %.2f ث · صوت %.2f ث · فرق %.2f"
                      % (name, _vd, _ad, abs(_vd - _ad)))
                stats = None
                break
            tmpout = "/workspace/gce/_aud_%s.mp4" % name
            if not mux(video, nwav, tmpout):
                stats = None
                continue
            _m = measure(tmpout)
            if _m and (-15.0 <= _m[0] <= -13.0) and _m[1] <= -1.0:
                done = (_tp, _m)
                break
            print("%s: سقف %.1f dB طلع TP=%.1f على الماستر — إعادة بسقف أهدأ" %
                  (name, _tp, _m[1] if _m else 0.0))
        if not done:
            print("%s: رفض — الماستر بره النطاق بعد كل المحاولات (المطلوب −14 · −15…−13 · TP −1.5)" % name)
            continue
        _tp_used, (_i, _tp_final) = done
        print("%s: قياس الماستر النهائي I=%.1f LUFS · TP=%.1f · سقف مستخدم %.1f"
              % (name, _i, _tp_final, _tp_used))
        wav = nwav
        # القياس على الماستر النهائي نفسه (بعد الترميز) — إعداد السكربت مش دليل
        _m = measure(tmpout)
        if _m is None:
            print("%s: رفض — مش قادر أقيس جهارة الماستر" % name)
            continue
        _i, _tp = _m
        if not (-15.0 <= _i <= -13.0) or _tp > -1.2:
            print("%s: رفض — الماستر بره النطاق: I=%.1f LUFS TP=%.1f (المطلوب −14 · −15…−13 · TP ≤ −1.5)"
                  % (name, _i, _tp))
            continue
        print("%s: قياس الماستر النهائي I=%.1f LUFS · TP=%.1f" % (name, _i, _tp))
        ad, vd = dur_of(wav), dur_of(video)
        print("%s: صوت %.2f ث · فيديو %.2f ث · فرق %.2f · قبل: I=%s LUFS TP=%s"
              % (name, ad, vd, ad - vd, stats["in_i"], stats["in_tp"]))
        os.replace(tmpout, video)
        try:
            import csv as _csv, datetime as _dt, hashlib as _h
            _md5 = _h.md5(open(video, "rb").read()).hexdigest()
            _lg = "/workspace/gce/AUDIO_LOG.csv"
            _new = not os.path.exists(_lg)
            with open(_lg, "a", encoding="utf-8", newline="") as _f:
                _w = _csv.writer(_f)
                if _new:
                    _w.writerow(["at", "ep", "master", "md5", "lufs", "tp_dbfs", "tp_target_used"])
                _w.writerow([_dt.datetime.now().astimezone().replace(microsecond=0).isoformat(),
                             name, os.path.basename(video), _md5, "%.1f" % _i, "%.1f" % _tp_final,
                             "%.1f" % _tp_used])
        except Exception as _e:
            print("تحذير: اللوج مكتوبش (%s)" % _e)
        for _f in (wav, nwav):
            if os.path.exists(_f):
                os.remove(_f)


if __name__ == "__main__":
    # كود الخروج مش بيتشال: main() بترجّع ٢ لما الأداة مش قادرة تشتغل،
    # وكان main() لوحده بيخلّي النداء يطلع ٠ — «مش قادر» بيبان نجاح.
    sys.exit(main() or 0)
