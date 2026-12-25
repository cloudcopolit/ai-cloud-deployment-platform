# Upgrade of the interface with libraries

Base `031f274` (`dev` after #133, #134 and #136) → head: the commit that adds this file · [Pull request #135](https://github.com/cloudcopolit/ai-cloud-deployment-platform/pull/135), branch `feat/ui-upgrade` · Written 2026-12-25

The owner decided on 24 December 2026: a black theme, a start page he had chosen on a prototype, a board on which one sees a deployment happen, and more of the libraries that are there for such things. Nothing of this is released, and nothing ran on AWS.

## 1. Summary

The product is black in the dark, with a light theme that works on every page. The start page shows a real run with its measured price and times, in English and Arabic. The design of an application is a board that can be zoomed, and a deployment is shown on it: each part says that it is planned, being made, there or failed, from what the steps report and from nothing else. Pages that show something that changes look again by themselves. Costs have a history. A log of ten thousand lines stays quick. The overview, the plan and the deployment speak Arabic.

**Gates:** all that a machine can check pass. Open: people who use a screen reader, a second reader of the Arabic, and a real deployment on AWS on the new board.

## 2. Before → after

| Area | Before | Now | Why it matters |
|---|---|---|---|
| Dark theme | Dark blue-grey; at the first visit always light | Black, cards a step lighter with a border; the device decides at the first visit | What the owner chose; people who set their device to dark got a white page |
| Colour | Blue for the main button and for what is going on | The main button is near white in the dark; blue is what is chosen or runs, teal what lives | A colour says one thing |
| Start page | Four steps and an invented plan | A board that asks for an approval and builds a real application, the technologies, the route, a conversation, measured times | It shows the product, and every number on it is measured or marked as an example |
| Live data | Nine places with a hook of our own, each with its copy of the answer | One store (TanStack Query) with the same good manners: slower when quiet, silent in a hidden tab, does not keep a session alive | Two parts of a page cannot disagree any more |
| Drawing | Our own SVG: no zoom, and the parts around the containers only as a line of text | React Flow after a still picture of the same; every part of the design is on it; zoom by button, pinch and keyboard; the table with the same facts beside it | Applications of up to sixty containers, and a place to show a deployment on |
| A running deployment | A list of steps | The same list, and the board above it with the state of each part | One sees where it stands, and which part broke |
| API of a deployment | A count of finished resources, five names | Every address that is finished, worked on or refused; which container failed and which work; which design it is | A picture made from the count would have been a guess |
| Costs | One month | The last months as bars, by project or client, for the team, for a client and in the console | Where it is going |
| Logs | Every line in the page | From 500 lines on only those in sight; search and copy see all | |
| Overview | As it was when it was opened | Looks again; decisions that somebody else took disappear | |
| Go to | Pages and projects | Also deployments and the guide | |
| Arabic | Public pages and sign-in | Also the overview, the plan and the deployment, with the frame around them | People decide there |
| Console | No chart over time, and no page looked again | Work, servers and overview look again, without keeping the session of staff alive | |

Pictures of every page before and after are with the owner; they are not in the repository.

### Script of each page, compressed, in KB

Both builds of the same day, the same data, everything until the page rests.

| Page | Before | Now | What the growth is |
|---|---|---|---|
| Sign-in, status, guide, a guide page, terms | 163–221 | 164–221 | nothing new |
| Prices | 222 | 229 | the total rolls when somebody changes it |
| Account, AWS, servers, agents, invoice, handover, close | 258–273 | 272–286 | the store for live data (11 KB) and links that know the language |
| Repository, analysis | 263–292 | 277–307 | the same |
| List of deployments | 269 | 277 | the same; the list came with less |
| Overview, project | 262–264 | 288–289 | the same, and the lists look again by themselves, so they are drawn in the browser too |
| Environments, new deployment | 271–276 | 292–297 | the same, and forms with rules (React Hook Form, 12 KB) |
| One environment, any tab | 308 | 331–338 | the same |
| A plan that waits | 284 | 299 | the store, the words for every change in two languages |
| Team | 286 | 302 | the store; forms |
| Team: billing, clients; one client | 262–286 | 405–429 | Recharts (127 KB), fetched when a chart comes near the screen |
| A design; a deployment that runs or ended | 284–293 | 397–398 | React Flow (86 KB), fetched after the page can be read |
| Start page, everything until it rests | 163 | 317 | first load 163 → **180 KB**; React Flow, Recharts and motion come later |

The largest thing painted on the start page is the headline, in both languages; it needs no script.

## 3. Current state

| | Before | Now |
|---|---|---|
| Backend | 1,110 tests | **1,115 tests, 96.3%** |
| Frontend | 210 unit, 60 browser tests | **247 unit, 66 browser tests** |
| Contrast | 0 of 94 pairs below AA | 0 of 94 pairs below AA |
| AWS cost of the tests | $0 | $0 |

**Looked at by eye:** 64 addresses of the product and the public site and 16 of the console, each at 1440, 820 and 390 px in light and dark: 480 pictures, with axe (WCAG 2.2 A and AA, best practices), script errors and width. The start page also without script and with reduced motion; the plan by keyboard alone. Data came from the real services running against a stand-in for AWS.

**What that last look found**, all repaired in this change:
- On a tablet the bar "To the decision" lay over the tick and the button *of the decision*. It now goes away while the decision is in sight, and points up when it is above.
- The overview of the console was black for everybody: the rule for the start page went by the address `/`.
- Two pages of the console were wider than a phone. The check had not seen it, because a phone reports the wider width as its own; the check and three browser tests now measure the right one.
- The names and descriptions of all AWS resources came with *every* page, 5.6 KB, because the window "Go to" shows the state of a deployment. A test now follows the imports.
- Columns that did not line up, a menu that broke into two lines on a tablet, a jump over two stops of the route that showed the wrong picture.

| Gate | Result |
|---|---|
| `lint`, `typecheck`, `test`, `build`, `build:ops`, contrast | **PASS** |
| Browser tests with axe | **PASS**: 58 on CI, the 8 of the components page on the workspace, where that page is switched on |
| Every workflow present and green | **PASS** at the head of the pull request |
| Content security policy, approval, permissions unchanged | **PASS**: `src/proxy.ts` only gained the redirect to the last read language; the tests of approval, hash and two people are untouched |
| New fields of a deployment carry no value, secret or message of AWS, and follow the right "details" | **PASS**, with tests; also for older deployments and for servers |
| A page of the product grew by more than 10 KB | **Yes, all of them**; the reasons are in the table |

## 4. Decisions

Each has its context, consequences and alternatives in [12](../12-decisions-adr.md).

### DU.1 Black dark theme, the device decides at first (ADR-103)
- **+** One look for product and start page; nobody gets a theme their device does not ask for. **−** Black shows every border; a border that is missing looks like a mistake. **Alternatives:** the blue-grey; light first; both themes for the start page. **Reversible:** easy. **[J]** Neutral.

### DU.2 Motion only where something changed, fetched after the page is there (ADR-104)
- **+** The start page is complete without script; nothing moves around a decision. **−** Two ways to move things (CSS and `follow.ts`). **Alternatives:** Motion's React parts (75 KB more in the first load, the same look); GSAP; no motion. **Reversible:** easy. **[J]** Neutral.

### DU.3 React Flow for every drawing (ADR-105)
- **+** One board for design, deployment and start page; touch and keyboard that we do not have to write. **−** 86 KB on two kinds of page; one more library to follow. **Alternatives:** our SVG with zoom; D3; Mermaid; a layout engine (ELK, dagre). **Market:** Railway made its canvas the first page of a project [1] and improved in December 2025 how it shows whether a service is online or failed [2]. **Reversible:** costly. **[J]** Ahead: on ours the parts are the resources in the customer's own account, before and while they are made.

### DU.4 One store for live data (ADR-106)
- **+** Two parts of a page say the same; failed questions are visible. **−** 11 KB on every signed-in page. **Alternatives:** our hook; SWR; server-sent events, which are worth it when seconds matter. **Reversible:** costly. **[J]** Neutral.

### DU.5 Recharts for bars, our own chart for metrics (ADR-107)
- **+** Stacks with a legend and a tip; the page that is open all day stays light. **−** Two ways to draw a chart. **Alternatives:** Recharts everywhere (127 KB on the page of metrics); visx; our own bars. **Reversible:** easy. **[J]** Neutral.

### DU.6 Numbers roll only under the hand, long logs are drawn in part (ADR-108)
- **+** One sees by how much a choice changes the price; ten thousand lines stay quick. **−** The browser's search does not find lines that are not drawn, so Ctrl F goes to our own field. **Reversible:** easy. **[J]** Neutral.

### DU.7 The start page shows a real run (ADR-109)
- **+** Nothing invented; one file holds all measured numbers. **−** GitLab and a server of one's own are named and were never tried for real. **Alternatives:** the page before; a film; a public demo. **Reversible:** easy. **[J]** Ahead of pages with quotes, as long as the numbers are kept up to date.

### DU.8 A deployment says which of its parts are there (ADR-110)
- **+** No clock and no guess; the customer's rights decide who sees it. **−** 6 KB more in an answer; a new block has to be named in `parts.ts`. **Alternatives:** working it out in the backend; reading log lines in the browser; a clock. **Market:** HCP Terraform lists the changes of a plan by resource with counts, and asks before it applies them [3] [4]. **Reversible:** easy. **[J]** Ahead: a state for each part of the *application*, not for each resource.

### DU.9 The history of costs comes from days that are noted anyway (ADR-111)
- **+** No new table. **−** It begins with the first noted day. **Alternatives:** Cost Explorer (each question costs money); a table of months. **Reversible:** easy. **[J]** Neutral.

### DU.10 Arabic page by page, at an address of its own (ADR-112)
- **+** No page in two languages at once; a link can be sent. **−** Most of the product is still English, and so is what the API writes. **Alternatives:** a cookie without an address; the API in two languages; waiting until all is done. **Market:** a search on 25 December 2026 found no hosting platform with a console in Arabic; that is not a proof. **Reversible:** easy. **[J]** Differentiator in Egypt and the Gulf, if the wording is good.

### DU.11 The names of all resources are fetched only with a plan
- **Context:** they came with every page. **Decision:** `lib/deployments/steps.ts` and the waiting plans are files of their own; the live board is fetched after the approval. **+** 5 KB less everywhere, 11 KB less on a plan. **−** One more file to know. **Alternatives:** shorter descriptions; the sentence from the API. **Reversible:** easy. **[J]** Not visible. **ADR candidate:** no.

## 5. Strengths

- One sees a deployment happen in one's own account, part by part, and nothing on the picture is guessed.
- The start page can be checked: price and times are in one file with the date of the run.
- The approval did not change, and nothing moves around it.
- Every page works in light, dark, by keyboard, on a phone and with less motion, and tests keep it so.

## 6. Weaknesses and debt

- **Never on a real AWS deployment:** the live board, and everything of #136 (HTTPS for applications, release commands, the look at the first page). They ran against a stand-in.
- **Every signed-in page is 8 to 30 KB heavier.** The rule was 10.
- **The rest of the product is English**, and so are messages about failures inside the Arabic pages.
- **The Arabic was written by a model and read by nobody else.**
- No test with a screen reader by a person.
- The console got the black theme and live lists, no new design; its wide tables scroll sideways on a phone.
- **A large design is smaller at first sight than before**: with thirteen services the names are about 9 px high until somebody zooms, because CloudFront, the balancer and the shared parts stand on the board now. The table below it says the same in full size.
- The board draws a part it cannot place as "not reported". That is honest, and for deployments from before this change it means a board without news.
- The team page breaks long addresses in the middle on a tablet.

## 7. Decisions to revisit

| Decision | Options | When |
|---|---|---|
| Questions every few seconds | server-sent events: news at once, one more connection for each tab | when many people watch deployments |
| Charts on two libraries | all on Recharts, all on our own | when a third kind of chart is asked for |
| Messages of the API in English | codes with texts in the page | with the next Arabic pages |

## 8. Market

| Capability | CloudPilot now | Railway | HCP Terraform | Gap / edge |
|---|---|---|---|---|
| Drawing of what runs | Board of the design and of the running deployment | Canvas is the default view of a project [1]; states on it since December 2025 [2] | Lists by resource [3] | Railway's can be edited on the canvas; ours cannot, on purpose: a design changes by a new design |
| Approval | One exact plan, price, rules, by hash | Not a step of a deployment, as far as its documents say [5] | Confirm or discard, with cost and policies [4] | Ours says in words what is lost |
| Language | Arabic where people decide | Not found | Not found | Edge in the region |

Sources, read on 25 December 2026: [1] [docs.railway.com/projects](https://docs.railway.com/projects) · [2] [railway.com/changelog/2025-12-05-smart-canvas](https://railway.com/changelog/2025-12-05-smart-canvas) · [3] [Structured run output, OneUptime](https://oneuptime.com/blog/post/2026-02-23-how-to-use-structured-run-output-in-hcp-terraform/view) · [4] [developer.hashicorp.com: run states](https://developer.hashicorp.com/terraform/cloud-docs/run/states), [run UI](https://developer.hashicorp.com/terraform/enterprise/run/ui) · [5] [docs.railway.com: deployments](https://docs.railway.com/deployments/reference)

## 9. Open for the owner

1. The merge of #135, and after that a release. Both wait for his word.
2. Q-16: GitLab and "your own server" on the start page were never tried for real. Try them or take them off before the page is public.
3. Q-17: the terms for the AWS logo and the official icons have to be read and accepted.
4. Q-18: were assistants of other makers tried on the public address? The start page names none until then.
5. Who reads the Arabic a second time?

## 10. For what comes next

- After the release: open the live start page and three pages of the product in a browser, then one deployment on AWS with the board open ([real-aws-2](real-aws-2.md) says why green is not enough).
- Arabic goes on with the environment, then the project.
