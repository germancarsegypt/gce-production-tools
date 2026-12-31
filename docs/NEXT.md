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
- 2026-12-31T10:19:15+00:00 · `cyc-20261231T101737Z-52946467056` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2026-12-31T11:15:37+00:00 · `cyc-20261231T111418Z-52954373324` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2026-12-31T12:10:18+00:00 · `cyc-20261231T120853Z-52961800565` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2026-12-31T13:32:50+00:00 · `cyc-20261231T133129Z-52973413016` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2026-12-31T14:49:54+00:00 · `cyc-20261231T144834Z-52984632090` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2026-12-31T15:44:17+00:00 · `cyc-20261231T154253Z-52992725557` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2026-12-31T16:44:40+00:00 · `cyc-20261231T164317Z-53001733537` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2026-12-31T18:41:28+00:00 · `cyc-20261231T184007Z-53018595727` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2026-12-31T19:41:20+00:00 · `cyc-20261231T193957Z-53026862335` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
- 2026-12-31T20:34:32+00:00 · `cyc-20261231T203309Z-53033922593` · cron · test1/research:ok · test1/script:ok · test1/voice:ok · test1/render:ok · test1/publish:ok · test1/analytics:ok · score:test1→research · score:idea-019→research
<!-- cycle-status:end -->
