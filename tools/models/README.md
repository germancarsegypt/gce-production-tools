# tools/models — الدليل على وجود الأداة هو الملف، مش الباكدج

**القاعدة:** الأداة موجودة لو **الملف** موجود. `pip list` مش دليل على حاجة — ممكن الباكدج
يكون مش متسطّب والأوزان والكود شغالين، وممكن العكس. أي جواب عن «هل الأداة موجودة؟»
بيتقال من `ls -la` على الملف + سطر التشغيل، مش من اسم باكدج.

## اللي على الديسك فعلًا (٣٠ ديسمبر ٢٠٢٦)

| الملف | الحجم | المحرّك | بيتنفّذ بـ | مين بيستخدمه |
|---|---|---|---|---|
| `2x_pulse.onnx` | ١٬٣٦١٬٠٩٤ | PULSE x2 | `onnxruntime` 1.23.2 | `tools/upscale.py` · `tools/upscale_pulse.py` (الافتراضي `ENGINE = "pulse"`) |
| `4x_pulse.onnx` | ١٬٤٢٧٬٠٤٨ | PULSE x4 | `onnxruntime` 1.23.2 | نفس الاتنين |
| `RealESRGAN_x4plus.pth` | ٦٧٬٠٤٠٬٩٨٩ | RRDBNet x4 (`params_ema`) | `torch` 2.14.1+cpu | `tools/rrdbnet.py` (مفيش `basicsr` — الكود محلي) |
| `EDSR_x2.pb` | ٣٨٬٤٩٠٬١٦٢ | EDSR x2 | OpenCV dnn_superres | `tools/enhance.py` |
| `ESPCN_x2.pb` | ٨٦٬٤٤٦ | ESPCN x2 | OpenCV dnn_superres | `tools/enhance.py` |
| `LICENSE_PULSE` | ١٬٠٧١ | ترخيص MIT (كود + أوزان، تدريب على CC0) | — | — |

**الافتراضي في الخط:** PULSE. البديلين في نفس الملف متعطّلين بالكومنت: `realesrgan` · `lanczos`.

**ترخيص:** أوزان Real-ESRGAN متدرّبة على DIV2K (academic-only) — مش مخلّصة لقناة تجارية.
PULSE هو المسار المخلّص. لو اتغيّر الافتراضي، ده قرار ترخيص مش قرار جودة.
