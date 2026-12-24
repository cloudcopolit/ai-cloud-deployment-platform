# Second run on a real AWS account: large applications

Base: `0473c12` → head: the commit that adds this file · Pull requests #127 to #131 and the ones named below · Written 2026-12-24

## 1. Summary

The owner asked for one thing: any application that somebody gives access to has to run, also the large ones with many services, Kafka and several databases; the platform has to design them, write their Terraform, and show every agent that takes part. His own application, Delivery Plus, was the first test, and very large public projects the next.

Before this run CloudPilot told an application of twelve services that it has too many. Now it reads how the containers belong together from the file with which the authors run them, designs all of them, writes the infrastructure as readable code, builds, orders their start and connects them by the names they already use.

**What ran on real AWS and was looked at from outside:**

| Application | What it is | Containers | A month | Result |
|---|---|---|---|---|
| Delivery Plus | The owner's: 13 services in NestJS, Kafka, ten databases, Redis | 15 with the job for the databases | $212.63 | Works. All services ready, restaurants and menus read from PostgreSQL through the gateway, six services in their Kafka groups |
| Google Online Boutique | 11 services in five languages that talk gRPC, Redis | 11 | $161.26 | Works. Catalogue, currencies, a cart with shipping |
| Spring Petclinic Microservices | Config server, Eureka, gateway, six more in Java | 8 | $134.11 | Works **after a repair**: every check was green, and no service found another |
| A page in a private repository | One file | – | $0.01 | A push was live after 99 seconds, and nobody pressed anything |

What the run is worth: seven faults that no test had shown, one of them on the live platform itself (section 4). Every application was removed afterwards. More applications are on their way while this is written; the next pull request adds them, with what everything cost.

## 2. Before → after

| Area | Before | Now | Why it matters |
|---|---|---|---|
| Reading an application | Folder by folder, "too many services" above a few | A `topology` from Compose or Kubernetes manifests: containers, order, names, stores, gaps to fill ([ADR-093](../12-decisions-adr.md)) | A microservice application can be deployed at all |
| Names between services | One balancer, each service had to be told an address | ECS Service Connect with the names from the Compose file ([ADR-094](../12-decisions-adr.md)) | `http://orders:3006` and `kafka:9092` work without a change of the code |
| Data | One database, one cache | One RDS with a database for each service, buckets, folders, brokers and other stores in containers, SQL Server for tests | Ten databases for the price of one |
| Terraform | An address of our repository and a file with values | A folder for each design and each deployment, readable, compared with what is applied in CI ([ADR-096](../12-decisions-adr.md)) | A customer can read it, take it along, and leave |
| Agents page | Four names | Thirteen, with what each did last and how much of it a model decided | The owner's own question |
| Languages with a Dockerfile of ours | Five and static sites | Eight and static sites: PHP, .NET and Rust are new ([ADR-098](../12-decisions-adr.md)) | WordPress, Laravel, Symfony, ASP.NET Core |
| Code that cannot run on AWS | A finding with file and line | The change, as a patch or a pull request ([ADR-097](../12-decisions-adr.md)) | Two of the first ten repositories needed exactly that |
| Networks | One for each environment | Small development environments share one ([ADR-092](../12-decisions-adr.md)) | Being tried on AWS |
| A push | Never proven with the real GitHub | Webhook connected by the platform itself, proven with a real push ([ADR-095](../12-decisions-adr.md)) | |
| A second release | Replaced every container, Kafka too | Leaves alone what it does not change ([ADR-099](../12-decisions-adr.md)) | |

## 3. Times

Seconds from the steps of each deployment.

| | Build | Plan | Apply | Rollout | Removing |
|---|---|---|---|---|---|
| Delivery Plus, first | 215 (15 images) | 19 | 818 | did not end: one service refused to start | |
| Delivery Plus, second, before the repairs | – | 25 | 18 | 1,003 | |
| Delivery Plus, third, after the repairs | – | 48 | 25 | 170 | |
| Online Boutique | 123 | 18 | 804 | 120 | 857 |
| Petclinic, first | 74 | 16 | 805 | 561 | |
| Petclinic, second | – | 20 | 16 | 200 | about 1,000 |
| Page by a push | 23 | 15 | 19 | 27 | |

A Java service needs one to two minutes to start on a quarter of a processor, and Service Connect puts a small program beside it that takes its share. AWS recommends another quarter of a processor for that program [1]. The smallest size keeps the price low and makes the first release slow; the size of each service can be changed on the page of the environment.

## 4. What was repaired

| What happened on real AWS | Now |
|---|---|
| **The rules refused every deployment with a network** ("Accepts an address range"), live, from the release of the shared network until #131. The rule for CloudFront's door had got an index in its address; the plans the rules are tested on were recorded before, so every test was green | The rule knows the address, the plans are recorded again with three more applications, and CI compares them with what the stack plans |
| The second release of Delivery Plus replaced Kafka although nothing about it was new. Every service lost its connection, two never found back, and the release waited 1,003 seconds for containers that ran already | What is as wanted stays; what runs is there for the others |
| Petclinic: every check green, every page of data "503". Spring Cloud told Eureka the address 169.254.172.2, a network card of AWS that each task has, the same for everybody | The design tells Spring Cloud which network its address has to come from, when the code uses a registry |
| A service that refuses to start (`payment-service` says so itself) kept a release waiting for 20 minutes, and the message was "Essential container in task exited" | A first release ends with the second failure, and quotes the application: "It said: Error: … refuses to start in production" |
| At a first release ECS started one container of the empty version beside the real one, which knew no names and failed | The first release starts without it |
| A design asked for over the API was made for `us-east-1`, where the team has no account | The region of the team's account |
| Petclinic's code is one application, and its repository has manifests that run an image somebody published. The manifests won | One image from elsewhere does not replace the code |
| koel, a Laravel application, was taken for a site of Vue; Laravel Sail for a second service; a pattern `postgres://(.*):(.*)@` and Symfony's `.env.test` for leaked passwords | All four are read right, each with a test |
| A test failed whenever the clock held the number 123, another when a connection was a moment late | Neither looks at the clock |

## 5. Current state

- **Built, tested and seen on AWS:** reading Compose, Service Connect, several databases, Kafka in a container, NAT for many containers, order of the first release, quota check (`compute_room`), release that leaves things alone, webhook and delivery by a push.
- **Built and tested, not seen on AWS:** a second public address for another front, buckets and folders of a large application, Kubernetes manifests as the source, SQL Server in a container, moving into a network from the generated Terraform.
- **Only as far as our rights go:** pull requests with changes. The GitHub App may read, not write.
- **Numbers.** Backend 1,094 tests, AI 634, frontend 210, 18 runs of the stack's own tests, generated Terraform equal to the stack for six cases.
- **Bench of generated Dockerfiles:** 41 of 44 public repositories are built, started and answer, on GitHub Actions. New: WordPress, Laravel, koel, two small PHP pages, ASP.NET Core, Actix.

## 6. Decisions

Each is written with its context and alternatives in [12](../12-decisions-adr.md); here is what matters for judging them.

### DL.1: Read the author's file, not guess from code ([ADR-093](../12-decisions-adr.md))
- **Decision:** the application is described by the Compose file or the manifests its authors run it with. Rules read it, no model.
- **Alternatives:** a model that reads it (it is a format, and one wrong port costs a deployment); one virtual machine with Compose (cheap, and what people want to leave); EKS (a cluster to look after, $73 a month before the first container).
- **Strengths:** works for what nobody can guess: order, names, first scripts, which key is shared. **Weaknesses:** without such a file a large application is still read folder by folder; .NET Aspire describes itself in a program, which we do not read.
- **Market:** Defang takes the same file to a customer's AWS account from the command line [2]. Railway imports a Compose file on its canvas, and its guide maps the services one by one and says that `depends_on` has no equivalent there [3]. **Reversible:** yes. **[J]** Differentiator: nobody we looked at shows the design, its price and its Terraform before anything is made.

### DL.2: Service Connect for names ([ADR-094](../12-decisions-adr.md))
- **Alternatives:** Cloud Map alone (a dead copy is called until its record runs out); one balancer with rules (no names).
- **Strengths:** no change of the code. **Weaknesses:** a program beside every task takes memory and processor; applications that find each other by a registry of their own need care (Eureka, section 4). **Reversible:** costly. **[J]** Neutral.

### DL.3: Kafka and other stores as containers, said to be temporary
- **Decision:** what Amazon runs for hundreds of dollars a month runs as one container, and the design says that its data goes with it. Kafka runs without Zookeeper.
- **Alternatives:** Amazon MSK by default (the smallest costs more than the rest of Delivery Plus together); refusing.
- **Weaknesses:** not for production, and a person has to read that sentence. **[J]** Right for development; for production a managed broker is the next thing to build.

### DL.4: Readable Terraform is generated, one stack is applied ([ADR-096](../12-decisions-adr.md))
- **Weaknesses:** two descriptions of one thing. CI plans both and compares every resource. HashiCorp's Terraform was not tried. **[J]** Differentiator, and honest only as long as CI compares.

### DL.5: Environments share a network through doors ([ADR-092](../12-decisions-adr.md))
- **Decision:** the first small development environment of an account opens six ports of its balancer to others of the same client. Production, restricted environments and applications of many containers have a network of their own.
- **Weaknesses:** a host cannot leave before its guests, and says so. **Reversible:** each environment can ask for a network of its own.

### DL.6: CloudPilot connects its own webhook ([ADR-095](../12-decisions-adr.md))
- **Decision:** after each release the API tells GitHub the address and the secret as the App itself. Nobody sees or carries the value.

### DL.7: Changes to code by rules, as a patch or a pull request ([ADR-097](../12-decisions-adr.md))
- **Weaknesses:** waits for the right to write. No rule for Go.

### DL.8: PHP, .NET and Rust in the same writer ([ADR-098](../12-decisions-adr.md))
- **Alternatives:** buildpacks, Railpack: more languages at once, and an image nobody can read. **[J]** Parity with Railway and Render in languages, ahead in what can be read.

### DL.9: A release leaves alone what it does not change ([ADR-099](../12-decisions-adr.md))
- **[J]** Not visible until it is wrong, and then it is the only thing visible.

### DL.10: Secrets in an author's files are warnings when they open nothing outside
- **Decision:** a password for a container on the author's machine, or a value for tests, does not stop a deployment: CloudPilot never uses it, the stack makes its own. A password with a public address still stops it.

## 7. Strengths and weaknesses

**Better than what we compared with [J]:** one address of a repository gives a design with a price, the Terraform, the quota that would stop it, and a running copy in the customer's own account; what went wrong is said in the words of the application.

**Weak:**
1. **Green is not the same as working.** Petclinic passed every check of ours while no page had data. A check that asks a page with data, or reads the first minutes of the logs for errors, would have seen it.
2. A first deployment still takes 17 to 25 minutes, thirteen of them AWS.
3. A large application costs $130 to $230 a month in its smallest form, most of it the containers.
4. Accounts begin with 6 processors on Fargate. The plan says so before anything is made, and AWS decides about more.
5. A broker in a container loses its topics when its own definition changes.
6. Connection strings that hold a password inside a longer text (common in .NET) have to be given as a whole secret.
7. The pull request with changes and the one with Terraform wait for rights of our App.

## 8. What to compare next

| Question | Options | For | Against |
|---|---|---|---|
| A broker for production | Amazon MSK Serverless · MSK Express · Redpanda or Confluent by address · SQS where the code allows | Data that stays | Price from the first hour, or a change of the code |
| Seeing that an application works, not only answers | A page with data that a person names · errors in the first logs · a request the assistant proposes | Finds what Petclinic had | Noise |
| Cheaper copies for development | Fargate Spot · ARM · sleeping at night (built, off) | Up to 70% | Interruptions; images for another processor |

## 9. What was not tried

Orders and payments in the shops (no accounts were made and no form with a card was sent), HashiCorp's Terraform, taking over an environment with the generated code, promotion between two real environments of a large application, a load test of one, Kubernetes manifests on AWS, and repositories above the limits of the analysis.

## Sources

Read on 2026-12-24.

1. AWS, Amazon ECS Service Connect components: https://docs.aws.amazon.com/AmazonECS/latest/developerguide/service-connect-concepts-deploy.html
2. Defang, FastAPI deployment, Heroku and Defang: https://dev.to/defanglabs/fastapi-deployment-heroku-vs-defang-fgh
3. Railway, Deploy a Docker Compose app to production: https://railway.com/guides/docker-compose
