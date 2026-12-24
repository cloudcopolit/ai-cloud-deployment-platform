"""What a container is: part of the application, a data store, or a tool for its developers."""

from __future__ import annotations

import re

from cloudpilot_ai.analysis.facts import Facts
from cloudpilot_ai.analysis.topology.raw import Raw

# In the name of an image, the first that fits. Whatever is not here runs as it is.
ENGINES = (
    (re.compile(r"timescale|citus|vectorchord|pgvecto-?rs|supabase/postgres"), "special-postgres"),
    (re.compile(r"(^|[/-])(postgres|postgresql|postgis|pgvector)([:@/-]|$)"), "postgresql"),
    (re.compile(r"(^|/)(mysql|percona)([:@/-]|$)|mysql/mysql-server"), "mysql"),
    (re.compile(r"(^|/)mariadb([:@/]|$)"), "mariadb"),
    (re.compile(r"redis-stack|redisearch|redisjson|redis/redis-stack"), "redis-stack"),
    (re.compile(r"(^|/)(redis|valkey|keydb|dragonfly)([:@/-]|$)"), "redis"),
    (re.compile(r"(^|/)(cp-)?(server-)?kafka([:@]|$)|redpanda([:@]|$)|cp-server"), "kafka"),
    (re.compile(r"zookeeper"), "zookeeper"),
    (
        re.compile(r"(^|/)(mongo|mongodb|mongodb-community-server|percona-server-mongodb)([:@]|$)"),
        "mongodb",
    ),
    (re.compile(r"(^|/)rabbitmq([:@]|$)"), "rabbitmq"),
    (re.compile(r"(^|/)(elasticsearch|opensearch)([:@]|$)"), "elasticsearch"),
    (re.compile(r"(^|/)(minio|silo|seaweedfs|garage)([:@]|$)"), "minio"),
    (re.compile(r"(^|/)memcached([:@]|$)"), "memcached"),
    (re.compile(r"(^|/)nats([:@]|$)"), "nats"),
    (re.compile(r"(^|/)(cassandra|scylla)([:@]|$)"), "cassandra"),
    (re.compile(r"(^|/)(clickhouse-server|clickhouse)([:@]|$)"), "clickhouse"),
    (re.compile(r"mssql/server|azure-sql-edge"), "sqlserver"),
    (
        re.compile(
            r"(^|/)(qdrant|weaviate|milvus|chroma|neo4j|influxdb|couchdb|cockroach)([:@]|$)"
        ),
        "other",
    ),
)
# Amazon runs these; one of each serves every service of the environment
DATABASES = {"postgresql": "postgresql", "mysql": "mysql", "mariadb": "mysql"}

# where a store listens when nothing says so
PORTS = {
    **{"special-postgres": 5432, "postgresql": 5432, "mysql": 3306, "mariadb": 3306},
    **{"redis-stack": 6379, "mongodb": 27017, "rabbitmq": 5672, "elasticsearch": 9200},
    **{"memcached": 11211, "nats": 4222, "cassandra": 9042, "clickhouse": 8123},
    **{"sqlserver": 1433},
}
DEVELOPMENT = re.compile(
    r"--reload\b|\b(npm|pnpm|yarn|bun)\s+(run\s+)?(dev|test|watch|start:dev)\b|\bnodemon\b|--inspect\b|"
    r"\btail\s+-f\s+/dev/null|\bsleep\s+infinity|\bdebugpy\b|\bvite\b(?!\s+(build|preview))|\bair\b"
)

TOOLS = re.compile(
    r"(^|/)(kafka-ui|kafdrop|akhq|kafka-manager|cmak|redpandadata/console|schema-registry-ui|adminer|"
    r"pgadmin4?|phpmyadmin|phpredisadmin|redis-?commander|redisinsight|mongo-express|mailhog|mailpit|"
    r"maildev|mailcatcher|inbucket|smtp4dev|localstack|portainer|dozzle|watchtower|cadvisor|"
    r"node-exporter|[\w-]*exporter|prometheus|grafana|loki|promtail|tempo|jaeger|all-in-one|zipkin|"
    r"alertmanager|kibana|opensearch-dashboards|logstash|filebeat|fluent-?bit|fluentd|certbot|"
    r"docker-socket-proxy|autoheal|selenium[\w-]*|playwright|k6|locust|opentelemetry-collector-ebpf[\w-]*)"
    r"([:@]|$)",
    re.I,
)
TOOL_NAMES = re.compile(
    r"^(adminer|pgadmin|phpmyadmin|prometheus|grafana|loki|tempo|jaeger|zipkin|kibana|mailhog|mailpit|"
    r"load-?gen(erator)?|locust|k6|loadtest|e2e|tests?|storybook|docs|certbot|portainer|watchtower|"
    r"cadvisor)(-server|-ui)?$",
    re.I,
)
ONCE = re.compile(
    r"(^|[-_])(migrat\w*|init\w*|setup|seed\w*|bootstrap|create[-_]\w+|prepare\w*)([-_]|$)", re.I
)
MIGRATES = re.compile(
    r"\bmigrat|\bdb:(prepare|setup|seed)|\bcollectstatic\b|\bcreatebucket|\bmc\s", re.I
)
SMALL_IMAGES = re.compile(r"(^|/)(busybox|alpine|bash|ubuntu|debian)([:@]|$)")
ENTRANCE = re.compile(
    r"(^|[-_])(api-?gateway|gateway|proxy|nginx|ingress|edge|traefik|caddy|envoy|kong|haproxy|apisix|"
    r"router|lb|loadbalancer)([-_]|$)",
    re.I,
)


def engine_of(raw: Raw, facts: Facts) -> str | None:
    image = (raw.image or "").lower()
    if raw.context is not None and raw.dockerfile:
        text = facts.snapshot.files.get(raw.dockerfile, "")
        bases = re.findall(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", text, re.M | re.I)
        image = bases[-1].lower() if bases else ""
    return next((engine for pattern, engine in ENGINES if pattern.search(image)), None)


def is_tool(raw: Raw) -> bool:
    return bool((raw.image and TOOLS.search(raw.image.lower())) or TOOL_NAMES.match(raw.name))


def runs_once(raw: Raw, waited_for: set[str]) -> bool:
    """A migration, a seed: it ends, and what comes after may count on its work."""
    if raw.name in waited_for:
        return True
    words = " ".join([*(raw.entrypoint or []), *(raw.command or [])])
    return raw.ends and not raw.ports and bool(ONCE.search(raw.name) or MIGRATES.search(words))
