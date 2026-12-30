#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""حزمة نشر جاهزة للمراجعة: عنوان + وصف + تاجات — **مسودة بس، مش نشر**.

    python3 tools/publish_pack.py --episode queue/ep24

القاعدة اللي بتحكم الأداة دي: **كل حرف بيطلع للناس لازم يكون متسحب من ملف الحلقة**
(`lines.txt` · `cards.csv` · `sources.csv`). مفيش صياغة جديدة، ومفيش رقم مش موجود في
المصدر، ومفيش صفة تسويقية («الأصلي» · «أفضل» · «أرخص») بتتقال من عندنا.

لو حاجة ناقصة، الأداة **بتطلع مسودة ناقصة وبتقول الناقص** — مش بتكمل من دماغها.
مسودة ناقصة واضحة أنفع من مسودة كاملة غلط.

مفيش أي اتصال بأي منصة: مفيش رفع ومفيش نشر ومفيش قراءة من يوتيوب. المخرَج ملفين في
مجلد الحلقة: `publish_pack.md` و`publish_pack.json`.
"""
import argparse
import csv
import json
import os
import re
import sys

# النطاق مكانه وصف اليوتيوب، مش على الشاشة. بيتغيّر بـGCE_DOMAIN لو الدومين اتغيّر.
DOMAIN = os.environ.get('GCE_DOMAIN', 'germancars-eg.com')

# إفصاح ثابت — جملة واحدة معتمدة، مش بتتولّد لكل حلقة.
DISCLOSURE = ('المحتوى تعليمي، وبيشرح خطوات الصيانة بالترتيب. '
              'الأرقام والخطوات من مصدر مذكور في الوصف.')

# صفات تسويقية ممنوعة في أي حرف بنكتبه أو بنسحبه للعنوان/التاجات.
BANNED = ['الأصلي', 'الأصلية', 'أفضل', 'أحسن', 'أرخص', 'أقوى', 'أضمن', 'أسرع', 'الوحيد',
          'مضمون', 'مضمونة', 'مجرب', 'مجربة', 'معتمد', 'معتمدة', 'أول', 'الأول']

TITLE_MIN, TITLE_MAX = 15, 60
TAG_MAX = 15          # يوتيوب بيدّي ٥٠٠ حرف لكل التاجات، و١٥ وسم طويل بيقفلها
TAG_CHARS = 450
STOP = set('في من على عن اللي إحنا احنا ده دي هو هي مش ما لا مع كده كدا أو و'.split())
# وسوم من كلام الحلقة: بنستبعد الكلمات اللي بتبدأ بحرف جر/فعل شائع (بـ · و · لـ · يـ · تـ · فـ)
# لأنها بتطلع أفعال وحروف مش وسوم. القايمة مسودة والبني آدم بيعدّلها، بس منبدأش بكلام مكسّر.
VERB_PREFIX = ('ب', 'و', 'ل', 'ي', 'ت', 'ف', 'ك', 'س')


def read_lines(ep):
    p = os.path.join(ep, 'lines.txt')
    if not os.path.exists(p):
        return None
    out = []
    for i, row in enumerate(open(p, encoding='utf-8'), 1):
        t = row.strip()
        if t:
            out.append((i, t))
    return out


def read_cards(ep):
    p = os.path.join(ep, 'cards.csv')
    if not os.path.exists(p):
        return None
    rows = []
    with open(p, encoding='utf-8', newline='') as fh:
        for i, row in enumerate(csv.DictReader(fh), 1):
            row['_row'] = i
            rows.append(row)
    return rows


def read_sources(ep):
    """sources.csv: line,kind,text,url — كل صف مصدر لسطر معيّن. الرابط بيتطبع حرف حرف."""
    p = os.path.join(ep, 'sources.csv')
    if not os.path.exists(p):
        return None
    rows = []
    with open(p, encoding='utf-8', newline='') as fh:
        for row in csv.DictReader(fh):
            rows.append({k: (v or '').strip() for k, v in row.items()})
    return rows


def digits(text):
    """كل الأرقام في نص — عربي-هندي أو لاتيني — عشان نتأكد إنها كلها من المصدر."""
    return set(re.findall(r'[0-9٠-٩]+', text or ''))


def banned_hits(text):
    return sorted({w for w in BANNED if w in (text or '')})


def title_candidates(cards, lines):
    """عنوان من سطر موجود حرف حرف — مفيش قص ومفيش صياغة."""
    cands, rejected = [], []
    for c in cards or []:
        for field in ('title', 'kicker'):
            t = (c.get(field) or '').strip()
            if not t:
                continue
            if banned_hits(t):
                # وقفة مش تصليح صامت: «أقوى مرسيدس في وقتها» عنوان معتمد فعلًا لحلقة ep97
                # لأن ٢٥٠ حصان كانت أعلى من أي مرسيدس إنتاج ساعتها. الأداة بتنبه، والبني
                # آدم بيقرر — فالسطر بيتوقف ومكتوب جنبه إيه اللي بيوقفه وإيه اللي يلزم.
                rejected.append({'text': t,
                                 'why': 'اتوقف بسبب كلمة: %s — لو عندك مصدر يدعمها، '
                                        'اكتبها بنفسك' % '، '.join(banned_hits(t)),
                                 'card': c['_row'], 'blocked_by': banned_hits(t)})
                continue
            if not (TITLE_MIN <= len(t) <= TITLE_MAX):
                rejected.append({'text': t, 'why': 'طول %d حرف (المسموح %d-%d)'
                                 % (len(t), TITLE_MIN, TITLE_MAX), 'card': c['_row']})
                continue
            cands.append({'text': t, 'card': c['_row'], 'field': field})
    if not cands:
        for i, t in lines or []:
            if TITLE_MIN <= len(t) <= TITLE_MAX and not banned_hits(t):
                cands.append({'text': t, 'line': i, 'field': 'lines.txt'})
    return cands, rejected


def tags_from(cards, lines):
    """تاجات من كلام الحلقة نفسه: كلمة/كلمتين من عنوان الكارت. مفيش اختراع."""
    seen, tags, skipped = set(), [], []
    for c in cards or []:
        for field in ('kicker', 'title'):
            t = (c.get(field) or '').strip()
            if not t:
                continue
            words = [w.strip('«».,:;!?()[]') for w in t.split()]
            for w in words:
                if len(w) < 4 or w in STOP:
                    continue
                if w.startswith(VERB_PREFIX) and len(w) < 8:
                    continue
                if banned_hits(w):
                    skipped.append({'tag': w, 'why': 'صفة تسويقية', 'card': c['_row']})
                    continue
                if w in seen:
                    continue
                seen.add(w)
                tags.append({'tag': w, 'card': c['_row'], 'field': field})
    out, used = [], 0
    for t in tags:
        if len(out) >= TAG_MAX:
            skipped.append({'tag': t['tag'], 'why': 'فوق الـ١٥ وسم', 'card': t['card']})
            continue
        if used + len(t['tag']) + 2 > TAG_CHARS:
            skipped.append({'tag': t['tag'], 'why': 'فوق %d حرف' % TAG_CHARS, 'card': t['card']})
            continue
        used += len(t['tag']) + 2
        out.append(t)
    return out, skipped


def build(ep):
    cards = read_cards(ep)
    lines = read_lines(ep)
    sources = read_sources(ep)
    missing = []

    if cards is None and lines is None:
        missing.append('مفيش cards.csv ولا lines.txt في %s — مفيش أي نص نشتغل عليه' % ep)

    cands, rejected = title_candidates(cards or [], lines or [])
    title = cands[0]['text'] if cands else ''
    if not title:
        missing.append('محتاج عنوان: مفيش سطر بين %d و%d حرف في cards.csv/lines.txt'
                       % (TITLE_MIN, TITLE_MAX))

    tags, skipped_tags = tags_from(cards or [], lines or [])
    if not tags:
        missing.append('محتاج تاجات: مفيش كلمات كفاية في كروت الحلقة')

    # التغطية سطر بسطر: مصدر للحلقة كلها مش مصدر لكل سطر. السطر اللي
    # مالوش مصدر مش منشور — ده شرط، مش ملاحظة.
    import source_gate as _SG
    _rows, _sp = _SG.read_sources(ep)
    _lines_n = len(lines or [])
    if _rows is not None and _lines_n:
        for _n in range(1, _lines_n + 1):
            _r = _rows.get(_n)
            if _r is None or not (_r.get('url') or '').startswith('http'):
                missing.append('سطر %d مالوش مصدر: %s' % (_n, (lines[_n - 1] or '')[:50]))

    if sources is None:
        missing.append('مفيش sources.csv — مفيش مصدر ولا رابط للسطور. '
                       'الوصف هينزل بالدومين والإفصاح بس، والمصدر ناقص.')
    else:
        links = [s for s in sources if s.get('url')]
        if not links:
            missing.append('sources.csv موجود بس مفيهوش أي رابط (عمود url فاضي)')

    desc = []
    if sources:
        desc.append('المصادر:')
        for s in sources:
            line_ref = s.get('line') or '?'
            kind = s.get('kind') or 'مصدر'
            text = s.get('text') or ''
            url = s.get('url') or ''
            desc.append('- (%s) سطر %s: %s%s' % (kind, line_ref, text,
                                                 (' — ' + url) if url else ''))
    desc.append('الموقع: %s' % DOMAIN)
    desc.append(DISCLOSURE)
    if tags:
        desc.append('الوسوم: ' + '، '.join(t['tag'] for t in tags))

    description = '\n'.join(desc)

    # فحص ذاتي: كل رقم في العنوان/الوصف لازم يكون موجود في المصدر، ومفيش صفة تسويقية
    source_text = ' '.join([t for _, t in (lines or [])] +
                           [' '.join((c.get(f) or '') for f in
                                     ('kicker', 'title', 'sub', 'num', 'chip'))
                            for c in (cards or [])] +
                           [' '.join(s.get(k, '') for k in ('text', 'url', 'line', 'kind'))
                            for s in (sources or [])])
    invented = sorted(digits(title + '\n' + description) - digits(source_text))
    marketing = banned_hits(title + '\n' + description)

    stops = [r for r in rejected if r.get('blocked_by')]
    return {
        'episode': os.path.basename(os.path.abspath(ep)),
        'stops': stops,
        'draft_only': True,
        'title': title,
        'title_candidates': cands[:5],
        'title_rejected': rejected[:10],
        'description': description,
        'tags': [t['tag'] for t in tags],
        'tag_sources': tags,
        'tags_skipped': skipped_tags[:10],
        'missing': missing,
        'self_check': {'invented_numbers': invented, 'marketing_words': marketing,
                       'ok': not invented and not marketing},
        'sources_rows': sources or [],
    }


def render_md(pack):
    L = []
    L.append('# حزمة نشر — %s' % pack['episode'])
    L.append('')
    L.append('**مسودة للمراجعة. مش منشورة، ومفيش أي كتابة على أي منصة.**')
    L.append('')
    if pack.get('stops'):
        L.append('## وقفات — محتاجة قرارك')
        for st in pack['stops']:
            L.append('- «%s» — %s' % (st['text'], st['why']))
        L.append('')
    if pack['missing']:
        L.append('## ناقص (%d)' % len(pack['missing']))
        for m in pack['missing']:
            L.append('- %s' % m)
        L.append('')
    L.append('## العنوان')
    L.append('```')
    L.append(pack['title'] or '')
    L.append('```')
    if pack['title_candidates']:
        same = [c for c in pack['title_candidates'] if c['text'] == pack['title']]
        where = ['كارت %s %s' % (c['card'], c['field']) if 'card' in c else 'سطر %s' % c['line']
                 for c in same]
        L.append('حرف حرف من: ' + ' · '.join(where) if where else '')
    if pack['title_rejected']:
        L.append('')
        L.append('سطور اتصلحت كعنوان:')
        for r in {r['text']: r for r in pack['title_rejected']}.values():
            L.append('- «%s» — %s' % (r['text'], r['why']))
    L.append('')
    L.append('## الوصف')
    L.append('```')
    L.append(pack['description'])
    L.append('```')
    L.append('')
    L.append('## التاجات (%d)' % len(pack['tags']))
    L.append('، '.join(pack['tags']) or '—')
    if pack['tags_skipped']:
        L.append('')
        L.append('كلمات اتستبعدت من التاجات: ' + '، '.join(
            '%s (%s)' % (s['tag'], s['why']) for s in pack['tags_skipped']))
    L.append('')
    chk = pack['self_check']
    L.append('## الفحص الذاتي')
    if chk['ok']:
        L.append('- كل الأرقام في العنوان والوصف موجودة في ملفات الحلقة.')
        L.append('- مفيش صفة تسويقية في أي حرف.')
    else:
        if chk['invented_numbers']:
            L.append('- **أرقام مش في المصدر:** %s' % '، '.join(chk['invented_numbers']))
        if chk['marketing_words']:
            L.append('- **صفات تسويقية:** %s' % '، '.join(chk['marketing_words']))
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--episode', required=True, help='مجلد الحلقة (cards.csv · lines.txt · sources.csv)')
    ap.add_argument('--out', default=None, help='مكان المخرَج (افتراضي: مجلد الحلقة)')
    ap.add_argument('--json-only', action='store_true')
    a = ap.parse_args()
    if not os.path.isdir(a.episode):
        print('مفيش مجلد: %s' % a.episode, file=sys.stderr)
        return 2
    pack = build(a.episode)
    outdir = a.out or a.episode
    jp = os.path.join(outdir, 'publish_pack.json')
    mp = os.path.join(outdir, 'publish_pack.md')
    with open(jp, 'w', encoding='utf-8') as fh:
        json.dump(pack, fh, ensure_ascii=False, indent=1)
    if not a.json_only:
        with open(mp, 'w', encoding='utf-8') as fh:
            fh.write(render_md(pack))
    print(render_md(pack))
    print('مسودة في: %s' % jp if a.json_only else 'مسودة في: %s · %s' % (mp, jp))
    # ناقص مصدر = مفيش نشر. مسودة تنفع للمراجعة، مش للنشر.
    src_missing = [x for x in pack['missing'] if 'مالوش مصدر' in x]
    # الظرف بيتكتب **دايمًا**: البوابة اللي بترفض من غير ما تقول ليه بتخلّي اللي
    # بيقرا يخمّن، وده أسوأ من الرفض نفسه. (٣٠ ديسمبر)
    import handoff
    checks = {'source_complete': not src_missing,
              'pack_written': os.path.isfile(jp)}
    reasons = []
    if src_missing:
        reasons.append('%d سطر من غير مصدر — الحزمة مسودة، مش جاهزة للنشر'
                       % len(src_missing))
        reasons.extend(src_missing[:4])
    for x in (pack.get('missing') or []):
        if 'مالوش مصدر' not in x and x not in reasons:
            reasons.append(x)
    env = handoff.emit_gate('publish', checks, confidence=0.85 if not src_missing else 0.3,
                            artifact=jp, status='ok' if not src_missing else 'blocked',
                            reasons=reasons)
    if src_missing:
        print('%d سطر من غير مصدر — الحزمة مسودة، مش جاهزة للنشر' % len(src_missing),
              file=sys.stderr)
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
