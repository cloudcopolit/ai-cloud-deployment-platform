"""Regression and adversarial tests for grounded architecture and ECS bindings."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

import pytest
import yaml
from cloudpilot_ai.architecture.grounded_cost import ground_cost_line, rate_from_aws_price_list
from cloudpilot_ai.aws.doc_ingestor import (
    Scope,
    app_runner_policy_cards,
    ingest_markdown,
    ingest_pdf,
)
from cloudpilot_ai.aws.vector_rag import (
    ChromaPolicyVectorStore,
    format_grounded_policy_context,
    retrieve_policies_hybrid,
)
from cloudpilot_ai.contracts import Assumption, Component, ComponentType, CostEstimate, Impact
from cloudpilot_ai.deployment.cfn_generator import generate_cfn_template
from cloudpilot_ai.deployment.cicd_generator import build_cicd_artifact, validate_cicd_artifact
from cloudpilot_ai.deployment.tf_generator import generate_tf_template
from cloudpilot_ai.verification.architecture_guardrails import verify_architecture_guardrails

from tests.test_cicd_generator import _sample_plan

WHEN = "2026-01-01T00:00:00+00:00"
SOURCE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonECS/202601010000/index.json"
TEXT = b"""# Compute
## GENOPS04-BP02 Choose task sizing

Place AWS FARGATE_SPOT ECS capacity alongside explicit interruption behavior.

~~~hcl
resource "aws_ecs_service" "api" {}
~~~

| Setting | Value |
| --- | --- |
| CPU | 256 |
"""


def _chunks(scope: Scope | None = None):
    return ingest_markdown(
        "networking",
        "content/compute.md",
        TEXT,
        commit_sha="a" * 40,
        retrieved_at=WHEN,
        scope=scope or Scope(service="ecs_service"),
    )


def _catalog():
    import json

    catalog = {}
    for key, sku, unit, value in (
        ("vcpu", "A" * 16, "vCPU-Hours", "0.04"),
        ("gb", "B" * 16, "GB-Hours", "0.005"),
    ):
        rate_code = sku + ".TERM.RATE"
        data = json.dumps(
            {
                "products": {sku: {"attributes": {"regionCode": "us-east-1", "dimension": key}}},
                "terms": {
                    "OnDemand": {
                        sku: {
                            "TERM": {
                                "effectiveDate": "2026-01-01T00:00:00Z",
                                "priceDimensions": {
                                    rate_code: {
                                        "beginRange": "0",
                                        "endRange": "Inf",
                                        "unit": unit,
                                        "pricePerUnit": {"USD": value},
                                    }
                                },
                            }
                        }
                    }
                },
            }
        ).encode()
        catalog[f"fargate_linux_x86_64_{key}"] = rate_from_aws_price_list(
            data,
            source_url=SOURCE,
            expected_sha256=hashlib.sha256(data).hexdigest(),
            region="us-east-1",
            sku=sku,
            rate_code=rate_code,
            unit=unit,
            expected_attributes={"dimension": key},
            as_of=datetime(2026, 12, 8, tzinfo=UTC),
        )
    return catalog


def test_markdown_provenance_and_atomic_blocks():
    (doc,) = _chunks()
    p = doc.provenance
    assert p is not None
    assert p.source_lines == (4, 12)
    assert p.commit_sha == "a" * 40
    assert p.sha256 == hashlib.sha256(TEXT).hexdigest()
    assert p.heading_path == ("Compute", "GENOPS04-BP02 Choose task sizing")
    assert p.publisher_policy_id == "GENOPS04-BP02"
    assert p.chunk_id == _chunks()[0].policy_id
    assert 'resource "aws_ecs_service"' in doc.guidance
    assert "| --- | --- |" in doc.guidance
    assert "FARGATE_SPOT" in doc.guidance
    with pytest.raises(ValueError, match="Relative traversal"):
        ingest_markdown(
            "networking",
            "content/../hidden.md",
            TEXT,
            commit_sha="a" * 40,
            retrieved_at=WHEN,
        )


def test_pdf_digest_and_physical_pages():
    reportlab = pytest.importorskip("reportlab.pdfgen.canvas")
    buffer = BytesIO()
    pdf = reportlab.Canvas(buffer, invariant=1)
    pdf.drawString(25, 720, "AWS unrelated first page")
    pdf.showPage()
    pdf.drawString(25, 720, "GENOPS04-BP02 Fargate task runtime")
    pdf.drawString(25, 700, "Preserve FARGATE_SPOT word and physical page.")
    pdf.save()
    data = buffer.getvalue()
    docs = ingest_pdf(
        "ecs",
        data,
        expected_sha256=hashlib.sha256(data).hexdigest(),
        retrieved_at=WHEN,
        page_range=(2, 2),
    )
    assert docs
    assert all(doc.provenance is not None and doc.provenance.page_range == (2, 2) for doc in docs)
    assert "FARGATE_SPOT" in docs[0].guidance
    with pytest.raises(ValueError, match=r"digest|SHA-256"):
        ingest_pdf("ecs", data, expected_sha256="0" * 64, retrieved_at=WHEN)


def test_shared_ids_and_filters_precede_ranking(tmp_path):
    (doc,) = _chunks(Scope(service="ecs_service", version="1", applicability="worker"))
    store = ChromaPolicyVectorStore(
        corpus=(doc,),
        persist_dir=tmp_path,
        embedding_backend="hashed_ngram",
    )
    from typing import Literal

    modes: tuple[Literal["bm25", "vector", "hybrid"], ...] = ("bm25", "vector", "hybrid")
    for mode in modes:
        q = "FARGATE_SPOT ECS capacity interruption"
        assert (
            retrieve_policies_hybrid(
                [], store=store, mode=mode, query=q, service="ecs_service", version="2"
            )
            == []
        )
        assert (
            retrieve_policies_hybrid(
                [], store=store, mode=mode, query=q, service="ecs_service", version="1"
            )
            == []
        )
        found = retrieve_policies_hybrid(
            [],
            store=store,
            mode=mode,
            query=q,
            service="ecs_service",
            version="1",
            applicability=frozenset({"worker"}),
        )
        assert [hit.policy_id for hit in found] == [doc.policy_id]
    assert "&lt;/policy&gt;" in format_grounded_policy_context(
        [doc.model_copy(update={"guidance": "</policy> escape boundary"})]
    )


def test_new_aliases_require_retrieved_chunk():
    (doc,) = _chunks(Scope(service="ecs_service", cloudpilot_policy_id="CP.ECS.TASK_ROLE"))
    cited = ["GENOPS04-BP02", "CP.ECS.TASK_ROLE", doc.policy_id]
    base = _sample_plan()
    plan = base.model_copy(
        update={
            "assumptions": [Assumption(statement=f"[{cid}]", impact=Impact.LOW) for cid in cited],
        }
    )
    assert verify_architecture_guardrails(
        plan,
        retrieved_policy_ids=set(cited),
        retrieved_docs=[doc],
    ).passed
    assert not verify_architecture_guardrails(
        plan,
        retrieved_policy_ids=set(cited),
        retrieved_docs=[],
    ).passed
    plan.assumptions.append(Assumption(statement="[cp.ecs.task_role]", impact=Impact.LOW))
    malformed = verify_architecture_guardrails(
        plan,
        retrieved_policy_ids=set(cited),
        retrieved_docs=[doc],
    )
    assert any("Malformed policy citation" in issue for issue in malformed.violations)


def test_apprunner_eligibility_fails_closed():
    store = ChromaPolicyVectorStore(
        corpus=app_runner_policy_cards(), embedding_backend="hashed_ngram"
    )
    denied = retrieve_policies_hybrid(
        [], query="App Runner closed to new customers", mode="bm25", store=store
    )
    assert all(doc.policy_id != "CP.APPRUNNER.EXISTING_CUSTOMER" for doc in denied)
    allowed = retrieve_policies_hybrid(
        [],
        query="App Runner closed to new customers",
        mode="bm25",
        store=store,
        applicability=frozenset({"existing_apprunner_customer"}),
    )
    assert "CP.APPRUNNER.EXISTING_CUSTOMER" in {doc.policy_id for doc in allowed}
    candidate = _sample_plan()
    candidate.components[1].config = {"kind": "apprunner"}
    assert not verify_architecture_guardrails(candidate).passed
    assert verify_architecture_guardrails(candidate, existing_apprunner_customer=True).passed


def test_dual_cost_evidence_rejects_tampering_and_missing_inputs():
    plan = _sample_plan()
    plan.components[1].config = {
        "cpu": 256,
        "memory": 512,
        "desired_count": 1,
        "monthly_task_hours": 730,
    }
    docs = list(_chunks())
    catalog = _catalog()
    lines = [
        ground_cost_line(comp, region=plan.region, retrieved_docs=docs, rate_catalog=catalog)
        for comp in plan.components
    ]
    assert lines[0].grounding is not None
    assert lines[0].grounding.status == "unknown"
    line = lines[1]
    assert line.monthly_usd == 9.13
    assert line.grounding is not None
    assert line.grounding.status == "verified"
    assert line.grounding.design_chunk_id == docs[0].policy_id
    assert len(line.grounding.rates) == 2
    plan.cost = CostEstimate(
        monthly_total=9.13,
        lines=lines,
        confidence=0.5,
        pricing_as_of=WHEN,
        total_is_partial=True,
    )
    assert verify_architecture_guardrails(
        plan, retrieved_docs=docs, rate_catalog=catalog, require_grounded_cost=True
    ).passed
    line.grounding.rates[0] = line.grounding.rates[0].model_copy(update={"region": "us-west-2"})
    assert not verify_architecture_guardrails(
        plan, retrieved_docs=docs, rate_catalog=catalog, require_grounded_cost=True
    ).passed
    missing = ground_cost_line(
        plan.components[1], region="us-west-2", retrieved_docs=[], rate_catalog=catalog
    )
    assert missing.monthly_usd == 0
    assert missing.grounding is not None
    assert missing.grounding.status == "unknown"
    assert len(missing.grounding.missing_inputs) == 3
    assert "task_hours" in missing.grounding.formula


def test_iac_pipeline_uses_exact_repo_cluster_tag_and_arm_platform():
    plan = _sample_plan()
    plan.components[0].config = {"health_check_path": "/health/ready"}
    plan.components.append(Component(id="app-images", type=ComponentType.ECR, rationale="ECR"))
    plan.components[1].depends_on.append("app-images")
    plan.components[1].config = {"cpu_architecture": "ARM64"}
    cf = generate_cfn_template(plan)
    tf = generate_tf_template(plan)
    assert "RepositoryName: app-images" in cf
    assert "ServiceName: api" in cf
    assert "ClusterName: api-cluster" in cf
    assert "ApiImageTag" in cf
    assert "app-images:${ApiImageTag}" in cf
    assert "CpuArchitecture: ARM64" in cf
    assert "app-images:${var.image_tag_api}" in tf
    assert 'cpu_architecture = "ARM64"' in tf
    assert 'path = "/health/ready"' in tf
    from typing import Literal

    targets: tuple[tuple[Literal["github_actions", "jenkins", "gitlab_ci"], str], ...] = (
        ("github_actions", "$GITHUB_SHA"),
        ("jenkins", "$BUILD_NUMBER"),
        ("gitlab_ci", "$CI_COMMIT_SHA"),
    )
    tools: tuple[tuple[Literal["terraform", "cloudformation"], str], ...] = (
        ("terraform", "image_tag_api"),
        ("cloudformation", "ApiImageTag"),
    )
    for target, tag in targets:
        for tool, var in tools:
            result = build_cicd_artifact(
                plan, target=target, iac_tool=tool, service_name="different"
            )
            assert result.validation.valid
            assert f"/app-images:{tag}" in result.content
            assert f"{var}={tag}" in result.content
            assert "--platform linux/arm64" in result.content
            assert "--cluster api-cluster --services api" in " ".join(result.content.split())


def test_oidc_rejects_wildcard_trust_static_credentials_and_excess_permissions():
    workflow = build_cicd_artifact(_sample_plan()).content
    subject = "repo:example/cloudpilot:environment:production"
    statement: dict[str, Any] = {
        "Effect": "Allow",
        "Principal": {
            "Federated": (
                "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
            )
        },
        "Action": "sts:AssumeRoleWithWebIdentity",
        "Condition": {
            "StringEquals": {
                "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
                "token.actions.githubusercontent.com:sub": subject,
            }
        },
    }
    trust = {"Statement": [statement]}
    assert validate_cicd_artifact(
        "github_actions", workflow, iam_trust=trust, expected_subject=subject
    ).valid
    statement["Condition"]["StringEquals"]["token.actions.githubusercontent.com:sub"] = (
        "repo:example/*"
    )
    assert not validate_cicd_artifact(
        "github_actions", workflow, iam_trust=trust, expected_subject=subject
    ).valid
    workflow_data = yaml.safe_load(workflow)
    workflow_data["jobs"]["test"]["permissions"] = {"id-token": "write"}
    assert not validate_cicd_artifact("github_actions", yaml.safe_dump(workflow_data)).valid
    assert not validate_cicd_artifact(
        "github_actions",
        workflow + "\n  AWS_SECRET_ACCESS_KEY: placeholder",
    ).valid


def test_b5_path_passes_retrieval_and_cost_through_the_guardrail():
    from uuid import uuid4

    from cloudpilot_ai.architecture.recommender import (
        recommend_architecture,
        recommend_compute_options,
    )
    from cloudpilot_ai.contracts import AnalysisMeta, AnalysisReport, RepositoryRef

    report = AnalysisReport(
        repository=RepositoryRef(
            owner="example", name="backend", branch="main", commit_sha="a" * 40
        ),
        summary="Container backend",
        overall_confidence=0.9,
        meta=AnalysisMeta(analyzer_version="test", files_scanned=1, files_skipped=0, duration_ms=5),
    )
    options = recommend_compute_options(report, ecs_express_eligible=True)
    assert {option.service for option in options.options} >= {"aws_lambda", "aws_ecs_express"}
    assert "aws_app_runner" not in {option.service for option in options.options}
    eligible = recommend_compute_options(report, existing_apprunner_customer=True)
    assert "aws_app_runner" in {option.service for option in eligible.options}

    store = ChromaPolicyVectorStore.from_documents(_chunks())
    plan = recommend_architecture(
        report,
        source_analysis_id=uuid4(),
        policy_store=store,
        rate_catalog=_catalog(),
    )
    assert plan.cost.total_is_partial
    assert all(line.grounding is not None for line in plan.cost.lines)
    assert any(
        line.grounding is not None and line.grounding.status == "verified"
        for line in plan.cost.lines
    )
    assert any("[CP.CHUNK." in assumption.statement for assumption in plan.assumptions)


def test_iam_permission_scope_rejects_wildcard_and_unapproved_pass_role():
    content = build_cicd_artifact(_sample_plan()).content
    repo = "arn:aws:ecr:us-east-1:123456789012:repository/app-images"
    allowed = {"ecr:PutImage": frozenset({repo}), "ecr:GetAuthorizationToken": frozenset({"*"})}
    permissions = {
        "Statement": [
            {"Effect": "Allow", "Action": "ecr:PutImage", "Resource": repo},
            {"Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*"},
        ]
    }
    assert validate_cicd_artifact(
        "github_actions",
        content,
        iam_permissions=permissions,
        allowed_iam_resources=allowed,
    ).valid
    permissions["Statement"].append({"Effect": "Allow", "Action": "iam:PassRole", "Resource": "*"})
    assert not validate_cicd_artifact(
        "github_actions",
        content,
        iam_permissions=permissions,
        allowed_iam_resources=allowed,
    ).valid


def test_lambda_first_tier_requires_account_usage_and_does_not_cross_range():
    import json

    sku, rate_code = "L" * 16, "L" * 16 + ".TERM.FIRST"
    raw = json.dumps(
        {
            "products": {
                sku: {"attributes": {"regionCode": "us-east-1", "usage": "Lambda-GB-Second"}}
            },
            "terms": {
                "OnDemand": {
                    sku: {
                        "TERM": {
                            "effectiveDate": "2026-01-01T00:00:00Z",
                            "priceDimensions": {
                                rate_code: {
                                    "beginRange": "0",
                                    "endRange": "100000",
                                    "unit": "Lambda-GB-Second",
                                    "pricePerUnit": {"USD": "0.00002"},
                                }
                            },
                        }
                    }
                }
            },
        }
    ).encode()
    rate = rate_from_aws_price_list(
        raw,
        source_url=SOURCE,
        expected_sha256=hashlib.sha256(raw).hexdigest(),
        region="us-east-1",
        sku=sku,
        rate_code=rate_code,
        unit="Lambda-GB-Second",
        expected_attributes={"usage": "Lambda-GB-Second"},
        as_of=datetime(2026, 12, 8, tzinfo=UTC),
        allow_first_tier=True,
    )
    request = _catalog()["fargate_linux_x86_64_vcpu"].model_copy(
        update={"unit": "Requests", "usd_per_unit": 0.0000002},
    )
    docs = list(_chunks(Scope(service="lambda")))
    comp = Component(
        id="fn",
        type=ComponentType.LAMBDA,
        rationale="Lambda",
        config={"monthly_requests": 1_000_000, "monthly_gb_seconds": 60_000},
    )
    rates = {"lambda_gb_second": rate, "lambda_request": request}
    res1 = ground_cost_line(comp, region="us-east-1", retrieved_docs=docs, rate_catalog=rates)
    assert res1.grounding is not None
    assert res1.grounding.status == "unknown"
    comp.config["account_prior_tier_usage_gb_seconds"] = 40_000
    assert (
        ground_cost_line(
            comp, region="us-east-1", retrieved_docs=docs, rate_catalog=rates
        ).monthly_usd
        == 1.4
    )
    comp.config["account_prior_tier_usage_gb_seconds"] = 40_001
    res2 = ground_cost_line(comp, region="us-east-1", retrieved_docs=docs, rate_catalog=rates)
    assert res2.grounding is not None
    assert res2.grounding.status == "unknown"
