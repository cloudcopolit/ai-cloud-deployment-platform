<!-- Written by `python -m app.reference_docs`. Do not edit; change the code instead. -->

# Database schema

48 tables.

## agent_runs

One execution of one AI agent inside a job: the trace behind the live activity view.

| Column | Type | Null | References |
|---|---|:-:|---|
| project_id | UUID | no | projects.id |
| analysis_id | UUID | yes | repository_analyses.id |
| deployment_id | UUID | yes |  |
| incident_id | UUID | yes |  |
| agent_type | VARCHAR(24) | no |  |
| model | VARCHAR(128) | yes |  |
| status | VARCHAR(16) | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| started_at | TIMESTAMP WITH TIME ZONE | yes |  |
| completed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| input_data | JSONB | yes |  |
| output_data | JSONB | yes |  |
| usage | JSONB | yes |  |
| error_code | VARCHAR(64) | yes |  |
| error_message | TEXT | yes |  |
| **id** | UUID | no |  |

- `ck_agent_runs_agent_type_valid`: agent_type IN ('ORCHESTRATOR','ANALYSIS','ARCHITECTURE','DIAGNOSIS','HEALING')
- `ck_agent_runs_status_valid`: status IN ('QUEUED','RUNNING','SUCCESS','BLOCKED','FAILED','TIMED_OUT','CANCELLED')

## agent_tasks

An ordered step inside an agent run (fetch tree, detect, validate, …).

| Column | Type | Null | References |
|---|---|:-:|---|
| agent_run_id | UUID | no | agent_runs.id |
| task_type | VARCHAR(48) | no |  |
| status | VARCHAR(16) | no |  |
| step_order | INTEGER | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| input_data | JSONB | yes |  |
| output_data | JSONB | yes |  |
| started_at | TIMESTAMP WITH TIME ZONE | yes |  |
| completed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| error_code | VARCHAR(64) | yes |  |
| error_message | TEXT | yes |  |
| **id** | UUID | no |  |

- `ck_agent_tasks_status_valid`: status IN ('QUEUED','RUNNING','SUCCESS','FAILED','SKIPPED')
- `ck_agent_tasks_step_order_positive`: step_order > 0

## ai_calls

One call to a language model, for costs, limits and the health of providers. No prompt, no answer.

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | yes | teams.id |
| task | VARCHAR(48) | no |  |
| provider | VARCHAR(24) | no |  |
| model | VARCHAR(128) | yes |  |
| outcome | VARCHAR(24) | no |  |
| input_tokens | INTEGER | no |  |
| output_tokens | INTEGER | no |  |
| cost_usd | NUMERIC(12, 6) | yes |  |
| latency_ms | INTEGER | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

## alerts

Something that is wrong with an environment, from when it began until it was over. One row for each time; at most one is open for the same thing.

| Column | Type | Null | References |
|---|---|:-:|---|
| environment_id | UUID | no | environments.id |
| kind | VARCHAR(20) | no |  |
| subject | VARCHAR(64) | no |  |
| status | VARCHAR(8) | no |  |
| message | VARCHAR(500) | no |  |
| opened_at | TIMESTAMP WITH TIME ZONE | no |  |
| closed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_alerts_ck_alerts_closed_has_time`: (status = 'CLOSED') = (closed_at IS NOT NULL)
- `ck_alerts_ck_alerts_kind`: kind IN ('SITE_DOWN','NOT_RUNNING','CPU_HIGH','MEMORY_HIGH','ERRORS_HIGH','STORAGE_LOW','SERVER_SILENT')
- `ck_alerts_ck_alerts_status`: status IN ('OPEN','CLOSED')
- `uq_alerts_one_open`: unique on environment_id, kind, subject

## api_tokens

A key for the command line or a pipeline: one person, one team, fewer rights than the person has. Only its hash is stored.

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| user_id | UUID | no | users.id |
| environment_id | UUID | yes | environments.id |
| name | VARCHAR(60) | no |  |
| prefix | VARCHAR(12) | no |  |
| token_hash | VARCHAR(64) | no |  |
| scopes | JSONB | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| expires_at | TIMESTAMP WITH TIME ZONE | no |  |
| last_used_at | TIMESTAMP WITH TIME ZONE | yes |  |
| revoked_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

## approvals

| Column | Type | Null | References |
|---|---|:-:|---|
| deployment_id | UUID | yes | deployments.id |
| requested_by | UUID | no | users.id |
| approved_by | UUID | yes | users.id |
| approved_with | VARCHAR(60) | yes |  |
| in_advance | BOOLEAN | no |  |
| status | VARCHAR(16) | no |  |
| reason | TEXT | yes |  |
| requested_at | TIMESTAMP WITH TIME ZONE | no |  |
| decided_at | TIMESTAMP WITH TIME ZONE | yes |  |
| plan_hash | VARCHAR(64) | yes |  |
| expires_at | TIMESTAMP WITH TIME ZONE | yes |  |
| consumed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_approvals_ck_approvals_status`: status IN ('PENDING','APPROVED','REJECTED','EXPIRED','SUPERSEDED','CONSUMED')

## architecture_versions

| Column | Type | Null | References |
|---|---|:-:|---|
| architecture_id | UUID | no | architectures.id |
| version_number | INTEGER | no |  |
| source_analysis_id | UUID | yes | repository_analyses.id |
| status | VARCHAR(16) | no |  |
| architecture_data | JSONB | no |  |
| created_by | UUID | yes | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

- `ck_architecture_versions_ck_architecture_versions_status`: status IN ('DRAFT','VALIDATED','INVALID','APPROVED','SUPERSEDED')
- `ck_architecture_versions_ck_architecture_versions_version_number`: version_number > 0

## architectures

| Column | Type | Null | References |
|---|---|:-:|---|
| project_id | UUID | no | projects.id |
| name | VARCHAR(255) | no |  |
| status | VARCHAR(16) | no |  |
| **id** | UUID | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |

- `ck_architectures_ck_architectures_status`: status IN ('ACTIVE','ARCHIVED')

## assistant_notes

What a look found, for as long as the answer takes. Unlogged like a server's answers: log lines of a customer belong in no backup of ours.

| Column | Type | Null | References |
|---|---|:-:|---|
| question_id | UUID | no | assistant_questions.id |
| number | INTEGER | no |  |
| look | JSONB | no |  |
| found | TEXT | yes |  |
| failed | BOOLEAN | no |  |
| deployments | JSONB | no |  |
| pages | JSONB | no |  |
| reading_id | UUID | yes |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

- `ix_assistant_notes_question_id_number`: unique on question_id, number

## assistant_questions

A question to the assistant and its answer. Only the person who asked sees it; it is deleted after 30 days, or when they say so (ADR-067).

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| user_id | UUID | no | users.id |
| thread_id | UUID | no |  |
| environment_id | UUID | yes | environments.id |
| deployment_id | UUID | yes | deployments.id |
| question | VARCHAR(2000) | no |  |
| about | VARCHAR(200) | no |  |
| may_look_at | JSONB | no |  |
| may_propose | BOOLEAN | no |  |
| status | VARCHAR(10) | no |  |
| round | INTEGER | no |  |
| wanted | JSONB | no |  |
| steps | JSONB | no |  |
| answer | JSONB | yes |  |
| error_message | VARCHAR(300) | yes |  |
| held_until | TIMESTAMP WITH TIME ZONE | yes |  |
| attempts | INTEGER | no |  |
| used_deployment_id | UUID | yes | deployments.id |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| completed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_assistant_questions_ck_assistant_questions_status`: status IN ('QUEUED','THINKING','LOOKING','DONE','FAILED')

## audit_logs

Append-only (a trigger rejects UPDATE/DELETE) and hash-chained per team (ADR-030).

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| actor_user_id | UUID | yes | users.id |
| actor_token | VARCHAR(60) | yes |  |
| action | VARCHAR(48) | no |  |
| target_type | VARCHAR(32) | no |  |
| target_id | VARCHAR(64) | yes |  |
| plan_hash | VARCHAR(64) | yes |  |
| ip | VARCHAR(64) | yes |  |
| user_agent | VARCHAR(255) | yes |  |
| correlation_id | VARCHAR(64) | yes |  |
| details | JSONB | no |  |
| prev_hash | VARCHAR(64) | yes |  |
| entry_hash | VARCHAR(64) | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

## aws_accounts

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| aws_account_id | VARCHAR(12) | no |  |
| role_arn | TEXT | yes |  |
| readonly_role_arn | TEXT | yes |  |
| external_id | VARCHAR(64) | no |  |
| default_region | VARCHAR(32) | no |  |
| status | VARCHAR(24) | no |  |
| connected_at | TIMESTAMP WITH TIME ZONE | no |  |
| last_verified_at | TIMESTAMP WITH TIME ZONE | yes |  |
| state_bucket | VARCHAR(63) | yes |  |
| boundary_arn | TEXT | yes |  |
| onboarding_stack | VARCHAR(128) | yes |  |
| verified_identity_arn | TEXT | yes |  |
| external_id_enforced | BOOLEAN | yes |  |
| verification_message | TEXT | yes |  |
| onboarding_version | INTEGER | yes |  |
| **id** | UUID | no |  |

- `ck_aws_accounts_ck_aws_accounts_status`: status IN ('PENDING_VERIFICATION','ACTIVE','VERIFICATION_FAILED','DISCONNECTED')

## branches

| Column | Type | Null | References |
|---|---|:-:|---|
| repository_id | UUID | no | repositories.id |
| name | VARCHAR(255) | no |  |
| is_default | BOOLEAN | no |  |
| is_deployment_branch | BOOLEAN | no |  |
| **id** | UUID | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |

- `uq_branches_one_deployment_branch`: unique on repository_id

## commits

A commit CloudPilot has seen: listed for a branch picker, pushed to the deployment branch (webhook) or analyzed. ``branch_id`` is the branch it was first seen on; a SHA is stored once per repository.

| Column | Type | Null | References |
|---|---|:-:|---|
| repository_id | UUID | no | repositories.id |
| branch_id | UUID | no | branches.id |
| sha | VARCHAR(40) | no |  |
| message | TEXT | no |  |
| author_name | VARCHAR(255) | yes |  |
| committed_at | TIMESTAMP WITH TIME ZONE | no |  |
| detected_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

## deliveries

The way of one commit into one environment: the repository's own checks, the analysis of the new code, and the deployment it became.

| Column | Type | Null | References |
|---|---|:-:|---|
| environment_id | UUID | no | environments.id |
| repository_id | UUID | no | repositories.id |
| commit_id | UUID | no | commits.id |
| branch_name | VARCHAR(255) | no |  |
| requested_by | UUID | yes | users.id |
| from_pipeline | BOOLEAN | no |  |
| status | VARCHAR(16) | no |  |
| reason | TEXT | yes |  |
| checks | JSONB | no |  |
| analysis_id | UUID | yes | repository_analyses.id |
| deployment_id | UUID | yes | deployments.id |
| github_deployment_id | VARCHAR(32) | yes |  |
| github_state | VARCHAR(16) | yes |  |
| next_at | TIMESTAMP WITH TIME ZONE | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| completed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_deliveries_ck_deliveries_status`: status IN ('CHECKING','ANALYZING','READY','DEPLOYING','UNDOING','SUCCESS','FAILED','BLOCKED','SUPERSEDED')

## deployment_steps

| Column | Type | Null | References |
|---|---|:-:|---|
| deployment_id | UUID | no | deployments.id |
| step_type | VARCHAR(32) | no |  |
| step_order | INTEGER | no |  |
| status | VARCHAR(16) | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| started_at | TIMESTAMP WITH TIME ZONE | yes |  |
| completed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| error_code | VARCHAR(64) | yes |  |
| error_message | TEXT | yes |  |
| input_data | JSONB | yes |  |
| output_data | JSONB | yes |  |
| **id** | UUID | no |  |

- `ck_deployment_steps_ck_deployment_steps_status`: status IN ('QUEUED','RUNNING','SUCCESS','FAILED','SKIPPED')
- `ck_deployment_steps_ck_deployment_steps_step_order`: step_order > 0

## deployments

| Column | Type | Null | References |
|---|---|:-:|---|
| project_id | UUID | no | projects.id |
| repository_id | UUID | no | repositories.id |
| commit_id | UUID | no | commits.id |
| architecture_version_id | UUID | no | architecture_versions.id |
| analysis_id | UUID | no | repository_analyses.id |
| aws_account_id | UUID | yes | aws_accounts.id |
| server_id | UUID | yes | servers.id |
| created_with | VARCHAR(60) | yes |  |
| status | VARCHAR(24) | no |  |
| trigger_type | VARCHAR(16) | no |  |
| environment_id | UUID | no | environments.id |
| promoted_from_id | UUID | yes | deployments.id |
| rolled_back_from_id | UUID | yes | deployments.id |
| rollback_target_id | UUID | yes | deployments.id |
| image_uri | TEXT | yes |  |
| config | JSONB | no |  |
| plan_hash | VARCHAR(64) | yes |  |
| plan_summary | JSONB | yes |  |
| cost_estimate | JSONB | yes |  |
| policy_results | JSONB | yes |  |
| outputs | JSONB | yes |  |
| health | JSONB | yes |  |
| destroy_check | JSONB | yes |  |
| sessions | JSONB | no |  |
| attempts | INTEGER | no |  |
| locked_by | VARCHAR(64) | yes |  |
| heartbeat_at | TIMESTAMP WITH TIME ZONE | yes |  |
| deadline_at | TIMESTAMP WITH TIME ZONE | yes |  |
| cancel_requested | BOOLEAN | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| started_at | TIMESTAMP WITH TIME ZONE | yes |  |
| completed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| error_code | VARCHAR(64) | yes |  |
| error_message | TEXT | yes |  |
| created_by | UUID | yes | users.id |
| replan_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_deployments_ck_deployments_one_place`: (aws_account_id IS NULL) <> (server_id IS NULL)
- `ck_deployments_ck_deployments_status`: status IN ('SOURCE_QUEUED','FETCHING_SOURCE','QUEUED','BUILDING','PLANNING','AWAITING_APPROVAL','BLOCKED','APPLY_QUEUED','APPLYING','VERIFY_QUEUED','VERIFYING','SUCCESS','FAILED','TIMED_OUT','CANCELLED','DESTROY_QUEUED','DESTROYING','DESTROYED','DESTROY_FAILED')
- `ck_deployments_ck_deployments_trigger_type`: trigger_type IN ('MANUAL','AUTO','RETRY','HEALING')
- `uq_deployments_in_progress`: unique on environment_id

## environment_domains

The customer's own address for an environment and its certificate.

| Column | Type | Null | References |
|---|---|:-:|---|
| environment_id | UUID | no | environments.id |
| name | VARCHAR(253) | no |  |
| certificate_arn | TEXT | yes |  |
| status | VARCHAR(24) | no |  |
| validation_records | JSONB | no |  |
| **id** | UUID | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |

- `ck_environment_domains_ck_environment_domains_status`: status IN ('PENDING_VALIDATION','ISSUED','FAILED')

## environment_variables

Name and kind of one variable. A secret's value is written to the customer's AWS account and never stored: the constraint makes that impossible, not just unintended. For a server it is kept sealed, and only that server has the key (ADR-056).

| Column | Type | Null | References |
|---|---|:-:|---|
| environment_id | UUID | no | environments.id |
| name | VARCHAR(128) | no |  |
| kind | VARCHAR(8) | no |  |
| plain_value | TEXT | yes |  |
| sealed_value | TEXT | yes |  |
| updated_by | UUID | yes | users.id |
| **id** | UUID | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |

- `ck_environment_variables_ck_environment_variables_kind`: kind IN ('plain','secret')
- `ck_environment_variables_ck_environment_variables_no_secret`: kind = 'plain' OR plain_value IS NULL
- `ck_environment_variables_ck_environment_variables_only_secrets_sealed`: kind = 'secret' OR sealed_value IS NULL

## environments

One running copy of a project: where it runs, size, access, variables and domain. Every deployment of the environment updates the same infrastructure (ADR-036).

| Column | Type | Null | References |
|---|---|:-:|---|
| project_id | UUID | no | projects.id |
| aws_account_id | UUID | yes | aws_accounts.id |
| server_id | UUID | yes | servers.id |
| server_port | INTEGER | yes |  |
| name | VARCHAR(20) | no |  |
| size | VARCHAR(16) | no |  |
| settings | JSONB | no |  |
| restricted | BOOLEAN | no |  |
| four_eyes | BOOLEAN | no |  |
| assistant_logs | BOOLEAN | no |  |
| delivery | JSONB | no |  |
| previews | JSONB | no |  |
| previews_checked_at | TIMESTAMP WITH TIME ZONE | yes |  |
| preview_of_id | UUID | yes | environments.id |
| preview | JSONB | yes |  |
| expires_at | TIMESTAMP WITH TIME ZONE | yes |  |
| hours | JSONB | no |  |
| power | VARCHAR(8) | no |  |
| power_since | TIMESTAMP WITH TIME ZONE | yes |  |
| power_error | VARCHAR(300) | yes |  |
| power_next_at | TIMESTAMP WITH TIME ZONE | yes |  |
| awake_until | TIMESTAMP WITH TIME ZONE | yes |  |
| branch_checked_at | TIMESTAMP WITH TIME ZONE | yes |  |
| protected | BOOLEAN | no |  |
| secret_arn | TEXT | yes |  |
| secret_version_id | VARCHAR(64) | yes |  |
| created_by | UUID | yes | users.id |
| archived_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |

- `ck_environments_ck_environments_one_place`: aws_account_id IS NULL OR server_id IS NULL
- `ck_environments_ck_environments_power`: power IN ('ON','STOPPING','OFF','STARTING')
- `ck_environments_ck_environments_preview_whole`: (preview_of_id IS NULL) = (preview IS NULL)
- `ck_environments_ck_environments_size`: size IN ('development','staging','production')

## infrastructure_resources

| Column | Type | Null | References |
|---|---|:-:|---|
| deployment_id | UUID | no | deployments.id |
| resource_type | VARCHAR(64) | no |  |
| resource_name | VARCHAR(255) | no |  |
| aws_resource_id | VARCHAR(255) | yes |  |
| aws_arn | TEXT | yes |  |
| region | VARCHAR(32) | no |  |
| status | VARCHAR(16) | no |  |
| metadata | JSONB | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

- `ck_infrastructure_resources_ck_infrastructure_resources_status`: status IN ('CREATING','ACTIVE','FAILED','DESTROYED')

## knowledge_passages

A section of a page that can be found by its words and, when an embedding model is configured, by its meaning.

| Column | Type | Null | References |
|---|---|:-:|---|
| source | VARCHAR(100) | no |  |
| anchor | VARCHAR(200) | no |  |
| position | INTEGER | no |  |
| title | VARCHAR(200) | no |  |
| heading | VARCHAR(200) | no |  |
| text | TEXT | no |  |
| codes | VARCHAR(64)[] | no |  |
| content_hash | VARCHAR(64) | no |  |
| words | TSVECTOR | no |  |
| embedding | vector | yes |  |
| embedding_model | VARCHAR(128) | yes |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

## limit_overrides

Another limit than the plan's, for one team and until a day.

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| limit_key | VARCHAR(48) | no |  |
| value | INTEGER | no |  |
| until | TIMESTAMP WITH TIME ZONE | no |  |
| reason | TEXT | no |  |
| made_by | UUID | no | staff_users.id |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| ended_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_limit_overrides_ck_limit_overrides_value`: value >= 0
- `uq_limit_overrides_team_id_limit_key`: unique on team_id, limit_key

## notification_channels

Where a team wants to be told, and about what.

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| kind | VARCHAR(10) | no |  |
| name | VARCHAR(80) | no |  |
| user_id | UUID | yes | users.id |
| project_id | UUID | yes | projects.id |
| topics | JSONB | no |  |
| sealed | TEXT | yes |  |
| last_sent_at | TIMESTAMP WITH TIME ZONE | yes |  |
| last_error | VARCHAR(300) | yes |  |
| created_by | UUID | no | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| removed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_notification_channels_ck_channels_email_user`: (kind = 'EMAIL') = (user_id IS NOT NULL)
- `ck_notification_channels_ck_channels_have_address`: kind = 'EMAIL' OR sealed IS NOT NULL OR removed_at IS NOT NULL
- `ck_notification_channels_ck_channels_kind`: kind IN ('EMAIL','SLACK','WEBHOOK')

## notifications

One message to one channel. It is written with what it tells about, in one transaction, and sent by a worker.

| Column | Type | Null | References |
|---|---|:-:|---|
| channel_id | UUID | no | notification_channels.id |
| environment_id | UUID | yes | environments.id |
| event | VARCHAR(32) | no |  |
| message | JSONB | no |  |
| status | VARCHAR(10) | no |  |
| attempts | INTEGER | no |  |
| next_at | TIMESTAMP WITH TIME ZONE | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

- `ck_notifications_ck_notifications_status`: status IN ('QUEUED','SENT','GIVEN_UP')

## pipeline_trusts

Runs of one repository on GitHub Actions may deploy to one environment, without a key that somebody has to store: GitHub signs who they are (ADR-069). They act for the person who allowed it, for as long as that person may do it.

| Column | Type | Null | References |
|---|---|:-:|---|
| environment_id | UUID | no | environments.id |
| github_repository_id | VARCHAR(50) | no |  |
| repository | VARCHAR(200) | no |  |
| ref | VARCHAR(255) | no |  |
| github_environment | VARCHAR(255) | yes |  |
| created_by | UUID | no | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| last_used_at | TIMESTAMP WITH TIME ZONE | yes |  |
| removed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

## plans

Catalog of subscription plans (FREE, STANDARD).

| Column | Type | Null | References |
|---|---|:-:|---|
| code | VARCHAR(30) | no |  |
| name | VARCHAR(100) | no |  |
| monthly_price | NUMERIC(10, 2) | no |  |
| currency | VARCHAR(3) | no |  |
| billing_interval | VARCHAR(10) | no |  |
| limits | JSONB | no |  |
| is_active | BOOLEAN | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

- `ck_plans_interval_valid`: billing_interval IN ('MONTHLY','YEARLY')

## projects

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| name | VARCHAR(255) | no |  |
| description | TEXT | yes |  |
| status | VARCHAR(20) | no |  |
| **id** | UUID | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |

- `ck_projects_status_valid`: status IN ('ACTIVE','ARCHIVED')

## rate_limit_buckets

Fixed-window counters for rate limits (ADR-031).

| Column | Type | Null | References |
|---|---|:-:|---|
| **key** | VARCHAR(200) | no |  |
| **window_start** | TIMESTAMP WITH TIME ZONE | no |  |
| count | INTEGER | no |  |

## repositories

GitHub repository metadata only. Source code is never stored.

| Column | Type | Null | References |
|---|---|:-:|---|
| project_id | UUID | no | projects.id |
| github_repository_id | VARCHAR(50) | no |  |
| owner | VARCHAR(255) | no |  |
| name | VARCHAR(255) | no |  |
| url | VARCHAR(500) | no |  |
| default_branch | VARCHAR(255) | no |  |
| is_private | BOOLEAN | no |  |
| access_mode | VARCHAR(16) | no |  |
| last_synced_at | TIMESTAMP WITH TIME ZONE | yes |  |
| connected_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

- `ck_repositories_access_mode_valid`: access_mode IN ('GITHUB_APP','TOKEN','ANONYMOUS')

## repository_analyses

| Column | Type | Null | References |
|---|---|:-:|---|
| repository_id | UUID | no | repositories.id |
| commit_id | UUID | no | commits.id |
| status | VARCHAR(16) | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| started_at | TIMESTAMP WITH TIME ZONE | yes |  |
| completed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| requested_by | UUID | yes | users.id |
| report_schema_version | VARCHAR(8) | yes |  |
| error_code | VARCHAR(64) | yes |  |
| error_message | TEXT | yes |  |
| analysis_data | JSONB | yes |  |
| branch_name | VARCHAR(255) | yes |  |
| parent_analysis_id | UUID | yes | repository_analyses.id |
| user_answers | JSONB | no |  |
| idempotency_key | VARCHAR(64) | yes |  |
| attempts | INTEGER | no |  |
| locked_by | VARCHAR(64) | yes |  |
| heartbeat_at | TIMESTAMP WITH TIME ZONE | yes |  |
| deadline_at | TIMESTAMP WITH TIME ZONE | yes |  |
| cancel_requested | BOOLEAN | no |  |
| warnings | JSONB | no |  |
| **id** | UUID | no |  |

- `ck_repository_analyses_ck_repository_analyses_status`: status IN ('QUEUED','RUNNING','SUCCESS','BLOCKED','FAILED','TIMED_OUT','CANCELLED')
- `uq_repository_analyses_requested_by_idempotency_key`: unique on requested_by, idempotency_key

## role_overrides

Another role for one member in one project, or in one of its environments.

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| user_id | UUID | no | users.id |
| project_id | UUID | no | projects.id |
| environment_id | UUID | yes | environments.id |
| role | VARCHAR(20) | no |  |
| created_by | UUID | no | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

- `ck_role_overrides_ck_role_overrides_role`: role IN ('OWNER','ADMIN','DEVELOPER','APPROVER','BILLING','VIEWER') AND role <> 'OWNER'
- `uq_role_overrides_place`: unique on user_id, project_id, environment_id

## server_questions

Something somebody wants to see from a server now. Unlogged: its rows are in no backup and on no standby, and they live for minutes (app/servers/questions.py).

| Column | Type | Null | References |
|---|---|:-:|---|
| server_id | UUID | no | servers.id |
| environment_id | UUID | no | environments.id |
| asked_by | UUID | no | users.id |
| kind | VARCHAR(16) | no |  |
| question | JSONB | no |  |
| status | VARCHAR(16) | no |  |
| answer | JSONB | yes |  |
| message | VARCHAR(300) | yes |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

- `ck_server_questions_ck_server_questions_kind`: kind IN ('LOGS','METRICS')
- `ck_server_questions_ck_server_questions_status`: status IN ('ASKED','TAKEN','DONE','FAILED')

## server_work

One signed order for one server. The deploy runner writes it after it has checked the approval; the API only passes it on and cannot make one.

| Column | Type | Null | References |
|---|---|:-:|---|
| server_id | UUID | no | servers.id |
| deployment_id | UUID | no | deployments.id |
| kind | VARCHAR(16) | no |  |
| status | VARCHAR(16) | no |  |
| body | TEXT | no |  |
| signature | VARCHAR(128) | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| expires_at | TIMESTAMP WITH TIME ZONE | no |  |
| taken_at | TIMESTAMP WITH TIME ZONE | yes |  |
| finished_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_server_work_ck_server_work_kind`: kind IN ('DEPLOY','DESTROY')
- `ck_server_work_ck_server_work_status`: status IN ('QUEUED','RUNNING','DONE','FAILED','WITHDRAWN')

## servers

A machine of the customer with CloudPilot's agent on it. It proves who it is with a key it made itself; CloudPilot holds the public halves only.

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| name | VARCHAR(60) | no |  |
| status | VARCHAR(16) | no |  |
| join_token_hash | VARCHAR(64) | yes |  |
| join_expires_at | TIMESTAMP WITH TIME ZONE | yes |  |
| public_key | VARCHAR(64) | yes |  |
| sealing_key | VARCHAR(64) | yes |  |
| agent_version | VARCHAR(32) | yes |  |
| facts | JSONB | yes |  |
| seen_address | VARCHAR(45) | yes |  |
| address | VARCHAR(45) | yes |  |
| last_seen_at | TIMESTAMP WITH TIME ZONE | yes |  |
| created_by | UUID | yes | users.id |
| revoked_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |

- `ck_servers_ck_servers_active_has_keys`: status <> 'ACTIVE' OR (public_key IS NOT NULL AND sealing_key IS NOT NULL)
- `ck_servers_ck_servers_status`: status IN ('PENDING','ACTIVE','REVOKED')

## services

| Column | Type | Null | References |
|---|---|:-:|---|
| analysis_id | UUID | no | repository_analyses.id |
| name | VARCHAR(255) | no |  |
| service_type | VARCHAR(32) | no |  |
| language | VARCHAR(64) | yes |  |
| framework | VARCHAR(64) | yes |  |
| path | VARCHAR(1024) | no |  |
| port | INTEGER | yes |  |
| metadata | JSONB | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

- `ck_services_ck_services_port`: port IS NULL OR (port >= 1 AND port <= 65535)

## site_checks

An environment that is opened from outside once a minute, and how the last times went.

| Column | Type | Null | References |
|---|---|:-:|---|
| **environment_id** | UUID | no | environments.id |
| next_at | TIMESTAMP WITH TIME ZONE | no |  |
| checked_at | TIMESTAMP WITH TIME ZONE | yes |  |
| streak | INTEGER | no |  |
| result | VARCHAR(200) | yes |  |

## staff_audit_logs

Everything staff did and every customer they looked at. Append-only (a trigger rejects UPDATE and DELETE) and one hash chain.

| Column | Type | Null | References |
|---|---|:-:|---|
| staff_id | UUID | yes | staff_users.id |
| action | VARCHAR(48) | no |  |
| target_type | VARCHAR(32) | no |  |
| target_id | VARCHAR(64) | yes |  |
| team_id | UUID | yes | teams.id |
| reason | TEXT | yes |  |
| details | JSONB | no |  |
| ip | VARCHAR(64) | yes |  |
| prev_hash | VARCHAR(64) | yes |  |
| entry_hash | VARCHAR(64) | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| **id** | UUID | no |  |

## staff_changes

Something one person of the staff asked for and a second one has to agree to.

| Column | Type | Null | References |
|---|---|:-:|---|
| kind | VARCHAR(32) | no |  |
| payload | JSONB | no |  |
| reason | TEXT | no |  |
| status | VARCHAR(16) | no |  |
| asked_by | UUID | no | staff_users.id |
| decided_by | UUID | yes | staff_users.id |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| expires_at | TIMESTAMP WITH TIME ZONE | no |  |
| decided_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_staff_changes_ck_staff_changes_kind`: kind IN ('MAKE_SUPERADMIN','PAUSE_PAYING_TEAM')
- `ck_staff_changes_ck_staff_changes_status`: status IN ('WAITING','DONE','REFUSED','EXPIRED')
- `ck_staff_changes_ck_staff_changes_two_people`: status <> 'DONE' OR (decided_by IS NOT NULL AND decided_by <> asked_by)

## staff_sessions

Kept here rather than in the cookie, so that removing somebody ends it at once.

| Column | Type | Null | References |
|---|---|:-:|---|
| staff_id | UUID | no | staff_users.id |
| key_hash | VARCHAR(64) | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| used_at | TIMESTAMP WITH TIME ZONE | no |  |
| expires_at | TIMESTAMP WITH TIME ZONE | no |  |
| ended_at | TIMESTAMP WITH TIME ZONE | yes |  |
| ip | VARCHAR(64) | yes |  |
| **id** | UUID | no |  |

## staff_users

| Column | Type | Null | References |
|---|---|:-:|---|
| github_login | VARCHAR(39) | no |  |
| github_user_id | VARCHAR(50) | yes |  |
| name | VARCHAR(255) | yes |  |
| role | VARCHAR(16) | no |  |
| added_by | UUID | yes | staff_users.id |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| signed_in_at | TIMESTAMP WITH TIME ZONE | yes |  |
| removed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_staff_users_ck_staff_users_login`: github_login = lower(github_login)
- `ck_staff_users_ck_staff_users_role`: role IN ('SUPPORT','BILLING','ENGINEER','SUPERADMIN')

## subscriptions

A team's plan history. One row per plan period.

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| plan_id | UUID | no | plans.id |
| status | VARCHAR(20) | no |  |
| price_at_subscription | NUMERIC(10, 2) | no |  |
| started_at | TIMESTAMP WITH TIME ZONE | no |  |
| current_period_start | TIMESTAMP WITH TIME ZONE | no |  |
| current_period_end | TIMESTAMP WITH TIME ZONE | yes |  |
| cancel_at_period_end | BOOLEAN | no |  |
| ended_at | TIMESTAMP WITH TIME ZONE | yes |  |
| external_subscription_id | VARCHAR(255) | yes |  |
| **id** | UUID | no |  |

- `ck_subscriptions_status_valid`: status IN ('ACTIVE','TRIALING','PAST_DUE','CANCELLED','EXPIRED')
- `uq_subscriptions_one_active_per_team`: unique on team_id

## switches

A part of CloudPilot that staff turned off, or off for some teams. ``app.core.switches`` says which parts there are; one without a row here is on.

| Column | Type | Null | References |
|---|---|:-:|---|
| **key** | VARCHAR(32) | no |  |
| on | BOOLEAN | no |  |
| except_teams | JSONB | no |  |
| note | VARCHAR(300) | yes |  |
| changed_by | UUID | no | staff_users.id |
| changed_at | TIMESTAMP WITH TIME ZONE | no |  |

## team_invitations

A link that lets one named person join a team. The link itself is never stored.

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | UUID | no | teams.id |
| email | VARCHAR(320) | yes |  |
| github_login | VARCHAR(39) | yes |  |
| role | VARCHAR(20) | no |  |
| token_hash | VARCHAR(64) | no |  |
| invited_by | UUID | no | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| expires_at | TIMESTAMP WITH TIME ZONE | no |  |
| accepted_at | TIMESTAMP WITH TIME ZONE | yes |  |
| accepted_by | UUID | yes | users.id |
| revoked_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

- `ck_team_invitations_ck_team_invitations_one_person`: (email IS NULL) <> (github_login IS NULL)
- `ck_team_invitations_ck_team_invitations_role`: role IN ('OWNER','ADMIN','DEVELOPER','APPROVER','BILLING','VIEWER')

## team_members

Junction table between users and teams (N:M).

| Column | Type | Null | References |
|---|---|:-:|---|
| **team_id** | UUID | no | teams.id |
| **user_id** | UUID | no | users.id |
| role | VARCHAR(20) | no |  |
| joined_at | TIMESTAMP WITH TIME ZONE | no |  |

- `ck_team_members_role_valid`: role IN ('OWNER','ADMIN','DEVELOPER','APPROVER','BILLING','VIEWER')

## teams

| Column | Type | Null | References |
|---|---|:-:|---|
| name | VARCHAR(255) | no |  |
| assistant | BOOLEAN | no |  |
| paused_at | TIMESTAMP WITH TIME ZONE | yes |  |
| paused_reason | VARCHAR(300) | yes |  |
| **id** | UUID | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |

## user_sessions

Somebody who is signed in. Kept here rather than in the cookie, so that a session can be ended at once, wherever it is used (ADR-065).

| Column | Type | Null | References |
|---|---|:-:|---|
| user_id | UUID | no | users.id |
| key_hash | VARCHAR(64) | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| used_at | TIMESTAMP WITH TIME ZONE | no |  |
| expires_at | TIMESTAMP WITH TIME ZONE | no |  |
| ended_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |

## users

| Column | Type | Null | References |
|---|---|:-:|---|
| github_user_id | VARCHAR(50) | no |  |
| name | VARCHAR(255) | yes |  |
| email | VARCHAR(320) | yes |  |
| avatar_url | VARCHAR(500) | yes |  |
| github_login | VARCHAR(39) | yes |  |
| closed_at | TIMESTAMP WITH TIME ZONE | yes |  |
| **id** | UUID | no |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |
