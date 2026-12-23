/** Plans, what they cost and what they hold. */
export const PRICES = {
  'You pay AWS yourself, at their prices. CloudPilot counts the projects that run, by the day, and never stops an application because of an invoice.':
    'تدفع لشركة AWS بنفسك وبأسعارها. يحسب CloudPilot المشاريع التي تعمل باليوم، ولا يوقف تطبيقًا أبدًا بسبب فاتورة.',
  'You pay for what runs': 'تدفع مقابل ما يعمل',
  'What your applications cost goes from you to AWS, directly. CloudPilot charges for looking after them.':
    'تكلفة تطبيقاتك تذهب منك إلى AWS مباشرة. أما CloudPilot فأجره مقابل العناية بها.',
  'Nothing is charged yet': 'الخدمة بدون مقابل حتى الآن',
  'CloudPilot does not take money at the moment. These are the prices we plan. Nobody pays them without choosing a plan first.':
    'لا يأخذ CloudPilot أي مبلغ في الوقت الحالي. هذه هي الأسعار التي نخطط لها، ولن يدفعها أحد قبل أن يختار باقة.',
  Plans: 'الباقات',
  'For a month, without taxes': 'في الشهر، بدون ضرائب',
  'for one project': 'لمشروع واحد',
  'for each project': 'لكل مشروع',
  'for each project, from {count}': {
    two: 'لكل مشروع، ابتداءً من مشروعين',
    few: 'لكل مشروع، ابتداءً من {count} مشاريع',
    other: 'لكل مشروع، ابتداءً من {count} مشروعًا'
  },
  'What would it be for you?': 'كم ستدفع أنت؟',
  'Counted the same way as an invoice, for a month of 30 days.': 'محسوبة بطريقة الفاتورة نفسها، لشهر من 30 يومًا.',
  'What does not change': 'ما لا يتغيّر',
  'You pay AWS yourself': 'تدفع لشركة AWS بنفسك',
  'Everything runs in your own account, at the prices of AWS, with your credits and discounts. We never resell it.':
    'كل شيء يعمل في حسابك أنت، بأسعار AWS، مع أرصدتك وخصوماتك. لا نعيد بيعه أبدًا.',
  'Counted by the day': 'محسوبة باليوم',
  'A project counts from the day something of it runs. Looking at a repository and its design does not begin one.':
    'يُحسب المشروع من اليوم الذي يعمل فيه شيء منه. تحليل المستودع وتصميمه لا يبدآن الحساب.',
  'An invoice stops nothing that runs': 'الفاتورة لا توقف ما يعمل',
  'You have 14 days to pay. After that new deployments wait, and your applications go on as before.':
    'لديك 14 يومًا للدفع. بعدها تنتظر عمليات النشر الجديدة، وتستمر تطبيقاتك كما كانت.',
  'You can leave with everything': 'يمكنك المغادرة بكل شيء',
  'Detach an environment, and it goes on in your account without CloudPilot. We no longer charge for it.':
    'افصل أي بيئة، فتستمر في حسابك من دون CloudPilot، ولا نحاسبك عليها بعد ذلك.',
  'How each line of an invoice is counted': 'كيف يُحسب كل بند في الفاتورة',

  // parts of a plan
  Projects: 'المشاريع',
  Environments: 'البيئات',
  'Your own servers': 'خوادمك الخاصة',
  'Analyses with AI': 'التحليل بالذكاء الاصطناعي',
  '1 project': 'مشروع واحد',
  '{count} projects': { two: 'مشروعان', few: '{count} مشاريع', other: '{count} مشروعًا' },
  '1 environment': 'بيئة واحدة',
  '{count} environments': { two: 'بيئتان', few: '{count} بيئات', other: '{count} بيئة' },
  '{environments}, no production': '{environments}، بدون بيئة إنتاج',
  '{price} for each that runs': '{price} لكل مشروع يعمل',
  '{price} for each that runs, at least {count}': {
    two: '{price} لكل مشروع يعمل، بحد أدنى مشروعان',
    few: '{price} لكل مشروع يعمل، بحد أدنى {count} مشاريع',
    other: '{price} لكل مشروع يعمل، بحد أدنى {count} مشروعًا'
  },
  'Production and {count} more in each project, each one more {price}': {
    one: 'بيئة الإنتاج وبيئة أخرى في كل مشروع، وكل بيئة إضافية {price}',
    two: 'بيئة الإنتاج وبيئتان أخريان في كل مشروع، وكل بيئة إضافية {price}',
    other: 'بيئة الإنتاج و{count} بيئات أخرى في كل مشروع، وكل بيئة إضافية {price}'
  },
  '{share} of what your applications cost there': '{share} من تكلفة تطبيقاتك هناك',
  '{share} of what your applications cost there, never more than {limit} for one environment':
    '{share} من تكلفة تطبيقاتك هناك، وبحد أقصى {limit} للبيئة الواحدة',
  '{percent} above': 'و{percent} لما فوق ذلك',
  '{percent} up to {limit}': '{percent} حتى {limit}',
  '{percent} of the first {limit}': '{percent} من أول {limit}',
  'No share': 'بدون نسبة',
  '{price} for each': '{price} لكل خادم',
  Included: 'ضمن الباقة',
  '{count} a month': { two: 'تحليلان في الشهر', few: '{count} تحليلات في الشهر', other: '{count} تحليلًا في الشهر' },
  '{count} a month for each project': {
    two: 'تحليلان في الشهر لكل مشروع',
    few: '{count} تحليلات في الشهر لكل مشروع',
    other: '{count} تحليلًا في الشهر لكل مشروع'
  },

  // the calculator
  'Projects that run': 'المشاريع التي تعمل',
  'Environments in each': 'البيئات في كل مشروع',
  'Copies for pull requests do not count.': 'النسخ الخاصة بطلبات الدمج (pull requests) لا تُحسب.',
  'What AWS costs, in dollars a month': 'تكلفة AWS بالدولار في الشهر',
  'Of all of them together. You see it before you deploy.': 'لها كلها معًا. تراها قبل أن تنشر.',
  'Connected with the agent.': 'المتصلة عن طريق برنامج CloudPilot.',
  'Fill in every number to see the new amounts.': 'املأ كل الأرقام لترى المبالغ الجديدة.',
  'What each plan costs a month for these numbers': 'تكلفة كل باقة في الشهر لهذه الأرقام',
  'A month': 'في الشهر',
  'CloudPilot, together': 'CloudPilot، المجموع',
  'Too small': 'لا تكفي',
  '{plans} does not hold so many.': 'الباقة {plans} لا تتسع لهذا العدد.',
  '{plans} do not hold so many.': 'الباقات {plans} لا تتسع لهذا العدد.',
  'What you pay to AWS comes on top, on their own bill. Taxes are not in it.':
    'ما تدفعه لشركة AWS يضاف إلى ذلك في فاتورتها هي. والضرائب غير محسوبة.'
} as const
