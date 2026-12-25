import { z } from 'zod'

/* Mirrors of backend response schemas. Parsing at the boundary means a backend change shows
 * up as an explicit error state instead of a silently broken screen. */

export const TeamSchema = z.object({
  id: z.string(),
  name: z.string(),
  role: z.enum(['OWNER', 'ADMIN', 'MEMBER']),
  created_at: z.string(),
  member_count: z.number(),
  project_count: z.number(),
  plan_code: z.string()
})
export type Team = z.infer<typeof TeamSchema>

export const ProjectSchema = z.object({
  id: z.string(),
  team_id: z.string(),
  team_name: z.string().nullable().optional(),
  name: z.string(),
  description: z.string().nullable().optional(),
  status: z.enum(['ACTIVE', 'ARCHIVED']),
  created_at: z.string(),
  updated_at: z.string(),
  repository_count: z.number()
})
export type Project = z.infer<typeof ProjectSchema>

export const AccessModeSchema = z.enum(['GITHUB_APP', 'TOKEN', 'ANONYMOUS'])
export type AccessMode = z.infer<typeof AccessModeSchema>

export const RepositorySchema = z.object({
  id: z.string(),
  project_id: z.string(),
  github_repository_id: z.string(),
  owner: z.string(),
  name: z.string(),
  url: z.string(),
  default_branch: z.string(),
  deployment_branch: z.string().nullable(),
  is_private: z.boolean(),
  access_mode: AccessModeSchema,
  branch_count: z.number(),
  branches_truncated: z.boolean(),
  connected_at: z.string(),
  updated_at: z.string(),
  last_synced_at: z.string().nullable()
})
export type Repository = z.infer<typeof RepositorySchema>

export const BranchSchema = z.object({
  id: z.string(),
  repository_id: z.string(),
  name: z.string(),
  is_default: z.boolean(),
  is_deployment_branch: z.boolean()
})
export type Branch = z.infer<typeof BranchSchema>

export const CommitSchema = z.object({
  id: z.string(),
  repository_id: z.string(),
  branch_id: z.string(),
  sha: z.string().regex(/^[0-9a-f]{40}$/),
  message: z.string(),
  author_name: z.string().nullable(),
  committed_at: z.string()
})
export type Commit = z.infer<typeof CommitSchema>

export const GitHubAccessSchema = z.object({
  app_configured: z.boolean(),
  app_installations: z.number().nullable(),
  app_installations_usable: z.number().nullable().optional(),
  app_install_url: z.string().nullable(),
  token_configured: z.boolean(),
  rate_limit_remaining: z.number().nullable(),
  rate_limit_limit: z.number().nullable(),
  mode_for_public_repos: AccessModeSchema,
  webhook_enabled: z.boolean()
})
export type GitHubAccess = z.infer<typeof GitHubAccessSchema>

export const ErrorEnvelopeSchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    correlation_id: z.string().optional(),
    details: z.unknown().optional()
  })
})

/* ───────────── analysis jobs (05 §3.4) ───────────── */

export const JobStatusSchema = z.enum(['QUEUED', 'RUNNING', 'SUCCESS', 'BLOCKED', 'FAILED', 'TIMED_OUT', 'CANCELLED'])
export type JobStatus = z.infer<typeof JobStatusSchema>

const EvidenceSchema = z.object({
  file_path: z.string(),
  line_start: z.number().nullable().optional(),
  detector: z.string()
})
const FindingSchema = z.object({
  code: z.string(),
  severity: z.enum(['BLOCKER', 'WARNING', 'INFO']),
  message: z.string(),
  evidence: z.array(EvidenceSchema).default([]),
  suggested_action: z.string().nullable().optional()
})
export type Finding = z.infer<typeof FindingSchema>

const ServiceSchema = z.object({
  name: z.string(),
  service_type: z.string(),
  language: z.string().nullable(),
  framework: z.string().nullable(),
  path: z.string(),
  port: z.number().nullable(),
  has_dockerfile: z.boolean(),
  health_endpoint: z.string().nullable(),
  confidence: z.number(),
  metadata: z.record(z.string(), z.unknown()).default({}),
  evidence: z.array(EvidenceSchema).default([])
})
export type DetectedService = z.infer<typeof ServiceSchema>

export const ReportSchema = z.object({
  schema_version: z.string(),
  summary: z.string(),
  languages: z.array(z.object({ name: z.string(), share_percent: z.number().nullable().optional() })).default([]),
  frameworks: z.array(z.object({ name: z.string(), version: z.string().nullable().optional(), kind: z.string() })).default([]),
  services: z.array(ServiceSchema).default([]),
  dependencies: z.array(z.object({ ecosystem: z.string(), name: z.string(), dev_only: z.boolean() })).default([]),
  config_files: z.array(z.object({ path: z.string(), kind: z.string() })).default([]),
  data_stores: z.array(
    z.object({ engine: z.string(), inferred_from: z.string(), confidence: z.number(), evidence: z.array(EvidenceSchema).default([]) })
  ).default([]),
  env_vars: z.array(z.object({ name: z.string(), required: z.boolean(), referenced_in: z.string().nullable().optional() })).default([]),
  blockers: z.array(FindingSchema).default([]),
  warnings: z.array(FindingSchema).default([]),
  missing_info: z.array(z.object({ key: z.string(), question: z.string(), required: z.boolean() })).default([]),
  unsupported: z.array(z.object({ name: z.string(), reason: z.string() })).default([]),
  recommendation: z
    .object({
      method: z.enum(['container', 'static_site', 'serverless', 'unsupported']),
      reasoning: z.string(),
      services: z.array(z.string()).default([]),
      automated_by_cloudpilot: z.boolean(),
      confidence: z.number()
    })
    .nullable()
    .optional(),
  overall_confidence: z.number(),
  meta: z.object({
    analyzer_version: z.string(),
    files_scanned: z.number(),
    files_skipped: z.number(),
    skip_reasons: z.record(z.string(), z.number()).optional(),
    truncated: z.boolean(),
    duration_ms: z.number(),
    model: z.string().nullable().optional()
  })
})
export type Report = z.infer<typeof ReportSchema>

export const AnalysisJobSchema = z.object({
  id: z.string(),
  repository_id: z.string(),
  project_id: z.string(),
  commit_sha: z.string(),
  branch_name: z.string().nullable(),
  status: JobStatusSchema,
  terminal: z.boolean(),
  created_at: z.string(),
  started_at: z.string().nullable(),
  completed_at: z.string().nullable(),
  duration_ms: z.number().nullable(),
  attempts: z.number(),
  cancel_requested: z.boolean(),
  parent_analysis_id: z.string().nullable(),
  user_answers: z.record(z.string(), z.string()).default({}),
  error_code: z.string().nullable(),
  error_message: z.string().nullable(),
  warnings: z.array(z.object({ code: z.string(), message: z.string() }).passthrough()).default([]),
  services_count: z.number().nullish().transform((v) => v ?? 0),
  report: ReportSchema.nullish().transform((v) => v ?? null)
})
export type AnalysisJob = z.infer<typeof AnalysisJobSchema>

const TaskSchema = z.object({
  id: z.string(),
  task_type: z.string(),
  status: z.enum(['QUEUED', 'RUNNING', 'SUCCESS', 'FAILED', 'SKIPPED']),
  step_order: z.number(),
  started_at: z.string().nullable(),
  completed_at: z.string().nullable(),
  duration_ms: z.number().nullable(),
  output: z.record(z.string(), z.unknown()).nullable(),
  error_code: z.string().nullable(),
  error_message: z.string().nullable()
})
export type AgentTask = z.infer<typeof TaskSchema>

const UsageSchema = z
  .object({
    provider: z.string().nullish(),
    model: z.string().nullish(),
    calls: z.number().nullish().transform((v) => v ?? 0),
    input_tokens: z.number().nullish().transform((v) => v ?? 0),
    output_tokens: z.number().nullish().transform((v) => v ?? 0),
    cost_usd: z.number().nullish().transform((v) => v ?? 0),
    latency_ms: z.number().nullish().transform((v) => v ?? 0),
    mocked: z.boolean().nullish().transform((v) => v ?? false)
  })
  .passthrough()

const RunSchema = z.object({
  id: z.string(),
  agent_type: z.string(),
  status: JobStatusSchema,
  model: z.string().nullable(),
  usage: UsageSchema.nullable(),
  started_at: z.string().nullable(),
  completed_at: z.string().nullable(),
  duration_ms: z.number().nullable(),
  input: z.record(z.string(), z.unknown()).nullable(),
  output: z.record(z.string(), z.unknown()).nullable(),
  error_code: z.string().nullable(),
  error_message: z.string().nullable(),
  tasks: z.array(TaskSchema)
})
export type AgentRun = z.infer<typeof RunSchema>

export const ActivitySchema = z.object({
  analysis_id: z.string(),
  status: JobStatusSchema,
  terminal: z.boolean(),
  attempts: z.number(),
  cancel_requested: z.boolean(),
  heartbeat_at: z.string().nullable(),
  runs: z.array(RunSchema)
})
export type Activity = z.infer<typeof ActivitySchema>

/* ── Architecture (ArchitecturePlan contract, ai/src/cloudpilot_ai/contracts.py) ── */

export const PlanComponentSchema = z.object({
  id: z.string(),
  type: z.string(),
  serves_service: z.string().nullable().optional(),
  config: z.record(z.string(), z.unknown()).default({}),
  depends_on: z.array(z.string()).default([]),
  rationale: z.string()
})
export type PlanComponent = z.infer<typeof PlanComponentSchema>

const CostLineSchema = z.object({
  component_id: z.string(),
  monthly_usd: z.number(),
  basis: z.string(),
  pricing_source: z.enum(['price_table', 'fallback', 'fallback_baseline']).default('price_table')
})

export const WorkloadProfileSchema = z.object({
  expected_users: z.number(),
  peak_to_avg_ratio: z.number(),
  region: z.string(),
  monthly_data_growth_gb: z.number(),
  availability_target: z.number(),
  avg_requests_per_user_per_day: z.number().default(10)
})

const IngressRouteSchema = z.object({
  priority: z.number(),
  match_type: z.string(),
  host: z.string().nullable().optional(),
  path_pattern: z.string(),
  target_component_id: z.string(),
  target_port: z.number(),
  health_check_path: z.string().default('/'),
  strip_prefix: z.boolean().default(false)
})

const ServiceLinkSchema = z.object({
  source_component_id: z.string(),
  target_component_id: z.string(),
  protocol: z.string(),
  port: z.number().nullable().optional(),
  discovery: z.string(),
  isolation_note: z.string()
})

const ScalingSpecSchema = z.object({
  component_id: z.string(),
  min_instances: z.number(),
  desired_instances: z.number(),
  max_instances: z.number(),
  availability_zones: z.number().default(2),
  placement_strategy: z.string(),
  scaling_metric: z.string().default('cpu_utilization'),
  target_value: z.number().nullable().optional(),
  scale_out_cooldown_sec: z.number().default(60),
  scale_in_cooldown_sec: z.number().default(300),
  stateless_required: z.boolean().default(true),
  session_state_store: z.string().default('none_stateless'),
  shared_storage_note: z.string().nullable().optional()
})

const NginxUpstreamSchema = z.object({
  name: z.string(),
  target_component_id: z.string(),
  backends: z.array(z.string()),
  load_balancing: z.string().default('least_conn'),
  max_fails: z.number().default(3),
  fail_timeout_sec: z.number().default(30)
})

const NginxProxySpecSchema = z.object({
  mode: z.string(),
  listen_ports: z.array(z.number()).default([80, 443]),
  tls_termination: z.string(),
  tls_min_version: z.string().default('TLSv1.2'),
  ssl_ciphers_profile: z.string().default('intermediate'),
  hsts_enabled: z.boolean().default(true),
  cert_auto_renew: z.boolean().default(true),
  http_to_https_redirect: z.boolean().default(true),
  gzip_enabled: z.boolean().default(true),
  client_max_body_size: z.string().default('10m'),
  proxy_read_timeout_sec: z.number().default(60),
  static_asset_root: z.string().nullable().optional(),
  upstreams: z.array(NginxUpstreamSchema).default([]),
  zero_downtime_reload_cmd: z.string().default('nginx -t && nginx -s reload')
})

export const TopologyDesignSchema = z.object({
  pattern: z.string(),
  summary: z.string(),
  multi_service: z.boolean(),
  multi_server: z.boolean(),
  ingress_routes: z.array(IngressRouteSchema).default([]),
  service_links: z.array(ServiceLinkSchema).default([]),
  scaling: z.array(ScalingSpecSchema).default([]),
  reverse_proxy: NginxProxySpecSchema.nullable().optional()
})

const HealthCheckSpecSchema = z.object({
  component_id: z.string(),
  protocol: z.string().default('HTTP'),
  path: z.string().nullable().optional(),
  port: z.number(),
  interval_sec: z.number().default(30),
  timeout_sec: z.number().default(5),
  healthy_threshold: z.number().default(2),
  unhealthy_threshold: z.number().default(3),
  startup_grace_period_sec: z.number().default(60)
})

const RollbackSpecSchema = z.object({
  automatic_rollback: z.boolean().default(true),
  mechanism: z.string(),
  failure_triggers: z.array(z.string()).default([]),
  max_rollback_time_sec: z.number().default(180)
})

export const DeploymentSafetyDesignSchema = z.object({
  zero_downtime_capable: z.boolean(),
  rollout_strategy: z.string(),
  minimum_healthy_percent: z.number().default(100),
  maximum_percent: z.number().default(200),
  deregistration_delay_sec: z.number().default(30),
  graceful_shutdown_timeout_sec: z.number().default(30),
  health_checks: z.array(HealthCheckSpecSchema).default([]),
  rollback: RollbackSpecSchema,
  db_migration_policy: z.string(),
  pre_deploy_checks: z.array(z.string()).default([]),
  operational_notes: z.array(z.string()).default([])
})

export const ArchitecturePlanSchema = z.object({
  schema_version: z.string(),
  source_analysis_id: z.string(),
  region: z.string(),
  workload_profile: WorkloadProfileSchema.nullable().optional(),
  archetype: z.string().nullable().optional(),
  automated: z.boolean().default(false),
  components: z.array(PlanComponentSchema),
  topology: TopologyDesignSchema.nullable().optional(),
  deployment_safety: DeploymentSafetyDesignSchema.nullable().optional(),
  assumptions: z
    .array(z.object({ statement: z.string(), impact: z.string(), confirmed_by_user: z.boolean().default(false) }))
    .default([]),
  security: z.object({
    network_isolation: z.string(),
    encryption_at_rest: z.boolean(),
    encryption_in_transit: z.boolean(),
    secrets_strategy: z.string(),
    least_privilege_notes: z.string().nullable().optional(),
    public_endpoints: z.array(z.string()).default([])
  }),
  cost: z.object({
    currency: z.string(),
    monthly_total: z.number(),
    lines: z.array(CostLineSchema).default([]),
    pricing_as_of: z.string(),
    confidence: z.number()
  }),
  risks: z.array(FindingSchema).default([])
})
export type ArchitecturePlan = z.infer<typeof ArchitecturePlanSchema>

export const ArchitectureVersionSchema = z.object({
  id: z.string(),
  architecture_id: z.string(),
  version_number: z.number(),
  source_analysis_id: z.string().nullable(),
  status: z.string(),
  architecture_data: z.record(z.string(), z.unknown()),
  created_by: z.string().nullable(),
  created_at: z.string(),
  monthly_cost: z.number()
})
export type ArchitectureVersion = z.infer<typeof ArchitectureVersionSchema>

export const ArchitectureSchema = z.object({
  id: z.string(),
  project_id: z.string(),
  name: z.string(),
  status: z.string(),
  created_at: z.string(),
  updated_at: z.string(),
  versions_count: z.number(),
  latest_version: ArchitectureVersionSchema.nullable()
})
export type Architecture = z.infer<typeof ArchitectureSchema>

export const TemplateValidationSchema = z.object({
  valid: z.boolean(),
  format: z.string(),
  validator: z.enum(['cfn-lint', 'builtin']).default('builtin'),
  issues: z
    .array(
      z.object({
        severity: z.string(),
        code: z.string(),
        resource_id: z.string().nullable().optional(),
        message: z.string()
      })
    )
    .default([]),
  cfn_lint_ran: z.boolean().default(false)
})

export const ArchitectureTemplateSchema = z.object({
  format: z.string(),
  stack_name: z.string(),
  region: z.string(),
  network_mode: z.string(),
  template_yaml: z.string(),
  validation: TemplateValidationSchema,
  deploy_commands: z.array(z.string()).default([])
})
export type ArchitectureTemplate = z.infer<typeof ArchitectureTemplateSchema>

export const ArchitectureEditResponseSchema = z.object({
  version: ArchitectureVersionSchema,
  applied_ops: z.array(z.record(z.string(), z.unknown())).default([]),
  conflicts: z.array(z.string()).default([]),
  diff_summary: z.array(z.string()).default([]),
  template_yaml: z.string(),
  validation: TemplateValidationSchema,
  deploy_commands: z.array(z.string()).default([])
})
export type ArchitectureEditResponse = z.infer<typeof ArchitectureEditResponseSchema>

export const LlmProviderSchema = z.object({
  provider: z.string(),
  mode: z.enum(['REAL', 'MOCKED-ONLY']),
  configured: z.boolean(),
  reachable: z.boolean().nullable(),
  models_listed: z.number().nullable(),
  chosen_model: z.string().nullable(),
  latency_ms: z.number().nullable(),
  error: z.string().nullable()
})
export type LlmProvider = z.infer<typeof LlmProviderSchema>

/* ── AWS accounts and deployments (ADR-027..033) ── */

export const AwsAccountSchema = z.object({
  id: z.string(),
  team_id: z.string(),
  aws_account_id: z.string(),
  role_arn: z.string().nullable(),
  external_id: z.string(),
  default_region: z.string(),
  status: z.string(),
  connected_at: z.string(),
  last_verified_at: z.string().nullable(),
  state_bucket: z.string().nullable(),
  onboarding_stack: z.string().nullable(),
  verified_identity_arn: z.string().nullable(),
  external_id_enforced: z.boolean().nullable(),
  verification_message: z.string().nullable()
})
export type AwsAccount = z.infer<typeof AwsAccountSchema>

export const OnboardingSchema = z.object({
  stack_name: z.string(),
  region: z.string(),
  role_arn: z.string(),
  state_bucket: z.string(),
  boundary_arn: z.string(),
  external_id: z.string(),
  platform_principal_arn: z.string(),
  template: z.string(),
  cli_command: z.string()
})
export type Onboarding = z.infer<typeof OnboardingSchema>

export const EgressIpSchema = z.object({ ip: z.string(), cidr: z.string(), source: z.string() })

const DeployStepSchema = z.object({
  id: z.string(),
  step_type: z.string(),
  step_order: z.number(),
  status: z.string(),
  started_at: z.string().nullable(),
  completed_at: z.string().nullable(),
  error_code: z.string().nullable(),
  error_message: z.string().nullable(),
  output_data: z.record(z.string(), z.unknown()).nullable()
})
export type DeployStep = z.infer<typeof DeployStepSchema>

export const ApprovalSchema = z.object({
  id: z.string(),
  status: z.string(),
  approved_by: z.string().nullable(),
  reason: z.string().nullable(),
  decided_at: z.string().nullable(),
  plan_hash: z.string().nullable(),
  expires_at: z.string().nullable(),
  consumed_at: z.string().nullable()
})

export const PolicyCheckSchema = z.object({ id: z.string(), passed: z.boolean(), message: z.string() })

export const DeploymentEnvironmentSchema = z.enum(['development', 'staging', 'production'])
export type DeploymentEnvironment = z.infer<typeof DeploymentEnvironmentSchema>

export const DeploymentSchema = z.object({
  id: z.string(),
  project_id: z.string(),
  repository_id: z.string(),
  architecture_version_id: z.string(),
  aws_account_id: z.string(),
  status: z.string(),
  environment: DeploymentEnvironmentSchema.default('staging'),
  promoted_from_id: z.string().nullable().optional().default(null),
  rolled_back_from_id: z.string().nullable().optional().default(null),
  rollback_target_id: z.string().nullable().optional().default(null),
  created_at: z.string(),
  started_at: z.string().nullable(),
  completed_at: z.string().nullable(),
  error_code: z.string().nullable(),
  error_message: z.string().nullable(),
  created_by: z.string().nullable(),
  image_uri: z.string().nullable(),
  ingress_cidrs: z.array(z.string()).default([]),
  public: z.boolean().default(false),
  region: z.string().nullable(),
  plan_hash: z.string().nullable(),
  plan_summary: z
    .object({
      add: z.number(),
      change: z.number(),
      destroy: z.number(),
      resources: z.array(z.object({ address: z.string(), type: z.string(), action: z.string() })).default([]),
      tofu_version: z.string().nullable().optional(),
      plan_key: z.string().optional()
    })
    .nullable(),
  cost_estimate: z
    .object({
      monthly_total: z.number(),
      lines: z.array(z.object({ item: z.string(), monthly_usd: z.number(), basis: z.string() })).default([]),
      pricing_as_of: z.string(),
      source: z.string().optional(),
      delta_note: z.string().optional()
    })
    .nullable(),
  policy_results: z.array(PolicyCheckSchema).nullable(),
  outputs: z.record(z.string(), z.unknown()).nullable(),
  health: z
    .object({
      passed: z.boolean(),
      url: z.string(),
      attempts: z.number(),
      status_code: z.number().nullable(),
      latency_ms: z.number().nullable(),
      body_excerpt: z.string().nullable(),
      error: z.string().nullable(),
      ecs_stable: z.boolean().nullable(),
      log: z.array(z.string()).default([])
    })
    .nullable(),
  destroy_check: z
    .object({
      clean: z.boolean(),
      remaining: z.array(z.string()).default([]),
      indexed_but_gone: z.array(z.string()).default([]),
      deleted_task_definitions: z.number().default(0),
      attempts: z.number().default(0),
      remaining_in_state: z.number().optional(),
      checked_at: z.string().optional()
    })
    .nullable(),
  sessions: z.array(z.object({ action: z.string(), session_name: z.string(), at: z.string() })).default([]),
  live_endpoint: z.string().nullable(),
  terminal: z.boolean(),
  steps: z.array(DeployStepSchema).default([]),
  approval: ApprovalSchema.nullable(),
  resources: z
    .array(
      z.object({
        id: z.string(),
        resource_type: z.string(),
        resource_name: z.string(),
        aws_resource_id: z.string().nullable(),
        status: z.string()
      })
    )
    .default([])
})
export type Deployment = z.infer<typeof DeploymentSchema>

export const AuditEntrySchema = z.object({
  id: z.string(),
  created_at: z.string(),
  action: z.string(),
  actor_user_id: z.string().nullable(),
  plan_hash: z.string().nullable(),
  ip: z.string().nullable(),
  details: z.record(z.string(), z.unknown()).default({}),
  entry_hash: z.string()
})
export type AuditEntry = z.infer<typeof AuditEntrySchema>
