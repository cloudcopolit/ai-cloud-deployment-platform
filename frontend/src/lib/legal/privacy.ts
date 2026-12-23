import { COMPANY, CONTACT, type LegalText } from './draft'

/**
 * Every statement describes what the software does. The times are the ones in
 * backend/app/jobs/housekeeping.py; change both together.
 */
export const PRIVACY: LegalText = {
  title: 'Privacy policy',
  summary: 'What CloudPilot knows about you, why, who else sees it, and how it goes away.',
  sections: [
    {
      anchor: 'who',
      heading: 'Who is responsible',
      text: `${COMPANY} runs CloudPilot and decides how the data of its users is handled. Write to ${CONTACT} with any question or request.

What your applications do with the data of your own customers is your responsibility. They run in your AWS account or on your server, and CloudPilot does not read their data.`
    },
    {
      anchor: 'account',
      heading: 'Your account',
      text: `When you sign in with GitHub, GitLab or Google we receive your identifier there, your name, e-mail address, picture, and GitHub login. GitHub and GitLab also say whether your account there has a second factor; people who manage your team can see that. We ask for nothing else, and the key we receive for that moment is not stored.

For every sign-in we keep when it was, when it was last used and when it ended, and only a fingerprint of the key in your browser.

If somebody invites you by e-mail address, we keep that address until 30 days after the invitation was used, was withdrawn or ended.`
    },
    {
      anchor: 'code',
      heading: 'Your code',
      text: `CloudPilot reads files of the repositories you connect, and never runs them on its own machines. The source is not stored. What stays is the report: technologies, names of files, names of settings without their values, and for each version the commit's id, message and author's name.

If you connect your GitLab account for a team, we keep its name and number and two keys that GitLab gives us, encrypted. With them CloudPilot reads the projects you choose, as far as you may read them yourself, and writes there only if you allow it. The keys and the name of the account are deleted when you disconnect it, leave the team or close your account.

To build your application, the source passes through CloudPilot on its way from GitHub or GitLab to your own AWS account or your own server. We keep no copy.`
    },
    {
      anchor: 'secrets',
      heading: 'Your secrets',
      text: `Values you mark as secret go to the secret store of your AWS account. For your own server they are encrypted for that server, so we hold only text that nobody but the server can read. We keep their names, not their values. Values you do not mark as secret are kept with the settings of the environment.

We never ask for passwords or access keys of AWS. You create a role that only CloudPilot can use, and you can delete it at any time.`
    },
    {
      anchor: 'infrastructure',
      heading: 'Your infrastructure',
      text: `We keep the number of your AWS account, the list of what CloudPilot created there, its settings and estimated price. For a server of yours: its name, address, operating system, size, and when it was last heard of.

Where your team turned alerts on, we open the application from outside once a minute and keep the last answer, and what was wrong and for how long.`
    },
    {
      anchor: 'messages',
      heading: 'Messages',
      text: `CloudPilot writes to you about your applications only if you or your team turned it on, and never to advertise. A message names the project and the environment and says what happened. If your team has a plan that costs something, its owners and the people who may pay get an e-mail about each invoice. The address of a Slack channel or a webhook is a key, so we keep it encrypted, and forget it when you remove the channel.`
    },
    {
      anchor: 'use',
      heading: 'What you do in CloudPilot',
      text: `The activity log of a team says who did what and when, with the internet address and browser it came from. It proves who approved a change, so its entries are never removed, and one that was altered would show.

Our servers also write a technical log of requests: address, page, time and result. It never contains cookies, keys or what you typed.

Staff of CloudPilot can see your team, its deployments and their errors when they help you or repair something. They cannot see your source, your secrets or your reports, and every look at your team is recorded.

They can open the pages of your team only while one of its owners allows it, for three days at most, and change nothing there. The owner gets an e-mail with the name and the reason of every visit.`
    },
    {
      anchor: 'ai',
      heading: 'Language models',
      text: `To understand an unusual project and to explain a design, CloudPilot sends short excerpts of configuration files and the facts it found to a language model. Anything that looks like a secret is removed first. We count how many words were sent, and do not keep them.

If an admin of your team turned the assistant on and you ask it something, your question goes to the model too, with what the assistant looked at to answer it: settings, deployments, alerts, metrics and passages of the guide. Lines of your application's log, which can hold data of your visitors, go there only from environments where an admin allowed that. What was looked at is deleted with the answer, after half an hour at the latest. The question and the answer stay for you alone.

The model is Claude, by Anthropic. Under its business terms Anthropic does not train models with this data and deletes it within 30 days, unless its rules were broken or a law demands otherwise. CloudPilot does not train models with your data either.

If an admin of your team allowed it, its members can connect assistants of other makers, like Claude or Cursor. Such an app sees what the person who connected it sees, never the values of secrets, and lines of logs only where an admin allowed that. What it reads goes to the company that makes it. You choose that company, and its own policy applies.

A model never decides anything: it cannot change your infrastructure, and a person of your team approves every plan.`
    },
    {
      anchor: 'cookies',
      heading: 'Cookies',
      text: `One cookie keeps you signed in: until you did nothing for an hour, and twelve hours at most. Another one protects signing in and lives for ten minutes. A third one remembers whether you read the site in English or Arabic. Your browser also remembers whether you prefer the light or the dark theme. There is no advertising, no tracking, and no analytics by others.`
    },
    {
      anchor: 'others',
      heading: 'Who else receives data',
      text: `- **Amazon Web Services** hosts CloudPilot, in Frankfurt, Germany.
- **GitHub** tells us who you are and gives us your repositories, within the limits you set there.
- **GitLab** does the same, if you sign in with it or connect your account.
- **Google** tells us who you are, if you sign in with it.
- **Anthropic** receives the excerpts and questions described above, in the United States.
- **[e-mail provider]** delivers our messages and sees your e-mail address and their text.
- **The makers of assistants** that members of your team connected receive what these read.
- **Slack**, or the service behind a webhook, receives the messages your team wants to have there.
- **[payment provider]** receives what is needed for a payment. We never see the number of your card.

We sell nothing to anybody. We hand data to authorities only when a law obliges us, and tell you unless it forbids that.`
    },
    {
      anchor: 'where',
      heading: 'Where the data is',
      text: `CloudPilot's database is in the European Union. The companies above work in the European Union and the United States, so data of users in Egypt leaves the country. [To be completed with the licence and permits of the Egyptian Personal Data Protection Center, and with the contracts that cover transfers from the European Union.]`
    },
    {
      anchor: 'how-long',
      heading: 'How long we keep it',
      text: `- Name, e-mail address, picture and login: until you close your account.
- Invitations: 30 days after they were used, withdrawn or ended.
- Sign-ins: 30 days after they ended.
- Messages about your applications: 30 days. Alerts: 180 days after they were over.
- Tokens of the command line, of which we only have a fingerprint: 90 days after they ended.
- Connected apps: 100 days after the connection ended.
- The keys of a connected GitLab account, and its name: until the connection ends.
- Counters that protect against floods of requests, by address: one day.
- Technical log of requests: 30 days.
- Lines of an application's log on its way from your server to the page you opened: five minutes at most. Logs and metrics otherwise stay where the application runs.
- How much a language model was used: 400 days.
- Questions to the assistant and its answers: 30 days, or until you delete them or close your account.
- Projects, designs, deployments and the list of visits by our support: 30 days after the team was closed.
- The activity log of a team, with the names of its projects and environments: it proves who approved what, and stays after the team was closed.
- Invoices, what they were calculated from, and payments: as long as tax law asks for them. [Number of years, to be completed by the accountant.]
- Copies for emergencies: 14 days longer than the original.`
    },
    {
      anchor: 'close',
      heading: 'Closing your account',
      text: `You can close your account yourself on the page [Your account](/account). Your name, e-mail address, picture and login are deleted at once and your sessions and tokens stop working. What you did stays in the log of your teams, as the act of a closed account.

If you were the only member of a team, it is closed too: CloudPilot loses its access to your AWS account and servers. Applications must be destroyed or detached first, because nobody could do it for you afterwards.

An owner can also close a team while others are in it. Everybody loses access at once.`
    },
    {
      anchor: 'rights',
      heading: 'Your rights',
      text: `You can ask what we know about you, have it corrected, moved or deleted, object to its use, and take back a consent. Write to ${CONTACT}; we answer within the time the law sets. You can also complain to the authority of your country: in Egypt the Personal Data Protection Center, in the European Union the authority where you live.`
    },
    {
      anchor: 'safety',
      heading: 'How it is protected',
      text: `Connections are encrypted, and so are the database and its copies. Every process of CloudPilot has only the keys it needs. If data is exposed in spite of that, we tell the authority and the people concerned within the time the law sets, and say what happened.`
    },
    {
      anchor: 'changes',
      heading: 'Changes',
      text: `We announce changes to this policy in CloudPilot before they apply, and keep the versions before.`
    }
  ]
}
