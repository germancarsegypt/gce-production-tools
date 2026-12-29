# vo_manifest.py — الصوت بيثبت نفسه بالبصمة، والريندر بيتحقق

`vo/manifest.json` بيتكتب مرة وقت توليد الصوت، وفيه بصمة نص الحلقة (sha256) واسم
كل ملف صوت ومده وبصمته. `render30.py` و`lightning_run.py` و`wer.py` بيقرّروا من
المانيفست: صوت مش موثّق = مفيش ريندر. مفيش بحث في المجلد ومفيش `durations.csv`
كتحقق (مصدره نفس المجلد، فبيطابق نفسه).

```sh
# بناء (مرة واحدة بعد توليد الصوت)
python3 tools/vo_manifest.py --build queue/ep24

# التحقق (قبل أي رندر)
python3 tools/vo_manifest.py --verify queue/ep24

# صوت مش من cards.csv — من ملف الأسطر نفسه (مسار vo-shard)
python3 tools/vo_manifest.py --build all/ep41 --lines packs/test41/lines_vo.txt \
    --pattern 'ep41_l{n:02d}.wav'

# تبصيم سطر واحد بعد إعادة توليده — بإثبات من التفريغ
python3 tools/vo_manifest.py --rebless queue/ep24 --line 5 --proof proof.json
```

**الإثبات (`--proof`)** لازم يكون فيه `verified_by` و`file_sha256` و`ts`.
`file_sha256` لازم يطابق الملف اللي على القرص دلوقتي — إثبات على بايتات تانية
مرفوض، وبايت جديد بعد التبصيم بيرجّع الوقفة.

**`--force`** بيبصم كل السطور بلا إثبات. ده مش طريق إصلاح: عشان سطر واحد اتصلّح،
الباقي بيتبصم على العميان.

**كود الخروج:** `0` تمام · `4` ناقص أو مش مطابق أو مفيش تبصيم · `2` استخدام غلط.
