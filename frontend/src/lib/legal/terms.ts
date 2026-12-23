import { COMPANY, CONTACT, type LegalText } from './draft'

export const TERMS: LegalText = {
  title: 'Terms of service',
  summary: 'What CloudPilot does for you, what stays your decision, and what happens when something goes wrong.',
  sections: [
    {
      anchor: 'agreement',
      heading: 'The agreement',
      text: `These terms are between you and ${COMPANY}. If you use CloudPilot for a company, you confirm that you may agree for it, and "you" means the company.`
    },
    {
      anchor: 'service',
      heading: 'What CloudPilot does',
      text: `CloudPilot reads a repository you connect, proposes how to run it, shows the changes and an estimated price, and carries out what you approve, in your own AWS account or on your own server.

CloudPilot does not host your applications. They keep running when CloudPilot does not.`
    },
    {
      anchor: 'account',
      heading: 'Your account and your team',
      text: `Keep access to your GitHub, GitLab or Google account safe: whoever can sign in there can sign in here. An owner decides who is in the team and what each member may do, and is responsible for what they do.`
    },
    {
      anchor: 'approval',
      heading: 'You approve, and you are responsible for what you approve',
      text: `Nothing in your account or on your server changes without an approval by a person of your team, or by a rule that your team set. A plan lists every change; read it before you approve.

Proposals, reports and explanations are partly written by software that can be wrong, including language models. They are help for your decision, not advice you can rely on without checking.`
    },
    {
      anchor: 'aws',
      heading: 'Your AWS account and your servers',
      text: `You pay AWS directly, at its prices. Our prices for AWS are estimates; its bill is what counts. You give CloudPilot a role with limited rights, and may take it away at any time. CloudPilot then can no longer change or remove what it created, and you do it yourself.

You are responsible for the backups, the laws and the contracts that apply to your applications and their data. CloudPilot offers backups and warns when they are off.`
    },
    {
      anchor: 'your-content',
      heading: 'Your code stays yours',
      text: `You keep every right to your code, your data and the infrastructure files made for you, and may go on using those files without CloudPilot. You allow us to process your code only to provide the service to you.`
    },
    {
      anchor: 'rules',
      heading: 'What is not allowed',
      text: `- Breaking a law, or the rules of AWS, GitHub, GitLab or another service you connect.
- Running malware, phishing, attacks on others, mining of cryptocurrencies with accounts that are not yours, or content that harms children.
- Connecting repositories, accounts or servers you have no right to.
- Trying to reach the data of other customers, or testing the security of CloudPilot without our consent. Reports of weaknesses are welcome.
- Getting around the limits of your plan.`
    },
    {
      anchor: 'prices',
      heading: 'Prices and payment',
      text: `The price list in CloudPilot applies. Part of the price may follow what your applications cost at AWS; each invoice shows how it was calculated. Prices do not include taxes. You pay after the month, for the days you used it. An invoice is due 14 days after it was written.

If it is not paid until then, new work of your team waits until it is. Your applications go on running, and the days on which you could not work are not charged. What you paid too much stays as a credit, or we send it back. [Refunds beyond that, and the rights of consumers, to be completed by a lawyer.]

Your team keeps the prices it chose. If we ever have to raise them for you, we write to you at least 30 days before, and you may leave before that.`
    },
    {
      anchor: 'availability',
      heading: 'Availability and support',
      text: `We work to keep CloudPilot available, and do not promise that it always is, unless a separate contract says so. Parts of it may be switched off for a while to repair or protect something; your applications go on running.`
    },
    {
      anchor: 'pause',
      heading: 'When we pause a team',
      text: `We may stop new work of a team when these rules are broken, a payment is missing, or it endangers others. The team sees why. What runs keeps running, and you can still remove it. Except in an emergency we write to you first.`
    },
    {
      anchor: 'end',
      heading: 'Ending the agreement',
      text: `You can stop at any time by closing your team or your account. Destroy what CloudPilot created first, or detach it and keep it: it is in your account and yours to run. If the last days cost something, there is a last invoice. What we delete, and when, is in the [privacy policy](/privacy).

We may end the agreement with 60 days' notice, and at once after a serious breach.`
    },
    {
      anchor: 'liability',
      heading: 'Liability',
      text: `CloudPilot is provided as it is. [Limits of liability, as far as the law allows: a cap at the fees of the last twelve months, no liability for lost profit or data that a backup would have saved, and none of this for intent, gross negligence or harm to persons. To be written by a lawyer.]`
    },
    {
      anchor: 'law',
      heading: 'Law and changes',
      text: `[Law of Egypt and courts of Cairo, without taking away the protection that consumers have where they live. To be confirmed by a lawyer.]

We announce changes to these terms in CloudPilot at least 30 days before they apply. If you do not agree, you may leave before that. Questions: ${CONTACT}.`
    }
  ]
}
