# Studio_ai

وكيل تطوير ذاتي للمستودعات البرمجية، يستخدم NVIDIA API للتخطيط والتنفيذ والمراجعة. يُشغّل من GitHub Actions، ويعمل على مستودع هدف منفصل عن مستودع أدوات Studio_ai.

## Architecture

- **Planner:** يحلل الهدف والملفات المصرح بها ويختار مهمة صغيرة قابلة للتحقق.
- **Executor:** ينفذ المهمة ضمن قائمة ملفات مسموح بها فقط.
- **Verifier:** يشغّل الفحص المحدد فعلياً ويعيد السجلات.
- **Reviewer:** يراجع الفرق والملفات ونتائج الفحوصات ويقرر المتابعة أو الحظر أو الاكتمال.
- **Creative playbook:** يفرض مقارنة بدائل هندسية، تحدي الافتراضات، البحث عن السبب الجذري، وتفضيل الحل الأبسط القابل للإثبات.
- **Report:** ينشئ JSON وpatch كـ Actions Artifact لمدة 14 يوماً.

الأدوار تستخدم نموذج NVIDIA نفسه برسائل نظام مختلفة؛ هذا فصل أدوار وليس استقلالاً إحصائياً بين النماذج. يجب التعامل مع مراجعة النموذج كطبقة تدقيق إضافية لا كبديل عن الاختبارات أو مراجعة بشرية.

## Repository layout

```text
Studio_ai/
├── .github/workflows/agent-loop.yml
├── scripts/orchestrator.py
├── scripts/dispatch_cycle.py
└── prompts/
    ├── engineering-charter.md
    ├── creative-playbook.md
    ├── roles/
    │   ├── planner.md
    │   ├── executor.md
    │   └── reviewer.md
    └── projects/
        └── n64-netplay.md
```

## Required GitHub Actions secrets

في مستودع **knkimon-lang/Studio_ai** افتح Settings → Secrets and variables → Actions وأضف:

- `NVIDIA_API_KEY`: مفتاح NVIDIA API.
- `KNKIMON`: رمز GitHub يملك صلاحية Contents: Read and write على المستودع الهدف `knkimon-lang/mupen64plus-libretro-nx`. هذا مطلوب لأن `GITHUB_TOKEN` الافتراضي للـWorkflow لا يملك تلقائياً صلاحية الكتابة إلى مستودع آخر.

لا تضع المفاتيح في الملفات أو مدخلات Workflow أو سجلات Actions.

## N64 profile

الإعداد الافتراضي:
- Target repository: `knkimon-lang/mupen64plus-libretro-nx`
- Working ref: `n64-local-netplay`
- Protected refs: `develop` و`master`؛ يمنع Workflow العمل عليهما.
- Model: `minimaxai/minimax-m2.7` (يُتحقق من ظهوره في `GET /v1/models` قبل إرسال أي طلب تخطيط). إذا لم يكن النموذج متاحاً للمفتاح أو نقطة الخدمة، تتوقف الدورة قبل استدعاء الوكيل وتُسجل سبب الفشل في التقرير؛ ظهور النموذج في القائمة لا يضمن وحده نجاح الاستدلال.
- Base URL: `https://integrate.api.nvidia.com/v1`
- Verification: Android NDK ARM64 build باستخدام NDK `26.1.10909125`.

ملف `prompts/projects/n64-netplay.md` يحدد الهدف والقيود: LAN/hotspot، إدخال تحكم صحيح، اكتشاف split-screen المبني على دليل، عدم تغيير عرض الألعاب ذات الشاشة الواحدة، lockstep محدود التأخير كاتجاه تصميمي يحتاج إعادة تحقق، واختبارات الاتصال والحزم ودورة حياة المضيف.

## Running

من Actions → Studio_ai Autonomous Cycle → Run workflow:

- اكتب الهدف النهائي ومعايير القبول في `project_goal`.
- اترك المستودع والفرع الافتراضيين لمشروع N64 ما لم يتغير قرار المشروع.
- اختر `n64-netplay` profile.
- أدخل مسارات الملفات الدقيقة في `targets` مفصولة بفواصل. لا تستخدم قائمة واسعة عشوائية؛ الملفات المحددة فقط هي المسموح للوكيل بتعديلها.
- اترك `n64-full` لتشغيل اختبارات netplay والـviewport ثم بناء Android ARM64.
- ابدأ بـ 3–5 خطوات في التشغيل التجريبي، ثم ارفع الحد بعد مراجعة النتائج.

يُنشأ فرع نتيجة جديد باسم `studio-ai/cycle-...` في المستودع الهدف. لا يكتب Workflow إلى `develop` أو `master`، ولا ينفذ دمجاً تلقائياً. حتى التغييرات غير المكتملة قد تُرفع إلى فرع معزول للمراجعة إذا أنتج الوكيل تعديلات قبل التوقف.


## تشغيل مستقل من Termux

يوفر `scripts/dispatch_cycle.py` مشغّلاً مستقلاً لا يستدعي NVIDIA مباشرة؛ بل يرسل طلب `workflow_dispatch` إلى GitHub Actions، حيث تعمل دورة NVIDIA الفعلية داخل `orchestrator.py`.

المتطلبات:
- Python 3.9 أو أحدث، دون مكتبات خارجية.
- رمز GitHub للمستودع `knkimon-lang/Studio_ai` بصلاحية **Actions: write**. يحتاج الاستعلام عن التشغيل ومراقبته أيضاً إلى صلاحية قراءة Actions.
- أسرار المستودع `NVIDIA_API_KEY` و`KNKIMON` تبقى داخل GitHub Actions Secrets ولا تُنقل إلى Termux.

مثال تشغيل ومراقبة الدورة الافتراضية:

```bash
export GH_TOKEN='YOUR_GITHUB_TOKEN'
python3 scripts/dispatch_cycle.py
```

إرسال التشغيل دون الانتظار:

```bash
python3 scripts/dispatch_cycle.py --no-wait
```

يمكن تغيير حدود الدورة أو الفحص:

```bash
python3 scripts/dispatch_cycle.py --max-steps 5 --max-fix-rounds 2 --check-profile n64-full
```

يمنع المشغّل افتراضياً إطلاق دورة ثانية إذا وجد تشغيلًا نشطاً على `main`. لا تستخدم `--allow-concurrent` إلا بعد التحقق من التشغيل السابق. انتهاء مهلة المراقبة لا يلغي تشغيل GitHub؛ يعرض المشغّل رابط التشغيل لمتابعته. بعد اكتماله، يجب مراجعة تقرير NVIDIA والـArtifact وفرع `studio-ai/cycle-...` قبل قبول أي تعديل.

## Verification profiles

- `n64-full`: يشغّل `make -C netplay/tests test` و`make -C viewport/tests test` ثم يبني Android ARM64 باستخدام NDK.
- `n64-android-arm64`: يبني Android ARM64 فقط باستخدام NDK. نجاح البناء لا يثبت صحة netplay أثناء التشغيل أو توافق جميع الألعاب.
- `python`: يشغّل `py_compile` لملفات Python المصرح بها.
- `none`: لا يشغّل فحصاً آلياً؛ لا يجوز اعتبار ذلك نجاح اختبار.

لا يدعم النظام حالياً تلقائياً جميع اختبارات C/C++ أو اختبارات الأجهزة الفعلية. يجب إضافة أوامر الاختبار الفعلية للمستودع بعد اكتشافها من CI وملفات البناء، وعدم اختراعها.

## Safety and completion

- يرفض السكربت المسارات المطلقة و`..` والروابط الرمزية والمجلدات والملفات الحساسة.
- يحدّ من عدد الملفات وحجم سياقها وحجم ردود النموذج وعدد الخطوات ومحاولات الإصلاح.
- لا يقبل الاكتمال إلا مع `STUDIO_AI_COMPLETE` و`goal_met=true` ودرجة لا تقل عن 95 وأدلة ومعايير قبول ناجحة وعدم وجود متطلبات ناقصة.
- بلوغ حد الخطوات أو فشل الاختبار أو نقص الدليل ينتج حالة غير مكتملة.
- لا توجد آلية ضمان أن تقييم النموذج موضوعي؛ يجب مراجعة الفرع والـdiff ونتائج CI قبل الدمج.
