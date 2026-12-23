---
title: Team, roles and tokens
summary: Invite people, choose what they may do, and give programs access.
---

## Invite somebody

Open **Members and access**, enter an email address or a GitHub login, choose a role and make the link. Send the link to that person. It works once and for seven days, and only for the person it was made for.

## Roles

- **Owner**: everything, including the team itself and lifting a protection.
- **Admin**: everything except money and owners.
- **Developer**: analyze, design, ask for deployments, set variables.
- **Approver**: read, and approve plans.
- **Billing**: read projects, choose the plan, and pay invoices.
- **Viewer**: read.

A person can have another role in one project or one environment.

## Clients of an agency

If your team works for others, name them under **Members and access**, **Clients**. Then give each client its projects, and its AWS account or server.

- A place that belongs to one client takes only projects of that client. So nothing of one ends up in the account of another by mistake. A place that belongs to nobody takes all of them.
- Under **Invite somebody** you can choose a client. That person sees and does only what is in the client's projects, as developer, approver or viewer. They do not learn who else you work for. An approver of the client can approve its releases.
- **Report** shows a month: what runs, what changed and who approved it, how long something could not be reached, and what AWS cost. It is in English or Arabic, carries the name of your team, and can be printed. What you pay for CloudPilot is not in it.

## Hand a project over

**Handover sheet** on the page of a project lists what somebody needs who looks after it from now on: where the code is, where each environment runs, the names of its variables and secrets, and where every part is. The new people can go on with CloudPilot, or you detach the environments and they go on without it.

## API tokens

A token lets a program act in your name, with at most your rights and only the ones you tick. It is shown once. It ends on the day you choose, or when you revoke it, or when you leave the team.

## Let CloudPilot's support look

Nobody of CloudPilot can open your pages. If you ask us for help, an owner can allow it on **Members and access**, under **Let CloudPilot's support look**, for one hour, one day or three days.

Then our support can see what a viewer sees, for half an hour at a time. They cannot change anything. They never see the values of variables, lines of your logs or invoices, and of a restricted environment only its name and state. The owner who allowed it gets an e-mail with the name and the reason of each visit, and the list below the switch shows all of them. **End it now…** ends a visit that goes on as well.

## Audit log

Who changed this environment, who approved that deployment, and when? The audit log says who changed what, when and from where. Entries are chained, so a removed or changed one is found. Admins and owners can read and download it. What CloudPilot's staff did for your team is there too, with the reason.

## Where you are signed in

A session ends after an hour in which you did nothing, and twelve hours after you signed in in any case. If it ends while you work, the page keeps what you typed: sign in again in the small window, and go on. **Your account** has **Sign out everywhere…** for a device you lost; it ends every session at once.
