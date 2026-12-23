"""`uvicorn app.ops.main:app`: the operations console's API. It answers to the console's own web
server only and must not be reachable from the internet."""

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.dependencies import DbSession
from app.core.errors import (
    CloudPilotError,
    handle_cloudpilot_error,
    handle_http_exception,
    handle_unexpected_error,
    handle_validation_error,
)
from app.core.logging import RequestIDMiddleware, configure_logging
from app.core.middleware import BodyLimitMiddleware, OriginSecurityMiddleware
from app.core.ratelimit import IpRateLimitMiddleware
from app.db.session import SessionLocal
from app.ops import platform
from app.ops.router import router
from app.ops.settings import ops_settings

configure_logging()

app = FastAPI(title="CloudPilot operations", docs_url=None, redoc_url=None)

app.add_middleware(BodyLimitMiddleware)
app.add_middleware(RequestIDMiddleware, service="ops-api")
app.add_middleware(OriginSecurityMiddleware, only_origin=ops_settings.url)
app.add_middleware(IpRateLimitMiddleware, session_factory=SessionLocal)
app.add_exception_handler(CloudPilotError, handle_cloudpilot_error)
app.add_exception_handler(StarletteHTTPException, handle_http_exception)
app.add_exception_handler(RequestValidationError, handle_validation_error)
app.add_exception_handler(Exception, handle_unexpected_error)
app.include_router(router)


@app.get("/health/db", include_in_schema=False)
def health(db: DbSession) -> dict[str, str]:
    platform.ready(db)
    return {"database": "ok"}
