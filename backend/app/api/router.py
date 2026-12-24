from fastapi import APIRouter

from app.modules.advice.router import router as advice_router
from app.modules.agent.router import router as agent_router
from app.modules.alerts.router import router as alerts_router
from app.modules.analysis.router import router as analysis_router
from app.modules.apps.router import router as apps_router
from app.modules.architectures.router import router as architectures_router
from app.modules.assistant.router import router as assistant_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.aws_accounts.router import router as aws_accounts_router
from app.modules.billing.router import router as billing_router
from app.modules.clients.router import router as clients_router
from app.modules.code.router import router as code_router
from app.modules.delivery.router import router as delivery_router
from app.modules.deployments.router import router as deployments_router
from app.modules.environments.router import router as environments_router
from app.modules.guide.router import router as guide_router
from app.modules.hours.router import router as hours_router
from app.modules.mcp.router import router as mcp_router
from app.modules.observe.router import router as observe_router
from app.modules.overview.router import router as overview_router
from app.modules.pipelines.router import router as pipelines_router
from app.modules.previews.router import router as previews_router
from app.modules.projects.router import router as projects_router
from app.modules.readiness.router import router as readiness_router
from app.modules.repositories.router import router as repositories_router
from app.modules.servers.router import router as servers_router
from app.modules.status.router import router as status_router
from app.modules.support.router import router as support_router
from app.modules.teams.router import router as teams_router
from app.modules.terraform.router import router as terraform_router
from app.modules.tokens.router import router as tokens_router
from app.modules.webhooks.router import router as webhooks_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(teams_router)
api_router.include_router(tokens_router)
api_router.include_router(audit_router)
api_router.include_router(overview_router)
api_router.include_router(projects_router)
api_router.include_router(clients_router)
api_router.include_router(repositories_router)
api_router.include_router(code_router)
api_router.include_router(analysis_router)
api_router.include_router(readiness_router)
api_router.include_router(architectures_router)
api_router.include_router(terraform_router)
api_router.include_router(aws_accounts_router)
api_router.include_router(servers_router)
api_router.include_router(agent_router)
api_router.include_router(environments_router)
api_router.include_router(pipelines_router)
api_router.include_router(previews_router)
api_router.include_router(hours_router)
api_router.include_router(billing_router)
api_router.include_router(support_router)
api_router.include_router(status_router)
api_router.include_router(advice_router)
api_router.include_router(apps_router)
api_router.include_router(mcp_router)
api_router.include_router(deployments_router)
api_router.include_router(observe_router)
api_router.include_router(alerts_router)
api_router.include_router(assistant_router)
api_router.include_router(delivery_router)
api_router.include_router(webhooks_router)
api_router.include_router(guide_router)
