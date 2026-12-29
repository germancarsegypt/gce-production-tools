#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة على أجزاء ٣دي قبل الرندر: أرقام، مش كلام.

**ليه:** «الجزء باين صح» مش فحص. الفحص اللي بيمسك عيب حقيقي هو رقم: هل الجسم
مقفول؟ الفتحة نافذة ولا خرم أعمى؟ الخلوص بين جزء متحرك واللي حواليه كام؟ الجزء
المتحرك بيلمس حد وهو بيلف؟ الأدوات دي موجودة في Bob (`clearance` · `slide_clear` ·
`swing_clear` · `genus`) — والباب اللي بيوصّلها بالخط هو الملف ده.

    python3 tools/bob_part_gate.py --pipe scene.pipe --spec gate.json [--bob PATH]

المواصفة (JSON) بتقول المطلوب، والأداة بتقيسه وبتقول **الرقم اللي طلع** و**المطلوب**:

    {
      "parts":     {"hub": {"watertight": true, "genus": 5, "min_volume": 0.0005}},
      "clearance": [{"a": "drum", "b": "hub", "min": 0.0005, "max": 0.005}],
      "slide":     [{"a": "valve", "b": "piston", "dir": "z", "dist": 0.008, "min": 0.001}],
      "swing":     [{"a": "rod", "b": "block", "axis": "y", "deg": 360, "steps": 48, "min": 0.0}]
    }

**الأرقام بالمتر** (Bob بيشتغل بالمتر)، والمسافات موقّعة: قيمة سالبة = تراكب.

كود الخروج: ٠ عدّى · ٣ رفض (وبيقول إيه اللي رفض) · ٢ استخدام غلط أو مواصفة غلط ·
٤ مفيش Bob أو المشهد مش بيتبني.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile


def die(code, msg):
    print(msg, file=sys.stderr)
    sys.exit(code)


def load_spec(path):
    try:
        spec = json.load(open(path, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        die(2, 'المواصفة مش مقروءة (%s): %s' % (path, e))
    if not isinstance(spec, dict) or not any(k in spec for k in ('parts', 'clearance', 'slide', 'swing')):
        die(2, 'المواصفة فاضية: لازم فيها parts أو clearance أو slide أو swing')
    return spec


def build_wrapper(src, spec):
    """السكربت + سطور القياس. كل قياس بيتطبع كـGATELINE عشان يتقري بالاسم."""
    lines = [src, '']
    for i, c in enumerate(spec.get('clearance') or []):
        lines.append('print("GATELINE clearance %d " + str(clearance(%s, %s)))' % (i, c['a'], c['b']))
    for i, s in enumerate(spec.get('slide') or []):
        lines.append('print("GATELINE slide %d " + str(slide_clear(%s, %s, dir=%s, dist=%s)))'
                     % (i, s['a'], s['b'], s.get('dir', 'z'), s['dist']))
    for i, w in enumerate(spec.get('swing') or []):
        # origin مهم: الدوران حوالين محور الكرنك مش حوالين مركز الجزء. من غيره
        # القياس بيطلع صفر كدب ويعدّي.
        o = w.get('origin')
        org = ('origin=(%s, %s, %s)' % tuple(o)) if o else ''
        lines.append('print("GATELINE swing %d " + str(swing_clear(%s, %s, axis=%s, deg=%s, steps=%s, %s)))'
                     % (i, w['a'], w['b'], w.get('axis', 'z'), w.get('deg', 360), w.get('steps', 48), org))
    return '\n'.join(lines) + '\n'


def run_bob(bob, script):
    work = tempfile.mkdtemp(prefix='bobgate_')
    p = os.path.join(work, 'gate.pipe')
    open(p, 'w', encoding='utf-8').write(script)
    try:
        r = subprocess.run([bob, 'eval', p, '--json'], capture_output=True, text=True, timeout=600)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return r


def parse(r):
    out = (r.stdout or '').strip()
    try:
        return json.loads(out)
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser(description='بوابة أجزاء ٣دي: أرقام مش كلام')
    ap.add_argument('--pipe', required=True, help='سكربت المشهد')
    ap.add_argument('--spec', required=True, help='المواصفة JSON')
    ap.add_argument('--bob', default=os.environ.get('BOB') or 'bob')
    ap.add_argument('--json', help='اكتب التقرير هنا')
    a = ap.parse_args()

    if not os.path.isfile(a.pipe):
        die(2, 'مفيش سكربت: %s' % a.pipe)
    bob = shutil.which(a.bob) or (a.bob if os.path.isfile(a.bob) else None)
    if not bob:
        die(4, 'مفيش Bob (جرّب --bob /path/to/bob) — مش قياس على أداة ناقصة')

    spec = load_spec(a.spec)
    src = open(a.pipe, encoding='utf-8').read()
    r = run_bob(bob, build_wrapper(src, spec))
    data = parse(r)
    if data is None:
        die(4, 'Bob مرجعش JSON (كود %d): %s' % (r.returncode, ((r.stderr or r.stdout or '')[-300:])))
    if not data.get('ok'):
        die(4, 'المشهد مش بيتبني: %s' % (data.get('error') or '')[:300])

    parts = data.get('parts') or {}
    log = data.get('log') or []
    if isinstance(log, str):
        log = log.splitlines()
    measured = {}
    for line in log:
        line = str(line).strip()
        if not line.startswith('GATELINE '):
            continue
        bits = line.split()
        try:
            measured[(bits[1], int(bits[2]))] = float(bits[3])
        except Exception:  # noqa: BLE001
            continue

    rows, fails = [], []

    def add(kind, label, got, want, ok):
        rows.append((kind, label, got, want, ok))
        if not ok:
            fails.append((kind, label, got, want))

    for name, want in (spec.get('parts') or {}).items():
        p = parts.get(name)
        if p is None:
            add('part', name, 'غايب', 'موجود', False)
            continue
        if 'watertight' in want:
            add('watertight', name, bool(p.get('watertight')), want['watertight'],
                bool(p.get('watertight')) == bool(want['watertight']))
        if 'genus' in want:
            g = p.get('genus', 0)
            add('genus', name, g, want['genus'], g == want['genus'])
        if 'min_thickness' in want:
            # السُمك = أصغر بُعد في الـbbox (مش محور بعينه) — مستقل عن اتجاه المحاور.
            # وبالـJSON الكامل مش النص المقرّب: تقريب خانتين عشريتين خلّى شمبر
            # سمكه ١٫٥ مم يبان «سُمك صفر».
            bb0, bb1 = p.get('bbox_min'), p.get('bbox_max')
            th = None
            if bb0 and bb1:
                th = min(float(bb1[i]) - float(bb0[i]) for i in range(3))
            ok = th is not None and th >= float(want['min_thickness'])
            add('thickness', name, th, '>= %s' % want['min_thickness'], ok)
        if 'min_volume' in want:
            v = p.get('volume')
            add('volume', name, v, '>= %s' % want['min_volume'],
                v is not None and float(v) >= float(want['min_volume']))
    for i, c in enumerate(spec.get('clearance') or []):
        got = measured.get(('clearance', i))
        lo = c.get('min', 0.0)
        hi = c.get('max')
        # `clearance` بيرجّع **-0.000001 لأي تراكب** (مقيس: تراكب ١ مم و٢ مم و٤ مم
        # كلهم -1e-6) و**٠ عند التلامس بالظبط**. يعني الرقم السالب علامة «فيهم
        # بعض»، مش عمق التراكب — وعشان كده ٠ وسالب الاتنين رفض.
        ok = got is not None and got > 0 and got >= lo and (hi is None or got <= hi)
        add('clearance', '%s↔%s' % (c['a'], c['b']), got,
            '%s..%s' % (lo, '-' if hi is None else hi), ok)
    for i, s in enumerate(spec.get('slide') or []):
        got = measured.get(('slide', i))
        lo = s.get('min', 0.0)
        # **صفر معناها لمس مش صفر خلوص.** `slide_clear`/`swing_clear` بيرجّعوا ٠
        # لما الجزء يخبط. فمقارنة «٠ >= ٠» بتعدّي خبطة — ودي كانت هتبقى بوابة
        # بتعدّي البايظ. الحارس: ٠ = رفض دايماً.
        ok = got is not None and got > 0 and got >= lo
        add('slide', '%s→%s (%s %s)' % (s['a'], s['b'], s.get('dir', 'z'), s['dist']), got, '>= %s' % lo, ok)
    for i, w in enumerate(spec.get('swing') or []):
        got = measured.get(('swing', i))
        lo = w.get('min', 0.0)
        ok = got is not None and got > 0 and got >= lo   # ٠ = خبطة، زي الـslide
        add('swing', '%s↻%s (%s %s°)' % (w['a'], w['b'], w.get('axis', 'z'), w.get('deg', 360)), got,
            '>= %s' % lo, ok)

    for kind, label, got, want, ok in rows:
        if isinstance(got, float):
            g = 'تراكب' if (kind == 'clearance' and got < 0) else (
                'تلامس' if (kind == 'clearance' and got == 0) else
                ('خبطة' if (kind in ('slide', 'swing') and got == 0) else
                 ('%.6f' % got).rstrip('0').rstrip('.')))
        else:
            g = str(got)
        print('  %-10s %-28s %-14s %-14s %s' % (kind, label, g, want, 'عدّى' if ok else 'رفض'))

    report = {'ok': not fails, 'rows': [{'kind': k, 'item': l, 'got': g, 'want': w, 'ok': o}
                                        for k, l, g, w, o in rows],
              'elapsed_ms': data.get('elapsed_ms'), 'parts': parts}
    if a.json:
        open(a.json, 'w', encoding='utf-8').write(json.dumps(report, ensure_ascii=False, indent=1, default=str))

    if fails:
        print('رفض: %d بند — %s' % (len(fails), ' · '.join('%s %s (طلع %s، المطلوب %s)' % f for f in fails)))
        return 3
    print('عدّى: %d بند، كلهم بأرقامهم (%s مللي ثانية)' % (len(rows), data.get('elapsed_ms')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
