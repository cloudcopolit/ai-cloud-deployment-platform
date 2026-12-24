/** Texts that the API, or a name in it, says in English on the signed-in pages (`t.known`). */
export const FROM_THE_API_INSIDE = {
  // rules of a plan (backend/app/deploy/policy.py, backend/app/servers)
  'Only the resource types this stack is made of.': 'لا توجد إلا أنواع الموارد التي يتكون منها هذا البناء.',
  'Nothing in the network accepts connections from the internet.': 'لا شيء في الشبكة يقبل اتصالات من الإنترنت.',
  'Visitors use HTTPS and only the listed addresses get in.': 'يستخدم الزوار HTTPS، ولا تدخل إلا العناوين المحددة.',
  'Visitors use HTTPS, open to everyone.': 'يستخدم الزوار HTTPS، والدخول متاح للجميع.',
  'The database and the public address stay.': 'تبقى قاعدة البيانات والعنوان العام.',
  'Databases, caches, folders and buckets are encrypted and closed to the internet.':
    'قواعد البيانات والذاكرة المؤقتة والمجلدات وحاويات الملفات مشفّرة ومغلقة أمام الإنترنت.',
  'IAM policies name exact actions and resources.': 'تحدد سياسات IAM الإجراءات والموارد بالضبط.',
  "Every resource carries the environment's tag.": 'يحمل كل مورد علامة البيئة.',
  'Every secret is sealed for this server only.': 'كل سر مختوم لهذا الخادم وحده.',
  'Docker is missing and will be installed first.': 'Docker غير موجود وسيُثبَّت أولًا.',
  'Not allowed': 'غير مسموح',
  'Accepts an address range': 'يقبل نطاقًا من العناوين',
  Problems: 'مشكلات',
  'Would be deleted or replaced': 'سيُحذف أو يُستبدل',
  'Not private or not encrypted': 'غير خاص أو غير مشفّر',
  'Wildcards in': 'صلاحيات مفتوحة في',
  'Missing the tag': 'من دون العلامة',

  // what happened (backend, audit log of a deployment)
  'Deployment requested': 'طُلب النشر',
  Built: 'تم البناء',
  'Plan created': 'أُعدّت الخطة',
  'Plan blocked': 'مُنعت الخطة',
  'Deployment approved': 'تمت الموافقة على النشر',
  'Deployment rejected': 'رُفض النشر',
  'Approval refused hash mismatch': 'رُفضت الموافقة لأن الخطة تغيّرت',
  'Apply requested': 'طُلب التنفيذ',
  'Apply started': 'بدأ التنفيذ',
  'Apply succeeded': 'نجح التنفيذ',
  'Deployment succeeded': 'نجح النشر',
  'Deployment failed': 'فشل النشر',
  'Deployment cancelled': 'أُلغي النشر',
  'Destroy requested': 'طُلب الحذف',
  'Destroy started': 'بدأ الحذف',
  'Destroy failed': 'فشل الحذف',

  // phases of a build, states of a step
  queued: 'في الانتظار',
  running: 'يعمل',
  success: 'نجحت',
  failed: 'فشلت',
  skipped: 'متجاوزة',
  provisioning: 'تجهيز المكان',
  install: 'التثبيت',
  'pre build': 'قبل البناء',
  build: 'البناء',
  'post build': 'بعد البناء',
  finalizing: 'الإنهاء',

  // names of parts of a design
  'Internal balancer': 'موازن داخلي',
  Bucket: 'حاوية ملفات',
  'Private names': 'أسماء داخلية',
  'Background worker': 'عامل في الخلفية',
  'Data in a container': 'بيانات في حاوية',
  'Runs before a release': 'يعمل قبل الإصدار',
  'Static site': 'موقع ثابت'
} as const
