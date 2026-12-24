import re
from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    database_url: str
    # requests of one process that use the database at the same time; the others wait their turn
    # what the operations console connects with; the release step creates that role (app.db.release)
    ops_database_url: str | None = None
    database_pool_size: int = Field(15, ge=1, le=100)
    # for work outside a request's session, such as counting rate limits
    database_pool_extra: int = Field(5, ge=1, le=20)
    database_wait_s: float = Field(10.0, gt=0)
    environment: Literal["development", "test", "staging", "production"] = "development"
    # numbers for CloudWatch as log lines (app.core.metrics)
    metrics_enabled: bool = False

    groq_api_key: str | None = None
    llm_model_groq: str | None = None
    llm_price_groq: str | None = None

    # NIST SP 800-63B-4 recommends at most one hour without activity and 24 hours in all
    session_idle_minutes: int = Field(60, ge=5, le=480)
    session_hours: int = Field(12, ge=1, le=24)
    frontend_url: str = "http://localhost:3000"
    github_client_id: str
    github_client_secret: str
    github_redirect_uri: str = "http://localhost:8000/auth/github/callback"
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://localhost:8000/auth/google/callback"

    # Repository access (ADR-021). All optional: without them only public repositories are
    # reachable, anonymously (60 requests/hour).
    github_token: str | None = None
    github_app_id: str | None = None
    github_app_slug: str | None = None
    # the key itself, or a file with it
    github_app_private_key: str | None = None
    github_app_private_key_path: str | None = None
    # owner/name of a public repository where the App is installed: with a token for it alone,
    # public repositories of everybody are read 5000 times an hour instead of 60
    github_app_home: str | None = Field(None, pattern=r"^[\w.-]+/[\w.-]+$")
    github_webhook_secret: str | None = None  # webhook endpoint answers 404 while unset
    github_api_url: str = "https://api.github.com"
    github_raw_url: str = "https://raw.githubusercontent.com"
    # dev only: repositories of this owner come from a local mirror of examples/ (never in
    # production); used to analyze CloudPilot's own reference app without a public repo
    github_dev_mirror_url: str | None = None
    github_dev_mirror_owner: str = "cloudpilot-examples"

    # Background jobs (ADR-008). Defaults follow 06 §3.5.
    job_timeout_s: int = Field(600, ge=10)
    worker_poll_interval_s: float = Field(1.0, gt=0)
    worker_heartbeat_interval_s: float = Field(5.0, gt=0)
    worker_stale_after_s: int = Field(60, ge=5)  # no heartbeat for this long = worker lost
    job_max_attempts: int = Field(2, ge=1)  # a lost job is re-queued until this many attempts
    max_active_jobs_per_team: int = Field(5, ge=1)
    # Whose turn it is (ADR-087): of one team, so many are worked on at once
    team_analyses_at_once: int = Field(3, ge=1)
    team_deployments_at_once: int = Field(3, ge=1)
    team_questions_at_once: int = Field(3, ge=1)

    # Architecture (ADR-023): priced, deployable patterns.
    architect_automated_archetypes: bool = True

    # CloudPilot's own AWS identity (ADR-028). Never the ambient AWS_* (LocalStack) values.
    cloudpilot_aws_access_key_id: str | None = None
    cloudpilot_aws_secret_access_key: str | None = None
    # Or no keys at all: a process that runs in AWS takes this role with the identity it has
    # there. Customers trust the role, so several processes can work in their name.
    cloudpilot_aws_role_arn: str | None = None
    cloudpilot_aws_region: str = "us-east-1"
    cloudpilot_aws_endpoint_url: str | None = None  # LocalStack in tests; empty = real AWS

    # Bucket in our own account, with object lock, that gets the ends of all activity logs once a
    # day (ADR-074). Empty: nothing is sealed.
    seals_bucket: str | None = None

    # Published copy of the onboarding template (an S3 https URL); without it the setup page
    # offers the command line only (ADR-040)
    onboarding_template_url: str | None = None
    # Addresses CloudPilot checks deployed applications from, comma-separated CIDRs. Empty: the
    # server's own public address is detected.
    platform_egress_cidrs: str = ""

    # Deployments (ADR-029/032/033)
    # Upper limit over every environment's own budget
    deploy_monthly_cost_cap_usd: float = Field(1000.0, gt=0)
    source_archive_max_mb: int = Field(250, ge=1)
    deploy_approval_ttl_hours: int = Field(24, ge=1)
    deploy_runner_stale_after_s: int = Field(300, ge=60)
    deploy_job_timeout_s: int = Field(5400, ge=600)  # apply + RDS + health check
    # For one runner of several: it takes plans and small releases only, so that these never wait
    # behind first deployments and removals, which wait for AWS for a quarter of an hour
    deploy_short_jobs_only: bool = False

    # Customers' own servers (ADR-055, ADR-079). The key that signs orders belongs to the deploy
    # runner alone: the ARN of a key in AWS KMS, or what `python -m app.servers.signing` prints.
    # Several, with commas between them, while it is being changed: the newest first. Every
    # process may know the public half of the newest.
    agent_signing_key: str | None = None
    agent_signing_public_key: str | None = None
    api_url: str = "http://localhost:8000"  # where agents and the command line reach this API
    # One release of the agent: its folder, its version, and the public key it is signed with
    # (.github/workflows/programs-release.yml)
    agent_download_url: str | None = None
    agent_version: str | None = Field(None, pattern=r"^\d+\.\d+\.\d+$")
    programs_public_key: str | None = Field(None, pattern=r"^[A-Za-z0-9+/]+=*$")

    # Alerts and notifications (ADR-064). Each way to reach somebody is offered when it is set up.
    # 32 random bytes in base64: `openssl rand -base64 32`. For addresses of Slack and webhooks.
    channel_key: str | None = None
    smtp_host: str | None = None
    smtp_port: int = Field(587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_starttls: bool = True
    mail_from: str | None = None  # "CloudPilot <alerts@example.com>"
    slack_client_id: str | None = None
    # GitLab as a host of code and to sign in with (ADR-083): an application there with the scopes
    # read_user, read_api and api, and the addresses /auth/gitlab/callback and /gitlab/callback of
    # this API. Connecting code needs CHANNEL_KEY as well, for the tokens.
    gitlab_url: str = "https://gitlab.com"
    gitlab_client_id: str | None = None
    gitlab_client_secret: str | None = None
    slack_client_secret: str | None = None

    # Billing (ADR-071, ADR-072). Off: no plan can be chosen, no invoice is written, and nobody is
    # stopped by the limits that only make sense when there is a plan with more.
    billing_enabled: bool = False
    billing_seller: str = ""  # who writes the invoices: name, address, tax number
    billing_tax_percent: Decimal = Field(Decimal(0), ge=0, le=100)
    billing_bank_details: str = ""  # shown on open invoices; empty: no bank transfers
    # what one person of the staff may give back or give away alone, in dollars
    billing_alone_up_to_usd: Decimal = Field(Decimal(100), ge=0)
    # The payment page (Paymob). Needed by the API, and the secret key by the worker for refunds.
    paymob_url: str = "https://accept.paymob.com"  # it differs per country
    paymob_public_key: str | None = None
    paymob_secret_key: str | None = None
    paymob_hmac_secret: str | None = None
    paymob_integrations: str = ""  # ids of the ways to pay, comma-separated
    paymob_currency: str = "EGP"  # of these integrations; only invoices in it are paid there

    # Rate limits (ADR-031)
    rate_limit_enabled: bool = True
    rate_limit_ip_per_minute: int = Field(120, ge=1)
    # addresses or networks, comma-separated, whose X-Forwarded-For is trusted
    trusted_proxies: str = ""

    # Search by meaning in the knowledge (ADR-059). Any service that speaks OpenAI's embeddings
    # format, for example one of our own; empty: search goes by words only.
    embeddings_url: str | None = None  # up to and without /embeddings
    embeddings_model: str | None = None
    embeddings_api_key: str | None = None

    # Language models (ADR-022). A provider without a key is never called (MOCKED-ONLY).
    llm_provider_priority: str = "anthropic,groq,openai,gemini,xai"
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    gemini_api_key: str | None = None
    xai_api_key: str | None = None
    # Optional: pin a model per provider; honored only if the provider lists it.
    llm_model_anthropic: str | None = None
    llm_model_openai: str | None = None
    llm_model_gemini: str | None = None
    llm_model_xai: str | None = None
    # Optional "input,output" USD per 1M tokens; without it cost is reported as unknown.
    llm_price_anthropic: str | None = None
    llm_price_openai: str | None = None
    llm_price_gemini: str | None = None
    llm_price_xai: str | None = None
    llm_max_calls_per_job: int = Field(6, ge=0)
    # When one provider's output fails the schema after its repair attempt, try the next
    # configured provider instead of failing the whole step (ADR-022).
    llm_fallback_on_invalid_output: bool = True
    llm_max_tokens_per_job: int = Field(60_000, ge=0)
    # questions to the assistant that one team may ask in 24 hours (ADR-067)
    assistant_questions_per_day: int = Field(50, ge=0)

    @field_validator("database_url", "ops_database_url")
    @classmethod
    def _our_driver(cls, url: str | None) -> str | None:
        """Hosted databases hand out plain addresses, which SQLAlchemy reads as psycopg2."""
        return re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url) if url else None


settings = Settings()
