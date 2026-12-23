# 32 · Threat model

> Who could want to hurt CloudPilot or its customers, how, what stops them, and what is left. Reviewed on 2026-12-23 against the code of batch 4. The rules that follow from it are in [08](08-security.md).

## 1. What is worth protecting, most valuable first

| | What | Why |
|---|---|---|
| A1 | The way into customers' AWS accounts: the platform role together with the external ids | Opens every connected account, within the limits of its boundary |
| A2 | The key customers' servers obey (`AGENT_SIGNING_KEY`) | Starts containers on every connected server |
| A3 | Approvals, and the log that proves them | Without them nobody can say who changed what |
| A4 | Customers' secrets on their way to their store | Open their databases and other services |
| A5 | Source code while it passes through | Business secrets, and sometimes secrets by mistake |
| A6 | Our database: teams, reports, resource lists | A map of every customer |
| A7 | Our own pipeline and images | Whoever changes them gets A1 to A6 |

## 2. Who might attack

A stranger on the internet · a customer who wants to see another customer · a member with few rights · the author of a repository that somebody else connects · whoever took over a customer's server · somebody who stole a session, a token or a GitHub account · one of our own staff, or whoever has their account · a dependency we use · a language model that was talked into something by a file it read.

## 3. Where trust changes

```mermaid
flowchart LR
    subgraph Outside
        u([Browser, command line])
        gh[GitHub]
        repo[/A repository: hostile until parsed/]
        llm[Language model]
        srv[Customer's server]
    end
    subgraph Platform[Our network]
        web[Site and API]
        ops[Console]
        db[(Database)]
        wk[Worker: internet, no AWS]
        rn[Runner: AWS, no internet, signing key]
    end
    subgraph Customer[Customer's AWS account]
        role[Role with a boundary]
        cb[CodeBuild: runs their code]
        app[Their application]
    end
    u -- B1 --> web
    st([Staff]) -- B2 --> ops
    gh -- B3 --> web
    repo -- B3 --> wk
    wk -- B4 --> llm
    web & wk & rn & ops -- B5 --> db
    rn -- B6 --> role --> cb --> app
    srv -- B7 --> web
    apps([Assistants of other makers]) -- B13 --> web
    dev([Developers, dependencies]) -- B8 --> Platform
```

## 4. What could happen, and what stops it

### B1 · People, browsers and tokens

| Threat | What stops it | What is left |
|---|---|---|
| Reading another team's data by guessing ids | Every query goes through the caller's membership; other teams' objects answer 404. A test calls every route with a read-only token | A second lock in the database shows a person's request only rows of their teams ([ADR-081](12-decisions-adr.md)). It does not count for work without a person: webhooks, workers |
| A page of another site acts in the name of a visitor | `SameSite` cookie, and the origin is checked on every change | — |
| A stolen session | A random key in an `HttpOnly` cookie, of which the database holds only the hash. It ends after an hour without activity and after twelve in any case, at once with "Sign out everywhere", and with the account (ADR-065) | Whoever has it can act until then; nobody is told about a sign-in from a new place |
| A stolen token of the command line | One team, chosen rights, an end, only a hash is stored; it cannot invite, create tokens or close the account | Whoever has it can use it until it is revoked; no alert for a new address |
| A member approves what they asked for | Two people as an option of the environment, checked in the service | It is an option, off by default |
| Script in a page | React escapes everything, the guide's Markdown knows no HTML, no framing by others. The site and the console run only scripts with a nonce that is new for every page (ADR-065); a planted script is part of the browser tests | Styles are allowed inline |
| Floods, huge requests | Firewall per address, limits per address and team, 2 MB for a request, no more requests than database connections | A distributed flood costs money: budget alarm |
| Somebody else signs in as a person | GitHub, GitLab or Google decide who it is; the development sign-ins do not exist in production (tests) | We depend on the customer's GitHub account. Its second factor is shown to who manages the team, and an environment can demand it for approving ([ADR-080](12-decisions-adr.md)): an option, off by default |

### B2 · Staff

| Threat | What stops it | What is left |
|---|---|---|
| A staff account is taken over | Member of our GitHub organization with a second factor *and* on our own list, listed networks only, 60 minutes without use, refunds and rights need a second person | Pausing teams and turning parts off is possible for one person |
| Somebody of the staff looks at a customer's pages | Only while an owner of the team allows it, half an hour at a time; the console's database role cannot write a consent. The address opens once within a minute and its key reaches no log. Nothing but `GET` is answered, in one place, and a test walks every route. Values, log lines, invoices and restricted environments stay closed. The owner gets a mail with name and reason ([ADR-075](12-decisions-adr.md)) | An owner who leaves it open for three days |
| Staff look at what is not their business | The database role of the console cannot read secrets, reports, plans or build output, and cannot write an approval; every look is in the customer's own log | The administrator of the AWS account can read the database |

### B3 · Repositories, GitHub and GitLab

| Threat | What stops it | What is left |
|---|---|---|
| Code of a repository runs on our machines | It is only read as text. Builds happen in the customer's account or on their server | — |
| Files that exhaust or escape: huge archives, links, `..` | Limits on count, size and time; paths are checked; no `git` on our side | — |
| A file tells the model what to answer | Facts come from rules first; the model has no tools, answers in a fixed form, and what it says is checked against the files | A wrong recommendation that a person approves |
| Somebody connects a private repository of somebody else, by its name | GitHub is asked whether this person may read it; without that the App's key is not used, and the answer is the one for a repository that does not exist ([ADR-082](12-decisions-adr.md)) | Who lost the right at GitHub keeps what they connected |
| A forged push | Signature of GitHub over the body, constant-time comparison, only registered branches | — |
| Somebody makes another person connect their GitLab account to a team that is not theirs | What travels through GitLab is sealed, names the person who started, and lives for ten minutes; PKCE binds the code to it | — |
| The database leaks | Tokens of GitLab accounts are sealed with a key that only the API and the worker have, each for its own row | With both, they open what those people can read, and for those who allowed it, write |
| Our GitHub App's key leaks | Only the API and the worker receive it; it opens contents to read, nothing to write | It would open the source of every connected repository until rotated |

### B4 · Language models

| Threat | What stops it | What is left |
|---|---|---|
| Secrets or code leave with a prompt | Short excerpts, anything that looks like a secret is removed, nothing of the prompt is stored | Redaction works by patterns: an unusual secret may pass |
| The model causes a change | It cannot call anything. Plans are made by code, checked by code, approved by a person | — |
| Its cost runs away | Limits per job and team, a switch for the whole platform, an alarm | — |

### B5 · The database

| Threat | What stops it | What is left |
|---|---|---|
| Somebody reads it | Private network, encrypted; tokens and invitations are hashes; secrets of AWS environments are not in it, those of servers are encrypted for the server | Reports, resource lists and external ids are readable |
| Somebody changes the log | Append-only by trigger, and each entry holds the hash of the one before | A database administrator can remove the trigger. A broken chain shows it, and a cut end or a chain written anew shows against the daily seal in a bucket that nobody can change ([ADR-074](12-decisions-adr.md)); entries since the last seal are not covered |
| It is lost | Standby in a second zone, 14 days of every second, deletion protection | A restore has never been practised (R1) |

### B6 · Customers' AWS accounts

| Threat | What stops it | What is left |
|---|---|---|
| Somebody makes us work in a foreign account | External id of 256 bits made by us, and we test that the role refuses without it | — |
| A plan does more than was approved | The hash of the plan file is approved and compared before it is applied; code refuses forbidden resources before a person sees the plan | — |
| Our role is used for something else | A boundary that the role cannot change, only tagged resources, one session for each job with its name in the customer's CloudTrail | Inside the boundary it can delete what we created |
| **The runner is taken over** | See section 5 | |
| The runner is used to carry data out | Its proxy knows the services of the role by name, and buckets only with the names we give them; a machine, a load balancer or an API that somebody has at AWS is refused. A test derives the list from the role | A service on the list, used with an AWS account of their own (R14) |
| A build breaks out | CodeBuild runs in the customer's account with a role that reads one folder and writes one image | It is their code and their account |

### B7 · Customers' servers

| Threat | What stops it | What is left |
|---|---|---|
| Orders from somebody else | Every order is signed with a key in AWS KMS that only the runner may use and nobody can read, names one server, ends after an hour, and is carried out once. The key can be changed: the old one names the new one ([ADR-079](12-decisions-adr.md)) | Whoever controls the runner can sign as long as they do |
| Our API is taken over and sends orders | It has no key: it can withhold orders, not write them | — |
| Somebody finds the port between the servers of an environment | TLS 1.3 with certificates on both sides, signed with the keys the approved plan names; it leads to this environment's database, cache and release, and to nothing else of the server | A flood of connections costs the main server its processor; the firewall in front of it can name the others |
| Somebody controls one of several servers | It has what the application has: the values of the secrets and a way to the database. It is nobody in other environments, and taking it out of the plan hangs up on it | Until the next deployment it stays connected; change the secrets as well |
| A server lies | It can only lie about itself; its reports are data, limited in size | — |
| A name of a customer leads our health check into our network | Resolved once, public addresses only, connected to that address | — |
| The agent's program is exchanged | A release has one signed list with its version. The installer checks it before it unpacks, the agent before it updates itself with the key it was built with ([ADR-079](12-decisions-adr.md)) | The first installation trusts the address of CloudPilot that shows the command |
| Whoever holds the API reads logs through the agent | The agent answers only about applications of CloudPilot, 500 lines at a time; each environment is asked with the rights of a person | A taken-over API can read logs it asks for, as it could on AWS. It still cannot change anything |
| Answers of a server are read by somebody else | Only the person who asked can collect one, once; the table is in no backup and rows live for five minutes | None known |

### B8 · Our own pipeline

| Threat | What stops it | What is left |
|---|---|---|
| A dependency turns hostile | Versions and images are pinned, actions by commit; audits on every change and each week | We do not read new versions; `orjson` has an open advisory (R9) |
| Somebody releases without us | GitHub's identity instead of keys, one repository, one environment with reviewers, the approved plan is the applied one; the pipeline can make no role outside a boundary | Whoever can approve in GitHub can release |
| A secret in the repository | Scans of every commit | Keys that were pasted elsewhere before must be rotated (R10) |

### B9 · Alerts and messages

| Threat | What stops it | What is left |
|---|---|---|
| A webhook address leads into our own network | Only public addresses are called, checked at the moment of the connection; answers cannot send us elsewhere | — |
| Somebody forges an alarm of AWS | Amazon's signature over the message, its certificate only from Amazon's own host, an age limit, and the topic has to belong to that customer's account | — |
| The database leaks the addresses of channels, which are keys | They are sealed with a key that is not in the database, and bound to their channel | Whoever has that key and the database can post into customers' Slack channels |
| A message reaches somebody who left | The right to see the environment is checked again when a message is sent | A Slack channel has its own members |

### B10 · The assistant

| Threat | What stops it | What is left |
|---|---|---|
| A stranger writes orders for the model into a log or an address | The model can only fill in a form: a look stays in the environment that was asked about, a suggestion becomes a plan that a person approves. Data stands between marks that change with every request | An answer that is wrong. It names what it rests on |
| An answer leads somebody to a harmful page | Addresses, links and tags are taken out; the only links go to our own guide | An address that is spelled in words |
| Somebody learns through it what they may not see | Each look runs in a request of that person, with the rights of that moment; a question belongs to the person who asked | — |
| Log lines with data of visitors reach a language model | Off for every environment until an admin allows it; what looks like a secret is removed first | Names and addresses in lines an admin allowed |
| Questions cost more than they bring | So many a day for a team, one at a time for a person, five rounds, and a switch for staff | — |

### B11 · Pull requests and pipelines

| Threat | What stops it | What is left |
|---|---|---|
| A stranger opens a pull request to run code in a customer's account | A fork never gets a copy, whatever the rule says | Somebody who may push to the repository can run code in a copy |
| Code in a copy reads secrets of a real environment | A copy gets no secret values unless an admin allows it, and the page says what that means | Where it was allowed, whoever may push to a branch can read them |
| Copies fill the account or the bill | So many at a time, a budget for each, an end some days after the last push, and a comparison that finds what an event missed | An account whose role was removed keeps its copies until it is connected again |
| Somebody forges the token of a pipeline, or uses one that was made for another service | The keys of GitHub or GitLab, each for its own tokens, one algorithm, our own address as the audience, minutes to live | A stolen token of a job, for its few minutes, for one environment |
| A new repository takes over the name of a trusted one | GitHub's number of the repository counts, not its name | — |
| A pipeline does more than deploy | Its key sees and deploys in one environment, for an hour, with the rights of the person who allowed it, and stops with the trust | A plan that the rule lets through without a person |

### B12 · Money

| Threat | What stops it | What is left |
|---|---|---|
| Somebody makes up that an invoice was paid | Only messages with the payment provider's HMAC count, matched by the provider's order, with our amount and currency; what a browser says decides nothing | Whoever has the HMAC secret. It is in the API only, and rotated at the provider |
| The same message comes again, or a customer pays twice | A message is stored once; money that came twice becomes a credit | — |
| Somebody of the staff gives money away | Two people above $100, added up for a payment and for 30 days of credits; the worker checks it before it sends; every step is in both logs with a reason | Two people together |
| An invoice is changed afterwards | A trigger refuses it; it can be counted again from the days of use | An administrator of the database who removes the trigger |
| Prices change behind a customer's back | A team keeps its version; publishing takes two people; choosing a plan names the version that was shown | — |
| Somebody learns what a team pays | Owners, admins and the billing role; mails go only to those who may pay | — |
| Reading costs shows more than ours | Off until an admin turns it on for one account; the question asks for our tag only | The role could ask AWS for all costs of the account |

### B13 · Assistants of other makers

| Threat | What stops it | What is left |
|---|---|---|
| A line in a log, or a name, talks somebody's assistant into a harmful call | No tool approves, destroys or reads a value. The worst it can do is save settings and make a plan, where the app may; both wait for a person, and the log names the app | A plan that a person approves without reading |
| An app gives itself another name | The page of consent says that nobody checked the name, or shows the address of the app's own page, and where the key goes. Allowing needs a click on our page, which nobody can frame | Somebody who allows what they did not start |
| A code or a key is caught on its way | PKCE; the way back is compared with what the app registered, and to a program only on the same computer; a code lives a minute and works once; a used key that comes back ends the connection | A key taken from the person's computer, for an hour |
| A key is used elsewhere | It opens `/mcp` only, one team, two rights | — |
| We are sent to an address in our own network, by an app that has a page about itself | The guard of B9: public addresses only, checked at the connection, no detours, small and quick answers | — |
| Data goes to a company we do not know | Off until an admin allows it; log lines only where an admin allowed a model to read them; what looks like a secret is removed | The customer chooses that company |
| Somebody leaves the team | Every connection of theirs ends with the membership, the account or the team | — |

### B14 · Clients inside one team

| Threat | What stops it | What is left |
|---|---|---|
| Somebody of one client looks at another client of the same agency | One function decides about every right and knows the client; PostgreSQL has the same rule for projects and all that is in them. A test walks every route with the ids of another client and looks for a word of them in the answers | A place that belongs to no client, for example a server of the agency, shows its name to the project that runs on it |
| An application of one client lands in the account of another | A place of a client takes only projects of that client; the database refuses a client of another team | A project that was given to the wrong client by hand |
| A person of a client gets the whole team | No click does that, only a new invitation, and it is in the audit log | — |
| A report that was printed goes around | It holds names and web addresses of environments, what changed, who approved, and what AWS cost. No values, nothing of other clients | Paper cannot be taken back |
| One team keeps everybody else waiting | Turns: whoever had least goes first, three at a time ([ADR-087](12-decisions-adr.md)) | Many new teams at once; signing up needs an account at a code host |

## 5. Three bad days

**Somebody controls the runner.** They have one job's session in one customer's account, and with the database and the platform role they can open the others; with the signing key they can order servers. This is the worst case, and the reason the runner is alone: no internet but the AWS services it has a use for, no code of customers, a fresh container for every job, no login. The key for servers cannot be copied: once they are out, they sign nothing. What would help next: an alarm when accounts are opened that have no job.
*What to do:* turn off deployments and servers in the console, delete the platform role's policy (every account is closed at once), then put a new key in front of the old one (runbook of `cloudpilot-infrastructure`) and take the old one away as soon as the servers moved.

**Somebody reads the database.** They know every customer's resources and external ids, but the ids open nothing without the platform role, and there are no secrets to use. *What to do:* tell the customers and the authority within the time the law sets, make new external ids.

**Somebody has a customer's GitHub account.** They can sign in and approve, within that person's rights. A second person for production stops them there. *What to do:* an owner removes the member, which ends their tokens at once.

## 6. What is left to do

| # | Risk | What to do | When |
|---|---|---|---|
| R1 | A restore was never practised | The steps are in the RUNBOOK; do it on the first real platform | Before the first paying customer |
| R9 | `orjson` 3.13.0 has an advisory | Decision of the owner: accept until fixed, or do without LangGraph | Now |
| R10 | Keys were pasted into a chat | Rotate them | Now |
| R11 | Nobody outside the team has looked | A penetration test and a review of the onboarding role | Before general availability |
| R13 | A stolen session can approve until it ends | A passkey for approvals, as an option of the environment | After v1.1 |
| R14 | Whoever controls the runner can carry data out through a service on its list, with an AWS account of their own | A proxy that knows which accounts are connected | With the penetration test |

## 7. When this changes

A new process, a new way in, a new kind of credential, or a new place where customers' data goes: change the picture and the table in the same pull request. Otherwise read it again at the end of every batch.
