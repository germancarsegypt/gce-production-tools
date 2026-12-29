#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""كونتاكت شيت: كل صور الدفعة في ورقة واحدة مرقّمة، عشان عين تبصّ عليها قبل أي كارت.

الفحص الآلي مش بوابة: watermark_scan.py مسك ١ من ٣ علامات مائية شفتها بعيني. البادج
والعلامة المائية بيبانوا في ورقة واحدة في ثانية، من غير OCR ومن غير أي كود ذكي.

    python3 tools/contact_sheet.py --in /workspace/imgzips_jpg --out /tmp/sheet.png \
        --cols 8 --cell 200 --index /tmp/sheet.tsv

بيطلع: الورقة (PNG) + فهرس TSV (رقم، اسم الملف) + JSON فيه نفس الحاجة.
"""
import argparse, json, os, sys

EXT = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--out', required=True, help='مسار ورقة PNG')
    ap.add_argument('--cols', type=int, default=4)
    ap.add_argument('--cell', type=int, default=400,
                    help='حجم المربع بالبكسل. ٤٠٠ حد أدنى إجباري (أصغر = الورقة بتكدب)')
    ap.add_argument('--per-page', type=int, default=0, help='صور في كل ورقة (0 = ورقة واحدة)')
    ap.add_argument('--index', default=None, help='مسار TSV للفهرس (رقم، اسم الملف)')
    ap.add_argument('--start', type=int, default=1, help='رقم أول صورة')
    a = ap.parse_args()

    # ٤٠٠px حد أدنى إجباري: عند ٢١٠px العلامة المائية الباهتة بتختفي، فالورقة بتكدب.
    # الورقة اللي بتكدب أسوأ من مفيش ورقة، فمفيش خيار أصغر.
    if a.cell < 400:
        print('--cell %d مرفوض: أقل من ٤٠٠ العلامة المائية الباهتة بتختفي والورقة بتكدب'
              % a.cell, file=sys.stderr)
        sys.exit(2)

    from PIL import Image, ImageDraw, ImageFont
    files = []
    if os.path.isfile(a.inp):
        files = [a.inp]
    else:
        for root, _, names in os.walk(a.inp):
            for n in sorted(names):
                if os.path.splitext(n)[1].lower() in EXT:
                    files.append(os.path.join(root, n))
        files.sort()
    if not files:
        print('مفيش صور في %s' % a.inp, file=sys.stderr); sys.exit(2)

    cell = a.cell
    cols = max(1, a.cols)
    per_page = a.per_page or len(files)
    pages = [files[i:i + per_page] for i in range(0, len(files), per_page)]
    rows = (len(pages[0]) + cols - 1) // cols
    sheet = Image.new('RGB', (cell * cols, cell * rows), (245, 245, 245))
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
                                  max(14, cell // 9))
    except OSError:
        font = ImageFont.load_default()

    index = []
    for i, f in enumerate(files):
        n = a.start + i
        x0, y0 = (i % cols) * cell, (i // cols) * cell
        try:
            im = Image.open(f).convert('RGB')
            im.thumbnail((cell - 8, cell - 8))
            sheet.paste(im, (x0 + (cell - im.width) // 2, y0 + (cell - im.height) // 2))
        except Exception:
            d.rectangle([x0 + 4, y0 + 4, x0 + cell - 4, y0 + cell - 4], outline=(200, 0, 0))
        # الرقم على مربع أسود عشان يبان فوق أي صورة
        label = str(n)
        tw = d.textlength(label, font=font)
        d.rectangle([x0 + 2, y0 + 2, x0 + 2 + tw + 10, y0 + 2 + font.size + 6], fill=(0, 0, 0))
        d.text((x0 + 7, y0 + 4), label, font=font, fill=(255, 255, 255))
        d.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], outline=(180, 180, 180))
        index.append({'n': n, 'file': os.path.basename(f), 'path': f})

    out_paths = []
    for pi, page in enumerate(pages):
        if pi:
            sheet = Image.new('RGB', (cell * cols, cell * rows), (245, 245, 245))
            d = ImageDraw.Draw(sheet)
        base, ext = os.path.splitext(a.out)
        path = a.out if len(pages) == 1 else '%s_%d%s' % (base, pi + 1, ext)
        # إعادة الرسم للصفحة الحالية
        for j, f in enumerate(page):
            n = a.start + pi * per_page + j
            x0, y0 = (j % cols) * cell, (j // cols) * cell
            try:
                im = Image.open(f).convert('RGB')
                im.thumbnail((cell - 8, cell - 8))
                sheet.paste(im, (x0 + (cell - im.width) // 2, y0 + (cell - im.height) // 2))
            except Exception:
                d.rectangle([x0 + 4, y0 + 4, x0 + cell - 4, y0 + cell - 4], outline=(200, 0, 0))
            label = str(n)
            tw = d.textlength(label, font=font)
            d.rectangle([x0 + 2, y0 + 2, x0 + 2 + tw + 10, y0 + 2 + font.size + 6], fill=(0, 0, 0))
            d.text((x0 + 7, y0 + 4), label, font=font, fill=(255, 255, 255))
            d.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], outline=(180, 180, 180))
        sheet.save(path)
        out_paths.append(path)
    if a.index:
        with open(a.index, 'w', encoding='utf-8') as fh:
            for r in index:
                fh.write('%d\t%s\n' % (r['n'], r['file']))
    print(json.dumps({'images': len(files), 'sheets': out_paths, 'cols': cols,
                      'rows': rows, 'index': a.index, 'items': index}, ensure_ascii=False))


if __name__ == '__main__':
    # sys.exit: لو main رجّعت كود، من غيره بيترمي والأداة بتخرج ٠ دايمًا
    sys.exit(main())
