---
title: Billing, budgets and leaving
summary: What a plan costs and how it is counted, how to pay and set a budget, and how to go on without CloudPilot.
---

## Two bills

Your applications run in your own AWS account or on your own server. You pay AWS or your provider for that, directly. CloudPilot writes its own invoice for looking after them. Both stand on **Members and access**, **Billing**. Owners and people with the billing role change something there; admins read it.

If the page says that CloudPilot costs nothing yet, there are no plans and no invoices. The numbers of AWS and the budget are there all the same.

## What is counted

This is how much CloudPilot costs. Everything is counted by the day, in UTC:

- **A project** costs something from the day on which one of its environments runs. Analyzing and designing alone do not.
- **Environments** beyond those of the plan. Copies for pull requests are never counted.
- **A share of what AWS costs** for each environment that runs there. The share gets smaller as the costs grow, and one environment has an upper limit.
- **Each of your own servers** that is connected. It has no share, because there is no bill of AWS.
- **Analyses with AI** beyond the plan, and only if you allowed them.

Under **until now** you see each line and how it was counted. The invoice is made of the same lines.

## Where the costs of AWS come from

At first from the plans: they know the prices of AWS and not your traffic. CloudPilot can read once a day what its resources really cost. Turn it on for each AWS account under **What AWS really costs**. AWS charges you one cent for each time. Two things have to be right in AWS: the CloudPilot stack has its newest version, and the tag `cloudpilot:environment-id` is turned on under **Billing**, **Cost allocation tags**. The tag appears there about a day after the first deployment.

An invoice says for each line whether AWS counted it or a plan estimated it.

## Choose another plan

It counts from the same day. Going up opens everything of the new plan at once. A plan with less can only be chosen when no more than it holds runs: CloudPilot never stops an application because of a plan. Destroy what you do not need, or detach it.

A team keeps the prices it chose. New prices count only for whoever chooses the plan after that.

## When the analyses with AI are used up

Further analyses go on with rules alone. They cost nothing and say so on their page. Under **Limits you set** you can allow a number of further ones a month, paid one by one.

## Pay an invoice

It is written on the third day of the next month, and you have 14 days. Open it from the list. **Pay online** leads to the page of our payment provider; we never see the number of a card. For a bank transfer, write the number of the invoice on it. **Print or save as PDF** gives you a copy.

Owners and people with the billing role get an e-mail when an invoice is ready, three days before it is due, and when it is late. A Slack channel or a webhook can hear about it too.

## When an invoice is late

If you do not pay in time, new analyses and deployments wait. What runs keeps running, and you can still read everything and destroy environments. The moment the invoice is paid, everything works again. The days on which you could not work are not charged.

## Set a budget for AWS

Under **Limits you set** you write what everything together may cost at AWS in a month. We warn you when the month is on its way to 80 and to 100 percent of it, before AWS gets too expensive. If you want more than a warning, turn on that a plan above the budget cannot be approved. A plan that makes something cheaper always can.

## Detach an environment

This keeps an application running without CloudPilot. Everything of the environment stays as it is, and CloudPilot no longer looks after it: no deployments, no alerts, no costs here. Find it at the end of the environment's page. Afterwards the list of environments shows where its parts are: in AWS they have a tag, and the state of OpenTofu is in a bucket in your account. On a server the containers go on.

You can attach it again as long as its AWS account or server is connected. The next plan then compares what is there with what should be. An environment that sleeps has to run before you can detach it.

## Close the team

This deletes the team. An owner finds it at the end of **Members and access**. Everything that runs has to be destroyed or detached first, and every invoice paid. If the last days cost something, there is a last invoice.

Then everybody loses access at once. After 30 days we delete reports, designs, plans and settings. The invoices stay as long as the law asks for them, and the activity log stays, because it proves who approved what. In AWS, delete the CloudPilot stack yourself, unless something you detached still runs there: its roles need a policy of that stack.
