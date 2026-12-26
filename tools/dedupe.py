#!/usr/bin/env python3
"""فيديوات شبه مكررة في المكتبة — قبل ما تصلّح ١٠٠ ملف، شوف كام منهم نفس الحاجة.

بصمة إدراكية (perceptual hash) من `videohash` (MIT · akamhy/videohash): ٦٤ بت لكل فيديو،
والمسافة بين بصمتين بتقيس قد إيه المحتوى مختلف. **بتعدّي إعادة الترميز وتغيير المقاس** —
ملف ٢٥ ميجا ١٠٨٠×١٩٢٠ ونسخته ٤٫٧ ميجا ٧٢٠×١٢٨٠ طلعوا مسافة **٠**، وفيديو تاني خالص **٢٥**.

الأداة بتطبع المجموعات والبني آدم بيقرر. مابتلمسش أي ملف، ومابتقولش «امسح ده».

**متطلب:** `pip install videohash` + Pillow 10 بيكسرها (`Image.ANTIALIAS` اتشال) — الشيم تحت
بيصلّحها، ومكتوب عشان أي حد يقع فيها يعرف السبب في سطر.

Usage:
  python3 dedupe.py --in DIR [--max 5] [--cache hashes.json] [--out report.json]
"""
import argparse
import json
import os
import sys

VIDEO_EXT = {'.mp4', '.mov', '.mkv', '.m4v', '.webm'}


def _import_videohash():
    try:
        import PIL.Image as I
        # Pillow 10 شال ANTIALIAS. videohash 3.0.1 لسه بتستخدمه، فبتركب من غير مفتاح
        # وتفشل عند أول فيديو. الشيم ده بيسد الفجوة من غير ما نثبّت Pillow قديم —
        # وتثبيته هيكسر باقي الأدوات اللي بتستخدم Pillow.
        if not hasattr(I, 'ANTIALIAS'):
            I.ANTIALIAS = I.LANCZOS
        from videohash import VideoHash
        return VideoHash
    except Exception as e:
        print('SKIP: videohash مش متسطّب (%s) — pip install videohash' % type(e).__name__)
        return None


def collect(inp):
    out = []
    for root, _, names in os.walk(inp):
        for n in names:
            if os.path.splitext(n)[1].lower() in VIDEO_EXT:
                out.append(os.path.join(root, n))
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--max', type=int, default=5,
                    help='أقصى مسافة تعتبر «نفس المحتوى» (افتراضي 5 من 64 بت)')
    ap.add_argument('--cache', default=None, help='ملف تخزين البصمات (يتقرأ ويتكتب)')
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    VH = _import_videohash()
    if VH is None:
        return 0
    files = collect(a.inp)
    if not files:
        print('مفيش فيديو في', a.inp)
        return 2
    cache = {}
    if a.cache and os.path.exists(a.cache):
        try:
            cache = json.load(open(a.cache, encoding='utf-8'))
        except Exception:
            cache = {}
    hashes, failed = {}, []
    for i, f in enumerate(files, 1):
        st = os.stat(f)
        k = '%s|%d|%d' % (os.path.abspath(f), st.st_size, st.st_mtime_ns)
        if k in cache:
            hashes[f] = int(cache[k], 16)
        else:
            try:
                h = VH(path=f).hash_hex
                hashes[f] = int(h, 16)
                cache[k] = h
                print('  %d/%d %s' % (i, len(files), os.path.basename(f)[:52]), flush=True)
            except Exception as e:
                failed.append({'file': f, 'error': str(e)[:150]})
    if a.cache:
        json.dump(cache, open(a.cache, 'w', encoding='utf-8'))

    # تجميع: كل ملف بيتقارن بالبصمات اللي قبله؛ لو قريب من واحدة، بيدخل مجموعتها.
    groups, seen = [], set()
    fs = sorted(hashes)
    for i, f in enumerate(fs):
        if f in seen:
            continue
        grp = [f]
        for g in fs[i + 1:]:
            if g in seen:
                continue
            d = bin(hashes[f] ^ hashes[g]).count('1')
            if d <= a.max:
                grp.append(g)
                seen.add(g)
        if len(grp) > 1:
            seen.add(f)
            groups.append(grp)

    print('\n%d ملف · %d مجموعة شبه مكررة · %d فشل' % (len(files), len(groups), len(failed)))
    for gi, grp in enumerate(groups, 1):
        print('  مجموعة %d: %s' % (gi, ' · '.join(os.path.basename(x) for x in grp)))
    if not groups:
        print('  مفيش تكرار — كل ملف محتواه مختلف')
    rep = {'files': len(files), 'max_distance': a.max, 'groups': groups, 'failed': failed,
           'note': 'الأداة بتطبع. القرار (تصلّح إيه وتسيب إيه) لبني آدم.'}
    if a.out:
        json.dump(rep, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
