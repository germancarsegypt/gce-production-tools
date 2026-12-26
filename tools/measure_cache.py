"""ذاكرة قياس — الملف الواحد مايتقاسش مرتين في نفس العملية.

السبب: `fix_all` بينادي `audio_qc.analyse` و`audio_fix.measure` على نفس الملف، والاتنين
بيشغّلوا **نفس أمر ffmpeg بالظبط** (`-af ebur128=peak=true`). على ملف ٧٠ ثانية ده ٧٫٦ ثانية
بتتكرر على الفاضي، ومرتين في المسار الواحد.

المفتاح: (المسار المطلق، الحجم، وقت التعديل بالنانو ثانية). أي كتابة على الملف بتغيّر الحجم
أو الوقت، فالنتيجة القديمة مابتستخدمش أبداً بعد تعديل.
"""
import hashlib
import os
import re
import subprocess

_CACHE = {}


def _key(path):
    """(الحجم، وقت التعديل، وأول ٦٤ كيلو من الملف) — مش المسار.

    المسار مش جزء من المفتاح عن قصد: `audio_fix` بيقيس الملف المؤقت، و`fix_all` بينقله
    لاسمه النهائي بعد كده وبيقيسه تاني. النقل بيحافظ على الحجم ووقت التعديل، فالبصمة
    بتفضل هي هي — والقياس التاني بيتاخد من الذاكرة بدل ما يتعاد.
    """
    st = os.stat(path)
    with open(path, 'rb') as fh:
        head = fh.read(65536)
    return (st.st_size, st.st_mtime_ns, hashlib.sha1(head).hexdigest())


def ebur128(path, timeout=1800):
    """(I, TP, LRA) من ebur128=peak=true — التنفيذ الوحيد، والنتيجة متخزّنة."""
    k = ('ebur128',) + _key(path)
    if k in _CACHE:
        return _CACHE[k]
    p = subprocess.run(['ffmpeg', '-v', 'info', '-nostats', '-i', path,
                        '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                       capture_output=True, timeout=timeout)
    err = p.stderr.decode('utf-8', 'replace')
    I = TP = LRA = None
    for line in err.splitlines():
        s = line.strip()
        if s.startswith('I:') and 'LUFS' in s and I is None:
            m = re.search(r'I:\s*(-?\d+(?:\.\d+)?)', s)
            if m:
                I = float(m.group(1))
        if s.startswith('LRA:') and LRA is None:
            m = re.search(r'LRA:\s*(-?\d+(?:\.\d+)?)', s)
            if m:
                LRA = float(m.group(1))
        if s.startswith('Peak:') and 'dBFS' in s:
            m = re.search(r'Peak:\s*(-?\d+(?:\.\d+)?)', s)
            if m:
                TP = float(m.group(1))
    _CACHE[k] = (I, TP, LRA)
    return _CACHE[k]


def stats():
    return {'entries': len(_CACHE)}
