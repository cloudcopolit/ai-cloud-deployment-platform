# Decisions log

One row per decision across all batches (see README.md in this folder).

| ID | Batch | Decision | Alternatives rejected | Verdict | ADR | Status |
|---|---|---|---|---|---|---|
| D1.1 | 1 | The environment owns infrastructure and state | A stack per deployment; one shared stack; an account per environment | Neutral | ADR-036 | Accepted |
| D1.2 | 1 | Images are built by CodeBuild in the customer's account | Our build machines; GitHub Actions; a builder in ECS | Differentiator | ADR-040 | Accepted |
| D1.3 | 1 | Dockerfiles by rules, measured on real repositories | Railpack, Buildpacks; written by a model | Differentiator | ADR-045 | Accepted |
| D1.4 | 1 | CloudFront with an internal Network Load Balancer | Public ALB; API Gateway; App Runner | Differentiator | ADR-039 | Accepted |
| D1.5 | 1 | Secret values only in the customer's Secrets Manager | Encrypted in our database; SSM; two-way sync | Differentiator | ADR-038 | Accepted |
| D1.6 | 1 | Release command, then a rolling update with automatic return | Blue/green; OpenTofu waits for the service | Neutral | ADR-041 | Accepted |
| D1.7 | 1 | A person approves the exact plan with its monthly cost (kept) | Deploy on push without a plan | Differentiator | ADR-029 | Accepted, rules per environment planned |
| D1.8 | 1 | Worker without AWS identity, runner without internet | One process with both | Neutral | ADR-040 | Accepted |
| D1.9 | 1 | Base images from ECR Public, builds sign in | Docker Hub; our own mirror | Neutral | ADR-040 | Accepted |
| D1.10 | 1 | Claude first among model providers | Groq first; one provider | Neutral | ADR-035 | Accepted |
| D1.11 | 1 | API types and reference pages are generated | Hand-written; a generated client | Neutral | ADR-043 | Accepted |
| D1.12 | 1 | Tool registry with risk tiers before agents | Functions per prompt; an MCP server first | Neutral | ADR-042 | Accepted |
| D1.13 | 1 | No TanStack Query or Monaco yet | Both, as planned | Revisit in batch 2 | No | Accepted |
| D1.14 | 1 | A process admits as many requests as it has connections | A larger pool; an async database driver | Neutral | No | Accepted |
| D1.15 | 1 | Sizes are starting values; what costs money is changed by a person | Fixed plans; raw OpenTofu variables | Differentiator | ADR-037 | Accepted |
| D1.16 | 1 | The exported OpenTofu is the one that deploys | A simplified generator | Differentiator | ADR-044 | Accepted |
| D2.1 | 2 | One stack whose parts are optional | A stack per kind of application; per service; Kubernetes | Neutral | ADR-046 | Accepted |
| D2.2 | 2 | Static sites are files behind CloudFront | Nginx in a task; S3 website hosting; Amplify | Neutral | ADR-047 | Accepted |
| D2.3 | 2 | Workers are services without an address | Several processes in one container; Lambda | Neutral | ADR-048 | Accepted |
| D2.4 | 2 | The cache is Valkey on ElastiCache | Redis OSS; serverless; Redis in a task | Small advantage | ADR-049 | Accepted |
| D2.5 | 2 | New code goes to an environment under a rule a person set | On push by default; a pipeline file; GitHub's approvals | Differentiator | ADR-050 | Accepted |
| D2.6 | 2 | Submodules are fetched without credentials | With the App's token; not at all | Neutral | ADR-051 | Accepted |
| D2.7 | 2 | Roles are sets of permissions, with exceptions per project and environment | Ranks; custom roles; a policy engine | Differentiator | ADR-052 | Accepted |
| D2.8 | 2 | Invitations and tokens are random values stored as hashes | Service accounts; OIDC first; JWTs | Neutral | ADR-053 | Accepted |
| D2.9 | 2 | Programs for other people's machines in Go without dependencies | Python; Node.js; Rust | Neutral | ADR-054 | Accepted |
| D2.10 | 2 | A server asks for work and gets signed descriptions, never commands | SSH; Ansible; k3s; Coolify as the base; mTLS | Differentiator | ADR-055 | Accepted |
| D2.11 | 2 | Secrets for a server are sealed with its key | Sealing in the browser; a key of ours | Differentiator | ADR-056 | Accepted |
| D2.12 | 2 | The operations console is another program with other rights | Admin pages in the product; Retool; a database client | Neutral | ADR-057 | Accepted |
| D2.13 | 2 | A design names what asked for each part; options with scores | A model writes the comparison; no weights | Differentiator | ADR-058 | Accepted |
| D2.14 | 2 | The guide is the knowledge, kept and searched in PostgreSQL | OpenSearch; a vector database; a hosted help centre | Neutral | ADR-059 | Accepted |
| D2.15 | 2 | CloudPilot as separate Fargate tasks; waiting single-use runners; no RDS Proxy | One host; EKS; a task per job | Neutral | ADR-060 | Accepted |
| D2.16 | 2 | Metrics as log lines, silence as an alarm | OpenTelemetry; Prometheus; Datadog | Neutral | ADR-061 | Accepted |
| D2.17 | 2 | People can disappear, what was done stays | Deleting rows; by hand only | Neutral | ADR-062 | Accepted |
| D3.1 | 3 | Logs and metrics stay with the customer and are read when somebody looks | A store of ours; an agent of a vendor | Differentiator | ADR-063 | Accepted |
| D3.2 | 3 | An alert is a state somebody can stop hearing about, and nothing is watched unasked | Our own metrics store; canaries; mail to any address | Neutral | ADR-064 | Accepted |
| D3.3 | 3 | A session is a row that can be ended, and only scripts with a nonce run | JWT with refresh token; a longer time; hashes of scripts | Neutral | ADR-065 | Accepted |
| D3.4 | 3 | Actors by name, a reason for a rejection, replaced counted on its own | Names one by one in the browser | Differentiator | ADR-066 | Accepted |
| D3.5 | 3 | A control room for watching, an engineering document for deciding | A map of services; chat first; one dashboard | Differentiator, not tested with customers | [34](../34-frontend-design.md) | Accepted by the owner |
| D3.6 | 3 | IBM Plex in the interface, Rajdhani for the brand; light by default, dark grey | Geist; Rajdhani everywhere; the theme of the device | Neutral | [34](../34-frontend-design.md) | Accepted by the owner |
| D3.7 | 3 | Stay on Radix, own tables, differences and charts | Base UI; React Aria; a template; TanStack Table; Recharts | Neutral | [34](../34-frontend-design.md) | Accepted |
| D3.8 | 3 | After an analysis the next step and the result come before the work of the agents | The agents' log first | Neutral | – | Accepted |
| D3.9 | 3 | The model asks to look, the person's own page looks, a suggestion becomes a plan | An agent with tools in the worker; the model's calls inside one request; a chat that acts | Differentiator | ADR-067 | Accepted |
| D3.10 | 3 | Copies for pull requests by comparing, from one environment, approved in advance within a budget | Working through events; one shared database; copied secrets | Differentiator on a customer's own server, otherwise parity | ADR-068 | Accepted |
| D3.11 | 3 | Pipelines sign in with GitHub's signature, for one environment and one hour | Keys in the repository's secrets | Parity with the clouds, ahead of most platforms | ADR-069 | Accepted |
| D3.12 | 3 | Working hours kept by the runner | Schedules in the customer's account; scaling to zero by traffic | Parity: Qovery has it (corrected after looking) | ADR-070 | Accepted |
| D3.13 | 3 | Use is noted every day, a month is paid afterwards from those notes, prices have versions | Paying in advance; Stripe Billing; counting when the invoice is due | Parity, ahead in how each line explains itself | ADR-071 | Accepted; two prices are proposals |
| D3.14 | 3 | Only Paymob's signed message pays an invoice, through its server or the customer's browser; bank transfers by hand | Stored cards every month; believing the way back | Parity | ADR-072 | Accepted; not tried with Paymob |
| D3.15 | 3 | Environments can be detached, and an owner can end a team | Destroying as the only way out | Differentiator | ADR-073 | Accepted |
| D3.16 | 3 | The ends of all activity logs go once a day into a bucket that nobody can change | A timestamping service; signing each entry with KMS | Differentiator | ADR-074 | Accepted; the bucket was never made |
| D3.17 | 3 | Support looks only while an owner allows it, and can change nothing | "Log in as customer"; a permanent read-only role | Good for trust; not compared product by product | ADR-075 | Accepted |
| D3.18 | 3 | The status page is made from signs of life and switches; staff add words | A bought page, changed by hand | Parity, more honest | ADR-076 | Accepted; needs a second page outside |
| D3.19 | 3 | Advice about sizes from rules and a week of numbers, used as a plan | AWS Compute Optimizer; a model | Parity in the advice, ahead in the way to an approved plan | ADR-077 | Accepted; not seen with a real application |
| D3.20 | 3 | No onboarding e-mails: we write only what somebody turned on, and about invoices | A series of mails after the sign-up | Behind on activation, ahead on trust | Privacy policy | Open for the owner |
| D4.1 | 4 | Assistants that people already use connect over MCP: they look and make plans, and never approve | The official SDK as the server; pasted tokens; a local program; approving by a second question | Parity in having it, ahead in what it cannot do | ADR-078 | Accepted; not yet used from a public address |
| D4.2 | 4 | The key that servers obey is in AWS KMS, and each key names the next one | Ed25519; an authority of certificates; joining every server again | Ahead of tools that install a shared key | ADR-079 | Accepted; the keys were never made in AWS |
| D4.3 | 4 | A release of the agent has one signed list with its version; installer and agent check it | Checksums from the same place; Sigstore's own program on the server; updates without asking | Ahead of `curl \| sh` installers | ADR-079 | Accepted; nothing was released yet |
| D4.4 | 4 | An environment can take approvals only from people with a second factor | Demanding it from everybody; codes of our own; passkeys (later, as an option) | Parity with bigger platforms | ADR-080 | Accepted |
| D4.5 | 4 | PostgreSQL shows a person's request only rows of their teams | A schema for each team; a login of its own; limiting background work too | Not visible to customers; good practice | ADR-081 | Accepted |
| D4.6 | 4 | The runner's way out names services and buckets instead of all of amazonaws.com | Leaving it; endpoints in the network for each service (a price for each) | Not visible to customers | ADR-026 | Accepted |
| D4.7 | 4 | Whoever connects a private repository shows at its host that they may read it | Choosing from a list with a token that reads everything; trusting the name | A hole that was closed before the first customer | ADR-082 | Accepted |
| D4.8 | 4 | GitLab is read with the account of the member who chose the repository; reading by default, writing only when they allow it | Project or group tokens that are pasted; one user of ours in every project; cloning with git | Parity in having it | ADR-083 | Accepted; never tried against the real GitLab |
| D4.9 | 4 | An application runs on up to five servers of the customer, joined by a bridge of our own; a new version comes to all of them or to none | WireGuard; Docker Swarm; K3s; our own servers in the way of the visitors | Coolify puts an application on several servers and leaves the balancer to the customer; Dokploy needs a Docker Swarm and a registry (their documentation, December 2026). Behind Kubernetes in everything above five servers | ADR-084 | Accepted; never tried between two providers |
| D4.10 | 4 | Copies on a server follow the load only between two numbers that a person approved, and only when somebody turned it on | On for everybody; asking for each copy | Parity with cloud autoscaling, which servers of one's own rarely have | ADR-084 | Accepted |
| D4.11 | 4 | Images come from a second registry when the first refuses, by the same digest | A registry of our own; an account at Docker for every customer | Not visible to customers | ADR-085 | Accepted |
| D4.12 | 4 | Public pages, sign-in, invitations and nine pages of the guide in Arabic, at addresses of their own; the product stays English until its words are settled | Everything at once; next-intl; one build for each language; the language of the browser decides | Dokploy has had an interface in several languages since v0.12 (its release notes); we did not find out whether Arabic is one. Behind it inside the product, whose texts stay English | ADR-086 | Accepted; the Arabic has to be read by a second person |
| D4.13 | 4 | Analyses, deployments and questions of all teams take turns, and one team has at most three of each worked on at once | The oldest first; a queue for each team; who pays more goes first | Not visible to customers until they would have waited | ADR-087 | Accepted |
| D4.14 | 4 | A team names its clients; projects, places and people of one do not mix with another; a report for each month and a handover sheet for each project | A team for each client; a link without signing in; exceptions for each project | Coolify limits members to projects, finer and by hand; Vercel moves a project between teams, which we cannot. Ahead in keeping accounts and servers apart too | ADR-088 | Accepted |
| D4.15 | 4 | CloudPilot's own hosting lives in a repository of its own and starts with one virtual machine; this repository ends with images | Fargate from the first day; hosting beside the application as before; a hosting company with a panel | Not visible to customers. Coolify and Dokploy start on one machine too | ADR-089 | Accepted (owner, 2026-12-23) |
| D4.16 | 4 | Two plain functions instead of LangGraph, which brought a package with known holes and no fix | An exception in the audit; an older version; another library | Not visible to customers | ADR-090 | Accepted when the pull request is merged |
| DR.1 | Real AWS | Only variables that the code cannot do without are asked for; names of the stack are filled in, secrets are made up unseen | Filling in silently; `${NAME}`; resolving in the backend | Parity with Railway in the idea, ahead in who sees the secret | ADR-091 | Accepted; tried with six applications |
| DR.2 | Real AWS | A guessed health path only has to answer; one from the code has to answer 200 to 399 | Asking every time; looking at the port alone | Not visible to customers until it is wrong | – | Accepted |
| DR.3 | Real AWS | What the analysis knows will stop an application from working stands before the approval, and does not stop it | Refusing; saying nothing | Differentiator | – | Accepted |
| DR.6 | Real AWS | The command that prepares the database is found, also next to a Dockerfile of the author, said, and changeable | Only asking; staying silent, which left an empty database behind green checks | Ahead of a field that a person fills in (Railway, Render) | – | Accepted |
| DR.4 | Real AWS | One runner of several keeps free for plans and small releases | More runners; stopping a runner while it waits for AWS | Not visible to customers | ADR-087 | Accepted |
| DR.5 | Real AWS | Environments of an account share a foundation unless they ask for their own | Staying as it is; an Application Load Balancer; ECS Express Mode | Would end the slowest and dearest start of all we compared | ADR-092 | Accepted as DL.5 |
| DL.1 | Large | A large application is described by the Compose file or the manifests its authors run it with, read by rules | A model that reads it; one machine with Compose; EKS | Ahead: the design, its price and its Terraform are shown before anything is made | ADR-093 | Accepted |
| DL.2 | Large | Containers call each other by the names of that file, through ECS Service Connect | Cloud Map alone; one balancer with rules | Parity with platforms that have private names | ADR-094 | Accepted |
| DL.3 | Large | Kafka and other stores run in one container each, and the design says that their data goes with it | Amazon MSK by default; refusing | Right for development, behind for production | ADR-094 | Accepted |
| DL.4 | Large | Readable Terraform is written for each design; the one stack is what is applied, and CI compares both | Applying the written code; only an address of our module | Differentiator | ADR-096 | Accepted |
| DL.5 | Large | Small development environments of an account live in one network; replaces DR.5, which was proposed | A network for each; a shared account of ours | Differentiator: the second environment took 4 minutes and not 17 | ADR-092 | Accepted |
| DL.6 | Large | CloudPilot tells GitHub its webhook itself, after each release | A person copies the secret | Not visible to customers | ADR-095 | Accepted |
| DL.7 | Large | Code that cannot run on AWS is changed by rules, as a patch or a pull request | A model that rewrites it; only a finding | Differentiator, waits for the right to write | ADR-097 | Accepted |
| DL.8 | Large | PHP, .NET and Rust get their Dockerfile from the same writer | Buildpacks; Railpack; FrankenPHP | Parity in languages, ahead in what can be read | ADR-098 | Accepted |
| DL.9 | Large | A release leaves alone what it does not change | Replacing everything; asking for each container | Not visible until it is wrong | ADR-099 | Accepted |
| DL.10 | Large | A password in an author's file that opens nothing outside is a warning and not a stop | Stopping; saying nothing | Not visible to customers | – | Accepted |
| DL.11 | Large | A PHP setting without a value is optional; the application is asked for its key, its address and the stores it uses | Asking for every name in its settings | Parity | – | Accepted |
| DL.12 | Large | A small nginx beside each public container says that visitors use HTTPS, because CloudFront does not deliver the header | Other headers; a load balancer with a certificate; a setting for each framework | Not visible until it is wrong | ADR-100 | Accepted, not released |
| DL.14 | Large | After a release the worker reads the first page and asks for its scripts and styles; what a browser would refuse becomes a sentence | A real browser in the worker; failing the release | Ahead of a field that stops at the health check | ADR-102 | Accepted, not released |
| DL.13 | Large | Before a release command runs what it needs: the job that makes its database, a store in a container | Commands as a part of the order of containers | Not visible to customers | ADR-101 | Accepted, not released |
| DU.1 | UI | Black dark theme; the device decides at the first visit; the start page is black for everybody | Blue-grey; light first; a start page in both themes | Neutral | ADR-103 | Accepted, not released |
| DU.2 | UI | Motion only where something changed, fetched after the page is there; nothing moves around a decision | Motion's React parts; GSAP; no motion | Neutral | ADR-104 | Accepted, not released |
| DU.3 | UI | React Flow for designs, deployments and the start page, after a still picture of the same | Our SVG with zoom; D3; Mermaid; ELK or dagre | Ahead | ADR-105 | Accepted, not released |
| DU.4 | UI | One store for live data (TanStack Query), our hook deleted | Keeping the hook; SWR; server-sent events | Neutral | ADR-106 | Accepted, not released |
| DU.5 | UI | Recharts for bars and stacks, our own chart for metrics | Recharts everywhere; visx; our own bars | Neutral | ADR-107 | Accepted, not released |
| DU.6 | UI | Estimates roll under the hand, never the price of a waiting plan; logs from 500 lines on are drawn in part | The number alone; fewer lines | Neutral | ADR-108 | Accepted, not released |
| DU.7 | UI | A start page that shows a measured run; no customers, no quotes | The page before; a film; a live demo | Ahead while the numbers are kept | ADR-109 | Accepted, not released |
| DU.8 | UI | The steps of a deployment name what is finished, worked on, refused or failed | Working it out in the backend; reading the log; a clock | Ahead | ADR-110 | Accepted, not released |
| DU.9 | UI | The history of costs is added up from the days noted for invoices | Cost Explorer; a table of months | Neutral | ADR-111 | Accepted, not released |
| DU.10 | UI | Arabic page by page at `/ar/…`: overview, plan, deployment | A cookie alone; the API in two languages; waiting for all pages | Differentiator in the region | ADR-112 | Accepted, not released |
| DU.11 | UI | Names of all resources and the board are fetched only by pages that show them | Shorter descriptions; the sentence from the API | Not visible | – | Accepted, not released |
