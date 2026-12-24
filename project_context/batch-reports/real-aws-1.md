# First run on a real AWS account: ten repositories

Base: `fb02c20` → head: the commit that adds this file · Pull requests #112 to #125 and the one of this report · Written 2026-12-24

## 1. Summary

The owner asked for ten repositories of different frameworks and shapes to go through the live platform into a real AWS account: analysis, design, plan, approval, release, health check, link, and removal. It was the first time that CloudPilot met a real AWS account since its rewrite. **Nine applications work; eight of them were opened in a browser, one only answered its health check. The tenth runs and cannot do its work**, because its code looks for its database under a name that exists only in Docker Compose. One of the nine looked fine and was not, until the last repair (footnote 3). What we could not repair at once is in section 7.

What the run is worth: until now every report said "not tried on a real AWS account". Before the first repair, no application with a service or a database could be planned at all.

## 2. The ten

Every row is a repository that somebody else wrote. Seconds are read from the steps of the deployment. Nothing in the repositories was changed.

| Repository | What it is | Build | Plan | Apply | Migrations | Rollout | Removing | A month | Seen from outside |
|---|---|---|---|---|---|---|---|---|---|
| `render-examples/fastapi` | Python, FastAPI | 56 | 18 | 972 | | 73 | 1,748 ¹ | $32.93 | Page and API |
| `heroku/nodejs-getting-started` | Node, Express | – | 15 | 992 | | 73 | 1,094 | $32.53 | Page |
| `nestjs/typescript-starter` | TypeScript, NestJS | 76 | 14 | 1,003 | | 175 | 1,013 | $32.53 | Health check 200, not opened in a browser |
| `digitalocean/sample-react` | React, files only | 76 | 14 | 183 | | | 210 | $0 | Page |
| `heroku/go-getting-started` | Go, Gin | 66 | 15 | 975 | | 165 | 962 | $32.53 | Page |
| `digitalocean/sample-django` | Django, PostgreSQL | 60 | 36 | 814 | 52 | 75 | 970 | $48.28 | Page, administration, a page that reads the database |
| `heroku/ruby-getting-started` | Rails, PostgreSQL | 71 | 16 | 807 | 57 | 70 | 963 | $48.28 | Page, a list from the database |
| `spring-projects/spring-petclinic` | Java, Spring Boot, MySQL | 45 | 16 | 808 | | 126 | 785 ² | $47.88 | The list of veterinarians, from MySQL |
| `fastapi/full-stack-fastapi-template` | React site and FastAPI in one repository, PostgreSQL | 86 | 17 | 810 | none ³ | 97 | 805 ² | $48.28 | Sign-in page, API behind the same address |
| the same again, after #125 | | 86 | 20 | 798 | 72 | 107 | 875 ² | $48.28 | Its tables are made by its own script, and a question that looks for a person in the database is answered |
| `dockersamples/example-voting-app` | Python, Node and .NET, PostgreSQL, Redis: three services from a Compose file | 50 | 19 | 808 | | 167 | 1,025 | $83.13 | Both pages open; **no vote is counted** |

¹ The first try broke off with an outage of CloudPilot, see section 4. ² With #124: CloudFront lets go while the tasks stop. ³ Its pages opened, its API answered, its health check passed, **and its database was empty**: the Dockerfile only starts the application, and only its own pipeline runs the migrations. Nobody could have signed in. We found it by reading the repository after the application had been removed, not by a check.


- **Build** is an image made by CodeBuild in the customer's account from a Dockerfile that CloudPilot wrote, unless the repository has one. A dash means that the image was there already.
- **Apply** is the first creation of everything; the next section says where the time goes.
- **Next release** of a service: plan 23 s, apply 18 s, 165 s until the new version was judged healthy with the rules of that day. After #119 the same step took 73 to 75 s.
- **Next release** of a site: plan 15 s, apply 20 s, 27 s until it was everywhere. **Going back** to the release before: plan 19 s, apply 16 s.
- The first five creations waited for CloudFront to reach every place; the later ones do not (#117), which is the difference between about 975 and 810 seconds.
- Spring's example with ten visitors at once on a quarter of a processor: 200 requests, none failed, half of them within 0.4 s, 95% within 0.9 s, from Cairo to Ireland.
- Prices are what the plan said, for the smallest size in Ireland (`eu-west-1`), before the customer's traffic.

**Also tried on real AWS:** variables that name the database, secrets that nobody has seen, migrations before a release (Django, Rails), logs, metrics, progress while something is created, the limit of five networks, three deployments of one team at once, and the assistant with a real model. Asked why the voting example counted no votes, it looked at the analysis and at the numbers of the database and answered in 13 seconds: the code connects to `redis` and `db`, names that exist only in Compose, and the database had no connection the whole time.

## 3. Where the time goes

A first deployment took 18 to 21 minutes when we began and takes 17 after the repairs. Thirteen of them are AWS making two things:

| Step | Time | What it is |
|---|---|---|
| Our own work: source, build, plan, rules | 1 to 2 min | Build 50 to 86 s, plan 14 to 36 s, rules under a second |
| Load balancer | 2 min 50 s | AWS |
| **VPC origin of CloudFront** | **10 min 10 s, every time** | AWS. Its documentation says up to 15 minutes [1] |
| Distribution | about 3 min | AWS. Not waited for any more since #117: the health check asks the address itself |
| Database | inside the time above | |
| Migrations and rollout | 70 to 130 s | Before #119 up to 175 s without migrations, because ECS gives its own verdict later than the balancer |

Removing took 16 to 18 minutes for the same reason: CloudFront has to let go of the origin before the load balancer can leave. Since #124 it takes 13 to 15.

A site made of files has no origin in a network: **3 minutes** for the first deployment, about a minute for the next one, $0 a month without visitors.

## 4. What was repaired

| Pull request | What happened on real AWS | Now |
|---|---|---|
| #112, #113 | Texts that AWS refuses in descriptions; JavaScript repositories with several applications | Both work |
| #114 | **No first plan with a service or a database worked** ("Invalid count argument"): a test with a stand-in for AWS knows every value, the real provider does not | The plan works, and a test runs with the real provider |
| #115 | A healthy application was judged unhealthy, because it answers 404 at `/`; answers of a person were asked again after the next analysis | Health checks are read from Compose files and Dockerfiles; a guessed path only has to answer; answers are kept |
| #116 | Sixteen minutes of "Applying" without a word | "12 of 30 done, working on: the load balancer" |
| #117 | Waiting for every place of CloudFront | The health check asks the address itself |
| #118 | The page of the full-stack template asked for 24 variables; five matter. Nobody could know the address of the database | Only what the code cannot do without is asked for, names such as `{{DB_HOST}}` are filled in by the stack, secrets are made up without anybody seeing them ([ADR-091](../12-decisions-adr.md)) |
| #119, #120 | A rollout was judged 90 seconds after it was over; steps kept running after their deployment had ended | Judged by what the load balancer says; steps end with their deployment |
| #121 | A public repository of Heroku was refused, because the organization lets only listed addresses use a token; Spring's database was not asked for; a deployment that cannot work was a "success" without a word | Read without our token; Spring's names are asked for and suggested; what the analysis knows stands before the approval |
| #123, #124 | **The full-stack template showed an XML error for every address but its home page.** The image of nginx has a `50x.html`, and one more HTML file made the build take the application for a site of pages | Error pages, proofs for search engines and hidden frames are no pages. The onboarding template is version 5 |
| #123 | A release of twenty seconds waited ten minutes behind three first deployments | A fourth runner keeps free for plans and small releases |
| #123 | A release of CloudPilot fetched 3 GB, and ten of them in a day filled 98% of the disk | The two images with Next.js hold only what their servers read (60 and 40 MB instead of 700 MB of packages); the machine keeps three versions |
| #124 | Removing waited for the last task and only then asked CloudFront to let go | Both at the same time |
| #125 | The full-stack template ran with an empty database, and every check was green | The analysis finds the command that prepares the database, also next to a Dockerfile of the author, says which one it chose and lets a person choose another |
| #125 | After everything was removed, nine folders of images were left in the account's registry: 14 cents a month, for ever and for nothing | They go with the last environment of a project |
| #124 | Spring needs 85 s to start on a quarter of a processor; ECS took silence for a failure after 60 | 180 |
| The one of this report | The overview said "Never released" about what had been removed | "Removed", with the time |
| #122 | Nearly every line in the logs of a quiet application was a health check | Left out unless somebody wants them |
| `cloudpilot-infrastructure` | A runner that was told to stop in its first second did not hear it, and a release waited up to 90 minutes for it (found by the trial on GitHub, not in production) | A small first program hears it |
| `cloudpilot-infrastructure` | **A release of CloudPilot took the site down for two minutes** (03:34 to 03:36 UTC on 2026-12-24), because it waited for a customer's job, and one removal broke off with it | The site is replaced first and each runner by itself, when its job is done; tried with a busy runner. The removal was repeated and left nothing behind |

## 5. Current state

- **Proven on real AWS now:** everything of section 2, including removal that leaves nothing behind except what a person keeps on purpose (checked in the account, not only in our database).
- **Tests:** 1,045 backend, 527 AI, 205 frontend, 16 runs of the customers' stack, one of them with the real provider; all browser tests on GitHub.
- **Cost of this test at AWS:** about $1, estimated from the prices of the plans and the hours that each application ran, not yet read from the bill.
- **One mistake in our own process:** #123 was merged into `dev` before its checks had started, because a script took "no checks yet" for "all done". Two checks were red on `dev` until #124. That version was never released. The script now demands that all checks are there and green.

| Gate | Result |
|---|---|
| Ten repositories of different frameworks deployed | **PASS**, nine work, one cannot by its own code |
| Health check and link checked from outside | **PASS** (one by health check alone) |
| Everything removed again | **PASS**. Looked up in the account after the last removal: no network, address, balancer, database, snapshot, cache, cluster, distribution, VPC origin, function, secret, role or alarm is left. Nine folders of images were, and were removed by hand; after #125 they went by themselves |
| Nothing merged without green checks | **FAIL** once (#123), repaired by #124 |

## 6. Decisions

### DR.1: Only what the code cannot do without is asked for
- Context: 24 names on the page of one template, five of which matter.
- Decision, alternatives, consequences: [ADR-091](../12-decisions-adr.md).
- Market: Railway fills in values by references such as `${{ … }}` and suggests variables it finds in the code [2]. Parity in the idea; the secret parts never pass through CloudPilot, which a platform on its own servers cannot say. **[J]**
- Reversibility: easy.

### DR.2: A guessed health path only has to answer
- Context: an API without a home page says 404 at `/` and is well.
- Decision: a path from the code, Compose or the Dockerfile has to answer 200 to 399; a guessed one anything below 500.
- Alternatives: asking the person every time (a question nobody can answer about someone else's code); a check of the port alone (a crashing application often still listens).
- Weakness: an application that answers 404 to everything passes. The page shows the answer, and the person has the link.
- ADR candidate: no.

### DR.6: The command that prepares the database is found, said and changeable
- Context: footnote 3 of the table.
- Decision: the author's own words first (a `Procfile`, what the pipeline runs in the container, a script in front), then what the tool in the repository always needs. It runs unless a person says otherwise, because an application without tables is broken for certain, and a command that fails stops the release with its output.
- Alternatives: only asking (the person would be asked something the repository already says); staying silent (what happened).
- Weakness: a command that is right in the author's pipeline may need something the image does not have. The release then stops before anything is replaced, and says so.
- Market: Railway [11] and Render [12] have a field for such a command, which a person fills in.
- ADR candidate: no.

### DR.3: What is known to fail is said before the approval, and does not stop it
- Context: the voting example passed every check and could not work.
- Decision: a warning on the page of the plan and of the running deployment. It is not a blocker, because a name in the code may have a second way that the analysis does not see.
- Alternatives: refusing the deployment (wrong in the cases just named); making the name work (section 7, point 3).
- ADR candidate: no.

### What these ten taught us about checks
A health check says that something answers. It does not say that the application works: two of ten were green and could not do their work. For the voting example the numbers knew it all along: its database had no connection the whole time. **[J]** An application that has a database and still has not connected to it after its first visitors should be a warning on its page.

## 7. What keeps CloudPilot from competing, and what to do about it

In the order of what it brings. The first needs a decision of the owner.

### 1. One foundation for an AWS account instead of one for every environment
Today every environment has a network, a load balancer and CloudFront's way into it. That is 13 of the 17 minutes, $19.27 of the $32.53 a month, and the limit of four environments at once.

| | Today | A shared foundation | ECS Express Mode |
|---|---|---|---|
| What it is | Everything for each environment | One network, one load balancer, and doors for CloudFront that are made in advance when the account is connected. An environment takes a free door | AWS's own shared balancer with an address of AWS |
| First deployment of the second and every further application | 17 min | A few minutes, like a site **[J]**: the 13 minutes of balancer and origin are over before anybody asks | Not measured |
| Small application, a month | $32.53 | About $13, plus $19.27 once for all | About $13, plus one balancer |
| Environments in one account | 4 (5 networks, one is AWS's) | 25 services by default (VPC origins of an account [3]), 50 for one load balancer [4] | 25 services for each balancer [5] |
| Kept apart by | Networks | Security groups, roles and secrets of each environment | Security groups and roles |
| Public addresses | CloudFront only | CloudFront only | The balancer is on the internet |
| What it costs us | – | A second stack, its own life and removal, a new version of the onboarding template | The same, and a way in that we do not control |

**Proposal [J]:** the shared foundation for development and preview environments, a network of its own as the choice for production. AWS itself shares one balancer between up to 25 services in its simplest way to run a container [5], and Elastic Beanstalk offers it to save money [6]. ADR candidate: yes → "ADR-092: Environments of an account share a foundation unless they ask for their own".

### 2. A pull request that makes the code ready
The analysis knows the file and the line where the code expects `db`, `localhost` or a file on the disk. The assistant explains it. The step that is missing is a pull request with the change, which the person reads and merges. We did not find it in the documentation that we read for this comparison, and it turns "it will not work" into "press here". It fits our rule: the AI proposes, a person approves.

### 3. Names of Docker Compose
`db` and `redis` could be made to work with a private zone ($0.50 a month and rights in Route 53). It would not have saved the voting example, whose password is written in its code as well. Worth less than point 2.

### 4. An address for each web service of an environment
The two pages of the voting example share one address, the second under a path. Applications that write links from `/` break there. A distribution of its own costs nothing by the month.

### 5. Smaller things
In the very first release of an environment AWS starts a task before the migrations have run, because the scaling rule asks for one at once; a second start follows after them, so nobody sees it, and it costs some seconds · a cheap size on one small server that CloudPilot makes and its agent runs · applications in a folder named `docs` are ignored · the agent of a server does not know `{{NAME}}` and still wants 200 to 399 from a health check · the network's way out is replaced for about a second in a release of CloudPilot.

## 8. Market comparison

| | CloudPilot, measured | Flightcontrol | Porter | AWS ECS Express Mode |
|---|---|---|---|---|
| Runs in the customer's account | Yes | Yes | Yes | Yes |
| First deployment | 17 min, a site 3 min | "up to ~15 minutes" in the guide of a customer of theirs [7] | A cluster first: 30 to 45 minutes [8] | Not measured |
| Lowest price at AWS, a month | $32.53, a site $0 | Shared load balancer for previews [9] | About $201 to $225 for the default cluster [8][10] | One balancer for up to 25 services [5] |
| Needs from the customer | A repository | A repository | A repository | An image and two roles [5] |
| Plan and price before anything is created, approved by a person | Yes | Not found | Prices of the cluster [8] | No |
| Says why something does not work, from the code and the numbers | Yes, tried with a real model | Not compared | Not compared | No |

Retrieved 2026-12-24:
[1] docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-vpc-origins.html ·
[2] docs.railway.com/variables ·
[3] docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-limits.html ·
[4] docs.aws.amazon.com/elasticloadbalancing/latest/network/load-balancer-limits.html ·
[5] aws.amazon.com/about-aws/whats-new/2025/11/announcing-amazon-ecs-express-mode ·
[6] docs.aws.amazon.com/elasticbeanstalk/latest/dg/environments-cfg-alb-shared.html ·
[7] docs.webstudio.is/university/self-hosting/flightcontrol ·
[8] docs.porter.run/cloud-accounts/creating-a-cluster ·
[9] flightcontrol.dev/docs/guides/flightcontrol/preview-environment ·
[10] docs.porter.run/cloud-accounts/pricing ·
[11] docs.railway.com/deployments/pre-deploy-command ·
[12] render.com/changelog/predeploy-command

## 9. Open questions for the owner

1. The shared foundation (section 7, point 1): yes or no, and whether production gets a network of its own by default.
2. The pull request that makes the code ready (point 2): whether it comes next.
3. Who may sign in to the pilot. Today anybody with a GitHub account can, and their analyses run on the owner's Claude key.
4. A public address for the onboarding template, so that connecting an AWS account is one click.

## 10. What was not tried

Pushing to a repository of our own, because the secret of GitHub's webhook waits for the owner · previews of pull requests and working hours on real AWS · alarms by e-mail · a customer's domain · an application under real load · a customer's own server.
