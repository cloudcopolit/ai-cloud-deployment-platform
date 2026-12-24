"""Applications of many containers: from Compose files or manifests to one description, and from it
to a design."""

from __future__ import annotations

from uuid import UUID

import pytest
from cloudpilot_ai.analysis.topology.compose import parse_env
from cloudpilot_ai.analysis.topology.raw import Gaps, is_secret
from cloudpilot_ai.architecture import design_architecture
from cloudpilot_ai.architecture.many import front_of
from cloudpilot_ai.contracts import AnalysisReport, ArchitecturePlan, Topology, Workload
from cloudpilot_ai.deployment.stack_inputs import containers, start_order

from tests.test_analysis_golden import analyze

NODE = 'FROM node:22-alpine\nARG SERVICE\nCMD ["node", "main.js"]\n'
BASE = """services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: ${POSTGRES_USER:-app}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-app}
    volumes: ["./ops/init.sql:/docker-entrypoint-initdb.d/init.sql:ro"]
  redis: {image: "redis:7", command: [redis-server, --appendonly, "yes"]}
  zookeeper: {image: "confluentinc/cp-zookeeper:7.6.1"}
  kafka:
    image: confluentinc/cp-kafka:7.6.1
    depends_on: [zookeeper]
    environment:
      KAFKA_ADVERTISED_LISTENERS: PLAINTEXT://kafka:29092,HOST://localhost:9092
"""
PRODUCTION = """services:
  db: {environment: {POSTGRES_USER: "${POSTGRES_USER:?}"}}
  gateway:
    build: {context: ., args: {SERVICE: gateway}}
    ports: ["3000:3000"]
    environment:
      ORDERS_URL: http://orders:3006
      CORS_ORIGINS: ${CORS_ORIGINS:?}
    healthcheck: {test: ["CMD", "wget", "-q", "http://localhost:3000/health"]}
    depends_on: {orders: {condition: service_healthy}}
  orders:
    build: {context: ., args: {SERVICE: orders}}
    environment:
      DATABASE_URL: postgres://${DB_LOGIN:?}:${DB_SECRET:?}@db:5432/orders
      REDIS_URL: redis://redis:6379
      KAFKA_BROKER: kafka:29092
      JWT_SECRET: ${JWT_SECRET:?}
      STRIPE_API_KEY: ${STRIPE_API_KEY:-}
      MAIL_FROM: ${MAIL_FROM:-shop@example.com}
      AWS_REGION: ${AWS_REGION:-us-east-1}
      AWS_ACCESS_KEY_ID: ${AWS_ACCESS_KEY_ID:-}
      AWS_S3_BUCKET: ${AWS_S3_BUCKET:?}
      AWS_PUBLIC_BASE_URL: ${AWS_PUBLIC_BASE_URL:?}
    healthcheck: {test: ["CMD", "wget", "-q", "http://localhost:3006/ready"]}
    depends_on: {db: {condition: service_healthy}, kafka: {condition: service_healthy}}
  billing:
    build: {context: ., args: {SERVICE: billing}}
    environment:
      DATABASE_URL: postgres://${DB_LOGIN:?}:${DB_SECRET:?}@db:5432/billing
      ORDERS_URL: http://orders:3006
      PORT: 3007
"""
SHOP = {
    "Dockerfile": NODE,
    "docker-compose.base.yml": BASE,
    "docker-compose.prod.yml": PRODUCTION,
    "docker-compose.dev.yml": BASE + "  adminer: {image: adminer}\n",
    "ops/init.sql": "-- one each\nCREATE DATABASE orders;\nCREATE DATABASE billing;\n",
    "services/gateway/package.json": '{"name": "gateway", "dependencies": {"express": "5"}}',
    "services/orders/package.json": '{"name": "orders", "dependencies": {"express": "5"}}',
    "services/billing/package.json": '{"name": "billing", "dependencies": {"express": "5"}}',
}


def topology_of(files: dict[str, str], **answers: str) -> Topology:
    found = analyze(files, user_answers=answers).topology
    assert found is not None
    return found


def named(topology: Topology) -> dict[str, Workload]:
    return {w.name: w for w in topology.workloads}


def design(report: AnalysisReport) -> ArchitecturePlan:
    return design_architecture(report, source_analysis_id=UUID(int=1), region="eu-west-1")


# ───────────────────────── Compose ─────────────────────────
def test_the_production_files_describe_the_application() -> None:
    report = analyze(SHOP)
    assert report.is_deployable
    assert not report.blockers
    found = report.topology
    assert found is not None
    assert found.sources == ["docker-compose.base.yml", "docker-compose.prod.yml"]
    parts = named(found)
    assert parts.keys() == {"kafka", "gateway", "orders", "billing"}
    assert (parts["orders"].dockerfile, parts["orders"].build_args) == (
        "Dockerfile",
        {"SERVICE": "orders"},
    )
    assert [p.number for p in parts["billing"].ports] == [3007]  # only its own PORT says so
    assert [w.name for w in found.workloads if w.public] == ["gateway"]
    assert parts["gateway"].health_path == "/health"
    assert parts["orders"].health_command == ["CMD", "wget", "-q", "http://localhost:3006/ready"]
    assert parts["orders"].after == ["kafka"]  # Amazon's database is there before anything starts
    assert [s.name for s in report.services] == ["gateway", "orders", "billing"]


def test_what_amazon_runs_has_another_address() -> None:
    found = topology_of(SHOP)
    orders = named(found)["orders"].environment
    login = "{{DB_USER}}:{{DB_PASSWORD}}@{{DB_HOST}}:{{DB_PORT}}"
    assert orders["DATABASE_URL"] == f"postgres://{login}/orders"
    assert orders["REDIS_URL"] == "redis://{{REDIS_HOST}}:{{REDIS_PORT}}"
    assert orders["KAFKA_BROKER"] == "kafka:29092"
    assert (found.database, found.cache) == ("postgresql", True)
    assert found.databases == ["orders", "billing"]
    assert found.database_scripts == []  # the script only makes the databases
    assert orders["AWS_REGION"] == "{{REGION}}"
    assert "AWS_ACCESS_KEY_ID" not in orders  # the role of the container is asked instead
    assert orders["AWS_S3_BUCKET"] == "{{BUCKET_FILES}}"
    assert orders["AWS_PUBLIC_BASE_URL"] == "{{BUCKET_FILES_URL}}"
    assert [(b.name, b.public) for b in found.buckets] == [("files", True)]


def test_only_what_nobody_can_know_is_asked() -> None:
    found = topology_of(SHOP)
    asked = {v.name: (v.secret, v.required, v.generate) for v in found.variables}
    assert asked == {
        "JWT_SECRET": (True, True, True),
        "STRIPE_API_KEY": (True, False, False),  # only Stripe knows it, and it may stay empty
    }
    assert named(found)["gateway"].environment["CORS_ORIGINS"] == "{{APP_URL}}"
    assert named(found)["orders"].environment["MAIL_FROM"] == "shop@example.com"


def test_kafka_runs_without_zookeeper_under_the_name_it_has() -> None:
    found = topology_of(SHOP)
    kafka = named(found)["kafka"]
    assert (kafka.role, kafka.engine, [p.number for p in kafka.ports]) == (
        "store",
        "kafka",
        [29092],
    )
    assert "APP://kafka:29092" in kafka.environment["KAFKA_ADVERTISED_LISTENERS"]
    assert found.left_out == {"zookeeper": "Kafka runs without ZooKeeper"}


def test_a_store_that_somebody_has_is_not_run() -> None:
    found = topology_of(SHOP, **{"datastore:kafka": "existing"})
    assert "kafka" not in named(found)
    assert named(found)["orders"].environment["KAFKA_BROKER"] == "${KAFKA_BROKER}"
    assert "KAFKA_BROKER" in {v.name for v in found.variables if v.required}


def test_another_description_can_be_chosen() -> None:
    report = analyze(SHOP)
    [question] = [m for m in report.missing_info if m.key == "topology:source"]
    assert not question.required
    assert "docker-compose.dev.yml" in [o.value for o in question.options]


QUEUE = """services:
  web:
    image: ghcr.io/example/shop-web:2.1.0
    ports: ["8080:80"]
    environment: [API_URL=http://localhost:9000/api, BACKEND=http://api:8000]
    volumes: ["./nginx/shop.conf:/etc/nginx/conf.d/shop.conf:ro"]
  api:
    build: ./api
    ports: ["9000:8000"]
    env_file: [api.env]
    volumes: ["uploads:/app/uploads", "./api:/app"]
    deploy: {resources: {limits: {memory: 900M}}}
  worker:
    build: ./api
    command: celery -A shop worker
    env_file: api.env
    volumes: ["uploads:/app/uploads"]
  migrate:
    build: ./api
    command: ["python", "manage.py", "migrate"]
    env_file: api.env
    restart: "no"
  queue:
    image: rabbitmq:3.13-management
    environment: {RABBITMQ_DEFAULT_USER: shop, RABBITMQ_DEFAULT_PASS: shop-queue-password}
  mail: {image: axllent/mailpit, ports: ["8025:8025"]}
  db:
    image: postgres:15
    environment: {POSTGRES_USER: shop, POSTGRES_PASSWORD: shop-db-password, POSTGRES_DB: shop}
    volumes: ["./sql:/docker-entrypoint-initdb.d"]
  traefik:
    image: traefik:3
    volumes: ["/var/run/docker.sock:/var/run/docker.sock"]
"""
RICH = {
    "docker-compose.yml": QUEUE,
    "api.env": "DB_HOST=db\nDB_USER=shop\nDB_PASSWORD=shop-db-password\nDB_NAME=shop\n"
    "BROKER=amqp://shop:shop-queue-password@queue:5672//\nEMAIL_URL=smtp://mail:1025\n"
    "SECRET_KEY=a-development-key\n# a comment\nWORKERS=2\n",
    "api/Dockerfile": "FROM python:3.13\nCOPY . .\nEXPOSE 8000\nCMD gunicorn shop\n",
    "api/requirements.txt": "django==5.1\ncelery==5.4\n",
    "api/shop/settings.py": "import os\n",
    "nginx/shop.conf": "server { location / { proxy_pass http://api:8000; } }",
    "sql/schema.sql": "CREATE TABLE notes (id int);\n",
}


def test_workers_jobs_queues_and_files_that_compose_lays_into_containers() -> None:
    report = analyze(RICH)
    found = report.topology
    assert found is not None
    assert not report.blockers  # passwords of containers on a developer's machine open nothing else
    parts = named(found)
    assert {n: w.role for n, w in parts.items()} == {
        "web": "service",
        "api": "service",
        "worker": "worker",
        "migrate": "job",
        "queue": "store",
    }
    assert found.left_out.keys() == {"mail", "traefik"}
    assert parts["web"].files == {"nginx/shop.conf": "/etc/nginx/conf.d/shop.conf"}
    assert parts["api"].files == {}  # the folder of the code is there for developers
    assert parts["api"].volumes == parts["worker"].volumes == {"uploads": "/app/uploads"}
    assert parts["api"].memory_mb == 900
    assert parts["worker"].ports == []
    assert found.database_scripts == ["sql/schema.sql"]


def test_nobody_looks_for_a_collector_that_is_not_deployed() -> None:
    """Saleor's worker wrote an error for every task, because Jaeger is not part of it."""
    traced = "    environment:\n      OTEL_EXPORTER_OTLP_ENDPOINT: "
    files = {
        "docker-compose.yml": (
            "services:\n"
            f"  api:\n    build: ./api\n    ports: ['8000:8000']\n{traced}http://jaeger:4317\n"
            f"  other:\n    build: ./other\n{traced}https://traces.example.com\n"
            "  third:\n    build: ./third\n"
            "  queue:\n    image: rabbitmq:4\n"
            "  jaeger:\n    image: jaegertracing/jaeger\n"
        ),
    }
    for name in ("api", "other", "third"):
        files[f"{name}/Dockerfile"] = "FROM python:3.13\nCOPY . .\nEXPOSE 8000\nCMD python app.py\n"
        files[f"{name}/app.py"] = "import flask\napp = flask.Flask(__name__)\n"
        files[f"{name}/requirements.txt"] = "flask==3.1\n"
    found = analyze(files).topology
    assert found is not None
    assert "jaeger" in found.left_out
    told = {n: w.environment.get("OTEL_SDK_DISABLED") for n, w in named(found).items()}
    assert told == {"api": "true", "other": None, "third": None, "queue": None}


def test_no_secret_of_the_files_is_in_the_report() -> None:
    report = analyze(RICH)
    found = report.topology
    assert found is not None
    text = report.model_dump_json()
    for secret in ("shop-db-password", "shop-queue-password", "a-development-key"):
        assert secret not in text
    api, queue = named(found)["api"].environment, named(found)["queue"].environment
    assert (api["DB_HOST"], api["DB_USER"], api["DB_PASSWORD"], api["DB_NAME"]) == (
        "{{DB_HOST}}",
        "{{DB_USER}}",
        "{{DB_PASSWORD}}",
        "shop",
    )
    # the same words in two containers stay the same words, and nobody has to think of any
    made_up = "{{RANDOM_RABBITMQ_DEFAULT_PASS}}"
    assert api["BROKER"] == f"amqp://shop:{made_up}@queue:5672//"
    assert queue["RABBITMQ_DEFAULT_PASS"] == made_up
    assert found.generated == ["RABBITMQ_DEFAULT_PASS"]
    assert [(v.name, v.generate) for v in found.variables] == [("SECRET_KEY", True)]
    assert api["EMAIL_URL"] == "smtp://mail:1025"  # what is left out answers nobody


def test_two_fronts_get_an_address_each() -> None:
    plan = design(analyze(RICH))
    assert plan.automated
    found = {c.id: c for c in plan.components}
    assert (found["web"].config["path"], found["web"].config["own_address"]) == ("/", False)
    assert (found["api"].config["path"], found["api"].config["own_address"]) == ("/", True)
    environment = found["web"].config["environment"]
    assert isinstance(environment, list)
    assert "API_URL={{URL_API}}/api" in environment


# ───────────────────────── Kubernetes ─────────────────────────
MANIFESTS = {
    "k8s/orders.yaml": """apiVersion: apps/v1
kind: Deployment
metadata: {name: orders}
spec:
  template:
    metadata: {labels: {app: orders}}
    spec:
      containers:
        - name: server
          image: orders
          ports: [{containerPort: 5000, name: grpc}]
          env:
            - {name: CACHE_ADDR, value: "cache:6379"}
            - {name: MODE, valueFrom: {configMapKeyRef: {name: settings, key: mode}}}
            - {name: API_TOKEN, valueFrom: {secretKeyRef: {name: hidden, key: token}}}
          resources: {limits: {memory: 200Mi}}
---
apiVersion: v1
kind: Service
metadata: {name: orders}
spec: {selector: {app: orders}, ports: [{port: 80, targetPort: grpc}]}
---
apiVersion: v1
kind: ConfigMap
metadata: {name: settings}
data: {mode: fast}
---
apiVersion: v1
kind: Secret
metadata: {name: hidden}
stringData: {token: a-very-secret-token}
""",
    "k8s/front.yaml": """apiVersion: apps/v1
kind: Deployment
metadata: {name: front}
spec:
  template:
    metadata: {labels: {app: front}}
    spec:
      containers:
        - image: registry.example.com/front:1.4.2
          ports: [{containerPort: 8080}]
          env: [{name: ORDERS, value: "orders:80"}]
          readinessProbe: {httpGet: {path: /ok, port: 8080}}
---
apiVersion: v1
kind: Service
metadata: {name: front-outside}
spec: {type: LoadBalancer, selector: {app: front}, ports: [{port: 80, targetPort: 8080}]}
""",
    "k8s/cache.yaml": """apiVersion: apps/v1
kind: Deployment
metadata: {name: cache}
spec:
  template:
    metadata: {labels: {app: cache}}
    spec: {containers: [{image: "redis:alpine", ports: [{containerPort: 6379}]}]}
""",
    "chart/templates/x.yaml": "kind: Deployment\nmetadata: {name: {{ .Name }}}\n",
    "src/orders/Dockerfile": "FROM golang:1.25\nEXPOSE 5000\n",
    "src/orders/go.mod": "module orders\n",
}


def test_manifests_give_the_same_description() -> None:
    report = analyze(MANIFESTS)
    found = report.topology
    assert found is not None
    parts = named(found)
    assert parts.keys() == {"orders", "front"}
    orders, front = parts["orders"], parts["front"]
    assert (orders.dockerfile, orders.image) == ("src/orders/Dockerfile", None)
    assert [(p.number, p.seen_as) for p in orders.ports] == [(5000, 80)]
    assert orders.environment["MODE"] == "fast"
    assert orders.environment["CACHE_ADDR"] == "{{REDIS_HOST}}:{{REDIS_PORT}}"
    assert orders.environment["API_TOKEN"] == "${API_TOKEN}"
    assert "a-very-secret-token" not in report.model_dump_json()
    assert (front.public, front.health_path, front.image) == (
        True,
        "/ok",
        "registry.example.com/front:1.4.2",
    )
    assert orders.memory_mb == 200
    assert not orders.public


# ───────────────────────── the design ─────────────────────────
def test_the_design_has_every_container_and_what_they_share() -> None:
    plan = design(analyze(SHOP))
    assert plan.automated
    found = {c.id: c for c in plan.components}
    assert {"names", "bucket-files", "db", "cache", "db-setup", "kafka", "gateway"} <= found.keys()
    assert found["db"].config["databases"] == ["orders", "billing"]
    order = start_order(plan)
    assert order["orders"] == ["db-setup", "kafka"]
    assert order["gateway"] == ["orders"]
    inputs = containers(plan)
    assert inputs["db-setup"]["job"]
    assert inputs["db-setup"]["seen_as"] is None
    assert inputs["orders"]["ports"] == {"3006": 3006}
    assert (inputs["orders"]["path"], inputs["gateway"]["path"]) == (None, "/")
    priced = {line.component_id for line in plan.cost.lines}
    assert {"orders", "gateway", "kafka", "db", "bucket-files"} <= priced
    assert "db-setup" not in priced  # it runs for a minute


def test_a_circle_of_dependencies_is_cut() -> None:
    plan = design(analyze(SHOP))
    ids = [c for c in plan.components if c.id in {"orders", "gateway"}]
    for one, other in (ids, ids[::-1]):
        one.config["after"] = [other.id]
    order = start_order(plan)
    assert sum(bool(order.get(c.id)) for c in ids) == 1


def test_the_main_address_goes_to_what_people_open() -> None:
    compose = (
        "services:\n  photos-machine-learning: {image: photos/ml, ports: ['3003:3003']}\n"
        "  photos-server: {image: photos/server, ports: ['2283:2283']}\n"
    )
    topology = topology_of({"docker-compose.yml": compose})
    front = front_of(topology)
    assert front is not None
    assert front.name == "photos-server"


def test_images_that_are_the_same_are_made_once() -> None:
    plan = design(analyze(RICH))
    owners = {c.id: c.config["image_of"] for c in plan.components if "image_of" in c.config}
    assert owners["worker"] == owners["migrate"] == owners["api"] == "api"
    assert owners["web"] == "web"


# ───────────────────────── gaps ─────────────────────────
@pytest.mark.parametrize(
    ("text", "settled", "opened"),
    [
        ("${A}-$A", "one-one", "one-one"),
        ("${NONE:-x}", "x", "x"),
        ("${NONE:-${A}}", "one", "one"),
        ("${EMPTY:-x}", "x", "x"),
        ("${EMPTY-x}", "x", "${EMPTY-}"),
        ("${NONE:-}", "", "${NONE-}"),
        ("${NONE:?say it}", "", "${NONE}"),
        ("${A:+yes}", "", "yes"),
        ("$$HOME", "$HOME", "\ue000HOME"),
        ("${SELF}", "", "${SELF}"),
        ("${TOKEN_SECRET}", "from-a-file", "${TOKEN_SECRET}"),
        ("${TOKEN_SECRET:-weak}", "from-a-file", "${TOKEN_SECRET}"),
        ("${LEVEL}", "info", "info"),  # only the example says so
        ("${SITE}", "http://localhost:1", "${SITE}"),  # right on one machine only
    ],
)
def test_gaps_are_filled_as_compose_does_and_secrets_stay_open(
    text: str, settled: str, opened: str
) -> None:
    values = {"A": "one", "EMPTY": "", "SELF": "${SELF}", "TOKEN_SECRET": "from-a-file"}
    gaps = Gaps(values, {"LEVEL": "info", "SITE": "http://localhost:1"})
    assert gaps.opened(text) == opened
    if ":+" not in text:
        assert gaps.settled(text) == settled


@pytest.mark.parametrize(
    ("name", "value", "secret"),
    [
        ("JWT_SECRET", "x" * 20, True),
        ("DB_PASSWORD", "", True),
        ("STRIPE_API_KEY", "sk", True),
        ("ACCESS_TOKEN_EXPIRE_MINUTES", "60", False),
        ("PASSWORD_RESET_ENABLED", "true", False),
        ("PUBLIC_KEY", "abc", False),
        ("SECRET_NAME", "abc", False),
        ("SORT_KEY", "10", False),
        ("LOG_LEVEL", "info", False),
    ],
)
def test_what_counts_as_a_secret(name: str, value: str, secret: bool) -> None:
    assert is_secret(name, value) is secret


def test_files_with_variables() -> None:
    text = "export A=1\nB = 'two words' \nC=x # why\n#D=1\nE=\"#5\"\nF=\nnot a line\n"
    assert parse_env(text) == {"A": "1", "B": "two words", "C": "x", "E": "#5", "F": ""}
