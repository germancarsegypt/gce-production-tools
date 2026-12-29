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

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ocr_check as OCR
import handoff  # noqa: E402

GATE_FIELDS = ('title', 'num')      # اللي بيتقري على الشاشة
CONTEXT_FIELDS = ('kicker', 'sub', 'chip')


def have_tesseract():
    return bool(shutil.which('tesseract'))



def _ink(img, band):
    """ماسك الحبر: النص الداكن والذهبي الاتنين تحت ٢٠٠، والكريمي والأبيض فوق."""
    import numpy as np
    W, H = img.size
    box = (int(W * band[0]), int(H * band[1]), int(W * band[2]), int(H * band[3]))
    a = np.array(img.crop(box).convert('L')).astype(int)
    return a < 200


def title_pixels(frame_path, title, kicker='', band=(0.06, 0.28, 0.94, 0.74)):
    """مقارنة بكسل لعنوان الكارت — مفيش OCR.

    بنرسم الكارت المتوقع بنفس الستايل بكل حالات التلوين (كلمة ذهبية واحدة في كل حالة،
    لأن الفريم بيتمسك والكلمة المضيئة بتتغير)، وبناخد أحسن تطابق.

    القياس على كارت حقيقي (فريم من Actions · ١٩٢٠×١٠٨٠):
        العنوان الصح        IoU = 0.575
        عنوان تاني (٤ كلمات) IoU = 0.262
        عنوان مختلف تماماً   IoU = 0.052
    العتبة 0.45 في النص بينهم.

    **ليه مش تطابق تام:** الشوت بيتعمل بزووم بسيط، فالفريم مش نسخة بكسل من الكارت.
    عشان كده بنقارن ماسك الحبر مش البكسل نفسه — الزووم البسيط بيأثر أقل على الشكل.
    """
    import numpy as np
    try:
        import card_styles as CS
    except Exception as e:
        return {'ok': None, 'error': 'card_styles مش متاح: %s' % e}
    frame = Image.open(frame_path)
    M = _ink(frame, band)
    if not M.any():
        return {'ok': None, 'error': 'مفيش حبر في شريط العنوان'}
    words = (title or '').split()
    best = None
    for gi in [None] + [{i} for i in range(len(words))]:
        tmp = tempfile.mktemp(suffix='.png')
        try:
            CS.draw('big', kicker or '', title, '', '', '', gold_idx=gi, out=tmp)
            img = Image.open(tmp)
            if img.size != frame.size:
                img = img.resize(frame.size)
            N = _ink(img, band)
            iou = float((M & N).sum()) / max(1, (M | N).sum())
            if best is None or iou > best[0]:
                best = (iou, gi)
        except Exception as e:
            return {'ok': None, 'error': 'رسم الكارت المتوقع فشل: %s' % e}
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    return {'ok': best[0] >= 0.45, 'iou': round(best[0], 3), 'gold': str(best[1])}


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

    # الـOCR هو أبطأ حاجة في البوابة (٦٢٪ من وقتها على حلقة حقيقية). كل نداء مستقل
    # تماماً — نفس الصورة، نفس الحكم، مفيش حالة مشتركة — فبنشغّلهم على كورات الجهاز
    # بدل واحد ورا التاني. **الحكم مايتغيرش:** نفس الصور، نفس النتائج، ونفس اختيار
    # «أحسن قراية». GCE_OCR_WORKERS=1 بيرجّعه لطريقة واحدة ورا التانية للمقارنة.
    # **الافتراضي عامل واحد**، لأن القياس على الستوديو قال العكس: ١٤٤ ث بعامل واحد
    # مقابل ٢٠٤ ث بأربعة عمال على نفس الملف (load average ١٥ على ٤ كور). الستوديو
    # مشغول من غيره، فزيادة العمال بتزوّد التزاحم بدل ما تقسّمه. على جهاز فاضي:
    # GCE_OCR_WORKERS=4.
    from concurrent.futures import ThreadPoolExecutor
    try:
        _workers = int(os.environ.get('GCE_OCR_WORKERS') or 1)
    except ValueError:
        _workers = 1

    def _ocr_job(job):
        path, psm = job
        return OCR.ocr_image(path, psm=psm) if psm else OCR.ocr_image(path)

    def _ocr_many(jobs):
        if not jobs:
            return {}
        if _workers <= 1:
            return {j: _ocr_job(j) for j in jobs}
        with ThreadPoolExecutor(max_workers=_workers) as ex:
            return dict(zip(jobs, ex.map(_ocr_job, jobs)))

    try:
        # كل الفريمات الأول، وبعدين كل الـOCR مع بعض — بدل كارت كارت.
        prep = []
        for c in rows:
            # تلات فريمات مش فريم واحد: الكارت بيتحرك والكلمة المضيئة بتتغير، وفريم واحد
            # ممكن يقع في لحظة انتقال. بناخد أحسن قراية لكل حقل — القرار على أحسن
            # لحظة، مش على حظ اللحظة اللي وقعت.
            t0, t1 = float(c['start']), float(c['end'])
            times = [round(t0 + (t1 - t0) * f, 2) for f in (0.25, 0.5, 0.75)]
            # مجلد لكل كارت: frames_from_video بيكتب أسماء فريمات متكررة، ومن غير
            # كده الكارت التاني بيدهس فريمات الأول (الـOCR بقى بيتنادى بعدين).
            sub = os.path.join(tmp, 'c%03d' % (len(prep) + 1))
            os.makedirs(sub, exist_ok=True)
            prep.append((c, times, OCR.frames_from_video(video, times, sub)))
        cache = _ocr_many([(p, None) for (_c, _t, imgs) in prep for p in imgs])

        for c, times, imgs in prep:
            texts = [cache[(p, None)] for p in imgs]
            fields = {}
            # كارت عنوان: الحكم بالبكسل **لما البكسل يبقى دليل**، وبالـOCR لما لأ.
            # البكسل اتحط أصلاً عشان الـOCR بيتأثر بنسخة tesseract (نفس الفريم: 1.00
            # محلياً و0.27 على الـrunner). بس البكسل نفسه بيبقى أعمى لما ستايل الكارت
            # اللي اترسم بيه مش هو اللي البوابة بترسمه — ساعتها IoU بيقع تحت 0.1 على
            # كارت سليم ١٠٠٪. الرقم اللي تحت 0.1 **مش دليل على غلطة**، هو دليل إن
            # المقارنة نفسها مش شغالة على الكارت ده. في الحالة دي الحكم بيرجع للـOCR
            # (اللي بيقرا العنوان صح على شغلنا الحقيقي)، ومابنعلنش نجاح من فراغ:
            # لو الـOCR كمان مقراش العنوان، البوابة بتوقف عادي.
            px = None
            if (c.get('title') or '').strip() and imgs:
                px = title_pixels(imgs[len(imgs) // 2], c['title'], c.get('kicker') or '')
                if px.get('ok') is True:
                    fields['title'] = {'expected': c['title'], 'score': px['iou'],
                                       'word_recall': 1.0,
                                       'missing': [], 'ocr_line': 'بكسل: IoU %.3f' % px['iou'],
                                       'gate': True, 'pass': True, 'mode': 'pixel'}
            for f in GATE_FIELDS + CONTEXT_FIELDS:
                exp = (c.get(f) or '').strip()
                if not exp or f in fields:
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
                _jobs6 = [(p, 6) for p in imgs]
                cache.update(_ocr_many(_jobs6))
                retry = [cache[j] for j in _jobs6]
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
                   'fields': fields, 'pixel': px}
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
    # الحكم النهائي بيتحسب من الحقول نفسها، مش من علم بيتجمّع في اللوب — أي مسار
    # جديد بيضيف حقل بوابة بيبقى داخل الحكم تلقائي.
    ok = all(d.get('pass') for r in out_rows for d in r['fields'].values()
             if d.get('gate'))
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
        handoff.emit_gate('label', {'no_error': False}, 0.0, artifact=a.video,
                          status='failed', reasons=[str(r['error'])[:200]])
        return 4
    if r['skipped']:
        print('SKIP: %s' % r['skipped'], flush=True)
        # «اتخطّى» مش «عدّى»: الظرف بيقول OCR ماشتغلش، والفشل مايعديش.
        handoff.emit_gate('label', {'ocr_ran': False}, 0.0, artifact=a.video,
                          status='blocked',
                          reasons=['OCR اتخطّى: %s' % r['skipped']])
        return 0
    n = len(r['cards'])
    nf = len(r.get('title_frames') or [])
    if nf:
        print('كروت العنوان: %d — راجعهم بالعين قبل النشر (الـOCR مش بيفرّق بين غلطة '
              'إملائية وغلطة قراية)' % nf, flush=True)
    if r['pass']:
        print('بوابة النص: %d كارت — اللي على الشاشة هو اللي كتبناه' % n, flush=True)
        handoff.emit_gate('label', {'text_on_screen_matches': True}, 1.0,
                          artifact=a.video)
        return 0
    bad = [c for c in r['cards']
           if any(d['gate'] and not d['pass'] for d in c['fields'].values())]
    handoff.emit_gate('label', {'text_on_screen_matches': False}, 1.0,
                      artifact=a.video,
                      reasons=['كارت %s: النص اللي على الشاشة مش اللي كتبناه' % c['card']
                               for c in bad[:10]])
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
