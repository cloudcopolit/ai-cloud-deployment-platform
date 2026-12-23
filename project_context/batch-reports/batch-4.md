# Batch 4 report: scale and reach

Base: end of batch 3 (`a8c6805`) → head: the commit that adds this file · Branch `feat/batch-4`, pull request #105 · Written 2026-12-23

## 1. Summary

Batch 4 opens CloudPilot to people it could not serve before. Whoever works with Claude Code or Cursor asks about an application there and gets a plan, which a person still approves on our page. Teams at GitLab can use everything that teams at GitHub can. An application that outgrows one server runs on up to five, and a new version reaches all of them or none. Visitors read about us, sign in and learn the first steps in Arabic. An agency keeps thirty clients apart in one team, lets a client look and approve, and prints a report each month. Below that, the points of the threat model that waited for this batch are done, and a hole with private repositories, found on the way, is closed.

**Gates:** all checks pass except two that wait for the owner: the audit of dependencies (`orjson`, since batch 1), and one finding of the static analysis that AWS makes impossible to satisfy (section 9, point 4). **As in every batch so far, nothing here has met the real thing:** no real GitLab, no two real servers, no assistant from outside, no AWS account. Section 3 says what stood in.

## 2. Before → after

| Area | Before | Now | Why it matters |
|---|---|---|---|
| Asking about an application | Only on our pages | Also from an assistant that a developer uses anyway: eleven tools over MCP, ten look, one makes a plan. None approves | All competitors we looked at in batch 3 have an MCP server |
| Signing in an app | – | OAuth in the browser, two separate rights, a key of one hour that opens one address | Nothing is pasted |
| The key that servers obey | Text in the runner's environment; changing it meant joining every server again | In AWS KMS, nobody can read it; a key names the next one and servers follow | The most valuable secret we had |
| Programs for servers | A checksum from the same place as the program | A signed list with its version; installer and agent check it, older versions are refused | |
| Approving with a stolen GitHub account | Possible | An environment can ask for a second factor. Off by default | |
| A forgotten filter in a query | Would show a customer the data of another | PostgreSQL has the same rule and shows nothing | Hundreds of queries, one mistake is enough |
| **Private repositories** | **Whoever knew the name of a customer's private repository could connect it to a project of their own, as soon as our GitHub App was installed there** | A person shows at GitHub that they may read it; only then our App's key is used | A hole since the first version. Nobody but us had used the platform ([ADR-082](../12-decisions-adr.md)) |
| Where code can live | GitHub | GitHub and GitLab: sign-in, repositories, pushes, checks, merge requests with copies, deployments on their page, GitLab CI without a stored key | |
| An application on a customer's server | One copy on one machine | Several copies, copies that follow the load, up to five machines, one approval, one version | A reboot of one machine was everybody's problem |
| Images we do not build | One registry; when it refused, a deployment failed | A second registry, the same bytes by their digest | Our own pipeline ran into the limit |
| Language | English | Public pages, status, sign-in, invitations and nine of 18 guide pages in Arabic, right to left, at addresses of their own | First customers are in Egypt |
| Agencies | One team where everybody saw everything, or a team for each client | Clients inside a team: projects, AWS accounts, servers and people of one never mix with another | The buyers we aim at first |
| What an agency shows its client | – | A report for each month and a handover sheet for each project, English or Arabic, to be printed | |
| Waiting | The oldest first: fifty analyses of one team held up everybody | Whoever had least goes first, three of a kind at once for a team | |

**Repaired on the way, found by using it:** invited people from outside the team got "This invitation is not valid any more" (since the rule in PostgreSQL) · "Leave the team" worked and said that it had not · a refusal by GitHub or GitLab looked like the end of the person's own session · support's link to a customer's pages led to the wrong address when both ran in Compose · the audit log, opened right after a change, did not show that change until the page was loaded again · settings for the turns were not passed on by Compose.

**Repaired because the pipeline said so:** the static analysis of our own code had three findings. A token of a pipeline was read before it was checked, only to see which host it names; now the key that signed it decides, and GitHub being away no longer stops the pipelines of GitLab. The keys for servers and programs were P-256 and are P-384, which cost nothing because nothing has been signed for a customer yet. The third is in section 9.

## 3. Current state

| | After batch 3 | Now |
|---|---|---|
| Backend | 769 tests, 96.2% | **991 tests, 96%**, 386 files type-checked |
| AI | 459 tests | 459 tests, 87% |
| Frontend | 156 unit, 52 browser tests | **201 unit, 60 browser tests, all 60 in one run** (on GitHub 52; the other 8 need the page that shows the components, which is not in the product) |
| Agent and command line (Go) | 23 test functions | **32**, among them two Docker daemons on one machine and the race detector |
| Infrastructure | 23 `tofu test` runs | 24 |
| Decisions written down | ADR-077 | **ADR-088** |
| Change | – | 428 files, +23,000 / −1,800 lines; a quarter of the new lines are tests |
| AWS cost of the tests | $0 | $0 |

What was real in the tests, and what was not:

| Part | Tried with | Not tried |
|---|---|---|
| MCP | The official clients in TypeScript (in the browser suite, with two versions of the protocol) and in Python | **Claude, Cursor or ChatGPT**: they need a public address |
| Keys and signed releases | Signing and changing keys with keys of the same kind; the real installer in a real shell, with folders and downloads that the test made up | The two keys in KMS, a first release |
| Rules in PostgreSQL | A test that asks each table as another team; 300,000 deployments of 2,000 teams for the speed (0.2 to 0.3 ms more for a query) | Customers |
| GitLab | A stand-in written after its documentation, in API and browser tests | **The real GitLab** |
| Several servers | Two real Docker daemons: a change of version without a failed request, a version that fails on the second server, a server that dies | **Two real providers**: their firewalls, their latency, their clocks |
| Copies that follow the load | Real containers that start and stop on a real Docker, with a load that the test made up | An application that is really busy |
| Arabic | Every public page in both languages, light and dark, on a phone and a desktop; a search for English that was left over | **A second person who reads it** |
| Clients | A walk through every route with the ids of another client; a browser walk of an agency and its client | An agency |

| Gate from the roadmap | Result |
|---|---|
| GitLab | **PASS** with a stand-in, **OPEN** with the real one |
| Replicas, copies under load, several servers | **PASS** on one machine, **OPEN** between two |
| Servers that are bought and given back with the load | **NOT BUILT**: needs an account at a provider |
| MCP server that reads and proposes | **PASS**, **OPEN** from a public address |
| Fairness between teams | **PASS** |
| Arabic, right to left | **PASS** for the pages before the sign-in and half of the guide; the product itself is **NOT TRANSLATED** (about 2,500 texts) |
| Clients of agencies | **PASS**; sharing designs between teams **NOT BUILT** |
| Threat model R2, R3, R7, R8, R12 | **PASS** |
| Penetration test, AWS Partner Network | Owner |
| All checks green | **FAIL**: `orjson`, and one finding about keys in KMS |

## 4. Decisions

The full text of each is its ADR in [12](../12-decisions-adr.md). Numbers in brackets are the sources in section 8; **[J]** marks a judgement.

### D4.1 Assistants of others look and suggest, and never approve (ADR-078)
- **+** The worst that a line in a log can talk an assistant into is a plan that waits. **−** Somebody who wants everything from the chat has to open our page once. We follow the changes of the protocol ourselves.
- **Alternatives:** the official SDK as the server; pasted tokens; a program on the developer's computer; a second question in the chat as approval (the model writes that question).
- **Market:** Vercel's server has tools for nearly every part of its product and advises people to turn on a confirmation in their own app [1]. Railway's has one that commits staged changes and deploys, with the instruction to the model to use it only after the person agreed, and others that delete a service or a volume for good [2]. The rule is a sentence to a model there, and a missing tool here. **Reversible:** easy. **[J]** Behind in breadth, ahead in what can go wrong. **ADR candidate:** written.

### D4.2, D4.3 The key for servers is in KMS and names the next one; releases are signed (ADR-079)
- **+** A stolen backup or a look into the runner is no longer a way onto every customer's server. **−** Two keys, $1 a month each. The first installation still trusts the address that shows the command.
- **Alternatives:** P-256 (first choice, changed after the static analysis); Ed25519; an authority for certificates; Sigstore's program on the customer's server; updates without asking. **Market:** not compared product by product. **Reversible:** costly once servers are joined. **[J]** Invisible until a customer's security person asks; then it is the answer.

### D4.4 A second factor, where an environment asks for it (ADR-080)
- **+** Fits the owner's rule: critical things are optional. **−** It says how somebody signed in, not that they are there now; a passkey for approvals would. **[J]** Parity.

### D4.5, D4.6 PostgreSQL as a second lock; the runner's way out names services (ADR-081, ADR-026)
- **+** A new table without a rule fails a test. **−** A count over all teams has to leave the role by name or is silently too small; one such place broke invitations, see section 2. **Reversible:** easy. **[J]** Good practice, not a reason to buy.

### D4.7 Whoever connects a repository shows that they may read it (ADR-082)
- **+** Closes the hole. **−** Somebody who signed in with Google cannot connect a private repository from GitHub. **Alternatives:** a list taken with a token that reads all of a person's code. **[J]** It had to be done before the first customer. Outside reviewers should look at exactly this place again.

### D4.8 GitLab is read with the account of the member who chose the repository (ADR-083)
- **+** One click, no user of ours in every customer's project. **−** GitLab has no small right that can write, so showing deployments there needs a right to everything the person may do; it is a question of its own, off by default. Two tokens for each connection are stored, sealed: the one exception to "no tokens of source hosts".
- **Alternatives:** project tokens, made and renewed by hand. **Market:** Render connects GitLab the same way, with sign-in and previews of merge requests [3]. Railway's own guide deploys from GitLab CI with a token that people store there [4]. **[J]** Parity with Render, ahead of Railway.

### D4.9 Several servers are joined by a small program of our own, and change version together (ADR-084)
- **+** No open port but one, no cluster to look after, no registry, no load balancer to buy; works between two providers and behind a firewall. **−** The main server stays the single point for the address and the data, and five is the limit. We maintain a bridge.
- **Alternatives:** WireGuard; Docker Swarm; K3s; the balancer of each provider.
- **Market:** Coolify puts an application on several servers, needs a registry for that, and leaves the load balancer to the customer [5]; its own Swarm support is deprecated [6]. Dokploy makes a Docker Swarm out of the servers, with a registry, and spreads copies over them [7]. **Reversible:** costly for applications that use it. **[J]** The easiest of the three to set up. Dokploy's Swarm survives the loss of more than ours does, if somebody looks after it.

### D4.10 Copies follow the load between two approved numbers (ADR-084)
- **+** Nobody gets up at night for a third copy. **−** Only the processor counts, not the length of a queue. Off by default. **[J]** Neither Coolify's nor Dokploy's pages that we read offer it.

### D4.11 A second registry, the same digest (ADR-085)
- **+** Two independent limits have to be reached before a deployment fails. **−** Base images in a customer's own Dockerfile are not covered. **[J]** Invisible, and it saved our own pipeline.

### D4.12 The English sentence is the key, and a page is Arabic as a whole or not at all (ADR-086)
- **+** A new sentence without its Arabic does not compile; the address decides the language, so both can be found by search engines. No library, 10 KB, only on Arabic pages. **−** Somebody reads Arabic up to the sign-in and English after it.
- **Alternatives:** everything at once; next-intl; a build for each language. **Market:** we found no competitor with Arabic pages, and did not look at each one for it. **[J]** Opens the door in Egypt. The product behind the door has to follow once the words are settled.

### D4.13 Turns between teams (ADR-087)
- **+** One query, no second system. **−** When all lines are always long, only more workers help. **Alternatives:** who pays more goes first: a decision about prices, not made. **[J]** Nobody will notice it, which is the aim.

### D4.14 Clients inside a team (ADR-088)
- **+** One team, one invoice, thirty clients who know nothing of each other; and what the agency hands over carries its own name. **−** The client's people still see CloudPilot's logo and address. A project cannot move to another team, so a client who takes over completely detaches its environments.
- **Alternatives:** a team for each client; a link without signing in; exceptions for each project.
- **Market:** Coolify limits a member to chosen projects, environments or single resources, with six levels from reading to deleting [8]: finer than ours, set by hand for each person. Vercel moves a project to another team without an interruption [9]: **we cannot**. Hosts for WordPress agencies offer pages without the host's name [10] and reports under the agency's own [11]. **[J]** Ahead in keeping clients apart as a whole (accounts and servers too) and with the monthly report; behind in moving a project and in hiding our name.

## 5. Strengths

- **The rule holds for the new ways in as well.** Assistants, GitLab, a client's own people: each can ask, none can go around the approval of the exact plan.
- **A version is everywhere or nowhere**, on several machines of different providers, without a cluster. A Docker Swarm can take a failed update back too, but it replaces copies one after the other, so both versions answer in between.
- **Keeping clients apart is checked by a machine**: a test takes the ids of one client through every route as another client's person.
- **For an agency in Cairo** the pieces now fit together: customers in accounts of their own, servers at any provider, a report in Arabic, and one invoice from us **[J]**.
- **Every batch finds old mistakes** because the browser tests walk like people do. The largest one so far was found by asking "what would this be at GitLab?".

## 6. Weaknesses and debt

1. **Nothing has run in reality, after four batches.** It was the largest risk in the last report and has grown by GitLab and several servers.
2. **Five pull requests stand on top of each other** (101 to 105). The last three together change most of the product. As far as we know nobody but their author has read them.
3. The Arabic was written by a model and read by nobody else. A wrong word on the first page costs more than no Arabic.
4. The main server of several is a single point of failure for the data. Every page says so, and customers will still be surprised.
5. The tokens for GitLab are the first keys to customers' code in our database. Sealed, and still there.
6. Half of the guide and all of the product are in English only.
7. No single sign-on for large customers, no transfer of a project, no white label.
8. The seals, the status page, one payment provider, no stored cards: unchanged since batch 3.

## 7. Decisions to revisit

| Decision | When | What to compare |
|---|---|---|
| No tool that approves over MCP | When people ask for it with an example | A passkey on the phone as the approval, asked for by us and not by the assistant |
| `api` as the right to write at GitLab | If customers refuse it | A project token that CloudPilot makes itself through the connection, where the plan of GitLab allows it |
| Our bridge between servers | With the first customer who needs more than five, or a second copy of the database | K3s; a database that somebody else runs |
| A client sees our name | After the first three agencies | The agency's name and address on the pages of its clients, as part of the Agency plan |
| Moving a project to another team | With the first handover that is refused | Moving with its history; a copy without it |
| Terms of the product in Arabic | After somebody has read the public pages | Translating plan, release and environment, or keeping the English words as developers in Egypt do |

## 8. Market comparison

| Capability | CloudPilot now | Coolify | Dokploy | Render | Railway | Vercel |
|---|---|---|---|---|---|---|
| MCP server | Yes, reads and plans | Not looked at | Not looked at | Yes [12] | Yes, also deploys and deletes [2] | Yes, for nearly everything [1] |
| GitLab | Yes, not tried for real | Not looked at | Not looked at | Yes [3] | Through GitLab CI [4] | Not looked at |
| One application on several servers of one's own | Up to five, balancing included | Yes, bring a registry and a balancer [5] | Yes, a Swarm and a registry [7] | – | – | – |
| Members limited to a part of a team | By client, with roles and exceptions | By project, environment or resource [8] | Not looked at | Not looked at | Not looked at | By project [13] |
| Accounts and servers kept to one client | **Yes** | Not found | Not found | – | – | – |
| Moving a project to another team | **No** | Not looked at | Not looked at | Not looked at | Not looked at | Yes [9] |
| Report for a client | Yes, English and Arabic | Not found | Not found | Not found | Not found | Not found |

"Not found" means that the pages read for this report do not mention it; "–" that the question does not fit the product. The table of batch 3 stands for everything else ([section 8 there](batch-3.md)).

**Reading it [J]:** the gap of batch 3, the MCP server, is closed. In functions we are now where a buyer would compare us and not dismiss us. What we lack is no function: it is one customer whose application runs through this.

Sources, read 23 December 2026: [1] vercel.com/docs/agent-resources/vercel-mcp/tools · [2] docs.composio.dev/toolkits/railway_mcp.md (a third party that lists Railway's tools) · [3] render.com/docs/gitlab · [4] blog.railway.com/p/gitlab-ci-cd · [5] coolify.io/docs/core/infrastructure/scaling/multi-server-deployments · [6] coolify.io/docs/core/infrastructure/scaling/docker-swarm · [7] docs.dokploy.com/docs/core/cluster and docs.dokploy.com/docs/core/applications/high-availability · [8] coolify.io/docs/core/team/members/set-member-access · [9] vercel.com/docs/projects/transferring-projects · [10] hostinger.com/support, "How to share an unbranded dashboard with your clients" · [11] instawp.com/for-agencies · [12] render.com/docs/mcp-server · [13] vercel.com/docs/rbac/access-roles

## 9. For the owner

**First**
1. **Merge 101, then 102, 103, 104, then this one (105).** Each waits for the one before.
2. **One real deployment** in account 333888905249, below $3 and destroyed afterwards, and **two small test servers at two providers**. This takes more risk away than anything that could be built now.
3. **Somebody who reads the Arabic**, page by page, and settles the words: plan, release, environment, approval.

**Decide**

4. Three exceptions that I did not make myself. `orjson`: accept it until there is a fixed release, or remove LangGraph. The invented values in old commits (`5dec85d`, `eb2571c`, `f9769e7`). And Semgrep's rule that every key in KMS renews itself (`infrastructure/platform/bootstrap/keys.tf`): AWS does that for keys that encrypt, not for keys that sign, and ours are changed by naming the next one (ADR-079). It needs one comment `nosemgrep` with that reason, like the five that are in the repository already.
5. From batch 3, still open: the limit of $300 for our share of one environment's AWS costs, $0.50 for each further analysis, paying after the month, onboarding e-mails.
6. Whether clients of an agency should see the agency's name instead of ours, and in which plan.
7. Whether to go on with the product in Arabic after point 3.

**Do**

8. An application at GitLab with the scopes `read_user`, `read_api` and `api` and two return addresses, and a first try with a real project.
9. A public address, so that Claude and Cursor can connect.
10. The two keys (`bootstrap/keys.tf`, $1 a month each), a GitHub environment `programs` with reviewers, and the first release `programs-v…`.
11. A key for a language model that was never in a chat; rotate the three that were.
12. Everything in [section 9 of batch 3](batch-3.md): Paymob and an accountant, the GitHub App, mail, Slack, the organization for staff, a lawyer, five people who are watched while they use it.
13. A penetration test, with the private repositories, the GitLab tokens and the clients of an agency as its first three questions.
14. An account at a provider with an API, only if servers should be bought by themselves; the AWS Partner Network, once a customer's application runs.

## 10. What comes after

The roadmap has no batch 5. What is left in it is for large customers (K3s, CloudPilot on their own machines, our own language model), and none of it should be started before there is one. In this order **[J]**: reality (points 1 to 3), the paid launch (Paymob, lawyer, domain), then what the first ten customers ask for. If building should go on meanwhile, the best next piece is the product in Arabic, then moving a project between teams, then a passkey for approvals.
