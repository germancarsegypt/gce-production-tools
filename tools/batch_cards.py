#!/usr/bin/env python3
"""Render a batch of cards in parallel, with the spell gate in front of it.

Rendering one card takes about six seconds. A hundred cards one at a time is ten minutes of a
person waiting. The gate runs first, on every line of the whole batch, so a typo on card 87 does not
waste the nine minutes before it.

Manifest: one card per line, tab separated.

    image.jpg<TAB>العنوان الأول<TAB>السطر التاني
    a167_1.jpg<TAB>فلتر الزيت المسدود<TAB>بيخنق الموتور

Output goes to --out-dir as <name>.mp4, named from the image file or an explicit first column.

Usage
  python3 batch_cards.py --manifest cards.tsv --out-dir /tmp/cards [--workers 4] [--duration 4]
  python3 batch_cards.py --manifest cards.tsv --out-dir /tmp/cards --no-spellcheck
"""
import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    from caption_spellcheck import gate_texts, report_gate
except Exception:
    gate_texts = None

IMAGE = os.path.join(HERE, 'image_card.py')


def load(path, image_root):
    cards = []
    for i, line in enumerate(open(path, encoding='utf-8')):
        line = line.rstrip('\n')
        if not line or line.startswith('#'):
            continue
        parts = line.split('\t')
        img = parts[0].strip()
        if image_root and not os.path.isabs(img):
            img = os.path.join(image_root, img)
        lines = [p.strip() for p in parts[1:] if p.strip()]
        name = os.path.splitext(os.path.basename(img))[0] + '.mp4'
        cards.append({'image': img, 'lines': lines, 'out': name, 'row': i + 1})
    return cards


def render(card, out_dir, duration, fps, preset='veryfast', allow_bg=False):
    out = os.path.join(out_dir, card['out'])
    cmd = [sys.executable, IMAGE, '--image', card['image'], '--out', out,
           '--duration', str(duration), '--fps', str(fps), '--no-spellcheck',
           '--preset', preset]
    if allow_bg:
        cmd.append('--allow-bg')
    for l in card['lines']:
        cmd += ['--line', l]
    t = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True)
    # 4 = الصورة خلفيتها ملوّنة: بتتستبعد مش بتفشل. قاعدة القناة إن الكارت كريمي دايمًا.
    skipped = p.returncode == 4
    return {'card': card, 'ok': p.returncode == 0 and os.path.exists(out),
            'skipped': skipped,
            'seconds': round(time.time() - t, 2),
            'error': (p.stderr or p.stdout)[-300:] if p.returncode not in (0, 4) else
                     ('خلفية ملوّنة' if skipped else '')}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--manifest', required=True)
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--image-root', default='')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--duration', type=float, default=4.0)
    ap.add_argument('--fps', type=int, default=30)
    ap.add_argument('--preset', default='veryfast',
                    help='libx264 preset; veryfast is 17%% faster than medium at SSIM 0.996')
    ap.add_argument('--no-spellcheck', dest='no_spellcheck', action='store_true')
    ap.add_argument('--allow-bg', dest='allow_bg', action='store_true',
                    help='ارسم الصور اللي خلفيتها ملوّنة كمان (هتطلع مستطيل) — للتجارب بس')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    cards = load(a.manifest, a.image_root)
    if not cards:
        print('manifest is empty', file=sys.stderr); sys.exit(2)
    os.makedirs(a.out_dir, exist_ok=True)

    # Gate the whole batch before rendering anything.
    if gate_texts is not None and not a.no_spellcheck:
        all_lines = [l for c in cards for l in c['lines']]
        problems = gate_texts(all_lines)
        if problems:
            report_gate(problems, where='batch')
            print(f'render stopped before any card was made: {len(problems)} problem(s) in '
                  f'{len(cards)} cards', file=sys.stderr)
            sys.exit(3)

    t0 = time.time()
    done = []
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(render, c, a.out_dir, a.duration, a.fps, a.preset, a.allow_bg): c for c in cards}
        for fu in as_completed(futs):
            r = fu.result()
            done.append(r)
            mark = 'skip' if r['skipped'] else ('ok  ' if r['ok'] else 'FAIL')
            print(f"{mark} {r['card']['out']:34s} {r['seconds']:6.2f}s"
                  f"{'' if r['ok'] else '  ' + r['error'][:80]}", flush=True)
    wall = round(time.time() - t0, 1)
    ok = sum(1 for r in done if r['ok'])
    skipped = [r['card']['out'] for r in done if r['skipped']]
    failed = [r['card']['out'] for r in done if not r['ok'] and not r['skipped']]
    serial = round(sum(r['seconds'] for r in done), 1)
    print(f'\n{ok}/{len(cards)} rendered, {len(skipped)} skipped (خلفية ملوّنة), '
          f'{len(failed)} failed in {wall}s wall with {a.workers} workers '
          f'(serial would be {serial}s, {round(serial / wall, 1)}x)')
    if skipped:
        print('مستبعدة:', ', '.join(skipped))
    if a.json:
        print(json.dumps({'cards': len(cards), 'ok': ok, 'skipped': skipped,
                          'wall_s': wall, 'serial_s': serial,
                          'speedup': round(serial / wall, 2), 'failed': failed},
                         ensure_ascii=False, indent=1))
    sys.exit(0 if not failed else 1)


if __name__ == '__main__':
    # sys.exit: لو main رجّعت كود، من غيره بيترمي والأداة بتخرج ٠ دايمًا
    sys.exit(main())
