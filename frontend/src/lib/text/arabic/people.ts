/** Signing in, invitations and roles. */
export const PEOPLE = {
  'Sign in to CloudPilot': 'سجّل الدخول إلى CloudPilot',
  'An account that you have already says who you are. There is no password to remember.':
    'حساب لديك بالفعل يثبت من أنت، ولا توجد كلمة مرور تحفظها.',
  'After that you go on to the page you opened.': 'بعدها تكمل إلى الصفحة التي فتحتها.',
  'GitHub did not confirm who you are. Try again.': 'لم يؤكد GitHub هويتك. حاول مرة أخرى.',
  'Google did not confirm who you are. Try again.': 'لم يؤكد Google هويتك. حاول مرة أخرى.',
  'GitLab did not confirm who you are. Try again.': 'لم يؤكد GitLab هويتك. حاول مرة أخرى.',
  'Signing in with Google is not set up here.': 'تسجيل الدخول بحساب Google غير مفعّل هنا.',
  'Signing in with GitLab is not set up here.': 'تسجيل الدخول بحساب GitLab غير مفعّل هنا.',
  'Signing in did not work. Try again.': 'لم ينجح تسجيل الدخول. حاول مرة أخرى.',
  'Continue with GitHub': 'المتابعة بحساب GitHub',
  'Continue with GitLab': 'المتابعة بحساب GitLab',
  'Continue with Google': 'المتابعة بحساب Google',
  'By signing in you accept the {terms}. The {privacy} says what we keep, and for how long.':
    'بتسجيل الدخول توافق على {terms}. وتوضح {privacy} ما نحتفظ به ومدة الاحتفاظ به.',
  'terms of service': 'شروط الخدمة (بالإنجليزية)',
  'privacy policy': 'سياسة الخصوصية (بالإنجليزية)',
  'What CloudPilot can see': 'ما الذي يراه CloudPilot',
  'When you sign in now': 'عند تسجيل الدخول الآن',
  'Your name and picture': 'اسمك وصورتك',
  'Your e-mail address': 'بريدك الإلكتروني',
  'Later, when you connect your code': 'لاحقًا، عندما تربط كودك',
  'A step of its own: the GitHub App, for the repositories you choose, or your GitLab account.':
    'خطوة مستقلة: تطبيق GitHub App للمستودعات التي تختارها، أو حسابك في GitLab.',
  'Names, branches and commits of the repositories you choose':
    'الأسماء والفروع (branches) والـcommits في المستودعات التي تختارها',
  'The files in them, as text, to find out what they need': 'ملفاتها كنص، لنعرف ما تحتاجه',
  Never: 'لن يحدث أبدًا',
  'Writing to your code': 'الكتابة في كودك',
  'Private code that you may not read yourself': 'كود خاص لا يحق لك أنت قراءته',

  Invitation: 'دعوة',
  'This link holds no invitation': 'لا توجد دعوة في هذا الرابط',
  'Open the whole link you were sent, or ask for a new one.': 'افتح الرابط كاملًا كما وصلك، أو اطلب رابطًا جديدًا.',
  'You are invited to a team': 'أنت مدعو إلى فريق',
  'Sign in as the person who was invited to see it.': 'سجّل الدخول بحساب الشخص المدعو لترى الدعوة.',
  'Join {team}': 'انضم إلى {team}',
  '{inviter} invites {person} as {role}.': 'يدعو {inviter} {person} بدور {role}.',
  'You will see the projects of {client} and nothing else of the team.': 'سترى مشاريع {client}، ولا شيء غيرها من الفريق.',
  Somebody: 'أحد الأعضاء',
  'Join the team': 'انضم إلى الفريق',
  'Joining…': 'جارٍ الانضمام…',
  'You are signed in as somebody else': 'سجّلت الدخول بحساب شخص آخر',
  'This invitation is only for {person}. Sign out and sign in as that person, or ask for an invitation of your own.':
    'هذه الدعوة لـ{person} فقط. سجّل الخروج وادخل بذلك الحساب، أو اطلب دعوة باسمك.',

  Owner: 'المالك',
  'Everything, including other owners and invoices.': 'كل شيء، ومنه الملّاك الآخرون والفواتير.',
  Admin: 'المدير',
  'Environments, connections, members and approvals.': 'البيئات والاتصالات والأعضاء والموافقات.',
  Developer: 'المطوّر',
  'Analyzes code, designs, plans deployments and sets variables. Does not approve.':
    'يحلل الكود، ويصمم، ويخطط للنشر، ويضبط المتغيرات. لا يوافق.',
  Approver: 'الموافِق',
  'Sees everything and approves plans. Changes nothing else.': 'يرى كل شيء ويوافق على الخطط. ولا يغيّر شيئًا آخر.',
  Billing: 'الحسابات',
  'Sees projects and prices, and the invoices.': 'يرى المشاريع والأسعار والفواتير.',
  Viewer: 'المشاهد',
  'Only looks.': 'يشاهد فقط.'
} as const
