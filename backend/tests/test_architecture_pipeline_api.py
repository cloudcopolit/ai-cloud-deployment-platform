"""Tests for backend Phase 2-4 architecture schemas and route wiring."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.modules.architectures.router import router
from app.modules.architectures.schemas import (
    ArchitectureClarifyRequest,
    ArchitectureEditRequest,
    ArchitectureGenerateRequest,
    WorkloadProfileInput,
)
from app.modules.architectures.service import clarify_workload_requirements
from app.modules.auth.router import router as auth_router


def test_architecture_router_exposes_phase2_4_endpoints() -> None:
    paths = {getattr(route, "path", None) for route in router.routes}
    assert "/analyses/{analysis_id}/architectures" in paths
    assert "/architectures/clarify" in paths
    assert "/architectures/{architecture_id}/versions/{version_number}/edit" in paths
    assert "/architectures/{architecture_id}/versions/{version_number}/template" in paths

    auth_paths = {getattr(route, "path", None) for route in auth_router.routes}
    assert "/auth/github/login" in auth_paths
    assert "/auth/google/login" in auth_paths
    assert "/auth/google/callback" in auth_paths
    assert "/auth/email-login" in auth_paths


def test_clarify_workload_service_roundtrip(db_session: Session) -> None:
    need = clarify_workload_requirements(
        db_session, ArchitectureClarifyRequest(conversation_history=["Deploy my FastAPI API"])
    )
    assert need.status == "clarification_needed"
    assert 2 <= len(need.questions) <= 3

    ready = clarify_workload_requirements(
        db_session,
        ArchitectureClarifyRequest(
            conversation_history=["10K users, 3x peak, eu-west-1, 99.99% SLA"]
        ),
    )
    assert ready.status == "ready"
    assert ready.workload_profile is not None
    assert ready.workload_profile["expected_users"] == 10_000
    assert ready.workload_profile["region"] == "eu-west-1"


def test_request_schemas_accept_workload_and_edit_payloads() -> None:
    gen = ArchitectureGenerateRequest(
        region="eu-west-1",
        workload_profile=WorkloadProfileInput(expected_users=10_000, region="eu-west-1"),
    )
    assert gen.workload_profile is not None
    edit = ArchitectureEditRequest(
        chat_message="switch the DB to Aurora",
        canvas_events=[{"event_type": "resource_added", "resource_id": "cache-redis"}],
        network_mode="external",
    )
    assert edit.network_mode == "external"
