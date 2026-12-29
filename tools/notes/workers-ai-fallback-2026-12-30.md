# Workers AI كبديل تالت في الراوتر — ٣٠ ديسمبر ٢٠٢٦

## اللي اتطلب
لما Gemini وGroq يقعوا (كوتة خلصت أو ٤٢٩)، الـworker على `quota-router.g2512benz.workers.dev`
يحوّل على Cloudflare Workers AI ويرجع **رد حقيقي**. والإثبات بنداء حقيقي، مش بس سطر في الكونفيج.
الكوتة: ١٠٬٠٠٠ نيورون/يوم، وكانت صفر مستخدمة. صفر مصروف.

## اللي كان موجود قبل
- Workers AI كان **مكتوب** في خريطة خطوة `script` كتالت واحد، وفي D1 صف `cloudflare`
  (موديل `@cf/meta/llama-3.3-70b-instruct-fp8-fast`، كوتة مليون توكن، مستخدم ٠).
- بس `step_runs` مكنش فيه ولا صف `cloudflare` لخطوة `script` — يعني السلسلة عمرها ما وصلت له.
- `/route` (الراوتر النصي) كان بيرتّب بـ`quality_rank` بس: github ٥٥ · cohere ٥٠ · cloudflare ٤٠ ·
  groq ١٠ · openrouter ٧ · gemini ٦. يعني Gemini كان **آخر** واحد، والرد العادي كان بيرجع من cohere.

## اللي اتغيّر (كود فقط، مفيش صف جديد ولا فلوس)
1. `cfAiText` — تنفيذ مخصوص لـWorkers AI: بيجرّب صف D1 زي ما هو (المسار اللي كان شغّال)،
   وبعده نفس الموديل على الـOpenAI-compatible، وبعده `llama-3.1-8b-instruct` على نفس الحساب،
   وبعده الـnative `ai/run`. لو الموديل اتشال من الحساب، البديل مش بيقف.
2. `/route` بيرتّب المرشّحين بسلسلة خطوة `script` (Gemini → Groq → Workers AI → …) وبعدين
   `quality_rank` للباقي. Gemini بقى الأول فعلًا.
3. `force_fail` على `/route` (زي `/step`) — الإثبات بنداء حقيقي على نفس الـendpoint.
4. `ai_budget` في D1 + `AI_TEXT_CAP` (٣٠٠٠ نيورون/يوم للنص): الحساب `default_usage_model = standard`
   يعني ممكن يكون على خطة Workers المدفوعة، والنيورون فوق المجاني بيتحاسب. السقف بيوقف مسار النص
   وبيسيب السلسلة تكمّل على OpenRouter/Cohere.
5. `/route` بقى مابيسلّمش `status: ok` مع `text: ""` — الرد الفاضي بيتسجل `empty` والسلسلة تكمّل.

## الإثبات
- `POST /step {"step":"script", force_fail:["gemini","groq"]}` → `provider: cloudflare`،
  نص عربي حقيقي عن فلتر الهوا، `step_runs` سجّل الصف ٢٣:١٢:٤٤Z بـ٢٢٤ بايت.
- `POST /route` بنفس `force_fail` → `provider: cloudflare`, 129 توكن, `via: d1`.
- Workers AI analytics: ٣ نداءات على llama-3.3-70b = ٣٠٫٨٧ نيورون يوم ٢٩ ديسمبر (المجاني ١٠٬٠٠٠).
- `providers.cloudflare.used_tokens`: ٠ → ٤٨٥.
- بسقف ١: الراوتر رد من `openrouter` — يعني القاطع شغّال والسلسلة مابتقفش.

## فاضل
- الخطة نفسها (Free ولا Paid) مش مقروءة بالتوكن الحالي: `/accounts/{id}/subscriptions` و`billing/profile`
  بيرجعوا Authentication error، و`workers/account-settings` بيقول `default_usage_model: standard`.
  لو الخطة Free، السقف احتياطي زيادة؛ لو Paid، السقف هو اللي بيمنع أي فاتورة.
- موديل الاحتياطي التاني (`llama-3.1-8b-instruct`) مش متأكد إنه متاح على الحساب: التوكن اللي في
  الساندبوكس مالوش صلاحية Workers AI، فمقدرتش أنده عليه مباشرة. المسار الأساسي متأكد منه بنداء حقيقي.
