# NEXT — المايسترو (docs/NEXT.md)

> الملف ده في الريبو عن قصد: المعرفة اللي على صندوق واحد بتضيع.
> **بلوك «حالة الدورات» بيتحدّث تلقائيًا** من آخر صفوف `CYCLE_LOG` (خطوة في
> `.github/workflows/maestro-cycle.yml` بتشغّل `tools/next_log.py`).
> باقي الملف مكتوب بالإيد — عدّله وقت ما الحالة تتغيّر، ومانمسحش البلوك.

## الحالة الحالية

- **الوركبوك:** `10s6WpkW5aWHazK6RZIsC9LURjrtAaWfao9h-lr778uY` — كل الكتابة `append` في تابات `*_RAW`، والتابات العريضة عروض بصيغة.
- **الجسر:** الـWeb App القديم (Version 2) شغال لـ`read`/`append`. `update`/`upsert` بيرجعوا `bad key` (المفتاح المشترك ومفتاح الصف في نفس الحقل `key`) — ومش محتاجينهم بعد تحويل كل الكتابة لـappend.
- **الراوتر** هو المكان الوحيد اللي شايل مفاتيح المزوّدين؛ الرنرز بيكلموا الراوتر بس.
- **المايسترو:** `tools/maestro.py` — دورة كل نص ساعة (`maestro-cycle.yml`)، أقسام research → script → voice → render → publish → analytics، والأظرف من `tools/handoff.py`.

## تابات الوركبوك

| التاب | إيه فيه |
|---|---|
| `SOURCE_REACH_RAW` · `SOURCE_REACH` | قياس الوصول من الصندوق والرنر · عرض أحدث صف لكل مصدر/جهة |
| `TOOL_REGISTRY_RAW` · `TOOL_REGISTRY` | ١٢ عمود + `source` (manual/maestro) · عرض أحدث صف لكل أداة |
| `KPI_DAILY_RAW` · `KPI_DAILY` | أعمدة `analytics_*` (مصدرها الأناليتكس) + `scheduled_from_pipeline` + `published_from_pipeline` · عرض «آخر صف غير فاضي» لكل عمود |
| `PIPELINE` · `PIPELINE_LOG` | جدول الأفكار · append لحالة العنصر (`idea_id · status · ts`) — مفيش update |
| `SCHEDULE_AUDIT` | تدقيق جدولة يوتيوب مقابل الوركبوك (`tools/schedule_audit.py`، كرون ٠٨:٠٥ UTC) |
| `CYCLE_LOG` · `ERROR_LOG` · `SYSTEM_HEALTH` | سجل الدورات · الأخطاء · صحة كل قسم وأداة |

## قواعد ثابتة (اتعلمناها بالغلط)

1. **مفيش `update` في أي تاب.** append في خام + عرض بصيغة.
2. **أي تاب بيتقرا كجدول يعدّي على `read_rows`** — صف الهيدر بيتشال، وصف بيانات حقيقي مايتشالش بالغلط. الاختبارات في `tools/test_readrows.py`.
3. **التواريخ بتتقارن بـ`day_key`** — الجسر بيرجّع خلايا التاريخ كـ`Date` (`2026-12-30T00:00:00.000Z`) أو سيريال (`46386`)، والمقارنة النصية بتفشل بصمت.
4. **الرفع من صفحة GitHub بيعمل rename لو الاسم موجود** (`maestro (2).py` …) — الكوميت بيبان ناجح والملف على main يبقى غلط. التأكد بـ`git fetch` + `git show origin/main:path`، مش من المحرر ومش من `raw.githubusercontent` (كاش).
5. **محرر Apps Script:** اللزق بيحط النص في مربع النص مش في موديل المحرر؛ لازم قراءة بعد الحفظ.
6. **الأرقام اللي بتخلط مصدرين بتكذب.** كل عمود يقول مصدره في هيدره.

## مفتوح

- **تدقيق جدولة يوتيوب — اتجاوب:** قراءة القناة (٤٦٤ فيديو) قالت **صفر فيديو مجدول في ٢٠٢٧ أو ٢٠٢٨**. يعني تواريخ `PIPELINE` (٢٠٢٧-٠١-٠١ … ٢٠٢٨-١٢-٠٢) **مكتوبة بإيد وغلط**. الـ١٦ صف **مش** من الـ١٥ `parked` (التقاطع صفر).
  - المطلوب: تصحيح `scheduled_publish` من `channel_master.tsv` (الملف عند صاحب الشغل، فيه `publish_at_utc` الحقيقي لكل فيديو) — مش من التخمين. الفيديو `parked`/`private` بلا تاريخ → الحقل يتساب فاضي.
  - `tools/schedule_audit.py` موجود كأداة (بياخد مفاتيح `GCE_YT_*` أو `~/.gce/yt_creds.json`)، والـworkflow بقى **dispatch يدوي بس** — مفيش كرون بيفشل كل يوم.
- **Workers AI بالـbinding:** `env.AI.run` بدل REST — محتاج توكن Cloudflare للنشر (خطأ 7003).
- **`maestro.yml` فاضي (٠ بايت):** GitHub بيرفض الكتابة عليه؛ متساب زي ما هو ومتسجل.
- **توسيع عرض `KPI_DAILY`** بعد ٤١ صف: الكتابة على دفعات (حد الـpayload بيمنع ١٠٠ صف مرة واحدة).

## حالة الدورات

<!-- cycle-status:start -->
- 2027-01-01T19:21:14+00:00 · `cyc-20270101T191955Z-53186820969` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2027-01-01T20:09:48+00:00 · `cyc-20270101T200824Z-53192610624` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2027-01-01T21:09:37+00:00 · `cyc-20270101T210816Z-53199807935` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2027-01-01T22:05:16+00:00 · `cyc-20270101T220358Z-53206403211` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2027-01-01T23:05:48+00:00 · `cyc-20270101T230428Z-53213441784` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2027-01-02T00:02:04+00:00 · `cyc-20270102T000039Z-53219814695` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2027-01-02T00:58:21+00:00 · `cyc-20270102T005701Z-53226061207` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2027-01-02T01:54:32+00:00 · `cyc-20270102T015308Z-53232088573` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2027-01-02T02:43:33+00:00 · `cyc-20270102T024212Z-53237248477` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2027-01-02T03:42:49+00:00 · `cyc-20270102T034129Z-53243393056` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
<!-- cycle-status:end -->
