from app.deploy.preflight import validate_deployment_request


def _plan() -> dict:
    return {
        "automated": True,
        "region": "us-east-1",
        "components": [{"type": "ecs_service"}, {"type": "rds"}],
    }


def test_preflight_accepts_immutable_staging_deployment() -> None:
    assert (
        validate_deployment_request(
            _plan(),
            environment="staging",
            account_region="us-east-1",
            image_uri="123456789012.dkr.ecr.us-east-1.amazonaws.com/api@sha256:"
            "0000000000000000000000000000000000000000000000000000000000000000",
            ingress_cidrs=["203.0.113.7/32"],
        )
        == []
    )


def test_preflight_blocks_mismatched_region_and_mutable_image() -> None:
    findings = validate_deployment_request(
        _plan(),
        environment="production",
        account_region="eu-west-1",
        image_uri="123456789012.dkr.ecr.us-east-1.amazonaws.com/api:latest",
        ingress_cidrs=["203.0.113.7/32"],
    )
    assert "architecture region does not match the target AWS account region" in findings
    assert "image_uri must be an immutable sha256 image digest" in findings


def test_preflight_blocks_unsafe_cidrs_invalid_env_and_missing_components() -> None:
    valid_digest = (
        "123456789012.dkr.ecr.us-east-1.amazonaws.com/api@sha256:"
        "0000000000000000000000000000000000000000000000000000000000000000"
    )
    findings = validate_deployment_request(
        {"automated": False, "region": "us-east-1", "components": [{"type": "ecs_service"}]},
        environment="qa",
        account_region="us-east-1",
        image_uri=valid_digest,
        ingress_cidrs=["0.0.0.0/0"],
    )
    assert "environment must be development, staging, or production" in findings
    assert any("0.0.0.0/0" in item for item in findings)
    assert "architecture is not an automated, module-backed deployment" in findings
    assert "automated container-postgres deployment is missing: rds" in findings

    bad_syntax = validate_deployment_request(
        _plan(),
        environment="staging",
        account_region="us-east-1",
        image_uri=valid_digest,
        ingress_cidrs=["not-a-cidr"],
    )
    assert any("IPv4 CIDRs" in item for item in bad_syntax)

    wrong_account = validate_deployment_request(
        _plan(),
        environment="staging",
        account_region="us-east-1",
        image_uri=valid_digest,
        ingress_cidrs=["203.0.113.7/32"],
        aws_account_id="999999999999",
    )
    assert any("target AWS account's ECR registry" in item for item in wrong_account)
