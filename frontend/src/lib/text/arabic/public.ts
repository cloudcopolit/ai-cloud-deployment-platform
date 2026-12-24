/** The landing page, the page of the status and the frame of the guide. */
export const PUBLIC = {
  'CloudPilot · Know what changes in your cloud before it changes': 'CloudPilot · اعرف ما سيتغيّر في سحابتك قبل أن يتغيّر',
  'CloudPilot reads your GitHub repository, writes the Dockerfile when there is none, shows every change, risk and price, and deploys to your own AWS account or server after you approve.':
    'يقرأ CloudPilot مستودعك على GitHub، ويكتب ملف Dockerfile إن لم يكن موجودًا، ويعرض كل تغيير وخطر وسعر، ثم ينشر تطبيقك على حسابك في AWS أو على خادمك بعد موافقتك.',
  'Know what changes in your cloud before it changes': 'اعرف ما سيتغيّر في سحابتك قبل أن يتغيّر',
  'CloudPilot reads your GitHub repository, works out what it needs to run, and writes the plan: every change, every risk, the monthly price. After you approve, it deploys to your own AWS account or your own server.':
    'يقرأ CloudPilot مستودعك على GitHub، ويحدد ما يحتاجه ليعمل، ثم يكتب الخطة: كل تغيير، وكل خطر، والسعر الشهري. وبعد موافقتك ينشر تطبيقك على حسابك في AWS أو على خادمك الخاص.',
  'Start with GitHub': 'ابدأ بحساب GitHub',
  'Read the first steps': 'اقرأ الخطوات الأولى',
  'Signing in reads your name, picture and e-mail address, nothing else.':
    'عند تسجيل الدخول نقرأ اسمك وصورتك وبريدك الإلكتروني، ولا شيء غير ذلك.',
  'See the plan for your own repository': 'شاهد خطة مستودعك أنت',

  // the example of a plan
  'Bookshop, release {commit}': 'متجر كتب، الإصدار {commit}',
  production: 'الإنتاج',
  'About this plan': 'عن هذه الخطة',
  'Price a month': 'السعر في الشهر',
  '{amount} with this plan': '{amount} مع هذه الخطة',
  Rules: 'القواعد',
  'budget {amount}': 'الميزانية {amount}',
  '{kept} of {all} kept': 'تحقّقت {kept} من {all}',
  'Approved by': 'وافق عليها',
  '23 Dec 2026, 09:14 UTC': '23 ديسمبر 2026، 09:14 UTC',
  'An example of a plan. Nothing in it runs before somebody approves exactly this version.':
    'مثال على خطة. لا يُنفَّذ منها شيء قبل أن يوافق شخص على هذه النسخة بالذات.',
  Removed: 'حذف',
  Replaced: 'استبدال',
  Changed: 'تغيير',
  New: 'جديد',
  'Deletes data': 'يحذف بيانات',
  Interrupts: 'يسبب انقطاعًا',
  'Changes access': 'يغيّر الصلاحيات',
  'Because this setting changes: {settings}': 'بسبب تغيّر هذا الإعداد: {settings}',
  Cache: 'الذاكرة المؤقتة',
  Service: 'خدمة',
  'An empty cache takes its place. Sessions, queues and counters kept only there are lost.':
    'تحل محلها ذاكرة فارغة، فتضيع الجلسات والطوابير والعدّادات المحفوظة فيها وحدها.',
  'The service stops and does not come back.': 'تتوقف الخدمة ولا تعود.',
  'This plan deletes data in one place. Read that first.': 'هذه الخطة تحذف بيانات في موضع واحد. اقرأه أولًا.',
  'This plan deletes data in {count} places. Read those first.': {
    two: 'هذه الخطة تحذف بيانات في موضعين. اقرأهما أولًا.',
    few: 'هذه الخطة تحذف بيانات في {count} مواضع. اقرأها أولًا.',
    other: 'هذه الخطة تحذف بيانات في {count} موضعًا. اقرأها أولًا.'
  },
  'This plan {changes}. No stored data is deleted.': 'هذه الخطة {changes}. ولا تُحذف أي بيانات محفوظة.',
  'removes 1 resource': 'تحذف موردًا واحدًا',
  'removes {count} resources': { two: 'تحذف موردين', few: 'تحذف {count} موارد', other: 'تحذف {count} موردًا' },
  'replaces 1 resource': 'تستبدل موردًا واحدًا',
  'replaces {count} resources': { two: 'تستبدل موردين', few: 'تستبدل {count} موارد', other: 'تستبدل {count} موردًا' },
  'Nothing is removed and no stored data is deleted.': 'لا يُحذف أي مورد ولا أي بيانات محفوظة.',
  'Only the version of the application changes.': 'يتغيّر إصدار التطبيق فقط.',

  // how it works
  'Four steps, and in each of them you can stop.': 'أربع خطوات، ويمكنك التوقف عند أي منها.',
  'Connect a repository': 'اربط مستودعًا',
  'CloudPilot reads the files as text and finds services, ports, databases and variables. Your code is never run to understand it.':
    'يقرأ CloudPilot الملفات كنص، ويجد الخدمات والمنافذ وقواعد البيانات والمتغيرات. لا نشغّل كودك أبدًا لكي نفهمه.',
  'A report with the line of code behind each finding': 'تقرير يذكر سطر الكود وراء كل نتيجة',
  'Look at the design': 'راجع التصميم',
  'It proposes what the application needs to run, writes a Dockerfile when there is none, and says why it chose each part.':
    'يقترح ما يحتاجه التطبيق ليعمل، ويكتب ملف Dockerfile إن لم يكن موجودًا، ويشرح سبب اختيار كل جزء.',
  'A diagram, the alternatives and a monthly price': 'رسم توضيحي، والبدائل، والسعر الشهري',
  'Approve one plan': 'وافق على خطة واحدة',
  'You see every resource that is removed, replaced, changed or new. If anything in the plan changes, your approval no longer counts.':
    'ترى كل مورد سيُحذف أو يُستبدل أو يتغيّر أو يُضاف. وإذا تغيّر أي شيء في الخطة، تسقط موافقتك.',
  'A signature that belongs to exactly this plan': 'توقيع يخص هذه الخطة وحدها',
  'Watch it run': 'تابعه وهو يعمل',
  'The new release starts beside the old one and takes over when it answers. Logs, metrics and the way back are on the same page.':
    'يبدأ الإصدار الجديد بجانب القديم، ويحل محله عندما يستجيب. السجلات والقياسات وطريق الرجوع كلها في صفحة واحدة.',
  'An address your visitors can open': 'عنوان يستطيع زوارك فتحه',

  // places
  'Your AWS account, or your own server': 'حسابك في AWS، أو خادمك الخاص',
  'Both work the same way: the same analysis, the same plan, the same approval.':
    'كلاهما يعمل بالطريقة نفسها: التحليل نفسه، والخطة نفسها، والموافقة نفسها.',
  AWS: 'AWS',
  'Your server': 'خادمك',
  'It runs as': 'يعمل على شكل',
  'Containers on AWS Fargate, behind CloudFront': 'حاويات على AWS Fargate خلف CloudFront',
  'Docker containers on your Linux machine': 'حاويات Docker على جهازك بنظام Linux',
  'Our way in': 'كيف نصل إليه',
  'A role you create in your account, with a limit that it cannot raise':
    'دور (role) تنشئه أنت في حسابك، بحدود لا يستطيع أن يرفعها',
  'A small program that calls us. It opens no port': 'برنامج صغير يتصل بنا، ولا يفتح أي منفذ',
  Database: 'قاعدة البيانات',
  'Amazon RDS for PostgreSQL or MySQL, reachable only by your application':
    'Amazon RDS بنظام PostgreSQL أو MySQL، ولا يصل إليها إلا تطبيقك',
  'PostgreSQL or MySQL beside your application, saved every day': 'PostgreSQL أو MySQL بجانب تطبيقك، مع نسخة احتياطية كل يوم',
  HTTPS: 'HTTPS',
  'From the first release': 'من أول إصدار',
  'With your domain; the certificate renews itself': 'مع نطاقك (الدومين)، والشهادة تتجدد تلقائيًا',
  'You pay': 'تدفع',
  'AWS directly, with the price in the plan before you approve': 'لشركة AWS مباشرة، والسعر مكتوب في الخطة قبل موافقتك',
  'For your server, as today': 'ثمن خادمك، كما تفعل اليوم',
  'When you leave': 'عندما تغادر',
  'Everything is deleted, and a check shows that nothing is left': 'يُحذف كل شيء، ويثبت الفحص أنه لم يبق شيء',
  'Your applications keep running': 'تستمر تطبيقاتك في العمل',

  // control
  'What stays in your hands': 'ما يبقى في يدك',
  'A second person': 'شخص ثانٍ',
  'Ask for two people where it matters. Whoever wants a release cannot approve it there.':
    'اطلب موافقة شخصين حيث يهمك الأمر. من يطلب الإصدار لا يستطيع أن يوافق عليه.',
  'A budget that holds': 'ميزانية لا تُتجاوز',
  'A plan above the monthly budget of an environment cannot be approved.':
    'لا يمكن الموافقة على خطة تتجاوز الميزانية الشهرية للبيئة.',
  'Secrets go one way': 'الأسرار في اتجاه واحد',
  'You set them and replace them. They are stored where the application runs and never shown again.':
    'تضبطها وتستبدلها. تُحفظ حيث يعمل التطبيق، ولا تُعرض مرة أخرى أبدًا.',
  'A log that shows tampering': 'سجل يكشف التلاعب',
  'Every decision has a name, a time and the hash of the entry before it.': 'لكل قرار اسم ووقت، وبصمة القيد الذي قبله.',
  'The way back': 'طريق الرجوع',
  'Bring back the release before, with its image and its values, in one step.':
    'أعد الإصدار السابق بصورته (image) وقيمه في خطوة واحدة.',
  'Nothing kept that we do not need': 'لا نحتفظ بما لا نحتاجه',
  'We store no source code and no AWS keys. Logs and metrics are read where they are.':
    'لا نخزّن كودك ولا مفاتيح AWS. والسجلات والقياسات نقرؤها من مكانها.',

  // what it understands
  'What it understands': 'ما الذي يفهمه',
  Languages: 'اللغات',
  'Node.js, Python, Go, Java, Ruby, PHP, .NET, Rust, and anything with a Dockerfile':
    'Node.js وPython وGo وJava وRuby وPHP و.NET وRust، وأي شيء فيه ملف Dockerfile',
  Kinds: 'الأنواع',
  'Websites, APIs, workers, static sites, and applications of many services from their Compose file':
    'مواقع، وواجهات API، ومهام تعمل في الخلفية، ومواقع ثابتة، وتطبيقات من خدمات كثيرة من ملف Compose الخاص بها',
  Data: 'البيانات',
  'PostgreSQL, MySQL, and caches that speak the Redis protocol': 'PostgreSQL وMySQL، وذاكرة مؤقتة متوافقة مع Redis',
  'Ways to work': 'طرق العمل',
  'The browser, a command line, and new releases when you push': 'المتصفح، وسطر الأوامر، وإصدار جديد مع كل push',

  // status
  'Whether each part of CloudPilot works now, what is planned, and what happened in the last 90 days.':
    'هل يعمل كل جزء من CloudPilot الآن، وما المخطط له، وما الذي حدث في آخر 90 يومًا.',
  'CloudPilot status': 'حالة CloudPilot',
  Works: 'يعمل',
  'Paused by us': 'أوقفناه مؤقتًا',
  'Does not answer': 'لا يستجيب',
  'Has a problem': 'به مشكلة',
  Maintenance: 'صيانة',
  Incident: 'عطل',
  'Something is wrong, and we work on it': 'هناك مشكلة، ونحن نعمل على حلها',
  'A part of CloudPilot does not answer': 'جزء من CloudPilot لا يستجيب',
  'We are doing maintenance': 'نقوم بأعمال صيانة',
  'A part of CloudPilot is paused': 'جزء من CloudPilot متوقف مؤقتًا',
  'Every part works': 'كل الأجزاء تعمل',
  'CloudPilot does not answer right now': 'CloudPilot لا يستجيب الآن',
  'Your applications run in your own AWS account or on your own server. They go on when CloudPilot does not.':
    'تطبيقاتك تعمل في حسابك على AWS أو على خادمك، وتستمر حتى لو توقف CloudPilot.',
  'Read {time}': 'آخر قراءة: {time}',
  Now: 'الآن',
  Parts: 'الأجزاء',
  Planned: 'مخطط له',
  'The last 90 days': 'آخر 90 يومًا',
  'Nothing was reported.': 'لم يُسجَّل شيء.',
  '{kind}, from {time}': '{kind}، من {time}',
  '{kind}, from {time} until {end}': '{kind}، من {time} إلى {end}',
  'This page could not ask the other parts': 'لم تستطع هذه الصفحة سؤال بقية الأجزاء',
  'So we cannot tell you what is wrong yet. Plans, approvals and logs cannot be reached; what runs is not touched. This page asks again by itself.':
    'لذلك لا نستطيع أن نخبرك بالمشكلة بعد. لا يمكن الوصول إلى الخطط والموافقات والسجلات، أما ما يعمل فلا يتأثر. وستسأل هذه الصفحة مرة أخرى تلقائيًا.',

  // guide
  'How to deploy a GitHub repository to your own AWS account or server with CloudPilot, and what to do when something fails.':
    'كيف تنشر مستودع GitHub على حسابك في AWS أو على خادمك باستخدام CloudPilot، وماذا تفعل إذا فشل شيء.',
  'From a repository to a running application, and what to do when something fails.':
    'من المستودع إلى تطبيق يعمل، وماذا تفعل إذا فشل شيء.',
  'All pages': 'كل الصفحات',
  'In English': 'بالإنجليزية',
  'This page is in English': 'هذه الصفحة بالإنجليزية',
  'We have not translated it yet. The names on the buttons are the same in both languages.':
    'لم نترجمها بعد. وأسماء الأزرار واحدة في اللغتين.',
  'Search the guide': 'ابحث في الدليل',
  'Ask a question, or paste an error code': 'اكتب سؤالًا، أو الصق رمز خطأ',
  Search: 'بحث',
  'Searching…': 'جارٍ البحث…',
  'The guide has nothing about this. Try other words.': 'لا يوجد في الدليل شيء عن هذا. جرّب كلمات أخرى.',
  Answers: 'الإجابات'
} as const
