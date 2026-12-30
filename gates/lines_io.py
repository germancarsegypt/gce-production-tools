"""قراءة lines.txt في مكان واحد — الترقيم بيتحسب هنا وبس.

المشكلة اللي الملف ده بيقفلها: `lines.txt` فيه عناوين أقسام على شكل
`== s166 الطلمبة بتخر زيت`. لما كل أداة تعدّها بنفسها، كل واحدة بتطلع ترقيم
مختلف: vo_shard كان بيعتبرها سطر كلام ويعمل لها صوت ويرقّم على أساسها،
وvoice_qc كان بيسأل عن نص السطور — فالنتيجة «ناقص ١» كل مرة، وكريدت TTS
بيتصرف على عنوان قسم.

القاعدة: **العنوان مش سطر**. بيتشال قبل الترقيم، في كل أداة، من هنا.
`read_raw` للي عايز يشوف الملف زي ما هو (تقارير، تشخيص).
"""
import io
import os

HEADER = '=='


def is_header(line):
    return line.lstrip().startswith(HEADER)


def read_lines(path):
    """سطور الكلام بس، بترتيبها، من غير عناوين ولا فراغات."""
    with io.open(path, encoding='utf-8') as f:
        return [l.strip() for l in f if l.strip() and not is_header(l)]


def read_raw(path):
    with io.open(path, encoding='utf-8') as f:
        return [l.rstrip('\n') for l in f]


def headers_in(path):
    """عدد العناوين — للتقرير: بيقول إن الترقيم اتغيّر فعلاً ولا لأ."""
    return sum(1 for l in read_raw(path) if is_header(l))


def numbering_changed(path):
    """True لو الترقيم النهاردة مختلف عن الترقيم اللي بيعدّ العناوين."""
    with io.open(path, encoding='utf-8') as f:
        naive = [l.strip() for l in f if l.strip()]
    return len(naive) != len(read_lines(path))


def existing_wavs(out_dir, ep):
    """أرقام الـwav الموجودة أصلاً في المجلد (لو فيه)."""
    import re
    if not os.path.isdir(out_dir):
        return []
    nums = []
    pat = re.compile(r'^ep%s_l(\d+)\.wav$' % re.escape(str(ep)))
    for f in os.listdir(out_dir):
        m = pat.match(f)
        if m:
            nums.append(int(m.group(1)))
    return sorted(nums)


def guard_renumber(path, out_dir, ep, force=False):
    """مايخلّيش ترقيم قديم يتزح بصمت.

    لو فيه wav متولّد قبل كده بأرقام أكبر من عدد سطور الكلام، معناها إن الترقيم
    القديم كان بيعدّ العناوين. نكمل بالترقيم الجديد معناه إن السطر رقم ٢ هياخد
    صوت السطر رقم ٢ القديم اللي هو حاجة تانية — يعني صوت غلط على نص غلط.
    بترفض وتطلب `--renumber` صريح، ومابتلمسش حاجة.
    """
    n = len(read_lines(path))
    have = existing_wavs(out_dir, ep)
    if force or not have:
        return None
    if have and have[-1] > n:
        return ('فيه %d wav موجود بأرقام لحد %d، وسطور الكلام %d بس. الترقيم '
                'اتغيّر (العناوين اتشالت) — إعادة التوليد هتزح الصوت على نص تاني. '
                'لو متأكد: زوّد --renumber، أو امسح مجلد الصوت وابدأ من الأول.'
                % (len(have), have[-1], n))
    return None
