"""Logs and numbers of one environment, straight from CloudWatch in the customer's account. The
session can read this environment's log group and metrics, and nothing else."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from app.deploy.aws import client
from app.modules.observe.schemas import (
    LONGEST_LINE,
    LogLine,
    Logs,
    LogsQuestion,
    Metrics,
    MetricsRequest,
    Series,
)

EDGE_REGION = "us-east-1"  # CloudFront reports there, wherever the application runs
# hours -> seconds between points: at most 336 of them, and minutes only while CloudWatch has them
STEPS = {1: 60, 6: 300, 24: 300, 72: 900, 168: 1800}
MOST_CALLS = 12  # a page takes a fraction of a second, and somebody is waiting


def log_permissions(
    outputs: Mapping[str, Any], region: str, account: str
) -> tuple[list[str], list[str]]:
    group = f"arn:aws:logs:{region}:{account}:log-group:{outputs['log_group']}"
    return ["logs:FilterLogEvents"], [group, f"{group}:*"]


def _quoted(words: str) -> str:
    """In quotes it is words, not a pattern."""
    return '"' + words.replace("\\", "\\\\").replace('"', '\\"') + '"'


def health_check_words(services: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """What stands in the line that a health check leaves behind. At "/" it looks like a visitor's,
    unless the application also writes down who asked."""
    paths = {str(service.get("health_path") or "/") for service in services.values()} - {"/"}
    return ["ELB-HealthChecker", *(f"GET {path} " for path in sorted(paths))]


def read_logs(
    session: Any, outputs: Mapping[str, Any], ask: LogsQuestion, without: Iterable[str] = ()
) -> Logs:
    """The newest lines. CloudWatch only reads forward from the oldest, so this looks at the last
    minute first and then at longer and longer spans before it."""
    assert ask.since is not None  # noqa: S101 - filled by the validator
    assert ask.until is not None  # noqa: S101
    api = client(session, "logs")
    kwargs: dict[str, Any] = {"logGroupName": outputs["log_group"], "limit": 1000}
    if ask.service:
        kwargs["logStreamNamePrefix"] = f"{ask.service}/"
    pattern = [_quoted(ask.search)] if ask.search else []
    pattern += [f"-{_quoted(words)}" for words in without]
    if pattern:
        kwargs["filterPattern"] = " ".join(pattern)
    first, end = int(ask.since.timestamp() * 1000), int(ask.until.timestamp() * 1000)
    lines: list[LogLine] = []
    span, calls, cut = 60_000, 0, False
    while end >= first and len(lines) < ask.limit and calls < MOST_CALLS:
        start = max(first, end - span)
        found: list[LogLine] = []
        token: str | None = None
        while True:
            page = {"nextToken": token} if token else {}
            answer = api.filter_log_events(**kwargs, **page, startTime=start, endTime=end)
            calls += 1
            found += map(_line, answer["events"])
            token = answer.get("nextToken")
            if token is None:
                break
            if calls >= MOST_CALLS:  # too many lines in this span to reach its end
                cut = True
                break
        lines = [*sorted(found, key=lambda line: line.at), *lines]
        end, span = start - 1, span * 4
    more = cut or len(lines) > ask.limit or end >= first
    return Logs(lines=lines[-ask.limit :], more=more)


def _line(event: Mapping[str, Any]) -> LogLine:
    service, _, rest = event["logStreamName"].partition("/")
    return LogLine(
        at=datetime.fromtimestamp(event["timestamp"] / 1000, UTC),
        service=service,
        copy_id=rest.rsplit("/", 1)[-1][:8],
        text=event["message"].rstrip()[:LONGEST_LINE],
    )


def _wanted(
    outputs: Mapping[str, Any], cache: str | None
) -> Iterator[tuple[Series, dict[str, Any]]]:
    """Which numbers exist for what this environment has."""

    def one(
        name: Any, of: str, unit: Any, namespace: str, metric: str, stat: str, **dimensions: str
    ) -> tuple[Series, dict[str, Any]]:
        found = [{"Name": key, "Value": value} for key, value in dimensions.items()]
        query = {"Namespace": namespace, "MetricName": metric, "Dimensions": found}
        return Series(name=name, of=of, unit=unit, points=[]), {"Metric": query, "Stat": stat}

    for service, names in sorted((outputs.get("services") or {}).items()):
        where = {"ClusterName": outputs["cluster_name"], "ServiceName": names["service_name"]}
        yield one("cpu", service, "percent", "AWS/ECS", "CPUUtilization", "Average", **where)
        yield one("memory", service, "percent", "AWS/ECS", "MemoryUtilization", "Average", **where)
    if database := outputs.get("database_identifier"):
        rds, where = "AWS/RDS", {"DBInstanceIdentifier": database}
        yield one("cpu", "database", "percent", rds, "CPUUtilization", "Average", **where)
        yield one(
            "connections", "database", "count", rds, "DatabaseConnections", "Maximum", **where
        )
        yield one(
            "storage_free", "database", "megabytes", rds, "FreeStorageSpace", "Minimum", **where
        )
    if cache:
        kind, where, used = (
            "AWS/ElastiCache",
            {"CacheClusterId": cache},
            "DatabaseMemoryUsagePercentage",
        )
        yield one("cpu", "cache", "percent", kind, "EngineCPUUtilization", "Average", **where)
        yield one("memory", "cache", "percent", kind, used, "Average", **where)


def _edge(outputs: Mapping[str, Any]) -> Iterator[tuple[Series, dict[str, Any]]]:
    for name, unit, metric, stat in (
        ("requests", "per_minute", "Requests", "Sum"),
        ("errors", "percent", "5xxErrorRate", "Average"),
    ):
        dimensions = [
            {"Name": "DistributionId", "Value": outputs["distribution_id"]},
            {"Name": "Region", "Value": "Global"},
        ]
        query = {"Namespace": "AWS/CloudFront", "MetricName": metric, "Dimensions": dimensions}
        yield (
            Series.model_validate({"name": name, "of": "site", "unit": unit, "points": []}),
            {"Metric": query, "Stat": stat},
        )


def _scale(series: Series, step_s: int) -> float:
    if series.unit == "megabytes":
        return 1 / (1024 * 1024)
    return 60 / step_s if series.unit == "per_minute" else 1


def read_metrics(
    session: Any, outputs: Mapping[str, Any], cache: str | None, ask: MetricsRequest
) -> Metrics:
    step = STEPS[ask.hours]
    end = datetime.now(UTC)
    found: list[Series] = []
    for region, wanted in (
        (None, list(_wanted(outputs, cache))),
        (EDGE_REGION, list(_edge(outputs)) if outputs.get("distribution_id") else []),
    ):
        if not wanted:
            continue
        answer = client(session, "cloudwatch", region).get_metric_data(
            MetricDataQueries=[
                {"Id": f"m{i}", "MetricStat": {**stat, "Period": step}}
                for i, (_, stat) in enumerate(wanted)
            ],
            StartTime=end - timedelta(hours=ask.hours),
            EndTime=end,
            ScanBy="TimestampAscending",
        )
        values = {r["Id"]: r for r in answer["MetricDataResults"]}
        for i, (series, _) in enumerate(wanted):
            points = values.get(f"m{i}", {"Timestamps": [], "Values": []})
            scale = _scale(series, step)
            series.points = [
                (at, round(value * scale, 2))
                for at, value in zip(points["Timestamps"], points["Values"], strict=True)
            ]
            found.append(series)
    return Metrics(step_s=step, series=found)
