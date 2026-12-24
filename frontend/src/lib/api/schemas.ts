import { z } from 'zod'

/* Mirrors of backend response schemas. Parsing at the boundary means a backend change shows
 * up as an explicit error state instead of a silently broken screen. */

export const ROLES = ['OWNER', 'ADMIN', 'DEVELOPER', 'APPROVER', 'BILLING', 'VIEWER'] as const
export const RoleSchema = z.enum(ROLES)
export type Role = z.infer<typeof RoleSchema>

/** What the signed-in person may do in one place; unknown names of a newer API are kept. */
export const PermissionsSchema = z.array(z.string())

export const TeamSchema = z.object({
  id: z.string(),
  name: z.string(),
  role: RoleSchema,
  /** you were invited to this client only, and see its projects and nothing else of the team */
  client: z.object({ id: z.string(), name: z.string() }).nullable().default(null),
  permissions: PermissionsSchema,
  created_at: z.string(),
  member_count: z.number(),
  project_count: z.number(),
  plan_code: z.string(),
  // its members may ask the assistant
  assistant: z.boolean(),
  apps: z.boolean().default(false),
  paused_reason: z.string().nullable().optional(),
  // new work waits because of an invoice
  unpaid: z.boolean()
})
export type Team = z.infer<typeof TeamSchema>

/** Who did something. A name is missing when that person closed their account. */
export const ActorSchema = z.object({
  kind: z.enum(['person', 'token', 'rule', 'cloudpilot']),
  name: z.string().nullable(),
  token: z.string().nullable(),
  you: z.boolean()
})
export type Actor = z.infer<typeof ActorSchema>

/** The guide for customers, and passages of it that answer a question. */
export const PageLinkSchema = z.object({
  slug: z.string(),
  title: z.string(),
  summary: z.string(),
  /** English where nobody translated the text yet */
  language: z.enum(['en', 'ar'])
})
export const GuideSectionSchema = z.object({
  anchor: z.string(),
  heading: z.string(),
  text: z.string(),
  codes: z.array(z.string())
})
export const GuidePageSchema = PageLinkSchema.extend({ sections: z.array(GuideSectionSchema) })
export const PassageSchema = z.object({
  page: z.string(),
  anchor: z.string(),
  title: z.string(),
  heading: z.string(),
  text: z.string()
})
export type Passage = z.infer<typeof PassageSchema>

/** Why a design is what it is: what it has to do, and how the ways to run it compare. */
export const RequirementSchema = z.object({
  id: z.string(),
  statement: z.string(),
  source: z.enum(['code', 'answer', 'workload', 'rule', 'default']),
  where: z.array(z.string()),
  met_by: z.array(z.string()),
  note: z.string().nullable()
})
export type Requirement = z.infer<typeof RequirementSchema>

const CriterionIdSchema = z.enum(['price', 'availability', 'data', 'effort', 'growth'])
export type CriterionId = z.infer<typeof CriterionIdSchema>
export const CriterionSchema = z.object({
  id: CriterionIdSchema,
  name: z.string(),
  weight: z.number(),
  why: z.string()
})
export type Criterion = z.infer<typeof CriterionSchema>
export const ScoreSchema = z.object({ criterion: CriterionIdSchema, points: z.number(), why: z.string() })
export const DesignOptionSchema = z.object({
  id: z.string(),
  name: z.string(),
  summary: z.string(),
  monthly_usd: z.number().nullable(),
  price_note: z.string(),
  scores: z.array(ScoreSchema),
  suits: z.number()
})
export type DesignOption = z.infer<typeof DesignOptionSchema>
export const DesignReasonsSchema = z.object({
  requirements: z.array(RequirementSchema),
  unasked: z.array(z.string()),
  criteria: z.array(CriterionSchema),
  options: z.array(DesignOptionSchema),
  left_out: z.array(z.object({ name: z.string(), reason: z.string() })),
  pricing_as_of: z.string().nullable()
})
export type DesignReasons = z.infer<typeof DesignReasonsSchema>

export const EnvironmentSizeSchema = z.enum(['development', 'staging', 'production'])
export type EnvironmentSize = z.infer<typeof EnvironmentSizeSchema>
/** An environment as other things name it. */
export const EnvironmentNameSchema = z.object({ id: z.string(), name: z.string(), size: EnvironmentSizeSchema })
export type EnvironmentName = z.infer<typeof EnvironmentNameSchema>

export const ProjectSchema = z.object({
  id: z.string(),
  team_id: z.string(),
  team_name: z.string().nullable().optional(),
  /** whom the team does it for */
  client_id: z.string().nullable().default(null),
  client_name: z.string().nullable().default(null),
  name: z.string(),
  description: z.string().nullable().optional(),
  status: z.enum(['ACTIVE', 'ARCHIVED']),
  created_at: z.string(),
  updated_at: z.string(),
  repository_count: z.number(),
  environments: z.array(EnvironmentNameSchema),
  /** only in the answer about one project */
  permissions: PermissionsSchema.nullable()
})
export type Project = z.infer<typeof ProjectSchema>

export const AccessModeSchema = z.enum(['GITHUB_APP', 'CONNECTION', 'TOKEN', 'ANONYMOUS'])
export type AccessMode = z.infer<typeof AccessModeSchema>

export const HostSchema = z.enum(['GITHUB', 'GITLAB'])
export type Host = z.infer<typeof HostSchema>

export const RepositorySchema = z.object({
  id: z.string(),
  project_id: z.string(),
  host: HostSchema,
  host_repository_id: z.string(),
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

/* ───────────── an account at GitLab (ADR-083) ───────────── */
export const CodeConnectionSchema = z.object({
  id: z.string(),
  account_name: z.string(),
  user_id: z.string(),
  user_name: z.string().nullable(),
  /** shows deployments at GitLab, and is told about pushes at once */
  writes: z.boolean(),
  repositories: z.number(),
  created_at: z.string()
})
export type CodeConnection = z.infer<typeof CodeConnectionSchema>
export const CodeAccessSchema = z.object({
  available: z.boolean(),
  url: z.string(),
  mine: CodeConnectionSchema.nullable(),
  others: z.array(CodeConnectionSchema)
})
export type CodeAccess = z.infer<typeof CodeAccessSchema>
export const ConnectAddressSchema = z.object({ url: z.string() })
export const RemoteProjectSchema = z.object({ path: z.string(), url: z.string(), private: z.boolean() })
export const WaysInSchema = z.object({ github: z.boolean(), gitlab: z.boolean(), google: z.boolean() })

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

const GeneratedDockerfileSchema = z.object({
  service: z.string(),
  path: z.string(),
  provider: z.string(),
  dockerfile: z.string(),
  dockerignore: z.string(),
  plan_hash: z.string(),
  port: z.number().nullable(),
  release_command: z.string().nullable(),
  build_args: z.array(z.string()).default([]),
  facts: z
    .array(
      z.object({
        name: z.string(),
        value: z.string(),
        status: z.enum(['detected', 'inferred', 'default', 'answered']),
        note: z.string().nullable(),
        evidence: z.array(EvidenceSchema).default([])
      })
    )
    .default([]),
  assumptions: z.array(z.string()).default([])
})
export type GeneratedDockerfile = z.infer<typeof GeneratedDockerfileSchema>

/** Something only a person knows. With options it is a choice; without, a free answer. */
export const QuestionSchema = z.object({
  key: z.string(),
  question: z.string(),
  required: z.boolean(),
  options: z.array(z.object({ value: z.string(), label: z.string() })).default([])
})
export type Question = z.infer<typeof QuestionSchema>

export const ReportSchema = z.object({
  schema_version: z.string(),
  summary: z.string(),
  languages: z.array(z.object({ name: z.string(), share_percent: z.number().nullable().optional() })).default([]),
  frameworks: z.array(z.object({ name: z.string(), version: z.string().nullable().optional(), kind: z.string() })).default([]),
  services: z.array(ServiceSchema).default([]),
  dependencies: z.array(z.object({ ecosystem: z.string(), name: z.string(), dev_only: z.boolean() })).default([]),
  config_files: z.array(z.object({ path: z.string(), kind: z.string() })).default([]),
  data_stores: z
    .array(
      z.object({
        engine: z.string(),
        inferred_from: z.string(),
        confidence: z.number(),
        evidence: z.array(EvidenceSchema).default([])
      })
    )
    .default([]),
  env_vars: z
    .array(z.object({ name: z.string(), required: z.boolean(), referenced_in: z.string().nullable().optional() }))
    .default([]),
  blockers: z.array(FindingSchema).default([]),
  warnings: z.array(FindingSchema).default([]),
  missing_info: z.array(QuestionSchema).default([]),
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
  dockerfiles: z.array(GeneratedDockerfileSchema).default([]),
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
  services_count: z
    .number()
    .nullish()
    .transform((v) => v ?? 0),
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
    calls: z
      .number()
      .nullish()
      .transform((v) => v ?? 0),
    input_tokens: z
      .number()
      .nullish()
      .transform((v) => v ?? 0),
    output_tokens: z
      .number()
      .nullish()
      .transform((v) => v ?? 0),
    cost_usd: z
      .number()
      .nullish()
      .transform((v) => v ?? 0),
    latency_ms: z
      .number()
      .nullish()
      .transform((v) => v ?? 0),
    mocked: z
      .boolean()
      .nullish()
      .transform((v) => v ?? false)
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

export const ArchitecturePlanSchema = z.object({
  schema_version: z.string(),
  source_analysis_id: z.string(),
  region: z.string(),
  workload_profile: WorkloadProfileSchema.nullable().optional(),
  archetype: z.string().nullable().optional(),
  automated: z.boolean().default(false),
  components: z.array(PlanComponentSchema),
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

/** What has to change in the code so that it runs in the cloud. */
export const CodeProposalSchema = z.object({
  files: z.array(
    z.object({
      path: z.string(),
      kind: z.enum(['fix', 'dockerfile']),
      why: z.string(),
      lines: z.array(z.object({ line: z.number(), before: z.string(), after: z.string(), reads: z.string().nullable() })),
      patch: z.string()
    })
  ),
  left: z.array(z.string()),
  into: z.string().nullable(),
  can_open: z.boolean(),
  why_not: z.string().nullable()
})
export type CodeProposal = z.infer<typeof CodeProposalSchema>
export const PullRequestCreatedSchema = z.object({ url: z.string() })

/** A design or a deployment as a folder of OpenTofu code. */
export const InfrastructureCodeSchema = z.object({
  name: z.string(),
  files: z.array(z.object({ path: z.string(), content: z.string(), shared: z.boolean() }))
})
export type InfrastructureCode = z.infer<typeof InfrastructureCodeSchema>

export const ArchitectureEditResponseSchema = z.object({
  version: ArchitectureVersionSchema,
  applied_ops: z.array(z.record(z.string(), z.unknown())).default([]),
  conflicts: z.array(z.string()).default([]),
  diff_summary: z.array(z.string()).default([])
})
export type ArchitectureEditResponse = z.infer<typeof ArchitectureEditResponseSchema>

/* ── AWS accounts, environments and deployments (ADR-027..041) ── */

export const AwsAccountSchema = z.object({
  id: z.string(),
  team_id: z.string(),
  /** only this client's projects may run there */
  client_id: z.string().nullable().default(null),
  aws_account_id: z.string(),
  role_arn: z.string().nullable(),
  external_id: z.string(),
  default_region: z.string(),
  status: z.string(),
  connected_at: z.string(),
  last_verified_at: z.string().nullable(),
  state_bucket: z.string().nullable(),
  onboarding_stack: z.string().nullable(),
  onboarding_version: z.number().nullable(),
  verified_identity_arn: z.string().nullable(),
  external_id_enforced: z.boolean().nullable(),
  verification_message: z.string().nullable()
})
export type AwsAccount = z.infer<typeof AwsAccountSchema>

export const ServerFactsSchema = z.object({
  os_name: z.string(),
  arch: z.string(),
  cpus: z.number(),
  memory_mb: z.number(),
  disk_total_gb: z.number(),
  disk_free_gb: z.number(),
  docker: z.string()
})
export const ServerSchema = z.object({
  id: z.string(),
  name: z.string(),
  /** only this client's projects may run there */
  client_id: z.string().nullable().default(null),
  status: z.enum(['PENDING', 'ACTIVE', 'REVOKED']),
  online: z.boolean(),
  last_seen_at: z.string().nullable(),
  agent_version: z.string().nullable(),
  newer_agent: z.string().nullable(),
  address: z.string().nullable(),
  /** the internet can reach its address, as far as the number tells */
  public: z.boolean(),
  /** where the team's other servers reach it, when that is another address */
  inner_address: z.string().nullable(),
  facts: ServerFactsSchema.nullable(),
  problems: z.array(z.string()),
  environments: z.array(
    z.object({
      id: z.string(),
      name: z.string(),
      project_id: z.string(),
      project_name: z.string(),
      /** false: it runs copies for another server */
      main: z.boolean()
    })
  )
})
export type Server = z.infer<typeof ServerSchema>
export const InstallCommandSchema = z.object({
  server: ServerSchema,
  command: z.string(),
  by_hand: z.string(),
  expires_at: z.string()
})
export type InstallCommand = z.infer<typeof InstallCommandSchema>

export const OnboardingSchema = z.object({
  stack_name: z.string(),
  region: z.string(),
  role_arn: z.string(),
  state_bucket: z.string(),
  boundary_arn: z.string(),
  external_id: z.string(),
  platform_principal_arn: z.string(),
  template: z.string(),
  cli_command: z.string(),
  quick_create_url: z.string().nullable()
})
export type Onboarding = z.infer<typeof OnboardingSchema>

export const EgressIpSchema = z.object({ ip: z.string(), cidr: z.string(), source: z.string() })

/** How big one copy of a service is, and how many copies run. */
export const ServiceSizeSchema = z.object({
  cpu: z.number(),
  memory: z.number(),
  min_tasks: z.number(),
  max_tasks: z.number()
})
export type ServiceSize = z.infer<typeof ServiceSizeSchema>

export const EnvironmentSettingsSchema = ServiceSizeSchema.extend({
  /** services that differ from the size above, by name */
  services: z.record(z.string(), ServiceSizeSchema),
  log_days: z.number(),
  monthly_budget_usd: z.number(),
  access: z.enum(['private', 'public']),
  allowed_cidrs: z.array(z.string()),
  egress_ports: z.array(z.number()),
  /** decided at the first deployment */
  network: z.enum(['own', 'shared']).default('own'),
  database: z.object({
    instance_class: z.string(),
    storage_gb: z.number(),
    max_storage_gb: z.number(),
    multi_az: z.boolean(),
    backup_days: z.number(),
    final_snapshot: z.boolean(),
    require_tls: z.boolean()
  }),
  cache: z.object({ node_type: z.string(), standby: z.boolean() }),
  alerts: z.object({
    /** opened from outside once a minute */
    site: z.boolean(),
    /** processor, memory, storage and errors */
    resources: z.boolean(),
    cpu_percent: z.number(),
    memory_percent: z.number(),
    errors_percent: z.number()
  }),
  /** on a server: more copies start by themselves, up to the most */
  grows: z.boolean()
})
export type EnvironmentSettings = z.infer<typeof EnvironmentSettingsSchema>

export const PowerSchema = z.enum(['ON', 'STOPPING', 'OFF', 'STARTING'])
export type Power = z.infer<typeof PowerSchema>

/** What the copy of an environment knows about its pull request. */
export const PullRequestSchema = z.object({
  number: z.number(),
  title: z.string(),
  branch: z.string(),
  head: z.string(),
  author: z.string().nullable().optional()
})

export const EnvironmentSchema = z.object({
  id: z.string(),
  project_id: z.string(),
  aws_account_id: z.string().nullable(),
  /** one of the two: an AWS account or a server */
  server_id: z.string().nullable(),
  server_port: z.number().nullable(),
  /** servers next to it that run copies as well, and the port on which they call the main one */
  other_servers: z.array(z.object({ id: z.string(), name: z.string() })),
  bridge_port: z.number().nullable(),
  name: z.string(),
  size: EnvironmentSizeSchema,
  settings: EnvironmentSettingsSchema,
  protected: z.boolean(),
  restricted: z.boolean(),
  four_eyes: z.boolean(),
  second_factor: z.boolean(),
  assistant_logs: z.boolean(),
  // OFF: outside of its working hours
  power: PowerSchema,
  // the copy for a pull request, and until when it stays
  preview: PullRequestSchema.nullable().optional(),
  expires_at: z.string().nullable().optional(),
  permissions: PermissionsSchema,
  created_at: z.string(),
  updated_at: z.string(),
  pending_settings: z.array(z.string()),
  has_infrastructure: z.boolean(),
  url: z.string().nullable(),
  // services with an address of their own
  addresses: z.record(z.string(), z.string()).default({}),
  // environments that share a network: whose it lives in, and who lives in its own
  lives_with: z.string().nullable().default(null),
  guests: z.array(z.string()).default([]),
  live_deployment_id: z.string().nullable(),
  latest_deployment_id: z.string().nullable(),
  latest_deployment_status: z.string().nullable(),
  open_alerts: z.number()
})
export type Environment = z.infer<typeof EnvironmentSchema>

export const SizeSchema = z.object({
  size: EnvironmentSizeSchema,
  settings: EnvironmentSettingsSchema,
  monthly_usd: z.number()
})
export type Size = z.infer<typeof SizeSchema>

export const ServiceEstimateSchema = z.object({ name: z.string(), worker: z.boolean(), size: ServiceSizeSchema })
export type ServiceEstimate = z.infer<typeof ServiceEstimateSchema>

/** What an environment runs for the project's code, and the price of that. */
export const EstimateSchema = z.object({
  region: z.string().nullable(),
  /** what it takes on a server, where nothing is paid to AWS */
  memory_mb: z.number().nullable(),
  database: z.string().nullable(),
  cache: z.boolean(),
  site: z.boolean(),
  services: z.array(ServiceEstimateSchema),
  monthly_usd: z.number(),
  /** whose network it lives in, or would */
  shares_with: z.string().nullable().default(null),
  lines: z.array(z.object({ part: z.string(), monthly_usd: z.number(), basis: z.string() })),
  pricing_as_of: z.string().nullable()
})
export type Estimate = z.infer<typeof EstimateSchema>

export const VariableSchema = z.object({
  name: z.string(),
  kind: z.enum(['plain', 'secret']),
  plain_value: z.string().nullable(),
  updated_at: z.string()
})
export type Variable = z.infer<typeof VariableSchema>

const KnownValueSchema = z.object({
  kind: z.enum(['plain', 'secret']),
  /** null: CloudPilot makes one up when it is saved */
  value: z.string().nullable()
})

export const VariablesSchema = z.object({
  variables: z.array(VariableSchema),
  missing: z.array(z.string()),
  /** read as well, with a value of their own in the code */
  optional: z.array(z.string()).default([]),
  suggested: z.record(z.string(), KnownValueSchema).default({}),
  pending: z.boolean()
})
export type Variables = z.infer<typeof VariablesSchema>

export const DomainSchema = z.object({
  name: z.string(),
  status: z.enum(['PENDING_VALIDATION', 'ISSUED', 'FAILED']),
  records: z.array(
    z.object({ purpose: z.enum(['certificate', 'traffic']), name: z.string(), type: z.string(), value: z.string() })
  )
})
export type Domain = z.infer<typeof DomainSchema>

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
  by: ActorSchema.nullable(),
  reason: z.string().nullable(),
  decided_at: z.string().nullable(),
  plan_hash: z.string().nullable(),
  expires_at: z.string().nullable(),
  consumed_at: z.string().nullable()
})

export const PolicyCheckSchema = z.object({ id: z.string(), passed: z.boolean(), message: z.string() })

/** One row of a list of deployments. */
export const DeploymentSummarySchema = z.object({
  id: z.string(),
  project_id: z.string(),
  environment: EnvironmentNameSchema,
  status: z.string(),
  /** nothing moves until a person acts */
  terminal: z.boolean(),
  kind: z.enum(['release', 'promotion', 'rollback']),
  commit_sha: z.string(),
  created_at: z.string(),
  completed_at: z.string().nullable(),
  requested_by: ActorSchema,
  monthly_cost_usd: z.number().nullable(),
  error_code: z.string().nullable(),
  error_message: z.string().nullable()
})
export type DeploymentSummary = z.infer<typeof DeploymentSummarySchema>

export const DeployedServiceSchema = ServiceSizeSchema.extend({
  name: z.string(),
  /** null until it is built */
  image_uri: z.string().nullable(),
  /** null: a worker, or a service only the others reach */
  path: z.string().nullable(),
  command: z.string().nullable(),
  release_command: z.string().nullable()
})
export type DeployedService = z.infer<typeof DeployedServiceSchema>

/** What a plan does to each resource. */
export const PlanSummarySchema = z.object({
  add: z.number(),
  change: z.number(),
  /** older plans counted a replacement as one removed and one new */
  replace: z.number().default(0),
  destroy: z.number(),
  resources: z
    .array(
      z.object({
        address: z.string(),
        type: z.string(),
        action: z.string(),
        exposed: z.boolean().default(false),
        /** names of the settings that force a replacement, never their values */
        because: z.array(z.string()).default([])
      })
    )
    .default([]),
  tofu_version: z.string().nullable().optional()
})
export type PlanSummary = z.infer<typeof PlanSummarySchema>

/** second_person: the reader asked for it, and this environment wants somebody else to decide.
 *  second_factor: it wants somebody who signed in with a second factor */
export const YourDecisionSchema = z.enum(['allowed', 'second_person', 'second_factor', 'not_allowed'])

export const DeploymentSchema = DeploymentSummarySchema.extend({
  repository_id: z.string(),
  architecture_version_id: z.string(),
  architecture_id: z.string(),
  architecture_version: z.number(),
  /** the analysis of the deployed commit; its design may come from an older one */
  analysis_id: z.string(),
  /** what will stop this commit from working, although it starts */
  known_problems: z
    .array(z.object({ code: z.string(), message: z.string(), suggested_action: z.string().nullable() }))
    .default([]),
  permissions: PermissionsSchema,
  /** the reader's role does not show logs and addresses here */
  details_hidden: z.boolean(),
  /** AUTO: it followed new code by itself */
  trigger_type: z.string(),
  cancel_requested: z.boolean(),
  aws_account_id: z.string().nullable(),
  server_id: z.string().nullable(),
  server_name: z.string().nullable(),
  promoted_from_id: z.string().nullable(),
  rolled_back_from_id: z.string().nullable(),
  rollback_target_id: z.string().nullable(),
  started_at: z.string().nullable(),
  /** built by CloudPilot; otherwise the customer named an image of their own */
  from_repository: z.boolean(),
  services: z.array(DeployedServiceSchema),
  /** folder of the static files this release shows */
  site: z.string().nullable(),
  region: z.string().nullable(),
  access: z.enum(['private', 'public']),
  allowed_cidrs: z.array(z.string()),
  domain: z.string().nullable(),
  monthly_budget_usd: z.number().nullable(),
  plan_hash: z.string().nullable(),
  plan_summary: PlanSummarySchema.nullable(),
  /** while the plan waits */
  your_decision: YourDecisionSchema.nullable(),
  cost_estimate: z
    .object({
      monthly_total: z.number(),
      monthly_change: z.number(),
      lines: z.array(z.object({ item: z.string(), monthly_usd: z.number(), basis: z.string() })).default([]),
      pricing_as_of: z.string()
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
      error: z.string().nullable()
    })
    .nullable(),
  destroy_check: z
    .object({
      clean: z.boolean(),
      remaining: z.array(z.string()).default([]),
      indexed_but_gone: z.array(z.string()).default([]),
      kept: z.array(z.string()).default([]),
      remaining_in_state: z.number().optional(),
      checked_at: z.string().optional()
    })
    .nullable(),
  sessions: z.array(z.object({ action: z.string(), session_name: z.string(), at: z.string() })).default([]),
  url: z.string().nullable(),
  // services with an address of their own
  addresses: z.record(z.string(), z.string()).default({}),
  steps: z.array(DeployStepSchema).default([]),
  approval: ApprovalSchema.nullable(),
  resources: z
    .array(z.object({ id: z.string(), resource_type: z.string(), resource_name: z.string(), status: z.string() }))
    .default([])
})
export type Deployment = z.infer<typeof DeploymentSchema>

export const AuditEntrySchema = z.object({
  id: z.string(),
  created_at: z.string(),
  action: z.string(),
  actor: ActorSchema.nullable(),
  plan_hash: z.string().nullable(),
  ip: z.string().nullable(),
  details: z.record(z.string(), z.unknown()).default({}),
  entry_hash: z.string()
})
export type AuditEntry = z.infer<typeof AuditEntrySchema>

// ───────────── the first page
export const HealthSchema = z.object({
  /** unwatched: the check from outside is off, so nobody knows */
  state: z.enum(['healthy', 'failing', 'unwatched', 'nothing_runs', 'asleep']),
  since: z.string().nullable(),
  checked_at: z.string().nullable(),
  result: z.string().nullable()
})
export type Health = z.infer<typeof HealthSchema>

/** What a part of CloudPilot did in the last 30 days. */
export const CrewMemberSchema = z.object({
  key: z.string(),
  done: z.number(),
  last_at: z.string().nullable(),
  working: z.boolean()
})
export type CrewMember = z.infer<typeof CrewMemberSchema>

export const EnvironmentOverviewSchema = z.object({
  environment: EnvironmentNameSchema,
  team_id: z.string(),
  project_id: z.string(),
  project_name: z.string(),
  on: z.enum(['aws', 'server']).nullable(),
  url: z.string().nullable(),
  health: HealthSchema,
  release: z.object({ deployment_id: z.string(), commit_sha: z.string(), at: z.string(), by: ActorSchema }).nullable(),
  removed_at: z.string().nullable(),
  monthly_usd: z.number().nullable(),
  open_alerts: z.number(),
  open_deployment_id: z.string().nullable(),
  open_deployment_status: z.string().nullable()
})
export type EnvironmentOverview = z.infer<typeof EnvironmentOverviewSchema>

export const WaitingPlanSchema = DeploymentSummarySchema.extend({
  project_name: z.string(),
  access: z.enum(['private', 'public']),
  plan_summary: PlanSummarySchema.nullable(),
  monthly_change: z.number().nullable(),
  your_decision: YourDecisionSchema
})
export type WaitingPlan = z.infer<typeof WaitingPlanSchema>

export const AttentionSchema = z.object({
  kind: z.enum(['alert', 'failed', 'silent']),
  environment: EnvironmentNameSchema,
  project_id: z.string(),
  project_name: z.string(),
  text: z.string(),
  since: z.string(),
  deployment_id: z.string().nullable()
})
export type Attention = z.infer<typeof AttentionSchema>
export const RecentDeploymentSchema = DeploymentSummarySchema.extend({ project_name: z.string() })
export type RecentDeployment = z.infer<typeof RecentDeploymentSchema>

export const OverviewSchema = z.object({
  waiting: z.array(WaitingPlanSchema),
  attention: z.array(AttentionSchema),
  environments: z.array(EnvironmentOverviewSchema),
  recent: z.array(RecentDeploymentSchema)
})
export type Overview = z.infer<typeof OverviewSchema>

// ───────────── alerts, and who is told
export const AlertSchema = z.object({
  id: z.string(),
  kind: z.string(),
  subject: z.string(),
  status: z.enum(['OPEN', 'CLOSED']),
  message: z.string(),
  opened_at: z.string(),
  closed_at: z.string().nullable()
})
export type Alert = z.infer<typeof AlertSchema>
export const AlertsSchema = z.object({
  open: z.array(AlertSchema),
  past: z.array(AlertSchema),
  site: z.object({ checked_at: z.string().nullable(), result: z.string().nullable() }).nullable(),
  waits_for_deployment: z.boolean()
})
export type Alerts = z.infer<typeof AlertsSchema>

export const CHANNEL_KINDS = ['EMAIL', 'SLACK', 'WEBHOOK'] as const
export const TOPICS = ['alerts', 'approvals', 'failures', 'releases', 'billing'] as const
export type Topic = (typeof TOPICS)[number]
export const ChannelSchema = z.object({
  id: z.string(),
  kind: z.enum(CHANNEL_KINDS),
  name: z.string(),
  user_id: z.string().nullable(),
  project_id: z.string().nullable(),
  topics: z.array(z.enum(TOPICS)),
  last_sent_at: z.string().nullable(),
  last_error: z.string().nullable()
})
export type Channel = z.infer<typeof ChannelSchema>
export const ChannelCreatedSchema = ChannelSchema.extend({ signing_key: z.string().nullable() })
export const ChannelsSchema = z.object({ channels: z.array(ChannelSchema), available: z.array(z.enum(CHANNEL_KINDS)) })
export type Channels = z.infer<typeof ChannelsSchema>
export const SlackStartSchema = z.object({ url: z.string() })

// ───────────── delivery: new code that goes to an environment ─────────────
export const DELIVERY_APPROVALS = ['always', 'new_versions', 'within_rules'] as const

export const DeliveryRuleSchema = z.object({
  on_push: z.boolean(),
  branch: z.string().nullable(),
  wait_for_checks: z.boolean(),
  /** empty: every check of the repository */
  required_checks: z.array(z.string()),
  approval: z.enum(DELIVERY_APPROVALS),
  undo_failed: z.boolean(),
  show_in_repository: z.boolean()
})
export type DeliveryRule = z.infer<typeof DeliveryRuleSchema>

/** The way of one commit into an environment. */
export const DeliverySchema = z.object({
  id: z.string(),
  status: z.string(),
  terminal: z.boolean(),
  reason: z.string().nullable(),
  commit_sha: z.string(),
  commit_message: z.string(),
  branch: z.string(),
  automatic: z.boolean(),
  repository_id: z.string(),
  analysis_id: z.string().nullable(),
  deployment_id: z.string().nullable(),
  deployment_status: z.string().nullable(),
  created_at: z.string()
})
export type Delivery = z.infer<typeof DeliverySchema>

export const DeliveryOverviewSchema = z.object({
  rule: DeliveryRuleSchema,
  approved_by: z.string().nullable(),
  /** where the live release came from; null before the first one */
  repository: z.string().nullable(),
  host: HostSchema.nullable(),
  branches: z.array(z.string()),
  has_webhook: z.boolean(),
  recent: z.array(DeliverySchema)
})
export type DeliveryOverview = z.infer<typeof DeliveryOverviewSchema>

// ───────────── people, tokens and the audit log of a team ─────────────
export const TeamMemberSchema = z.object({
  user_id: z.string(),
  name: z.string().nullable(),
  email: z.string().nullable(),
  avatar_url: z.string().nullable(),
  role: RoleSchema,
  /** sees only this client's projects */
  client_id: z.string().nullable().default(null),
  joined_at: z.string(),
  second_factor: z.boolean().nullable()
})
export type TeamMember = z.infer<typeof TeamMemberSchema>

export const InvitationSchema = z.object({
  id: z.string(),
  email: z.string().nullable(),
  github_login: z.string().nullable(),
  role: RoleSchema,
  client_id: z.string().nullable().default(null),
  expires_at: z.string()
})
export type Invitation = z.infer<typeof InvitationSchema>
export const InvitationCreatedSchema = InvitationSchema.extend({ link: z.string() })

export const InvitationPreviewSchema = z.object({
  team_name: z.string(),
  invited_by: z.string().nullable(),
  role: RoleSchema,
  client: z.string().nullable().default(null),
  person: z.string(),
  is_you: z.boolean()
})
export type InvitationPreview = z.infer<typeof InvitationPreviewSchema>
export const JoinedTeamSchema = z.object({ team_id: z.string() })

/** Another role for one member in one project or environment. */
export const RoleExceptionSchema = z.object({
  id: z.string(),
  user_id: z.string(),
  user_name: z.string().nullable(),
  project_name: z.string(),
  environment_name: z.string().nullable(),
  role: RoleSchema
})
export type RoleException = z.infer<typeof RoleExceptionSchema>

export const ApiTokenSchema = z.object({
  id: z.string(),
  name: z.string(),
  prefix: z.string(),
  scopes: z.array(z.string()),
  user_id: z.string(),
  user_name: z.string().nullable(),
  expires_at: z.string(),
  last_used_at: z.string().nullable()
})
export type ApiToken = z.infer<typeof ApiTokenSchema>
export const ApiTokenCreatedSchema = ApiTokenSchema.extend({ token: z.string() })

export const TeamAuditEntrySchema = z.object({
  id: z.string(),
  created_at: z.string(),
  action: z.string(),
  /** null: CloudPilot itself */
  actor_user_id: z.string().nullable(),
  actor_name: z.string().nullable(),
  /** the name of the token that did it for that person */
  actor_token: z.string().nullable(),
  target_type: z.string(),
  target_id: z.string().nullable(),
  target_name: z.string().nullable(),
  ip: z.string().nullable(),
  details: z.record(z.string(), z.unknown())
})
export type TeamAuditEntry = z.infer<typeof TeamAuditEntrySchema>
export const AuditPageSchema = z.object({ entries: z.array(TeamAuditEntrySchema), next: z.string().nullable() })
export type AuditPage = z.infer<typeof AuditPageSchema>
export const AuditActionsSchema = z.object({ actions: z.array(z.string()) })
export const AuditVerificationSchema = z.object({
  intact: z.boolean(),
  entries: z.number(),
  broken_entry_id: z.string().nullable(),
  checked_at: z.string()
})
export type AuditVerification = z.infer<typeof AuditVerificationSchema>

// ───────────── logs and metrics
export const LogLineSchema = z.object({ at: z.string(), service: z.string(), copy_id: z.string(), text: z.string() })
export type LogLine = z.infer<typeof LogLineSchema>
export const LogsSchema = z.object({ lines: z.array(LogLineSchema), more: z.boolean() })
export type Logs = z.infer<typeof LogsSchema>
export const SeriesSchema = z.object({
  name: z.enum(['cpu', 'memory', 'copies', 'requests', 'errors', 'latency', 'storage_free', 'connections', 'disk_used']),
  of: z.string(),
  unit: z.enum(['percent', 'count', 'megabytes', 'milliseconds', 'per_minute']),
  points: z.array(z.tuple([z.string(), z.number()]))
})
export type Series = z.infer<typeof SeriesSchema>
export const MetricsSchema = z.object({ step_s: z.number(), series: z.array(SeriesSchema) })
export type Metrics = z.infer<typeof MetricsSchema>
/** AWS answers at once; a server is asked with its next call, so its answer is collected later. */
export const ReadingSchema = z.object({
  state: z.enum(['DONE', 'WAITING', 'FAILED']),
  id: z.string().nullable(),
  logs: LogsSchema.nullable(),
  metrics: MetricsSchema.nullable(),
  message: z.string().nullable()
})
export type Reading = z.infer<typeof ReadingSchema>

// ───────────────────────── the assistant ─────────────────────────
export const LookedAtSchema = z.object({ number: z.number(), kind: z.string(), text: z.string(), failed: z.boolean() })
export const AnswerPageSchema = z.object({ page: z.string(), anchor: z.string(), title: z.string() })
export const SuggestedChangeSchema = z.object({
  setting: z.string(),
  service: z.string().nullable().optional(),
  before: z.string(),
  after: z.string()
})
export const SuggestionSchema = z.object({
  kind: z.enum(['settings', 'go_back', 'deploy_again']),
  why: z.string(),
  changes: z.array(SuggestedChangeSchema),
  commit_sha: z.string().nullable().optional(),
  monthly_before: z.number().nullable().optional(),
  monthly_after: z.number().nullable().optional(),
  not_possible: z.string().nullable().optional(),
  used_deployment_id: z.string().nullable().optional()
})
export type Suggestion = z.infer<typeof SuggestionSchema>
export const AnswerSchema = z.object({
  text: z.string(),
  certainty: z.enum(['shown', 'likely', 'unknown']),
  because: z.array(z.number()),
  pages: z.array(AnswerPageSchema),
  by_rules: z.boolean(),
  suggestion: SuggestionSchema.nullable().optional()
})
export type Answer = z.infer<typeof AnswerSchema>
export const AskedQuestionSchema = z.object({
  id: z.string(),
  question: z.string(),
  about: z.string(),
  status: z.enum(['QUEUED', 'THINKING', 'LOOKING', 'DONE', 'FAILED']),
  steps: z.array(LookedAtSchema),
  answer: AnswerSchema.nullable().optional(),
  error_message: z.string().nullable().optional()
})
export type AskedQuestion = z.infer<typeof AskedQuestionSchema>
export const SuggestionUsedSchema = z.object({ project_id: z.string(), deployment_id: z.string() })

// ───────────────────────── copies for pull requests ─────────────────────────
export const PreviewRuleSchema = z.object({
  on: z.boolean(),
  branch: z.string().nullable(),
  label: z.string().nullable(),
  most: z.number(),
  days: z.number(),
  monthly_budget_usd: z.number(),
  with_secrets: z.boolean()
})
export type PreviewRule = z.infer<typeof PreviewRuleSchema>
export const PreviewSchema = z.object({
  environment_id: z.string(),
  name: z.string(),
  copy_of: z.string(),
  pull_request: PullRequestSchema,
  pull_request_url: z.string(),
  expires_at: z.string(),
  status: z.enum(['preparing', 'running', 'waits', 'failed', 'ending']),
  reason: z.string().nullable().optional(),
  url: z.string().nullable().optional(),
  deployment_id: z.string().nullable().optional(),
  monthly_usd: z.number().nullable().optional()
})
export type Preview = z.infer<typeof PreviewSchema>
export const PreviewsSchema = z.object({
  rule: PreviewRuleSchema,
  approved_by: z.string().nullable().optional(),
  repository: z.string().nullable().optional(),
  monthly_usd: z.number().nullable().optional(),
  previews: z.array(PreviewSchema)
})
export type Previews = z.infer<typeof PreviewsSchema>

// ───────────────────────── working hours ─────────────────────────
export const WorkingHoursSchema = z.object({
  on: z.boolean(),
  timezone: z.string(),
  /** Monday is 1 */
  days: z.array(z.number()),
  start: z.string(),
  end: z.string(),
  database: z.boolean()
})
export type WorkingHours = z.infer<typeof WorkingHoursSchema>
export const HoursSchema = z.object({
  rule: WorkingHoursSchema,
  possible: z.boolean(),
  power: PowerSchema,
  should_run: z.boolean(),
  since: z.string().nullable().optional(),
  error: z.string().nullable().optional(),
  awake_until: z.string().nullable().optional(),
  next_change: z.string().nullable().optional(),
  saves_usd: z.number().nullable().optional()
})
export type Hours = z.infer<typeof HoursSchema>

// ───────────────────────── pipelines ─────────────────────────
export const PipelineTrustSchema = z.object({
  id: z.string(),
  host: HostSchema,
  repository: z.string(),
  ref: z.string(),
  job_environment: z.string().nullable().optional(),
  created_by_name: z.string().nullable().optional(),
  created_at: z.string(),
  last_used_at: z.string().nullable().optional()
})
export type PipelineTrust = z.infer<typeof PipelineTrustSchema>
export const PipelinesSchema = z.object({
  trusts: z.array(PipelineTrustSchema),
  repositories: z.array(z.object({ id: z.string(), host: HostSchema, name: z.string(), default_branch: z.string() })),
  api_url: z.string(),
  reference: z.string()
})
export type Pipelines = z.infer<typeof PipelinesSchema>

// ───────────────────────── billing ─────────────────────────
export const PriceStepSchema = z.object({ up_to_usd: z.number().nullable(), percent: z.number() })

export const PricesSchema = z.object({
  project: z.number(),
  projects_at_least: z.number(),
  environments_included: z.number(),
  environment: z.number(),
  server: z.number(),
  aws_share: z.array(PriceStepSchema),
  aws_share_limit: z.number().nullable(),
  ai_runs_included: z.number(),
  ai_run: z.number()
})
export type Prices = z.infer<typeof PricesSchema>

export const PlanLimitsSchema = z.object({
  max_projects: z.number().nullable().optional(),
  max_environments: z.number().nullable().optional(),
  production: z.boolean()
})

export const PlanOfferSchema = z.object({
  code: z.string(),
  name: z.string(),
  price_version_id: z.string(),
  currency: z.string(),
  prices: PricesSchema,
  limits: PlanLimitsSchema,
  current: z.boolean(),
  a_month_like_today: z.number().nullable().optional()
})
export type PlanOffer = z.infer<typeof PlanOfferSchema>

/** One line of an invoice, and how its amount came about. */
export const InvoiceLineSchema = z.object({
  kind: z.string(),
  project_id: z.string().nullable().optional(),
  project: z.string().nullable().optional(),
  text: z.string(),
  how: z.string(),
  amount: z.number()
})
export type InvoiceLine = z.infer<typeof InvoiceLineSchema>

export const BillingMonthSchema = z.object({
  first: z.string(),
  last: z.string(),
  lines: z.array(InvoiceLineSchema),
  total: z.number(),
  currency: z.string()
})
export type BillingMonth = z.infer<typeof BillingMonthSchema>

export const AiRunsSchema = z.object({ made: z.number(), included: z.number().nullable() })

export const AwsSpendSchema = z.object({ so_far: z.number(), expected: z.number() })

export const CostAccountSchema = z.object({
  id: z.string(),
  aws_account_id: z.string(),
  reads_costs: z.boolean(),
  costs_read_at: z.string().nullable(),
  costs_error: z.string().nullable()
})
export type CostAccount = z.infer<typeof CostAccountSchema>

export const BillingDetailsSchema = z.object({
  name: z.string().nullable().optional(),
  address: z.string().nullable().optional(),
  tax_id: z.string().nullable().optional(),
  phone: z.string().nullable().optional()
})
export type BillingDetails = z.infer<typeof BillingDetailsSchema>

export const SpendingLimitsSchema = z.object({
  extra_ai_runs: z.number(),
  budget_usd: z.number().nullable().optional(),
  budget_stops: z.boolean()
})
export type SpendingLimits = z.infer<typeof SpendingLimitsSchema>

export const InvoiceSummarySchema = z.object({
  id: z.string(),
  name: z.string(),
  period_start: z.string(),
  period_end: z.string(),
  total: z.number(),
  currency: z.string(),
  status: z.enum(['OPEN', 'PAID', 'VOID']),
  issued_at: z.string(),
  due_at: z.string(),
  late: z.boolean(),
  paid_at: z.string().nullable()
})
export type InvoiceSummary = z.infer<typeof InvoiceSummarySchema>

export const BuyerSchema = z.object({
  name: z.string(),
  address: z.string().nullable().optional(),
  tax_id: z.string().nullable().optional()
})

export const InvoicePaymentSchema = z.object({
  provider: z.string(),
  amount: z.number(),
  status: z.enum(['STARTED', 'PAID', 'FAILED']),
  created_at: z.string(),
  settled_at: z.string().nullable(),
  refunded: z.number()
})

export const InvoiceSchema = InvoiceSummarySchema.extend({
  team_id: z.string(),
  plan_name: z.string(),
  lines: z.array(InvoiceLineSchema),
  subtotal: z.number(),
  credit: z.number(),
  tax_percent: z.number(),
  tax: z.number(),
  seller: z.string(),
  buyer: BuyerSchema,
  void_reason: z.string().nullable(),
  payments: z.array(InvoicePaymentSchema),
  can_pay_online: z.boolean(),
  bank_details: z.string().nullable()
})
export type Invoice = z.infer<typeof InvoiceSchema>

export const PaymentPageSchema = z.object({ url: z.string() })

/** What AWS cost in one month, project by project; the month that goes on, until today. */
export const CostMonthSchema = z.object({
  first: z.string(),
  projects: z.array(
    z.object({
      project_id: z.string(),
      project: z.string(),
      client_id: z.string().nullable(),
      client: z.string().nullable(),
      usd: z.number()
    })
  )
})
export type CostMonth = z.infer<typeof CostMonthSchema>

export const BillingSchema = z.object({
  enabled: z.boolean(),
  may_change: z.boolean(),
  plan: z.string().nullable(),
  plan_name: z.string().nullable(),
  plans: z.array(PlanOfferSchema),
  month: BillingMonthSchema.nullable(),
  runs: AiRunsSchema,
  spend: AwsSpendSchema,
  details: BillingDetailsSchema,
  limits: SpendingLimitsSchema,
  credit: z.number(),
  unpaid_since: z.string().nullable(),
  invoices: z.array(InvoiceSummarySchema),
  accounts: z.array(CostAccountSchema)
})
export type Billing = z.infer<typeof BillingSchema>

// ───────────────────────── leaving ─────────────────────────
/** An environment that goes on without CloudPilot. */
export const DetachedSchema = z.object({
  id: z.string(),
  name: z.string(),
  detached_at: z.string().nullable(),
  kept: z.array(z.string())
})
export type Detached = z.infer<typeof DetachedSchema>

export const AttachedSchema = z.object({ id: z.string() })

export const StillThereSchema = z.object({
  project_id: z.string(),
  project: z.string(),
  environment_id: z.string(),
  environment: z.string(),
  moving: z.boolean()
})

/** What has to go before a team can end. */
export const ClosingSchema = z.object({
  still_there: z.array(StillThereSchema),
  open_invoices: z.array(InvoiceSummarySchema),
  servers: z.array(z.string()),
  aws_accounts: z.array(z.string())
})
export type Closing = z.infer<typeof ClosingSchema>

export const ClosedSchema = z.object({ closed: z.boolean(), invoice_id: z.string().nullable().optional() })

// ───────────────────────── for everybody: prices and status ─────────────────────────
export const PublicPlanSchema = PlanOfferSchema.pick({ code: true, name: true, currency: true, prices: true, limits: true })
export type PublicPlan = z.infer<typeof PublicPlanSchema>
export const PublicPlansSchema = z.object({ enabled: z.boolean(), plans: z.array(PublicPlanSchema) })

export const PlanEstimateSchema = z.object({
  code: z.string(),
  name: z.string(),
  currency: z.string(),
  lines: z.array(InvoiceLineSchema),
  total: z.number(),
  fits: z.boolean()
})
export type PlanEstimate = z.infer<typeof PlanEstimateSchema>

export const StatusPartSchema = z.object({
  key: z.string(),
  name: z.string(),
  state: z.enum(['ok', 'paused', 'silent']),
  note: z.string().nullable().optional()
})
export type StatusPart = z.infer<typeof StatusPartSchema>
export const AnnouncementSchema = z.object({
  id: z.string(),
  kind: z.enum(['INCIDENT', 'MAINTENANCE']),
  title: z.string(),
  parts: z.array(z.string()),
  said: z.array(z.object({ at: z.string(), text: z.string() })),
  starts_at: z.string(),
  ends_at: z.string().nullable()
})
export type Announcement = z.infer<typeof AnnouncementSchema>
export const StatusSchema = z.object({
  at: z.string(),
  parts: z.array(StatusPartSchema),
  now: z.array(AnnouncementSchema),
  planned: z.array(AnnouncementSchema),
  past: z.array(AnnouncementSchema)
})
export type Status = z.infer<typeof StatusSchema>

// ───────────────────────── CloudPilot's support looks ─────────────────────────
export const SupportVisitSchema = z.object({
  staff_login: z.string(),
  reason: z.string(),
  opened_at: z.string(),
  ended_at: z.string().nullable(),
  expires_at: z.string()
})
export const SupportSchema = z.object({
  until: z.string().nullable(),
  given_by: z.string().nullable(),
  visits: z.array(SupportVisitSchema)
})
export type Support = z.infer<typeof SupportSchema>
export const EnteredSchema = z.object({ team_id: z.string() })

// ───────────────────────── advice from a week of numbers ─────────────────────────
export const AdviceSchema = z.object({
  key: z.string(),
  kind: z.enum(['larger', 'smaller', 'hours']),
  title: z.string(),
  why: z.string(),
  wanted: z.array(z.object({ setting: z.string(), service: z.string().nullable().optional(), to: z.string() })),
  changes: z.array(SuggestedChangeSchema),
  monthly_before: z.number().nullable().optional(),
  monthly_after: z.number().nullable().optional(),
  not_possible: z.string().nullable().optional()
})
export type Advice = z.infer<typeof AdviceSchema>
export const AdviceListSchema = z.object({
  state: z.enum(['DONE', 'WAITING', 'FAILED']),
  reading_id: z.string().nullable().optional(),
  message: z.string().nullable().optional(),
  days: z.number(),
  enough: z.boolean(),
  advice: z.array(AdviceSchema)
})
export type AdviceList = z.infer<typeof AdviceListSchema>
export const AdviceUsedSchema = z.object({ deployment_id: z.string() })

// ───────────────────────── apps of others ─────────────────────────
export const AppScopeSchema = z.enum(['read', 'propose'])
export type AppScope = z.infer<typeof AppScopeSchema>
export const AppTeamSchema = z.object({ id: z.string(), name: z.string(), apps: z.boolean(), may_allow: z.boolean() })
export const WishSchema = z.object({
  name: z.string(),
  host: z.string().nullable(),
  goes_to: z.string(),
  scopes: z.array(AppScopeSchema),
  teams: z.array(AppTeamSchema),
  refused: z.string()
})
export type Wish = z.infer<typeof WishSchema>
export const AllowedSchema = z.object({ address: z.string() })
export const ConnectedAppSchema = z.object({
  id: z.string(),
  name: z.string(),
  host: z.string().nullable(),
  goes_to: z.string(),
  scopes: z.array(AppScopeSchema),
  user_id: z.string(),
  user_name: z.string().nullable().optional(),
  created_at: z.string(),
  refreshed_at: z.string().nullable()
})
export type ConnectedApp = z.infer<typeof ConnectedAppSchema>
export const ConnectedAppsSchema = z.object({ address: z.string(), apps: z.array(ConnectedAppSchema) })
export type ConnectedApps = z.infer<typeof ConnectedAppsSchema>

// ───────────── the clients of a team
export const LanguageSchema = z.enum(['en', 'ar'])
export const ClientPlaceSchema = z.object({ kind: z.enum(['aws', 'server']), id: z.string(), name: z.string() })
export type ClientPlace = z.infer<typeof ClientPlaceSchema>
export const ClientSchema = z.object({
  id: z.string(),
  team_id: z.string(),
  name: z.string(),
  report_language: LanguageSchema,
  projects: z.array(z.object({ id: z.string(), name: z.string() })),
  places: z.array(ClientPlaceSchema),
  /** invited to this client only */
  people: z.number(),
  running: z.number(),
  open_alerts: z.number(),
  /** at AWS this month, until now */
  aws_usd: z.number()
})
export type Client = z.infer<typeof ClientSchema>

export const ReportReleaseSchema = z.object({
  at: z.string(),
  kind: z.enum(['release', 'promotion', 'rollback']),
  commit_sha: z.string(),
  message: z.string(),
  approved_by: ActorSchema.nullable()
})
export const ReportEnvironmentSchema = z.object({
  ...EnvironmentNameSchema.shape,
  /** it is there, and you may not see more of it */
  hidden: z.boolean(),
  url: z.string().nullable(),
  place: ClientPlaceSchema.nullable(),
  /** only in the report of the month that goes on */
  health: HealthSchema.nullable(),
  watched: z.boolean(),
  outages: z.number(),
  minutes_down: z.number(),
  answered_percent: z.number().nullable(),
  releases: z.array(ReportReleaseSchema),
  failed: z.number(),
  aws_usd: z.number().nullable(),
  /** AWS counted every day of it */
  aws_counted: z.boolean()
})
export type ReportEnvironment = z.infer<typeof ReportEnvironmentSchema>
export const MonthReportSchema = z.object({
  team: z.string(),
  client: z.string(),
  language: LanguageSchema,
  first: z.string(),
  last: z.string(),
  projects: z.array(
    z.object({
      id: z.string(),
      name: z.string(),
      description: z.string().nullable(),
      environments: z.array(ReportEnvironmentSchema)
    })
  ),
  aws_usd: z.number().nullable()
})
export type MonthReport = z.infer<typeof MonthReportSchema>

/** What somebody needs who looks after a project from now on. */
export const HandoverEnvironmentSchema = z.object({
  ...EnvironmentNameSchema.shape,
  url: z.string().nullable(),
  domain: z.string().nullable(),
  place: ClientPlaceSchema.nullable(),
  region: z.string().nullable(),
  commit_sha: z.string().nullable(),
  released_at: z.string().nullable(),
  architecture_id: z.string().nullable(),
  version_number: z.number().nullable(),
  monthly_usd: z.number().nullable(),
  variables: z.array(z.object({ name: z.string(), kind: z.enum(['plain', 'secret']) })),
  kept: z.array(z.string())
})
export type HandoverEnvironment = z.infer<typeof HandoverEnvironmentSchema>
export const HandoverSchema = z.object({
  team: z.string(),
  client: z.string().nullable(),
  project: z.string(),
  description: z.string().nullable(),
  at: z.string(),
  repositories: z.array(z.object({ owner: z.string(), name: z.string(), url: z.string() })),
  environments: z.array(HandoverEnvironmentSchema)
})
