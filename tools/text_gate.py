#!/usr/bin/env python3
"""بوابة النص — اللي على الشاشة هو اللي كتبناه؟

`render30` بيكتب `<episode>_cards.json`: كل كارت، نصه، وامتى بيبان في الفيديو النهائي.
البوابة دي بتاخد فريم من نص مدة الكارت، بتقراه بـtesseract (عربي)، وبتقارنه بالنص اللي
المفروض يبان. عشان نمسك الحالة اللي الفونت بيبظ فيها أو الحروف مابتتوصلش — ساعتها اللي
على الشاشة مش اللي في `cards.csv`، ومحدش بيلاحظ غير المشاهد.

**الحكم على العنوان** (والرقم لو موجود): دول اللي بيتقروا على الشاشة. `kicker` و`sub`
و`chip` بيتطبعوا كسياق — لو الفونت باظ كلهم بيبوحشوا مع بعض، فالعنوان كفاية عشان يمسك
العطل، ومابنخليش سطر صغير يعمل أحمر على كارت سليم.

كود الخروج ٣ = نص مش موجود على الشاشة. لو tesseract مش متسطّب: SKIP واضح وexit 0.

Usage:
  python3 text_gate.py --video out/ep_final.mp4 --cards out/ep_cards.json [--out report.json]
"""
import argparse
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ocr_check as OCR

GATE_FIELDS = ('title', 'num')      # اللي بيتقري على الشاشة
CONTEXT_FIELDS = ('kicker', 'sub', 'chip')


def have_tesseract():
    return bool(shutil.which('tesseract'))


def check(video, cards, min_score=0.60, verbose=True, frames_dir=None):
    if not have_tesseract():
        return {'skipped': 'مفيش tesseract — النص مش متفحص', 'pass': None, 'cards': []}
    # الفيديو والcards.json بيتكتبوا في نفس الرندر. لو واحد فيهم مش موجود، دي مش
    # «مفيش حاجة تتفحص» — دي التوصيل نفسه باظ، ولازم تبان.
    for p in (video, cards):
        if not os.path.exists(p):
            return {'error': 'مش موجود: %s' % p, 'pass': False, 'cards': []}
    rows = json.load(open(cards, encoding='utf-8'))
    tmp = tempfile.mkdtemp(prefix='textgate_')
    out_rows, ok = [], True
    try:
        for c in rows:
            # تلات فريمات مش فريم واحد: الكارت بيتحرك والكلمة المضيئة بتتغير، وفريم واحد
            # ممكن يقع في لحظة انتقال. بناخد أحسن قراية لكل حقل — القرار على أحسن
            # لحظة، مش على حظ اللحظة اللي وقعت.
            t0, t1 = float(c['start']), float(c['end'])
            times = [round(t0 + (t1 - t0) * f, 2) for f in (0.25, 0.5, 0.75)]
            imgs = OCR.frames_from_video(video, times, tmp)
            texts = [OCR.ocr_image(p) for p in imgs]
            fields = {}
            for f in GATE_FIELDS + CONTEXT_FIELDS:
                exp = (c.get(f) or '').strip()
                if not exp:
                    continue
                s = w = 0.0
                best, missing = '', []
                for text in texts:
                    s_i, best_i = OCR.score(exp, text.splitlines())
                    w_i, miss_i = OCR.words(exp, text)
                    if (s_i, w_i) > (s, w):
                        s, w, best, missing = s_i, w_i, best_i, miss_i
                # الحكم على تشابه السطر مش على كل كلمة. فريم الفيديو مضغوط، والـOCR
                # بيبلع كلمة قصيرة أحياناً من غير ما يكون فيه عيب على الشاشة —
                # «الموتور بيسخن من الزيت» اتقريت «بيبسخن» على فريم مضغوط بنسبة 0.98.
                # اللي البوابة دي بتقيسه هو إن النص **موجود ومقروء**، مش تدقيق إملائي:
                # النص البايظ (مربعات، حروف مقطّعة، فونت ناقص) بينزل تحت 0.5 بسرعة.
                passed = (s >= min_score)
                fields[f] = {'expected': exp, 'score': s, 'word_recall': w,
                             'missing': missing, 'ocr_line': best,
                             'gate': f in GATE_FIELDS, 'pass': passed}
                if f in GATE_FIELDS and not passed:
                    ok = False
            # لو العنوان ضاع، جرّب psm 6 (بلوك نص واحد) على نفس الفريمات. نسخة
            # tesseract على السيرفرات بتختلف في تجزئة الصفحة الافتراضية: نفس الفريم
            # بالظبط قري محلياً 1.00 وعلى الـrunner 0.27 — نفس الصورة ونفس الموديل.
            tf = fields.get('title')
            if tf and not tf['pass']:
                retry = [OCR.ocr_image(p, psm=6) for p in imgs]
                s2 = w2 = 0.0
                best2, miss2 = '', []
                for text in retry:
                    s_i, best_i = OCR.score(tf['expected'], text.splitlines())
                    w_i, miss_i = OCR.words(tf['expected'], text)
                    if (s_i, w_i) > (s2, w2):
                        s2, w2, best2, miss2 = s_i, w_i, best_i, miss_i
                if s2 > tf['score']:
                    tf.update({'score': s2, 'word_recall': w2, 'ocr_line': best2,
                               'missing': miss2, 'pass': s2 >= min_score, 'psm': 6})
            row = {'card': c.get('card'), 'line': c.get('line'), 'at': times,
                   'fields': fields}
            # كارت العنوان بيتحفظ فريمه — الـOCR بيقيس الحضور والوضوح، ومابيفرّقش
            # بين «غلطة إملائية» و«غلطة قراية» (حرف واحد في كلمة عربية). الفريم
            # المحفوظ ده اللي حد يبصّ عليه بعينه قبل النشر.
            if frames_dir and (c.get('title') or '').strip() and len(imgs) >= 2:
                try:
                    os.makedirs(frames_dir, exist_ok=True)
                    dst = os.path.join(frames_dir, 'title_card%02d.png' % int(c.get('card') or 0))
                    shutil.copyfile(imgs[1], dst)   # فريم النص (٥٠٪ من المدة)
                    row['title_frame'] = dst
                except Exception as e:
                    row['title_frame_error'] = str(e)
            out_rows.append(row)
            if verbose:
                for f, d in fields.items():
                    mark = 'OK  ' if d['pass'] else ('MISS' if d['gate'] else 'warn')
                    print('  كارت %-3s %-6s %-4s %-4s score %.2f · كلمات %.2f · %s'
                          % (c.get('card'), f, mark, '', d['score'], d['word_recall'],
                             d['expected'][:34]), flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    titles = [r for r in out_rows if r.get('title_frame')]
    return {'skipped': None, 'pass': ok, 'min_score': min_score, 'cards': out_rows,
            'title_frames': [r['title_frame'] for r in titles]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--video', required=True)
    ap.add_argument('--cards', required=True)
    ap.add_argument('--out')
    ap.add_argument('--min', type=float, default=0.60,
                    help='أقل تشابه مقبول لسطر العنوان (0.60 بيمسك النص البايظ '
                         'وبيسيب ضوضاء الضغط)')
    ap.add_argument('--frames-dir', default=None,
                    help='مجلد فريمات كروت العنوان — اللي حد يبصّ عليه بعينه')
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args()
    r = check(a.video, a.cards, a.min, verbose=not a.quiet,
              frames_dir=a.frames_dir)
    if a.out:
        json.dump(r, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if r.get('error'):
        print('STOP: %s' % r['error'], file=sys.stderr)
        return 4
    if r['skipped']:
        print('SKIP: %s' % r['skipped'], flush=True)
        return 0
    n = len(r['cards'])
    nf = len(r.get('title_frames') or [])
    if nf:
        print('كروت العنوان: %d — راجعهم بالعين قبل النشر (الـOCR مش بيفرّق بين غلطة '
              'إملائية وغلطة قراية)' % nf, flush=True)
    if r['pass']:
        print('بوابة النص: %d كارت — اللي على الشاشة هو اللي كتبناه' % n, flush=True)
        return 0
    bad = [c for c in r['cards']
           if any(d['gate'] and not d['pass'] for d in c['fields'].values())]
    print('\nSTOP: النص اللي على الشاشة مش اللي كتبناه في %d كارت من %d' % (len(bad), n),
          file=sys.stderr)
    for c in bad:
        for f, d in c['fields'].items():
            if d['gate'] and not d['pass']:
                print('  كارت %s · %s: متوقع «%s» — الـOCR قرا «%s»'
                      % (c['card'], f, d['expected'], d['ocr_line'][:60]), file=sys.stderr)
    return 3


if __name__ == '__main__':
    sys.exit(main())
