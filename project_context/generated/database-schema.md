<!-- Written by `python -m app.reference_docs`. Do not edit; change the code instead. -->

# Database schema

25 tables.

## agent_runs

One execution of one AI agent inside a job: the trace behind the live activity view.

| Column | Type | Null | References |
|---|---|:-:|---|
| project_id | CHAR(32) | no | projects.id |
| analysis_id | CHAR(32) | yes | repository_analyses.id |
| deployment_id | CHAR(32) | yes |  |
| incident_id | CHAR(32) | yes |  |
| agent_type | VARCHAR(24) | no |  |
| model | VARCHAR(128) | yes |  |
| status | VARCHAR(16) | no |  |
| created_at | DATETIME | no |  |
| started_at | DATETIME | yes |  |
| completed_at | DATETIME | yes |  |
| input_data | JSONB | yes |  |
| output_data | JSONB | yes |  |
| usage | JSONB | yes |  |
| error_code | VARCHAR(64) | yes |  |
| error_message | TEXT | yes |  |
| **id** | CHAR(32) | no |  |

- `ck_agent_runs_agent_type_valid`: agent_type IN ('ORCHESTRATOR','ANALYSIS','ARCHITECTURE','DIAGNOSIS','HEALING')
- `ck_agent_runs_status_valid`: status IN ('QUEUED','RUNNING','SUCCESS','BLOCKED','FAILED','TIMED_OUT','CANCELLED')

## agent_tasks

An ordered step inside an agent run (fetch tree, detect, validate, …).

| Column | Type | Null | References |
|---|---|:-:|---|
| agent_run_id | CHAR(32) | no | agent_runs.id |
| task_type | VARCHAR(48) | no |  |
| status | VARCHAR(16) | no |  |
| step_order | INTEGER | no |  |
| created_at | DATETIME | no |  |
| input_data | JSONB | yes |  |
| output_data | JSONB | yes |  |
| started_at | DATETIME | yes |  |
| completed_at | DATETIME | yes |  |
| error_code | VARCHAR(64) | yes |  |
| error_message | TEXT | yes |  |
| **id** | CHAR(32) | no |  |

- `ck_agent_tasks_status_valid`: status IN ('QUEUED','RUNNING','SUCCESS','FAILED','SKIPPED')
- `ck_agent_tasks_step_order_positive`: step_order > 0

## approvals

| Column | Type | Null | References |
|---|---|:-:|---|
| deployment_id | CHAR(32) | yes | deployments.id |
| requested_by | CHAR(32) | no | users.id |
| approved_by | CHAR(32) | yes | users.id |
| status | VARCHAR(16) | no |  |
| reason | TEXT | yes |  |
| requested_at | DATETIME | no |  |
| decided_at | DATETIME | yes |  |
| plan_hash | VARCHAR(64) | yes |  |
| expires_at | DATETIME | yes |  |
| consumed_at | DATETIME | yes |  |
| **id** | CHAR(32) | no |  |

- `ck_approvals_ck_approvals_status`: status IN ('PENDING','APPROVED','REJECTED','EXPIRED','SUPERSEDED','CONSUMED')

## architecture_versions

| Column | Type | Null | References |
|---|---|:-:|---|
| architecture_id | CHAR(32) | no | architectures.id |
| version_number | INTEGER | no |  |
| source_analysis_id | CHAR(32) | yes | repository_analyses.id |
| status | VARCHAR(16) | no |  |
| architecture_data | JSONB | no |  |
| created_by | CHAR(32) | yes | users.id |
| created_at | DATETIME | no |  |
| **id** | CHAR(32) | no |  |

- `ck_architecture_versions_ck_architecture_versions_status`: status IN ('DRAFT','VALIDATED','INVALID','APPROVED','SUPERSEDED')
- `ck_architecture_versions_ck_architecture_versions_version_number`: version_number > 0

## architectures

| Column | Type | Null | References |
|---|---|:-:|---|
| project_id | CHAR(32) | no | projects.id |
| name | VARCHAR(255) | no |  |
| status | VARCHAR(16) | no |  |
| **id** | CHAR(32) | no |  |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |

- `ck_architectures_ck_architectures_status`: status IN ('ACTIVE','ARCHIVED')

## audit_logs

Append-only (a trigger rejects UPDATE/DELETE) and hash-chained per team (ADR-030).

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | CHAR(32) | no | teams.id |
| actor_user_id | CHAR(32) | yes | users.id |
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
| created_at | DATETIME | no |  |
| **id** | CHAR(32) | no |  |

## aws_accounts

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | CHAR(32) | no | teams.id |
| aws_account_id | VARCHAR(12) | no |  |
| role_arn | TEXT | yes |  |
| readonly_role_arn | TEXT | yes |  |
| external_id | VARCHAR(64) | no |  |
| default_region | VARCHAR(32) | no |  |
| status | VARCHAR(24) | no |  |
| connected_at | DATETIME | no |  |
| last_verified_at | DATETIME | yes |  |
| state_bucket | VARCHAR(63) | yes |  |
| boundary_arn | TEXT | yes |  |
| onboarding_stack | VARCHAR(128) | yes |  |
| verified_identity_arn | TEXT | yes |  |
| external_id_enforced | BOOLEAN | yes |  |
| verification_message | TEXT | yes |  |
| onboarding_version | INTEGER | yes |  |
| **id** | CHAR(32) | no |  |

- `ck_aws_accounts_ck_aws_accounts_status`: status IN ('PENDING_VERIFICATION','ACTIVE','VERIFICATION_FAILED','DISCONNECTED')

## branches

| Column | Type | Null | References |
|---|---|:-:|---|
| repository_id | CHAR(32) | no | repositories.id |
| name | VARCHAR(255) | no |  |
| is_default | BOOLEAN | no |  |
| is_deployment_branch | BOOLEAN | no |  |
| **id** | CHAR(32) | no |  |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |

- `uq_branches_one_deployment_branch`: unique on repository_id

## commits

A commit CloudPilot has seen: listed for a branch picker, pushed to the deployment branch (webhook) or analyzed. ``branch_id`` is the branch it was first seen on; a SHA is stored once per repository.

| Column | Type | Null | References |
|---|---|:-:|---|
| repository_id | CHAR(32) | no | repositories.id |
| branch_id | CHAR(32) | no | branches.id |
| sha | VARCHAR(40) | no |  |
| message | TEXT | no |  |
| author_name | VARCHAR(255) | yes |  |
| author_email | VARCHAR(320) | yes |  |
| committed_at | DATETIME | no |  |
| detected_at | DATETIME | no |  |
| **id** | CHAR(32) | no |  |

## deployment_steps

| Column | Type | Null | References |
|---|---|:-:|---|
| deployment_id | CHAR(32) | no | deployments.id |
| step_type | VARCHAR(32) | no |  |
| step_order | INTEGER | no |  |
| status | VARCHAR(16) | no |  |
| created_at | DATETIME | no |  |
| started_at | DATETIME | yes |  |
| completed_at | DATETIME | yes |  |
| error_code | VARCHAR(64) | yes |  |
| error_message | TEXT | yes |  |
| input_data | JSONB | yes |  |
| output_data | JSONB | yes |  |
| **id** | CHAR(32) | no |  |

- `ck_deployment_steps_ck_deployment_steps_status`: status IN ('QUEUED','RUNNING','SUCCESS','FAILED','SKIPPED')
- `ck_deployment_steps_ck_deployment_steps_step_order`: step_order > 0

## deployments

| Column | Type | Null | References |
|---|---|:-:|---|
| project_id | CHAR(32) | no | projects.id |
| repository_id | CHAR(32) | no | repositories.id |
| commit_id | CHAR(32) | no | commits.id |
| architecture_version_id | CHAR(32) | no | architecture_versions.id |
| aws_account_id | CHAR(32) | no | aws_accounts.id |
| status | VARCHAR(24) | no |  |
| trigger_type | VARCHAR(16) | no |  |
| environment_id | CHAR(32) | no | environments.id |
| promoted_from_id | CHAR(32) | yes | deployments.id |
| rolled_back_from_id | CHAR(32) | yes | deployments.id |
| rollback_target_id | CHAR(32) | yes | deployments.id |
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
| heartbeat_at | DATETIME | yes |  |
| deadline_at | DATETIME | yes |  |
| created_at | DATETIME | no |  |
| started_at | DATETIME | yes |  |
| completed_at | DATETIME | yes |  |
| error_code | VARCHAR(64) | yes |  |
| error_message | TEXT | yes |  |
| created_by | CHAR(32) | yes | users.id |
| **id** | CHAR(32) | no |  |

- `ck_deployments_ck_deployments_status`: status IN ('SOURCE_QUEUED','FETCHING_SOURCE','QUEUED','BUILDING','PLANNING','AWAITING_APPROVAL','BLOCKED','APPLY_QUEUED','APPLYING','VERIFY_QUEUED','VERIFYING','SUCCESS','FAILED','TIMED_OUT','CANCELLED','DESTROY_QUEUED','DESTROYING','DESTROYED','DESTROY_FAILED')
- `ck_deployments_ck_deployments_trigger_type`: trigger_type IN ('MANUAL','AUTO','RETRY','HEALING')
- `uq_deployments_in_progress`: unique on environment_id

## environment_domains

The customer's own address for an environment and its certificate.

| Column | Type | Null | References |
|---|---|:-:|---|
| environment_id | CHAR(32) | no | environments.id |
| name | VARCHAR(253) | no |  |
| certificate_arn | TEXT | no |  |
| status | VARCHAR(24) | no |  |
| validation_records | JSONB | no |  |
| **id** | CHAR(32) | no |  |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |

- `ck_environment_domains_ck_environment_domains_status`: status IN ('PENDING_VALIDATION','ISSUED','FAILED')

## environment_variables

Name and kind of one variable. A secret's value is written to the customer's account and never stored: the constraint makes that impossible, not just unintended.

| Column | Type | Null | References |
|---|---|:-:|---|
| environment_id | CHAR(32) | no | environments.id |
| name | VARCHAR(128) | no |  |
| kind | VARCHAR(8) | no |  |
| plain_value | TEXT | yes |  |
| updated_by | CHAR(32) | yes | users.id |
| **id** | CHAR(32) | no |  |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |

- `ck_environment_variables_ck_environment_variables_kind`: kind IN ('plain','secret')
- `ck_environment_variables_ck_environment_variables_no_secret`: kind = 'plain' OR plain_value IS NULL

## environments

One running copy of a project: its AWS account, size, access, variables and domain. Every deployment of the environment updates the same infrastructure (ADR-036).

| Column | Type | Null | References |
|---|---|:-:|---|
| project_id | CHAR(32) | no | projects.id |
| aws_account_id | CHAR(32) | yes | aws_accounts.id |
| name | VARCHAR(20) | no |  |
| size | VARCHAR(16) | no |  |
| settings | JSONB | no |  |
| protected | BOOLEAN | no |  |
| secret_arn | TEXT | yes |  |
| secret_version_id | VARCHAR(64) | yes |  |
| created_by | CHAR(32) | yes | users.id |
| archived_at | DATETIME | yes |  |
| **id** | CHAR(32) | no |  |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |

- `ck_environments_ck_environments_size`: size IN ('development','staging','production')

## infrastructure_resources

| Column | Type | Null | References |
|---|---|:-:|---|
| deployment_id | CHAR(32) | no | deployments.id |
| resource_type | VARCHAR(64) | no |  |
| resource_name | VARCHAR(255) | no |  |
| aws_resource_id | VARCHAR(255) | yes |  |
| aws_arn | TEXT | yes |  |
| region | VARCHAR(32) | no |  |
| status | VARCHAR(16) | no |  |
| metadata | JSONB | no |  |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |
| **id** | CHAR(32) | no |  |

- `ck_infrastructure_resources_ck_infrastructure_resources_status`: status IN ('CREATING','ACTIVE','FAILED','DESTROYED')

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
| created_at | DATETIME | no |  |
| **id** | CHAR(32) | no |  |

- `ck_plans_interval_valid`: billing_interval IN ('MONTHLY','YEARLY')

## projects

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | CHAR(32) | no | teams.id |
| name | VARCHAR(255) | no |  |
| description | TEXT | yes |  |
| status | VARCHAR(20) | no |  |
| **id** | CHAR(32) | no |  |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |

- `ck_projects_status_valid`: status IN ('ACTIVE','ARCHIVED')

## rate_limit_buckets

Fixed-window counters for rate limits (ADR-031).

| Column | Type | Null | References |
|---|---|:-:|---|
| **key** | VARCHAR(200) | no |  |
| **window_start** | DATETIME | no |  |
| count | INTEGER | no |  |

## repositories

GitHub repository metadata only. Source code is never stored.

| Column | Type | Null | References |
|---|---|:-:|---|
| project_id | CHAR(32) | no | projects.id |
| github_repository_id | VARCHAR(50) | no |  |
| owner | VARCHAR(255) | no |  |
| name | VARCHAR(255) | no |  |
| url | VARCHAR(500) | no |  |
| default_branch | VARCHAR(255) | no |  |
| is_private | BOOLEAN | no |  |
| access_mode | VARCHAR(16) | no |  |
| last_synced_at | DATETIME | yes |  |
| connected_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |
| **id** | CHAR(32) | no |  |

- `ck_repositories_access_mode_valid`: access_mode IN ('GITHUB_APP','TOKEN','ANONYMOUS')

## repository_analyses

| Column | Type | Null | References |
|---|---|:-:|---|
| repository_id | CHAR(32) | no | repositories.id |
| commit_id | CHAR(32) | no | commits.id |
| status | VARCHAR(16) | no |  |
| created_at | DATETIME | no |  |
| started_at | DATETIME | yes |  |
| completed_at | DATETIME | yes |  |
| requested_by | CHAR(32) | yes | users.id |
| report_schema_version | VARCHAR(8) | yes |  |
| error_code | VARCHAR(64) | yes |  |
| error_message | TEXT | yes |  |
| analysis_data | JSONB | yes |  |
| branch_name | VARCHAR(255) | yes |  |
| parent_analysis_id | CHAR(32) | yes | repository_analyses.id |
| user_answers | JSONB | no |  |
| idempotency_key | VARCHAR(64) | yes |  |
| attempts | INTEGER | no |  |
| locked_by | VARCHAR(64) | yes |  |
| heartbeat_at | DATETIME | yes |  |
| deadline_at | DATETIME | yes |  |
| cancel_requested | BOOLEAN | no |  |
| warnings | JSONB | no |  |
| **id** | CHAR(32) | no |  |

- `ck_repository_analyses_ck_repository_analyses_status`: status IN ('QUEUED','RUNNING','SUCCESS','BLOCKED','FAILED','TIMED_OUT','CANCELLED')
- `uq_repository_analyses_requested_by_idempotency_key`: unique on requested_by, idempotency_key

## services

| Column | Type | Null | References |
|---|---|:-:|---|
| analysis_id | CHAR(32) | no | repository_analyses.id |
| name | VARCHAR(255) | no |  |
| service_type | VARCHAR(32) | no |  |
| language | VARCHAR(64) | yes |  |
| framework | VARCHAR(64) | yes |  |
| path | VARCHAR(1024) | no |  |
| port | INTEGER | yes |  |
| metadata | JSONB | no |  |
| created_at | DATETIME | no |  |
| **id** | CHAR(32) | no |  |

- `ck_services_ck_services_port`: port IS NULL OR (port >= 1 AND port <= 65535)

## subscriptions

A team's plan history. One row per plan period.

| Column | Type | Null | References |
|---|---|:-:|---|
| team_id | CHAR(32) | no | teams.id |
| plan_id | CHAR(32) | no | plans.id |
| status | VARCHAR(20) | no |  |
| price_at_subscription | NUMERIC(10, 2) | no |  |
| started_at | DATETIME | no |  |
| current_period_start | DATETIME | no |  |
| current_period_end | DATETIME | yes |  |
| cancel_at_period_end | BOOLEAN | no |  |
| ended_at | DATETIME | yes |  |
| external_subscription_id | VARCHAR(255) | yes |  |
| **id** | CHAR(32) | no |  |

- `ck_subscriptions_status_valid`: status IN ('ACTIVE','TRIALING','PAST_DUE','CANCELLED','EXPIRED')
- `uq_subscriptions_one_active_per_team`: unique on team_id

## team_members

Junction table between users and teams (N:M).

| Column | Type | Null | References |
|---|---|:-:|---|
| **team_id** | CHAR(32) | no | teams.id |
| **user_id** | CHAR(32) | no | users.id |
| role | VARCHAR(20) | no |  |
| joined_at | DATETIME | no |  |

- `ck_team_members_role_valid`: role IN ('OWNER','ADMIN','MEMBER')

## teams

| Column | Type | Null | References |
|---|---|:-:|---|
| name | VARCHAR(255) | no |  |
| **id** | CHAR(32) | no |  |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |

## users

| Column | Type | Null | References |
|---|---|:-:|---|
| github_user_id | VARCHAR(50) | no |  |
| name | VARCHAR(255) | yes |  |
| email | VARCHAR(320) | yes |  |
| avatar_url | VARCHAR(500) | yes |  |
| **id** | CHAR(32) | no |  |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |
