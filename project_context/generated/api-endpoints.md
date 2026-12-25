<!-- Written by `python -m app.reference_docs`. Do not edit; change the code instead. -->

# API endpoints

## advice

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/environments/{environment_id}/advice` | AdviceRequest | Whether it is too small, too large, or runs for nobody, from a week of its numbers. |
| POST | `/environments/{environment_id}/advice/use` | AdviceUse | Change the settings and make a plan, which waits for approval. |

## agent

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/agent/install.sh` |  | Installs the agent; the one-time key is its argument. |
| POST | `/agent/v1/join` | JoinRequest | Join |
| GET | `/agent/v1/program` |  | For `cloudpilot-agent update`, which a person starts on the server. |
| POST | `/agent/v1/questions/{question_id}/answer` | Answer | Answer Question |
| POST | `/agent/v1/work` | Greeting | Says that the server is there, and answers with an order or with when to ask again. |
| POST | `/agent/v1/work/{work_id}/outcome` | Outcome | Finish Work |
| POST | `/agent/v1/work/{work_id}/report` | Report | Also without steps, every few seconds: the agent is still at it. While it works it does not ask for work, so questions reach it here. |
| GET | `/agent/v1/work/{work_id}/source` |  | Get Source |

## alerts

| Method | Path | Body | What it does |
|---|---|---|---|
| PATCH | `/channels/{channel_id}` | ChannelUpdate | Change Channel |
| DELETE | `/channels/{channel_id}` |  | Remove Channel |
| POST | `/channels/{channel_id}/test` |  | Sends a message a moment later. How it went is in the list of channels. |
| GET | `/environments/{environment_id}/alerts` |  | List Alerts |
| GET | `/teams/{team_id}/channels` |  | List Channels |
| POST | `/teams/{team_id}/channels` | ChannelCreate | Add Channel |
| POST | `/teams/{team_id}/slack` | SlackRequest | Start Slack |
| POST | `/webhooks/aws-alarms` |  | Amazon SNS brings alarms of customers' accounts. Its signature is what lets it in. |

## analysis

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/analyses/{analysis_id}` |  | Get Analysis By Id |
| GET | `/analyses/{analysis_id}/activity` |  | Agent runs and their tasks, for the live activity view (poll every 1-2 s). |
| POST | `/analyses/{analysis_id}/answers` | AnswersCreate | Answer a BLOCKED analysis's questions; queues a new analysis of the same commit. |
| POST | `/analyses/{analysis_id}/cancel` |  | Cancel Analysis |
| GET | `/analyses/{analysis_id}/services` |  | Get Analysis Services |
| GET | `/projects/{project_id}/analyses` |  | List Project Analyses |
| POST | `/repositories/{repo_id}/analyses` |  | Queue an analysis (202). The worker runs it; poll GET /analyses/{id}. |
| GET | `/repositories/{repo_id}/analyses` |  | List Repository Analyses |

## apps

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/oauth/allow` | Allow | Let the app in, for one team. Only a person who is signed in can. |
| POST | `/oauth/register` | About | The older way for an app to say who it is (RFC 7591). |
| POST | `/oauth/token` |  | A code, or the key for the next hour, becomes a key for /mcp. |
| POST | `/oauth/wish` | Wish | Which app asks, for what, and where the key would go. |
| GET | `/teams/{team_id}/apps` |  | Your connected apps; those of everybody for people who manage the team. |
| DELETE | `/teams/{team_id}/apps/{app_id}` |  | End a connection. The app is out at once. |

## architectures

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/analyses/{analysis_id}/architectures` |  | Generate Architecture From Analysis |
| POST | `/architectures/clarify` | ArchitectureClarifyRequest | Clarify Architecture Workload |
| GET | `/architectures/{architecture_id}/versions/{version_number}` |  | Get Architecture Version Detail |
| POST | `/architectures/{architecture_id}/versions/{version_number}/edit` | ArchitectureEditRequest | Edit Architecture Version Endpoint |
| GET | `/architectures/{architecture_id}/versions/{version_number}/reasons` |  | Explain Architecture Version |
| GET | `/architectures/{architecture_id}/versions/{version_number}/template` |  | Get Architecture Template Endpoint |
| GET | `/projects/{project_id}/architectures` |  | Get Project Architectures |

## assistant

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/assistant/questions` | AskRequest | Ask |
| GET | `/assistant/questions/{question_id}` |  | Ask every second or two until the status is DONE or FAILED. When it is LOOKING, call ``go-on``. |
| POST | `/assistant/questions/{question_id}/go-on` |  | Look at what the assistant asks for, with the rights of the person who asked. Only their page calls this, so nothing is looked at when nobody waits. |
| POST | `/assistant/questions/{question_id}/plan` |  | Make a plan from what the assistant suggests. It waits for approval like every other. |
| GET | `/assistant/questions/{question_id}/thread` |  | This question and the ones it belongs to, oldest first. |
| DELETE | `/assistant/questions/{question_id}/thread` |  | Forget Thread |

## audit

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/teams/{team_id}/audit` |  | Newest first. |
| GET | `/teams/{team_id}/audit/actions` |  | Kinds of entries this team has, for a filter. |
| GET | `/teams/{team_id}/audit/export` |  | Export Audit Log |
| GET | `/teams/{team_id}/audit/verification` |  | Verify Audit Log |

## auth

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/auth/dev-login` | DevLoginRequest | Development only: sign in as a seeded user without GitHub. Returns the key (for Swagger/tools) and sets the same HttpOnly cookie as the GitHub callback (for browsers). |
| POST | `/auth/email-login` | EmailLoginRequest | Sign in or create an account with any email/Gmail address (development/test). |
| GET | `/auth/github/callback` |  | Github Callback |
| GET | `/auth/github/login` |  | Github Login |
| GET | `/auth/gitlab/callback` |  | Gitlab Callback |
| GET | `/auth/gitlab/login` |  | Gitlab Login |
| GET | `/auth/google/callback` |  | Google Callback |
| GET | `/auth/google/login` |  | Google Login |
| POST | `/auth/logout` |  | Logout |
| POST | `/auth/logout-everywhere` |  | End every session of this person, on every device, this one too. API tokens go on. |
| GET | `/auth/me` |  | Read Me |
| DELETE | `/auth/me` |  | Remove everything that says who this person is. Refused while a team depends on them. |
| GET | `/auth/ways` |  | For the page to sign in on: it offers what is set up here. |

## aws accounts

| Method | Path | Body | What it does |
|---|---|---|---|
| PATCH | `/aws-accounts/{account_id}` | AWSAccountUpdate | Update Aws Account |
| GET | `/aws-accounts/{account_id}/onboarding` |  | The CloudFormation template (and how to deploy it) for this account. |
| POST | `/aws-accounts/{account_id}/verify` |  | Real STS AssumeRole with the External ID; also proves it fails without it. |
| GET | `/network/egress-ip` |  | Get Egress Ip |
| POST | `/teams/{team_id}/aws-accounts` | AWSAccountConnectRequest | Connect Aws Account To Team |
| GET | `/teams/{team_id}/aws-accounts` |  | Get Team Aws Accounts |

## billing

| Method | Path | Body | What it does |
|---|---|---|---|
| PUT | `/aws-accounts/{account_id}/costs` | ReadCosts | Read Costs |
| GET | `/invoices/{invoice_id}` |  | Read Invoice |
| POST | `/invoices/{invoice_id}/pay` |  | The address of the payment provider's page for this invoice. |
| GET | `/plans` |  | What CloudPilot costs. Open to everybody. |
| GET | `/plans/estimate` |  | A whole month with this much, in every plan, counted like an invoice. |
| GET | `/teams/{team_id}/billing` |  | The plan, this month until now, the limits the team set, and its invoices. |
| PUT | `/teams/{team_id}/billing/details` | BillingDetails | Set Details |
| PUT | `/teams/{team_id}/billing/limits` | SpendingLimits | Set Limits |
| GET | `/teams/{team_id}/costs` |  | What AWS cost month by month, project by project, in dollars. |
| PUT | `/teams/{team_id}/plan` | PlanChoice | From today on. It is refused while more runs than the plan holds: nothing that runs is ever stopped by a plan. |
| POST | `/webhooks/payments/{name}` |  | What came of a payment. Only a message with the provider's signature counts. |

## changes to the code

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/analyses/{analysis_id}/proposal` |  | What has to change in the code so that it runs in the cloud, and the Dockerfiles CloudPilot wrote for it. |
| POST | `/analyses/{analysis_id}/pull-request` | PullRequestCreate | The chosen files on a new branch, as a pull request that a person merges. |

## clients

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/clients/{client_id}` |  | Read Client |
| PATCH | `/clients/{client_id}` | ClientUpdate | Change Client |
| DELETE | `/clients/{client_id}` |  | Archive Client |
| GET | `/clients/{client_id}/costs` |  | What AWS cost month by month for the projects of this client, in dollars. |
| GET | `/clients/{client_id}/report` |  | Read Report |
| GET | `/projects/{project_id}/handover` |  | Read Handover |
| GET | `/teams/{team_id}/clients` |  | List Clients |
| POST | `/teams/{team_id}/clients` | ClientCreate | Add Client |

## code

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/teams/{team_id}/gitlab` |  | Your GitLab account in this team; those of everybody for people who manage it. |
| POST | `/teams/{team_id}/gitlab` | ConnectStart | Where the browser goes to connect an account, or to allow more or less with it. |
| GET | `/teams/{team_id}/gitlab/projects` |  | List Projects |
| DELETE | `/teams/{team_id}/gitlab/{connection_id}` |  | Disconnect |

## delivery

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/deliveries/{delivery_id}` |  | Get Delivery By Id |
| POST | `/environments/{environment_id}/deliveries` |  | Deploy the newest commit of the branch the environment follows, or the one that is named. Poll GET /deliveries/{id}. |
| GET | `/environments/{environment_id}/delivery` |  | The environment's rule for new code, and what the latest commits led to. |
| PUT | `/environments/{environment_id}/delivery` | DeliveryRule | Set Delivery Rule |

## deployments

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/deployments/{deployment_id}` |  | Get Deployment |
| POST | `/deployments/{deployment_id}/apply` |  | Apply Deployment |
| POST | `/deployments/{deployment_id}/approve` | ApprovalDecisionRequest | ADMIN/OWNER only; the request must carry the hash of the plan that was reviewed. |
| GET | `/deployments/{deployment_id}/audit` |  | Get Deployment Audit |
| POST | `/deployments/{deployment_id}/cancel` |  | Stops a deployment that nobody works on yet. |
| POST | `/deployments/{deployment_id}/promote` | PromoteDeploymentRequest | Plans the same release in another environment, with its own approval. |
| POST | `/environments/{environment_id}/destroy` | DestroyRequest | Removes the environment's infrastructure and proves that nothing is left. |
| POST | `/environments/{environment_id}/rollback` | RollbackDeploymentRequest | Plans an earlier release again: image, variables and secret version together. |
| POST | `/projects/{project_id}/deployments` | DeploymentCreateRequest | Queues the build and the plan. Nothing in AWS runs until the plan is approved and applied. |
| GET | `/projects/{project_id}/deployments` |  | List Deployments |

## environments

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/environments/{environment_id}` |  | Get Environment |
| PATCH | `/environments/{environment_id}` | EnvironmentUpdateRequest | Partial change of the settings. It reaches AWS with the next approved deployment. |
| DELETE | `/environments/{environment_id}` |  | Archive Environment |
| POST | `/environments/{environment_id}/attach` |  | Attach Environment |
| POST | `/environments/{environment_id}/detach` | DetachRequest | It goes on running, and CloudPilot no longer looks after it or charges for it. |
| GET | `/environments/{environment_id}/domain` |  | Read Domain |
| POST | `/environments/{environment_id}/domain` | DomainRequest | Set Domain |
| DELETE | `/environments/{environment_id}/domain` |  | Remove Domain |
| GET | `/environments/{environment_id}/estimate` |  | What this environment runs for the project's code, and what that costs. |
| POST | `/environments/{environment_id}/estimate` | EstimateRequest | Price of a change of the settings; nothing is saved. |
| GET | `/environments/{environment_id}/variables` |  | Read Variables |
| PUT | `/environments/{environment_id}/variables` | VariablesUpdateRequest | Secret values go straight to the customer's AWS Secrets Manager; only names are stored. |
| GET | `/projects/{project_id}/detached` |  | List Detached |
| GET | `/projects/{project_id}/environment-sizes` |  | List Sizes |
| GET | `/projects/{project_id}/environments` |  | List Environments |
| POST | `/projects/{project_id}/environments` | EnvironmentCreateRequest | Create Environment |

## guide

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/guide` |  | List Pages |
| GET | `/guide/{slug}` |  | Read Page |
| GET | `/knowledge/search` |  | Passages of the guide that answer a question. No model writes anything here. |

## infrastructure as code

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/architectures/{architecture_id}/versions/{version_number}/code` |  | The design as OpenTofu code, in the smallest size. |
| GET | `/architectures/{architecture_id}/versions/{version_number}/code.zip` |  | Download Code Of Design |
| GET | `/deployments/{deployment_id}/code` |  | What this deployment applied, as OpenTofu code with its sizes, values and images. |
| GET | `/deployments/{deployment_id}/code.zip` |  | Download Code Of Deployment |

## observe

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/environments/{environment_id}/logs` | LogsRequest | What the application said. A POST because a search term does not belong into an address. |
| POST | `/environments/{environment_id}/metrics` | MetricsRequest | Read Metrics |
| GET | `/readings/{reading_id}` |  | The answer of a server that was asked before. It can be read once. |

## other

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/health/db` |  | Health Db |
| GET | `/meta` |  | For programs without a browser: where people open the same things. |

## overview

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/overview` |  | What waits for a decision, what needs a look, and how every environment is doing. |
| GET | `/overview/crew` |  | What the agents and engines did in the last 30 days in the projects you see. |

## pipelines

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/environments/{environment_id}/pipelines` |  | Read Pipelines |
| POST | `/environments/{environment_id}/pipelines` | TrustCreate | Trust Pipeline |
| DELETE | `/environments/{environment_id}/pipelines/{trust_id}` |  | Remove Pipeline |
| POST | `/pipelines/sign-in` | PipelineSignIn | A run on GitHub Actions shows who it is and gets a key for one environment and one hour. Authenticated by GitHub's signature, not by a session. |

## previews

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/environments/{environment_id}/end` |  | Remove the copy for a pull request now, with everything in it. |
| POST | `/environments/{environment_id}/keep` |  | The copy for a pull request stays a few days longer. |
| GET | `/environments/{environment_id}/previews` |  | The rule for copies of this environment, and the ones that exist. |
| PUT | `/environments/{environment_id}/previews` | PreviewRule | Set Previews |
| GET | `/projects/{project_id}/previews` |  | List Previews |

## projects

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/projects` |  | Get User Projects |
| GET | `/projects/{project_id}` |  | Get Project By Id |
| PATCH | `/projects/{project_id}` | ProjectUpdate | Update Project By Id |
| POST | `/projects/{project_id}/archive` |  | Archive Project By Id |
| GET | `/teams/{team_id}/projects` |  | Get Team Projects |
| POST | `/teams/{team_id}/projects` | ProjectCreate | Create Project In Team |

## repositories

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/github/access` |  | Which GitHub access modes this deployment has (App, token, anonymous) and the quota. |
| GET | `/projects/{project_id}/repositories` |  | Get Project Repositories |
| POST | `/projects/{project_id}/repositories` | RepositoryConnect | Connect Repo To Project |
| GET | `/repositories/{repo_id}` |  | Get Repository By Id |
| GET | `/repositories/{repo_id}/branches` |  | Get Repository Branches |
| GET | `/repositories/{repo_id}/commits` |  | Commits of ``branch`` (default: the deployment branch). ``refresh=true`` reads GitHub. |
| PUT | `/repositories/{repo_id}/deployment-branch` | DeploymentBranchUpdate | Set Repo Deployment Branch |
| POST | `/repositories/{repo_id}/sync` |  | Sync Repository |

## servers

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/servers/{server_id}` |  | Get Server |
| PATCH | `/servers/{server_id}` | ServerUpdate | Update Server |
| DELETE | `/servers/{server_id}` |  | The server's access ends at once; what runs on it goes on running. |
| POST | `/servers/{server_id}/install-command` |  | Renew Install Command |
| GET | `/teams/{team_id}/servers` |  | List Servers |
| POST | `/teams/{team_id}/servers` | ServerCreate | The answer holds the command to run on the server. It is shown once. |

## status

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/status` |  | How CloudPilot itself is doing. Open to everybody. |

## support

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/support/enter` | DoorKey | Staff come in with a key that the console gave them for one minute. |
| POST | `/support/leave` |  | Leave |
| GET | `/teams/{team_id}/support` |  | Read Support |
| PUT | `/teams/{team_id}/support` | ConsentGive | CloudPilot's staff may look at the team's pages for so many hours, and change nothing. |
| DELETE | `/teams/{team_id}/support` |  | End Support |

## teams

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/invitations/accept` | InvitationKey | Accept Invitation |
| POST | `/invitations/preview` | InvitationKey | Preview Invitation |
| GET | `/teams` |  | Get User Teams |
| POST | `/teams` | TeamCreate | Create New Team |
| GET | `/teams/{team_id}` |  | Get Team By Id |
| PATCH | `/teams/{team_id}` | TeamUpdate | Update Team By Id |
| POST | `/teams/{team_id}/close` | TeamClose | The end of the team for everybody. If there is a last invoice, it has to be paid first. |
| GET | `/teams/{team_id}/closing` |  | What has to be destroyed, detached or paid before the team can end. |
| GET | `/teams/{team_id}/exceptions` |  | Members with another role in one project or environment. |
| POST | `/teams/{team_id}/exceptions` | ExceptionCreate | Add Role Exception |
| DELETE | `/teams/{team_id}/exceptions/{exception_id}` |  | Remove Role Exception |
| GET | `/teams/{team_id}/invitations` |  | Get Open Invitations |
| POST | `/teams/{team_id}/invitations` | InvitationCreate | The answer holds the link for this one person. It is shown once. |
| DELETE | `/teams/{team_id}/invitations/{invitation_id}` |  | Withdraw Invitation |
| GET | `/teams/{team_id}/members` |  | Get Team Members |
| PATCH | `/teams/{team_id}/members/{user_id}` | MemberUpdate | Change Member Role |
| DELETE | `/teams/{team_id}/members/{user_id}` |  | Take somebody out of the team, or leave it. Their API tokens for this team stop working. |

## tokens

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/teams/{team_id}/tokens` |  | List Api Tokens |
| POST | `/teams/{team_id}/tokens` | TokenCreate | The answer holds the token. It is shown once and stored as a hash. |
| DELETE | `/teams/{team_id}/tokens/{token_id}` |  | Revoke Api Token |

## webhooks

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/webhooks/github` |  | Authenticated by HMAC signature, not by cookie (exempt from the Origin check). |
| POST | `/webhooks/gitlab` |  | Authenticated by the secret that CloudPilot gave GitLab for this one project. |

## working hours

| Method | Path | Body | What it does |
|---|---|---|---|
| POST | `/environments/{environment_id}/awake` | AwakeRequest | Start it now, or keep it on, for some hours. |
| DELETE | `/environments/{environment_id}/awake` |  | Back To The Rule |
| GET | `/environments/{environment_id}/hours` |  | Read Hours |
| PUT | `/environments/{environment_id}/hours` | WorkingHours | Set Hours |
| POST | `/environments/{environment_id}/hours/estimate` | WorkingHours | What this rule would save. Nothing is stored. |
