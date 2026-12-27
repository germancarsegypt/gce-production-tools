"""عدّ الكروت اللي كيكرها كان بيضيع في الرندر — من غير ما تفتح فيديو.

العيب: ستايل `keyword` مابيرسمش الكيكر. `pick_styles` كان بيديه لأي كارت، فالكارت
اللي كيكره «تحذير» كان بيطلع في الفيديو من غير كلمة تحذير — والبوابة تقول
«OCR ضعيف» لأنها بتدوّر على نص مش موجود أصلاً.

الأداة دي بتقرا `cards.csv` بس وبتعيد حساب الستايلات بالقاعدة **القديمة** (زي ما
كانت وقت الرندر) وبتقول أي كارت كان هيضيع كيكره. مفيش فيديو ومفيش دقيقة انتظار.

    python3 tools/kicker_audit.py --packs /path/to/packs
    python3 tools/kicker_audit.py --cards ep97/cards.csv --json

النتيجة: قايمة (حلقة · كارت · الكيكر اللي كان بيضيع). صفر سطر معناها مفيش حاجة متأثرة.
"""
import argparse
import csv
import glob
import io
import json
import os
import sys

STYLES = ['big', 'keyword', 'quote', 'car', 'badge']
DROPS_KICKER = {'keyword'}


def old_styles(cards):
    """نفس منطق pick_styles قبل الإصلاح — بالحرف."""
    out = []
    for c in cards:
        want = (c.get('visual') or '').strip().lower()
        if want not in STYLES:
            want = None
        if want is None:
            if len(out) >= 2 and out[-1] == out[-2]:
                cand = [s for s in STYLES if s != out[-1]]
            elif out:
                i = STYLES.index(out[-1])
                cand = STYLES[i + 1:] + STYLES[:i + 1]
            else:
                cand = STYLES[:]
            want = cand[0]
        if len(out) >= 2 and out[-1] == want and out[-2] == want:
            alt = [s for s in STYLES if s != want]
            want = alt[len(out) % len(alt)]
        if out.count(want) >= 3 and out[-3:].count(want) >= 2:
            alt = [s for s in STYLES if s not in out[-2:]]
            alt.sort(key=lambda s: (out.count(s), STYLES.index(s)))
            if alt:
                want = alt[0]
        out.append(want)
    return out


def audit_cards(path):
    with io.open(path, encoding='utf-8-sig') as f:
        cards = list(csv.DictReader(f))
    styles = old_styles(cards)
    hits = []
    for i, (c, st) in enumerate(zip(cards, styles), 1):
        k = (c.get('kicker') or '').strip()
        if k and st in DROPS_KICKER:
            hits.append({'card': i, 'style': st, 'kicker': k,
                         'title': (c.get('title') or '').strip()})
    return {'cards': len(cards), 'hits': hits, 'styles': styles}


def find_cards(packs_dir):
    pats = ['cards.csv', '*_cards.csv', '*/cards.csv', '*/*/cards.csv']
    out = []
    for p in pats:
        out += glob.glob(os.path.join(packs_dir, p))
    return sorted(set(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--packs', default=None, help='مجلد فيه مجلدات الحلقات')
    ap.add_argument('--cards', default=None, help='ملف cards.csv واحد')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    files = [a.cards] if a.cards else (find_cards(a.packs) if a.packs else [])
    if not files:
        print('مفيش cards.csv — مرّر --packs أو --cards')
        return 2

    rows = []
    for f in files:
        try:
            r = audit_cards(f)
        except (OSError, UnicodeDecodeError, csv.Error) as e:
            rows.append({'ep': os.path.basename(os.path.dirname(os.path.abspath(f))),
                         'cards': f, 'error': str(e)[:120], 'hits': []})
            continue
        rows.append({'ep': os.path.basename(os.path.dirname(os.path.abspath(f))),
                     'cards': f, 'total': r['cards'], 'hits': r['hits']})

    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        n_ep = 0
        n_card = 0
        for r in rows:
            if r.get('error'):
                print('%-22s تعذّر القراءة: %s' % (r['ep'][:22], r['error']))
                continue
            if not r['hits']:
                continue
            n_ep += 1
            n_card += len(r['hits'])
            print('%-22s %d من %d كارت' % (r['ep'][:22], len(r['hits']), r['total']))
            for h in r['hits']:
                print('    كارت %d · ستايل %s · كيكر «%s» · %s'
                      % (h['card'], h['style'], h['kicker'], h['title'][:34]))
        print('\n%d حلقة فيها كروت ضايعة الكيكر · %d كارت' % (n_ep, n_card))
        if not n_card:
            print('صفر: كل كارت ليه كيكر بيظهر.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
