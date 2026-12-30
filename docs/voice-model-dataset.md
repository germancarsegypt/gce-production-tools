# موديل الصوت كـDataset — يوفّر تنزيل ٢٫١٤ جيجا في كل جلسة

**المشكلة المقاسة:** كل جلسة Kaggle جديدة بتنزّل موديل Chatterbox المصري
(`oddadmix/chatterbox-egyptian-v0`، أكبر ملف فيه `t3_mtl23ls_v2.safetensors` = ٢٫١٤ جيجا)
من Hugging Face من غير توكن. في محاولة ٣٠ ديسمبر الساعة ١٠:٤٩ م التنزيل وقف عند
٣٣٪ والجلسة خلصت من غير سطر واحد. التنزيل المجهول بيتخنق.

**التكلفة:** ~٢–٣ دقايق تحضير في كل جوب. على ٢٠ جوب في اليوم = ساعة تقريبًا مهدرة.

**الحل:** الموديل يترفع **مرة واحدة** كـKaggle Dataset ويتعمل mount في كل جلسة
read-only من `/kaggle/input/...`. مفيش تنزيل، ومفيش شبكة، ومفيش انتظار.

---

## الخطوة ١ — ابنِ الـDataset (مرة واحدة)

الأسهل من غير رفع ٢٫١٤ جيجا من نت بطيء: **نوت‌بوك يبني الـDataset من مخرجاته**.

1. نوت‌بوك جديد على Kaggle، Accelerator = None، Internet = On.
2. الخلية دي بالظبط:

```python
import os
from huggingface_hub import snapshot_download
p = snapshot_download(
    "oddadmix/chatterbox-egyptian-v0",
    local_dir="/kaggle/working/ckpt",
    allow_patterns=["ve.pt", "t3_mtl23ls_v2.safetensors", "s3gen.pt",
                    "grapheme_mtl_merged_expanded_v1.json", "conds.pt",
                    "Cangjie5_TC.json"],
)
print(sorted(os.listdir(p)))
import subprocess
print(subprocess.run(["du", "-sh", "/kaggle/working/ckpt"], capture_output=True, text=True).stdout)
```

3. `Save Version` → **Save & Run All** → استنى لحد ما يخلص.
4. من صفحة النسخة: **Output** → **New Dataset** (أو "Create dataset from notebook output").
   سمّيه `chatterbox-egyptian-v0` واعمله **Private**.
5. انسخ الـslug: `kaggle.com/datasets/germancarsegypt/chatterbox-egyptian-v0`.

> مهم: الـDataset **ثابت** — الموديل مش بيتدرّب تاني. نسخة واحدة تكفي.

## الخطوة ٢ — استخدمه في كل جوب

1. في نوت‌بوك الجوب: **Add Input** → Your Datasets → `chatterbox-egyptian-v0`.
2. بدّل مسار الموديل من تنزيل لمسار mount:

```python
import os
os.environ["HF_HUB_OFFLINE"] = "1"      # أي محاولة شبكة تفشل بصوت، مش بصمت
CK = "/kaggle/input/chatterbox-egyptian-v0/ckpt"
assert os.path.exists(CK + "/s3gen.pt"), os.listdir("/kaggle/input")
from src.chatterbox.mtl_tts import ChatterboxMultilingualTTS
m = ChatterboxMultilingualTTS.from_checkpoint(CK + "/", "cuda" if torch.cuda.is_available() else "cpu")
```

3. **الصوت المرجعي** (`ar_prompts2.flac`) نزّله مرة واحدة كمان وحطه في نفس الـDataset،
   بدل `urllib.request.urlretrieve` في كل جلسة:

```python
REF = "/kaggle/input/chatterbox-egyptian-v0/ref/ar_prompts2.flac"
```

## الخطوة ٣ — قِس الفرق

سجّل في اللوج قبل وبعد:

```
PREP_S = الوقت من أول سطر في الخلية لحد أول سطر صوت اتولد
```

المتوقع: **~١٨٦ ث → ٤٥–٦٠ ث**. الأرضية الجديدة هي `pip` (٣٥–٤٣ ث مقاسة على Kaggle
والحزم مخزّنة). لو عايز تنزلها كمان: الحزم تتحط في نفس الـDataset كـwheels
و`pip install --no-index --find-links /kaggle/input/.../wheels`.

## الأرقام المرجعية (٣٠ ديسمبر ٢٠٢٦)

| البند | القيمة | المصدر |
|---|---|---|
| pip (حزم مخزّنة) | ٣٥٫٣ ث · ٤٢٫٦ ث | قياس على Kaggle |
| git clone للريبو | ~٢ ث (٤٫١٥ ميجا) | لوج الجلسة |
| تنزيل الموديل | ٢٫١٤ جيجا · مجهول · بيتخنق | لوج الجلسة (وقف عند ٣٣٪) |
| الجهاز | ٤ vCPU · ٣٢٫٨ جيجا رام | لوج الجلسة |
| إنتاج الصوت الفعلي | ١٥٣ سطر/ساعة ب٣ جلسات | ٣ حلقات حقيقية، لوجات Kaggle |
