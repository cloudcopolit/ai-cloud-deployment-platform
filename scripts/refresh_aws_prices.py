#!/usr/bin/env python3
"""Refresh CloudPilot's AWS price table from the public AWS Price List (no credentials).

    python scripts/refresh_aws_prices.py [--region us-east-1]

Downloads the per-service on-demand offer files from pricing.us-east-1.amazonaws.com, picks
the exact SKUs the architecture agent prices (listed in SELECTORS), and writes
ai/src/cloudpilot_ai/architecture/prices/<region>.json with each price, its unit, the SKU,
AWS's own description, and the offer's publication date. The plan's `pricing_as_of` is the
oldest publication date among the offers it used. Standard library only; the downloaded JSON
is parsed as data.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import urllib.request
from pathlib import Path

BASE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws"
OUT_DIR = Path(__file__).resolve().parents[1] / "ai" / "src" / "cloudpilot_ai" / "architecture" / "prices"

# key -> (offer, regional?, attribute filters, first tier only)
SELECTORS: dict[str, tuple[str, bool, dict[str, str]]] = {
    "fargate_vcpu_hour": ("AmazonECS", True, {"usagetype": "{P}Fargate-vCPU-Hours:perCPU"}),
    "fargate_gb_hour": ("AmazonECS", True, {"usagetype": "{P}Fargate-GB-Hours"}),
    "alb_hour": ("AWSELB", True, {"usagetype": "{P}LoadBalancerUsage", "productFamily": "Load Balancer-Application"}),
    "alb_lcu_hour": ("AWSELB", True, {"usagetype": "{P}LCUUsage", "productFamily": "Load Balancer-Application"}),
    "public_ipv4_hour": ("AmazonVPC", True, {"usagetype": "{P}PublicIPv4:InUseAddress"}),
    "rds_postgres_t4g_micro_hour": (
        "AmazonRDS",
        True,
        {
            "usagetype": "{P}InstanceUsage:db.t4g.micro",
            "databaseEngine": "PostgreSQL",
            "deploymentOption": "Single-AZ",
        },
    ),
    "rds_gp3_gb_month": (
        "AmazonRDS",
        True,
        {"usagetype": "{P}RDS:GP3-Storage", "databaseEngine": "PostgreSQL", "deploymentOption": "Single-AZ"},
    ),
    "elasticache_redis_t4g_micro_hour": (
        "AmazonElastiCache",
        True,
        {"usagetype": "{P}NodeUsage:cache.t4g.micro", "cacheEngine": "Redis"},
    ),
    "msk_t3_small_broker_hour": ("AmazonMSK", True, {"usagetype": "{P}Kafka.t3.small"}),
    "msk_storage_gb_month": ("AmazonMSK", True, {"usagetype": "{P}Kafka.Storage.GP2"}),
    "mq_rabbitmq_t3_micro_hour": ("AmazonMQ", True, {"usagetype": "{P}RabbitMQ-Single-InstanceUsage:mq.t3.micro"}),
    "mq_rabbitmq_storage_gb_month": ("AmazonMQ", True, {"usagetype": "{P}TimedStorage-RabbitMQ-ByteHrs"}),
    "opensearch_t3_small_hour": ("AmazonES", True, {"usagetype": "{P}ESInstance:t3.small"}),
    "s3_standard_gb_month": ("AmazonS3", True, {"usagetype": "{P}TimedStorage-ByteHrs", "volumeType": "Standard"}),
    "secretsmanager_secret_month": (
        "AWSSecretsManager",
        True,
        {"usagetype": "{P}AWSSecretsManager-Secrets|{P}AWSSecretsManager-Secret"},
    ),
    "dynamodb_write_request_unit": (
        "AmazonDynamoDB",
        True,
        {"usagetype": "{P}WriteRequestUnits"},
    ),
    "dynamodb_storage_gb_month": (
        "AmazonDynamoDB",
        True,
        {"usagetype": "{P}TimedStorage-ByteHrs"},
    ),
    # CloudWatch lists a "Legacy" and a "Current" SKU for the same usage; price the current one.
    "cloudwatch_logs_ingest_gb": (
        "AmazonCloudWatch",
        True,
        {"usagetype": "{P}DataProcessing-Bytes", "version": "Current"},
    ),
    "cloudwatch_logs_storage_gb_month": (
        "AmazonCloudWatch",
        True,
        {"usagetype": "{P}TimedStorage-ByteHrs", "version": "Current"},
    ),
    "ecr_storage_gb_month": ("AmazonECR", True, {"usagetype": "{P}TimedStorage-ByteHrs"}),
    "cloudfront_us_transfer_out_gb": ("AmazonCloudFront", False, {"usagetype": "US-DataTransfer-Out-Bytes"}),
    "route53_hosted_zone_month": ("AmazonRoute53", False, {"usagetype": "HostedZone"}),
    "aurora_serverless_v2_acu_hour": (
        "AmazonRDS",
        True,
        {"usagetype": "{P}Aurora:ServerlessV2Usage", "databaseEngine": "Aurora PostgreSQL"},
    ),
    "lambda_request": ("AWSLambda", True, {"usagetype": "{P}Request"}),
    "lambda_gb_second": ("AWSLambda", True, {"usagetype": "{P}Lambda-GB-Second"}),
    "apigateway_http_million_requests": (
        "AmazonApiGateway",
        True,
        {"usagetype": "{P}ApiGatewayHttpRequest"},
    ),
    "sqs_standard_million_requests": (
        "AWSQueueService",
        True,
        {"usagetype": "{P}Requests-RBP|{P}Requests-Tier1"},
    ),
}
SELECTORS |= {
    "nlb_hour": ("AWSELB", True, {"usagetype": "{P}LoadBalancerUsage", "productFamily": "Load Balancer-Network"}),
    "nlb_lcu_hour": ("AWSELB", True, {"usagetype": "{P}LCUUsage", "productFamily": "Load Balancer-Network"}),
    "rds_gp3_multi_az_gb_month": (
        "AmazonRDS",
        True,
        {"usagetype": "{P}RDS:Multi-AZ-GP3-Storage", "databaseEngine": "PostgreSQL", "deploymentOption": "Multi-AZ"},
    ),
    "codebuild_small_minute": ("CodeBuild", True, {"usagetype": "{P}Build-Min:Linux:g1.small"}),
    "codebuild_medium_minute": ("CodeBuild", True, {"usagetype": "{P}Build-Min:Linux:g1.medium"}),
}
# One way out for many containers, and the folders they share.
SELECTORS |= {
    "nat_gateway_hour": ("AmazonEC2", True, {"usagetype": "{P}NatGateway-Hours", "operation": "NatGateway"}),
    "nat_gateway_gb": ("AmazonEC2", True, {"usagetype": "{P}NatGateway-Bytes", "operation": "NatGateway"}),
    "efs_gb_month": ("AmazonEFS", True, {"usagetype": "{P}TimedStorage-ByteHrs"}),
}
# Every database size CloudPilot offers, for both engines, with and without a standby.
DATABASE_CLASSES = ("db.t4g.micro", "db.t4g.small", "db.t4g.medium", "db.t4g.large", "db.m7g.large")
for _engine, _name in (("postgres", "PostgreSQL"), ("mysql", "MySQL")):
    for _class in DATABASE_CLASSES:
        for _mode, _usage, _option in (
            ("single", "InstanceUsage", "Single-AZ"),
            ("multi", "Multi-AZUsage", "Multi-AZ"),
        ):
            SELECTORS[f"rds_{_engine}_{_class.removeprefix('db.').replace('.', '_')}_{_mode}_hour"] = (
                "AmazonRDS",
                True,
                {
                    "usagetype": f"{{P}}{_usage}:{_class}",
                    "databaseEngine": _name,
                    "deploymentOption": _option,
                },
            )
# Caches speak the Redis protocol; Valkey is the engine AWS charges least for.
CACHE_NODES = ("cache.t4g.micro", "cache.t4g.small", "cache.t4g.medium", "cache.m7g.large")
for _node in CACHE_NODES:
    SELECTORS[f"elasticache_valkey_{_node.removeprefix('cache.').replace('.', '_')}_hour"] = (
        "AmazonElastiCache",
        True,
        {"usagetype": f"{{P}}NodeUsage:{_node}", "cacheEngine": "Valkey"},
    )
# Regional usage-type prefixes across AWS Price List offers.
REGION_PREFIX = {
    "us-east-1": ["", "USE1-"],
    "eu-west-1": ["", "EU-", "EUW1-"],
    "eu-central-1": ["", "EUC1-"],
    "me-central-1": ["", "MEC1-"],
    "ap-southeast-1": ["", "APS1-"],
}


# Not sold in every region; a plan that needs a missing price is not automated there.
OPTIONAL = ("apigateway_", "aurora_", "codebuild_", "elasticache_", "mq_", "msk_", "opensearch_", "rds_")


def _download(offer: str, region: str | None) -> dict:
    url = f"{BASE}/{offer}/current/{region}/index.json" if region else f"{BASE}/{offer}/current/index.json"
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310 - fixed https URL
        return json.load(response)


def _download_lines(offer: str, region: str, wanted: str) -> dict:
    """The offer of EC2 is hundreds of megabytes. Its CSV is read line by line, and only the lines
    with ``wanted`` in them are kept, in the shape of the JSON of the other offers."""
    url = f"{BASE}/{offer}/current/{region}/index.csv"
    products, terms, published, header = {}, {}, "", []
    with urllib.request.urlopen(url, timeout=600) as response:  # noqa: S310 - fixed https URL
        for line in io.TextIOWrapper(response, encoding="utf-8", newline=""):
            if line.startswith('"Publication Date"'):
                published = next(csv.reader([line]))[1]
            elif line.startswith('"SKU"'):
                header = next(csv.reader([line]))
            elif header and wanted in line:
                row = dict(zip(header, next(csv.reader([line])), strict=False))
                if row["TermType"] != "OnDemand":
                    continue
                sku = row["SKU"]
                products[sku] = {
                    "attributes": {"usagetype": row["usageType"], "operation": row["operation"]},
                    "productFamily": row["Product Family"],
                }
                price = {
                    "beginRange": row["StartingRange"],
                    "pricePerUnit": {"USD": row["PricePerUnit"]},
                    "unit": row["Unit"],
                    "description": row["PriceDescription"],
                }
                offer_terms = terms.setdefault(sku, {}).setdefault("all", {"priceDimensions": {}})
                offer_terms["priceDimensions"][row["RateCode"]] = price
    return {"products": products, "terms": {"OnDemand": terms}, "publicationDate": published}


def _match(product: dict, filters: dict[str, str], prefixes: list[str]) -> bool:
    attributes = {**product.get("attributes", {}), "productFamily": product.get("productFamily")}
    for key, wanted in filters.items():
        choices = wanted.split("|")
        expanded = (
            {c.replace("{P}", p) for c in choices for p in prefixes}
            if "{P}" in wanted
            else set(choices)
        )
        if attributes.get(key) not in expanded:
            return False
    return True


def refresh(region: str) -> dict:
    prefixes = REGION_PREFIX.get(region)
    if prefixes is None:
        raise SystemExit(f"no usage-type prefix mapping for {region}; add it to REGION_PREFIX")
    offers: dict[tuple[str, bool], dict] = {}
    items: dict[str, dict] = {}
    for key, (offer, regional, filters) in SELECTORS.items():
        cache_key = (offer, regional)
        if cache_key not in offers:
            offers[cache_key] = (
                _download_lines(offer, region, "NatGateway")
                if offer == "AmazonEC2"
                else _download(offer, region if regional else None)
            )
        data = offers[cache_key]
        skus = [sku for sku, product in data["products"].items() if _match(product, filters, prefixes)]
        if not skus and key.startswith(OPTIONAL):
            print(f"{region}: {key} is not offered", file=sys.stderr)
            continue
        if len(skus) != 1:
            usage = sorted(
                {str(p.get("attributes", {}).get("usagetype")) for p in data["products"].values()}
            )
            raise SystemExit(
                f"{key}: expected exactly one SKU, found {len(skus)}: {skus[:5]}\n{usage[:60]}"
            )
        sku = skus[0]
        dimensions = [
            dim for term in data["terms"]["OnDemand"][sku].values() for dim in term["priceDimensions"].values()
        ]
        first = min(dimensions, key=lambda d: float(d.get("beginRange") or 0))
        items[key] = {
            "usd": float(first["pricePerUnit"]["USD"]),
            "unit": first["unit"],
            "sku": sku,
            "offer": offer,
            "description": first["description"].strip(),
            "published": data["publicationDate"][:10],
        }
    return {
        "region": region,
        "source": "AWS Price List (public on-demand offers), first pricing tier",
        "pricing_as_of": min(item["published"] for item in items.values()),
        "items": dict(sorted(items.items())),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", choices=sorted(REGION_PREFIX), action="append")
    parser.add_argument("--print", action="store_true", dest="echo", help="also print the tables")
    args = parser.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for region in args.region or sorted(REGION_PREFIX):
        table = refresh(region)
        path = OUT_DIR / f"{region}.json"
        path.write_text(json.dumps(table, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {path} ({len(table['items'])} prices, pricing_as_of {table['pricing_as_of']})")
        if args.echo:
            print(f"PRICES {region} {json.dumps(table, separators=(',', ':'))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
