-- مزوّدون بيشتغلوا ومش ليهم صف في جدول providers (main، 30 ديسمبر).
--
-- الـworker بيسجّل كل نداء لمزوّد مش موجود في الجدول في جدول `unattributed`
-- (index.mjs: noteUnattributed)، فيظهر في /health تحت unattributed ومش بيدخل
-- الـledger. القياس الحي وقت كتابة الملف: ٤ أسماء · ٢٢ نداء.
--
-- الكوتة مش معروفة لأي واحد فيهم، فبتتكتب صفر = «مش متحققة». الراوتر النصي
-- بيستثني أي صف quota_tokens <= 0 (index.mjs: quota <= 0 = مقفول)، وده الصح هنا:
-- دول مزوّدون خطوات (تفريغ · صوت · صورة) مش مزوّدون نص.
--
-- التطبيق:
--   npx wrangler d1 execute quota_ledger --remote --file=orchestrator/migrations/0003_unattributed_providers.sql
-- محتاج توكن فيه D1:Edit. التوكن الحالي بيرجّع 7403 (not authorized) — يعني
-- الملف ده **لسه مااتطبقش**، وده مكتوب في التقرير مش مخفي.
--
-- الأعمدة مأخوذة من الكود اللي بيقرا ويكتب الجدول: provider · model ·
-- quality_rank · quota_tokens · used_tokens · status · card_required · reset_utc ·
-- updated_at. لو الجدول فيه عمود NOT NULL تاني، الأمر هيفشل ويقول اسمه — مش
-- هيفشل بصمت.

INSERT OR IGNORE INTO providers
  (provider, model, quality_rank, quota_tokens, used_tokens, status, card_required, reset_utc, updated_at)
VALUES
  ('groq_whisper', 'whisper-large-v3-turbo',                    0, 0, 0, 'active', 0, NULL, '2026-12-30T00:00:00Z'),
  ('gtts',         'gtts',                                      0, 0, 0, 'active', 0, NULL, '2026-12-30T00:00:00Z'),
  ('cf_flux',      '@cf/black-forest-labs/flux-1-schnell',      0, 0, 0, 'active', 0, NULL, '2026-12-30T00:00:00Z'),
  ('gemini_tts',   'gemini-2.5-flash-preview-tts',              0, 0, 0, 'active', 0, NULL, '2026-12-30T00:00:00Z');

-- عدّاد «استخدام مش مسجّل» بقى ماله معنى بعد ما الصفوف دخلت: النداءات نفسها
-- محفوظة في جدول calls، واللي بيتشال هنا هو العدّاد اللي كان بيعدّها على إنها
-- ضايعة. لو سيبناها، /health هيفضل يصرخ على حاجة بقت مسجّلة.
DELETE FROM unattributed
 WHERE provider IN ('groq_whisper', 'gtts', 'cf_flux', 'gemini_tts');
