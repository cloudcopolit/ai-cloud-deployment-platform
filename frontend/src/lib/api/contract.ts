import type { z } from 'zod'

import type { components } from './openapi'
import type * as schemas from './schemas'

/* Compile-time proof that every field the pages read exists in the API. openapi.d.ts is generated
 * from the backend (scripts/dev/api-types.sh), so a renamed or removed field fails `pnpm typecheck`
 * instead of failing in front of a customer; so does a field that can now be null. Extra fields in
 * the API are fine. */

type Api = components['schemas']
type Schema = keyof typeof schemas
type FieldsOf<S extends Schema> = (typeof schemas)[S] extends z.ZodObject ? keyof z.input<(typeof schemas)[S]> : never

type Read<S extends Schema> = (typeof schemas)[S] extends z.ZodObject ? z.input<(typeof schemas)[S]> : never

/** Fields a page reads that the API does not have, or that it can leave empty and the page's
 * schema would refuse: must be nobody. */
type Unknown<S extends Schema, A extends keyof Api> =
  | Exclude<FieldsOf<S>, keyof Api[A]>
  | {
      [F in keyof Read<S> & keyof Api[A]]: null extends Api[A][F] ? (null extends Read<S>[F] ? never : F) : never
    }[keyof Read<S> & keyof Api[A]]
type Nobody<T extends never> = T

export type Contract = [
  Nobody<Unknown<'TeamSchema', 'TeamRead'>>,
  Nobody<Unknown<'ProjectSchema', 'ProjectRead'>>,
  Nobody<Unknown<'RepositorySchema', 'RepositoryRead'>>,
  Nobody<Unknown<'CodeConnectionSchema', 'ConnectionRead'>>,
  Nobody<Unknown<'CodeAccessSchema', 'CodeAccess'>>,
  Nobody<Unknown<'ConnectAddressSchema', 'ConnectAddress'>>,
  Nobody<Unknown<'RemoteProjectSchema', 'RemoteProject'>>,
  Nobody<Unknown<'WaysInSchema', 'WaysIn'>>,
  Nobody<Unknown<'AwsAccountSchema', 'AWSAccountRead'>>,
  Nobody<Unknown<'ServerSchema', 'ServerRead'>>,
  Nobody<Unknown<'ServerFactsSchema', 'Facts'>>,
  Nobody<Unknown<'InstallCommandSchema', 'InstallCommand'>>,
  Nobody<Unknown<'OnboardingSchema', 'OnboardingRead'>>,
  Nobody<Unknown<'EnvironmentSchema', 'EnvironmentRead'>>,
  Nobody<Unknown<'EnvironmentSettingsSchema', 'EnvironmentSettings'>>,
  Nobody<Unknown<'ServiceSizeSchema', 'ServiceSize'>>,
  Nobody<Unknown<'SizeSchema', 'SizeRead'>>,
  Nobody<Unknown<'ServiceEstimateSchema', 'ServiceEstimate'>>,
  Nobody<Unknown<'EstimateSchema', 'EstimateRead'>>,
  Nobody<Unknown<'VariablesSchema', 'VariablesRead'>>,
  Nobody<Unknown<'VariableSchema', 'VariableRead'>>,
  Nobody<Unknown<'DomainSchema', 'DomainRead'>>,
  Nobody<Unknown<'DeploymentSummarySchema', 'DeploymentSummary'>>,
  Nobody<Unknown<'TeamMemberSchema', 'TeamMemberRead'>>,
  Nobody<Unknown<'InvitationCreatedSchema', 'InvitationCreated'>>,
  Nobody<Unknown<'InvitationPreviewSchema', 'InvitationPreview'>>,
  Nobody<Unknown<'RoleExceptionSchema', 'ExceptionRead'>>,
  Nobody<Unknown<'ApiTokenCreatedSchema', 'TokenCreated'>>,
  Nobody<Unknown<'TeamAuditEntrySchema', 'TeamAuditEntry'>>,
  Nobody<Unknown<'AuditVerificationSchema', 'AuditVerification'>>,
  Nobody<Unknown<'DeliveryRuleSchema', 'DeliveryRule'>>,
  Nobody<Unknown<'DeliverySchema', 'DeliveryRead'>>,
  Nobody<Unknown<'DeliveryOverviewSchema', 'DeliveryOverview'>>,
  Nobody<Unknown<'DeployedServiceSchema', 'DeployedService'>>,
  Nobody<Unknown<'LogLineSchema', 'LogLine'>>,
  Nobody<Unknown<'LogsSchema', 'Logs'>>,
  Nobody<Unknown<'SeriesSchema', 'Series'>>,
  Nobody<Unknown<'MetricsSchema', 'Metrics'>>,
  Nobody<Unknown<'ReadingSchema', 'Reading'>>,
  Nobody<Unknown<'DeploymentSchema', 'DeploymentRead'>>,
  Nobody<Unknown<'ActorSchema', 'Actor'>>,
  Nobody<Unknown<'EnvironmentNameSchema', 'ProjectEnvironment'>>,
  Nobody<Unknown<'EnvironmentNameSchema', 'DeploymentEnvironment'>>,
  Nobody<Unknown<'HealthSchema', 'Health'>>,
  Nobody<Unknown<'EnvironmentOverviewSchema', 'EnvironmentOverview'>>,
  Nobody<Unknown<'WaitingPlanSchema', 'WaitingPlan'>>,
  Nobody<Unknown<'AttentionSchema', 'Attention'>>,
  Nobody<Unknown<'RecentDeploymentSchema', 'RecentDeployment'>>,
  Nobody<Unknown<'OverviewSchema', 'OverviewRead'>>,
  Nobody<Unknown<'AlertSchema', 'AlertRead'>>,
  Nobody<Unknown<'AlertsSchema', 'AlertsRead'>>,
  Nobody<Unknown<'ChannelCreatedSchema', 'ChannelCreated'>>,
  Nobody<Unknown<'ChannelsSchema', 'ChannelsRead'>>,
  Nobody<Unknown<'SlackStartSchema', 'SlackStart'>>,
  Nobody<Unknown<'ApprovalSchema', 'ApprovalRead'>>,
  Nobody<Unknown<'AuditEntrySchema', 'AuditEntryRead'>>,
  Nobody<Unknown<'ArchitectureVersionSchema', 'ArchitectureVersionRead'>>,
  Nobody<Unknown<'DesignReasonsSchema', 'DesignReasons'>>,
  Nobody<Unknown<'RequirementSchema', 'Requirement'>>,
  Nobody<Unknown<'CriterionSchema', 'Criterion'>>,
  Nobody<Unknown<'DesignOptionSchema', 'Option'>>,
  Nobody<Unknown<'GuidePageSchema', 'PageRead'>>,
  Nobody<Unknown<'PassageSchema', 'PassageRead'>>,
  Nobody<Unknown<'AskedQuestionSchema', 'QuestionRead'>>,
  Nobody<Unknown<'LookedAtSchema', 'StepRead'>>,
  Nobody<Unknown<'AnswerSchema', 'AnswerRead'>>,
  Nobody<Unknown<'AnswerPageSchema', 'AnswerPage'>>,
  Nobody<Unknown<'SuggestionSchema', 'SuggestionRead'>>,
  Nobody<Unknown<'SuggestedChangeSchema', 'SuggestedChange'>>,
  Nobody<Unknown<'SuggestionUsedSchema', 'SuggestionUsed'>>,
  Nobody<Unknown<'PullRequestSchema', 'PullRequest'>>,
  Nobody<Unknown<'PreviewRuleSchema', 'PreviewRule'>>,
  Nobody<Unknown<'PreviewSchema', 'PreviewRead'>>,
  Nobody<Unknown<'PreviewsSchema', 'PreviewsRead'>>,
  Nobody<Unknown<'WorkingHoursSchema', 'WorkingHours'>>,
  Nobody<Unknown<'HoursSchema', 'HoursRead'>>,
  Nobody<Unknown<'PipelineTrustSchema', 'TrustRead'>>,
  Nobody<Unknown<'PipelinesSchema', 'PipelinesRead'>>,
  Nobody<Unknown<'PriceStepSchema', 'ShareStep'>>,
  Nobody<Unknown<'PricesSchema', 'PricesRead'>>,
  Nobody<Unknown<'PlanLimitsSchema', 'PlanLimits'>>,
  Nobody<Unknown<'PlanOfferSchema', 'PlanOffer'>>,
  Nobody<Unknown<'InvoiceLineSchema', 'LineRead'>>,
  Nobody<Unknown<'BillingMonthSchema', 'MonthRead'>>,
  Nobody<Unknown<'AiRunsSchema', 'RunsRead'>>,
  Nobody<Unknown<'AwsSpendSchema', 'SpendRead'>>,
  Nobody<Unknown<'CostAccountSchema', 'CostAccount'>>,
  Nobody<Unknown<'BillingDetailsSchema', 'BillingDetails'>>,
  Nobody<Unknown<'SpendingLimitsSchema', 'SpendingLimitsRead'>>,
  Nobody<Unknown<'InvoiceSummarySchema', 'InvoiceSummary'>>,
  Nobody<Unknown<'BuyerSchema', 'Buyer'>>,
  Nobody<Unknown<'InvoicePaymentSchema', 'PaymentRead'>>,
  Nobody<Unknown<'InvoiceSchema', 'InvoiceRead'>>,
  Nobody<Unknown<'PaymentPageSchema', 'PaymentPage'>>,
  Nobody<Unknown<'BillingSchema', 'BillingRead'>>,
  Nobody<Unknown<'DetachedSchema', 'DetachedRead'>>,
  Nobody<Unknown<'AttachedSchema', 'AttachedRead'>>,
  Nobody<Unknown<'StillThereSchema', 'StillThere'>>,
  Nobody<Unknown<'ClosingSchema', 'ClosingRead'>>,
  Nobody<Unknown<'ClosedSchema', 'Closed'>>,
  Nobody<Unknown<'PublicPlanSchema', 'PublicPlan'>>,
  Nobody<Unknown<'PublicPlansSchema', 'PublicPlans'>>,
  Nobody<Unknown<'PlanEstimateSchema', 'PlanEstimate'>>,
  Nobody<Unknown<'StatusPartSchema', 'PartRead'>>,
  Nobody<Unknown<'AnnouncementSchema', 'AnnouncementRead'>>,
  Nobody<Unknown<'StatusSchema', 'StatusRead'>>,
  Nobody<Unknown<'SupportVisitSchema', 'VisitRead'>>,
  Nobody<Unknown<'SupportSchema', 'SupportRead'>>,
  Nobody<Unknown<'EnteredSchema', 'Entered'>>,
  Nobody<Unknown<'AdviceSchema', 'AdviceRead'>>,
  Nobody<Unknown<'AdviceListSchema', 'AdviceList'>>,
  Nobody<Unknown<'AdviceUsedSchema', 'AdviceUsed'>>,
  Nobody<Unknown<'AppTeamSchema', 'AppTeam'>>,
  Nobody<Unknown<'WishSchema', 'WishRead'>>,
  Nobody<Unknown<'AllowedSchema', 'Allowed'>>,
  Nobody<Unknown<'ConnectedAppSchema', 'AppRead'>>,
  Nobody<Unknown<'ConnectedAppsSchema', 'AppsRead'>>
]
