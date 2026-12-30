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
- 2026-12-30T01:48:00+00:00 · `corr-20261230T0148Z` · correction · تصحيح: الدورات التلاتة الليلة كتبت videos_published=0 ليوم 2026-12-30. الرقم الصح 1 (idea-035، scheduled، video VNF7kjoPXdg). السبب: المقارنة كانت str(خلية)==ال
- 2026-12-30T01:55:00+00:00 · `audit-20261230T0155Z` · audit · تدقيق الصفوف المستقبلية في PIPELINE: ١٦ صف (idea-019…idea-034) كلهم status=scheduled وكلهم ليهم video_id. ٦ بتواريخ 2027-01-01…2027-01-23، و١٠ بتواريخ 2028-12-0
- 2026-12-30T02:53:02+00:00 · `cyc-20261230T025259Z-52666261916` · cron · score:test1→research · score:idea-019→research
- 2026-12-30T03:48:45+00:00 · `cyc-20261230T034841Z-52673803760` · cron · score:test1→research · score:idea-019→research
- 2026-12-30T04:51:10+00:00 · `cyc-20261230T045107Z-52681985937` · cron · score:test1→research · score:idea-019→research
- 2026-12-30T05:49:00+00:00 · `cyc-20261230T054857Z-52689459154` · cron · score:test1→research · score:idea-019→research
- 2026-12-30T06:56:37+00:00 · `cyc-20261230T065634Z-52698643129` · cron · score:test1→research · score:idea-019→research
- 2026-12-30T08:01:37+00:00 · `cyc-20261230T080110Z-52707732551` · cron · score:test1→research · score:idea-019→research
- 2026-12-30T08:40:00+00:00 · `fix-20261230T1040Z` · correction · تصحيح تواريخ PIPELINE من channel_master.tsv (464 فيديو من videos.list): ١٠ صفوف (idea-019…idea-028) كانت scheduled_publish = 2028-12-01/02 وهي في يوتيوب parked 
- 2026-12-30T09:17:44+00:00 · `cyc-20261230T091740Z-52719413952` · cron · score:test1→research · score:idea-019→research
<!-- cycle-status:end -->
