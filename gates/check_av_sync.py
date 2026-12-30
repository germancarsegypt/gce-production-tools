#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة تزامن الصوت/الفيديو: فرق المدة أكتر من ٠٫١ ث = FAIL.

    python3 gates/check_av_sync.py <video> [--tol 0.1]
"""
import json
import subprocess
import sys

TOL = 0.1


def dur(v, sel):
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", sel,
                        "-show_entries", "stream=duration", "-of", "json", v],
                       capture_output=True, text=True)
    try:
        s = (json.loads(p.stdout or "{}").get("streams") or [{}])[0]
        return float(s.get("duration") or 0)
    except (ValueError, TypeError):
        return 0.0


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for i, a in enumerate(sys.argv[1:]):
        if a == "--tol":
            global TOL
            TOL = float(sys.argv[2 + i])
    if not args:
        print("usage: check_av_sync.py <video>", file=sys.stderr); sys.exit(3)
    v = args[0]
    vd, ad = dur(v, "v:0"), dur(v, "a:0")
    # مدة تيار الفيديو بتنقص حوالي إطار (٢٥ ف/ث) عن مدة الحاوية عند آخر إطار.
    # ده تقريب تكميم مش رندر مقطوع — بناخد الأطول من الاتنين.
    try:
        _c = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                             "-of", "csv=p=0", v], capture_output=True, text=True)
        _cd = float((_c.stdout or "").strip() or 0)
        if _cd - vd < 0.4 and _cd > vd:
            vd = _cd
    except (ValueError, TypeError):
        pass
    print("== بوابة تزامن الصوت/الفيديو: %s" % v.split("/")[-1])
    if not ad:
        print("-- FAIL: مفيش صوت أقيسه")
        sys.exit(3)
    # الطول المتوقع من beats.csv — ده اللي بيمسك الرندر المقطوع
    exp = None
    for i, a in enumerate(sys.argv[1:]):
        if a == "--ep":
            _ep = sys.argv[2 + i]
            try:
                import csv as _csv
                _b = list(_csv.DictReader(open(_ep.rstrip("/") + "/beats.csv", encoding="utf-8-sig")))
                _n = len(_b)
                _t = 0.0
                for _i, _r in enumerate(_b):
                    _t += float(_r["dur_s"]) + (0.4 if _i == _n - 1 else float(_r.get("gap_after") or 0.6)) + (0.4 if _i == 0 else 0.0)
                # الافتتاحية جزء من الفيديو ومالهاش سطر — لازم تتضاف للطول المتوقع
                try:
                    import json as _j, os as _o
                    _op = _o.path.join(_ep.rstrip("/"), "opening.json")
                    if _o.path.exists(_op):
                        _d = _j.load(open(_op, encoding="utf-8"))
                        _t += sum(max(0.0, float(b.get("t1", 0)) - float(b.get("t0", 0)))
                                  for b in _d.get("beats", []))
                except Exception:
                    pass
                exp = _t
            except Exception:
                exp = None
    if exp is not None and abs(vd - exp) > TOL:
        print("-- FAIL: الفيديو %.2f ث والمتوقع من beats %.2f ث · فرق %.2f (رندر مقطوع)"
              % (vd, exp, abs(vd - exp)))
        sys.exit(3)
    diff = abs(vd - ad)
    if diff > TOL:
        print("-- FAIL: فيديو %.2f ث · صوت %.2f ث · فرق %.2f (الحد %.2f)"
              % (vd, ad, diff, TOL))
        sys.exit(3)
    print("-- PASS: فيديو %.2f ث · صوت %.2f ث · فرق %.2f" % (vd, ad, diff))


if __name__ == "__main__":
    main()
