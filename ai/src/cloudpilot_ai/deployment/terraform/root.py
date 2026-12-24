"""The code of one environment: a small root module that says in plain values which blocks are used
and how they fit together. The blocks are the reviewed modules that CloudPilot applies itself.

The input is the input of the stack `infrastructure/opentofu/stacks/web-app`, and both make the same
resources: `scripts/ci/check_generated_code.py` plans both and compares them."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from cloudpilot_ai.deployment.terraform.hcl import Block, Call, Ref, Text, Value, text, write

FIRST_PORT, LAST_PORT = 10000, 14095
FIRST_DOOR = 14100
ENTRANCE_PORT = 41080  # of the proxy that tells a public container about HTTPS (ADR-100)
DATABASE_PORTS = {"postgres": 5432, "mysql": 3306}
SECRET_FACTS = {"{{DB_PASSWORD}}", "{{DATABASE_URL}}"}
DATABASE_FACTS = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER")
CACHE_FACTS = ("REDIS_URL", "REDIS_HOST", "REDIS_PORT")
PINNED = re.compile(r"@sha256:[0-9a-f]{64}$")
_GAP = re.compile(r"\{\{([^{}]+)\}\}")


def _upper(name: str) -> str:
    return name.upper().replace("-", "_")


def _short(name: str) -> str:
    return name.replace("-", "_")


class Environment:
    """Reads the input once and writes each file from it."""

    def __init__(self, given: Mapping[str, Any]) -> None:
        self.given = given
        self.services: dict[str, dict[str, Any]] = {
            name: dict(service) for name, service in sorted((given.get("services") or {}).items())
        }
        self.database: dict[str, Any] | None = given.get("database")
        self.cache: dict[str, Any] | None = given.get("cache")
        self.site: dict[str, Any] | None = given.get("site")
        self.buckets: dict[str, dict[str, Any]] = dict(sorted((given.get("buckets") or {}).items()))
        self.random: list[str] = list(given.get("random_secrets") or [])
        self.settings: list[str] = list(given.get("settings") or [])
        self.alarms: dict[str, Any] | None = given.get("alarms")
        self.wired = {n: s for n, s in self.services.items() if s.get("wired")}
        self.listening = {
            name: service
            for name, service in self.services.items()
            if service.get("port") is not None
            and not service.get("job")
            and (not service.get("wired") or service.get("path") is not None)
        }
        self.public = {n: s for n, s in self.listening.items() if s.get("path") is not None}
        self.own = [name for name, s in self.listening.items() if s.get("own_address")]
        self.inside: dict[str, Any] | None = given.get("inside")
        self.doors = int(given.get("doors") or 0) if self.listening else 0
        self.folders = sorted({f for s in self.services.values() for f in s.get("folders") or {}})
        self.secret_names: list[str] = sorted((given.get("app_secret") or {}).get("names") or [])

    # ───────────── what a gap in a text stands for
    def facts(self) -> dict[str, tuple[str | Ref, ...]]:
        known: dict[str, tuple[str | Ref, ...]] = {
            "APP_URL": (Ref("module.edge.url"),),
            "APP_HOST": (Ref("local.host"),),
            "REGION": (str(self.given["region"]),),
        }
        if self.database:
            known |= {f: (Ref(f'module.database.environment["{f}"]'),) for f in DATABASE_FACTS}
        if self.cache:
            known |= {f: (Ref(f'module.cache.environment["{f}"]'),) for f in CACHE_FACTS}
        known |= {f"URL_{_upper(n)}": (Ref(f"module.address_{_short(n)}.url"),) for n in self.own}
        for name in self.buckets:
            known[f"BUCKET_{_upper(name)}"] = (Ref(f'module.buckets.names["{name}"]'),)
            known[f"BUCKET_{_upper(name)}_URL"] = (Ref("module.edge.url"), f"/_files/{name}")
        known |= {f"SETTING_{n}": (Ref(f'var.settings["{n}"]'),) for n in self.settings}
        return known

    def hidden_facts(self) -> dict[str, tuple[str | Ref, ...]]:
        """What nobody may read in a task definition."""
        known: dict[str, tuple[str | Ref, ...]] = {
            f"RANDOM_{n}": (Ref(f'random_password.shared["{n}"].result'),) for n in self.random
        }
        if self.database:
            known["DB_PASSWORD"] = (Ref("module.database.password"),)
        return known

    def fill(self, raw: str, facts: Mapping[str, tuple[str | Ref, ...]]) -> str | Ref | Text:
        """A gap nothing is known about stays as it is, like in the stack."""
        parts: list[str | Ref] = []
        end = 0
        for gap in _GAP.finditer(raw):
            if gap[1] in facts:
                parts += [raw[end : gap.start()], *facts[gap[1]]]
                end = gap.end()
        return text(*parts, raw[end:])

    def is_hidden(self, raw: str) -> bool:
        return any(f"{{{{{name}}}}}" in raw for name in self.hidden_facts())

    def hidden_texts(self) -> dict[str, str]:
        return {
            f"{name}__{key}": raw
            for name, service in self.wired.items()
            for key, raw in sorted((service.get("environment") or {}).items())
            if self.is_hidden(raw)
        }

    # ───────────── files
    def files(self) -> Iterator[tuple[str, list[Block]]]:
        yield "versions.tf", self._versions()
        yield "variables.tf", self._variables()
        if self.services:
            yield "network.tf", self._network()
            yield "services.tf", self._services()
        yield "edge.tf", self._edge()
        if self.database or self.cache or self.buckets or self.folders:
            yield "data.tf", self._data()
        if self.random or self.hidden_texts():
            yield "secrets.tf", self._secrets()
        if self.alarms:
            yield "alarms.tf", self._alarms()
        yield "outputs.tf", self._outputs()
        yield "moved.tf", self._moved()

    def _module(self, name: str, block: str, **values: Value) -> Block:
        base: dict[str, Value] = {"source": f"./modules/{block}", "name_prefix": Ref("local.name")}
        return Block("module", (name,), base | values)

    def _versions(self) -> list[Block]:
        tags: dict[str, Value] = {
            **dict(sorted((self.given.get("tags") or {}).items())),
            "cloudpilot:environment-id": Ref("local.environment_id"),
            "cloudpilot:managed-by": "cloudpilot",
        }
        requirements = Block(
            "required_providers",
            values={
                "aws": {"source": "hashicorp/aws", "version": "= 5.100.0"},
                "random": {"source": "hashicorp/random", "version": "= 3.9.1"},
            },
        )
        state = Block(
            "backend", ("s3",), remark="bucket, key and region are passed to init; see README.md"
        )
        host = Call("trimprefix", (Ref("module.edge.url"), "https://"))
        return [
            Block(
                "terraform",
                values={"required_version": ">= 1.10.0"},
                blocks=[requirements, state],
            ),
            Block(
                "locals",
                values={
                    "name": str(self.given["name_prefix"]),
                    "environment_id": str(self.given["environment_id"]),
                    "host": host,
                    "tags": tags,
                },
            ),
            Block(
                "provider",
                ("aws",),
                {"region": str(self.given["region"])},
                [Block("default_tags", values={"tags": Ref("local.tags")})],
            ),
            Block(
                "provider",
                ("aws",),
                {"alias": "edge", "region": "us-east-1"},
                [Block("default_tags", values={"tags": Ref("local.tags")})],
                remark="CloudFront tells its numbers in us-east-1, wherever the application runs.",
            ),
        ]

    def _variables(self) -> list[Block]:
        found = []
        if self.services:
            found.append(
                Block(
                    "variable",
                    ("images",),
                    {
                        "type": Call("map", (Ref("string"),)),
                        "description": "Image of each container, with its digest: "
                        "registry/name@sha256:…",
                    },
                )
            )
        if self.secret_names:
            shape = Call("object", ({"arn": Ref("string"), "version_id": Ref("string")},))
            found.append(
                Block(
                    "variable",
                    ("app_secret",),
                    {
                        "type": shape,
                        "description": "Secret in Secrets Manager with one key for each secret "
                        "variable, and the version the containers start with.",
                    },
                )
            )
        if self.settings:
            found.append(
                Block(
                    "variable",
                    ("settings",),
                    {
                        "type": Call("map", (Ref("string"),)),
                        "description": "Values that only you know. They are not secret.",
                    },
                )
            )
        return found

    def _port(self, name: str) -> int:
        """Stays the same whatever services come and go around it."""
        if self.inside:
            return int(self.inside["doors"][name]["port"])
        digest = hashlib.md5(name.encode(), usedforsecurity=False).hexdigest()
        return FIRST_PORT + int(digest[:3], 16)

    def _network(self) -> list[Block]:
        ports = list(dict.fromkeys(int(s["port"]) for s in self.listening.values()))
        if self.public:
            ports.append(ENTRANCE_PORT)
        optional: dict[str, Value] = {}
        if self.database:
            optional["database_port"] = DATABASE_PORTS[self.database["engine"]]
        if self.cache:
            optional["cache_port"] = 6379
        if self.given.get("egress_ports"):
            optional["egress_ports"] = list(self.given["egress_ports"])
        for name, wanted in {
            "one_way_out": bool(self.given.get("one_way_out")),
            "speak_to_each_other": bool(self.wired),
            "folders": bool(self.folders),
        }.items():
            if wanted:
                optional[name] = True
        if self.doors:
            optional["door_ports"] = {"from": FIRST_DOOR, "to": FIRST_DOOR + 99}
        if self.inside:
            optional["inside"] = {
                key: self.inside[key]
                for key in ("vpc_id", "private_subnet_ids", "task_subnet_ids", "task_public_ip")
            } | {"balancer_security_group_id": self.inside["balancer"]["security_group_id"]}
            optional["guest_ports"] = [self._port(name) for name in self.listening]
        found = [
            self._module(
                "network",
                "network",
                service_ports=ports,
                listener_ports={"from": FIRST_PORT, "to": LAST_PORT},
                **optional,
            )
        ]
        if self.listening:
            behind: dict[str, Value] = {
                name: {
                    "port": int(service["port"]),
                    "listener_port": self._port(name),
                    "health_path": service.get("health_path") or "/",
                    **({} if service.get("health_known", True) else {"health_known": False}),
                    **({"public": True} if name in self.public else {}),
                }
                for name, service in self.listening.items()
            }
            whose: dict[str, Value] = {}
            if self.inside:
                shared = self.inside["balancer"]
                whose["shared"] = {"arn": shared["arn"], "dns_name": shared["dns_name"]}
            else:
                groups = ["edge", *(["guests"] if self.doors else [])]
                whose["security_group_ids"] = [
                    Ref(f"module.network.{group}_security_group_id") for group in groups
                ]
            found.append(
                self._module(
                    "balancer",
                    "balancer",
                    vpc_id=Ref("module.network.vpc_id"),
                    subnet_ids=Ref("module.network.private_subnet_ids"),
                    **whose,
                    services=behind,
                )
            )
            found[-1].remark = (
                "The network and the load balancer belong to another environment."
                if self.inside
                else "Inside of the network; the only way in is CloudFront."
            )
        return found

    def _front(self, services: Mapping[str, Value], **more: Value) -> dict[str, Value]:
        values: dict[str, Value] = {}
        if self.listening:
            values["load_balancer"] = {
                "arn": Ref("module.balancer.arn"),
                "dns_name": Ref("module.balancer.dns_name"),
            }
        values |= {"services": services, **more}
        if self.given.get("allowed_cidrs"):
            values["allowed_cidrs"] = list(self.given["allowed_cidrs"])
        if self.inside:
            doors = self.inside["doors"]
            values["doors"] = {name: doors[name]["vpc_origin_id"] for name in services}
        return values

    def _edge(self) -> list[Block]:
        routes: dict[str, Value] = {
            name: {
                "listener_port": self._port(name),
                "path": service["path"],
                "strip_path": bool(service.get("strip_path")),
            }
            for name, service in self.listening.items()
            if service.get("path") is not None and name not in self.own
        }
        more: dict[str, Value] = {}
        public = [name for name, bucket in self.buckets.items() if bucket.get("public")]
        if public:
            more["buckets"] = {n: Ref(f'module.buckets.domains["{n}"]') for n in public}
        if self.site:
            region = self.given["region"]
            more["site"] = {
                "bucket_domain": f"{self.site['bucket']}.s3.{region}.amazonaws.com",
                "release": self.site["release"],
                "spa": self.site["spa"],
            }
        if self.given.get("domain"):
            more["domain"] = dict(self.given["domain"])
        found = [self._module("edge", "edge", **self._front(routes, **more))]
        found += [
            self._module(
                f"address_{_short(name)}",
                "edge",
                **self._front(
                    {name: {"listener_port": self._port(name), "path": "/", "strip_path": False}}
                ),
            )
            for name in self.own
        ]
        if self.doors:
            found.append(self._spare_doors())
        return found

    def _spare_doors(self) -> Block:
        endpoint: dict[str, Value] = {
            "name": text(Ref("local.name"), "-door-", Ref("each.key")),
            "arn": Ref("module.balancer.arn"),
            "http_port": Ref("each.value"),
            "https_port": 443,
            "origin_protocol_policy": "http-only",
        }
        return Block(
            "resource",
            ("aws_cloudfront_vpc_origin", "door"),
            {"for_each": {str(n): FIRST_DOOR + n for n in range(self.doors)}},
            [
                Block(
                    "vpc_origin_endpoint_config",
                    values=endpoint,
                    blocks=[
                        Block("origin_ssl_protocols", values={"items": ["TLSv1.2"], "quantity": 1})
                    ],
                )
            ],
            remark="Ways in for other environments that may live in this network.",
        )

    def _data(self) -> list[Block]:
        inside: dict[str, Value] = {"subnet_ids": Ref("module.network.private_subnet_ids")}
        found = []
        if self.database:
            keys = (
                "engine",
                "engine_version",
                "instance_class",
                "storage_gb",
                "max_storage_gb",
                "multi_az",
                "backup_days",
                "final_snapshot",
                "require_tls",
            )
            found.append(
                self._module(
                    "database",
                    "database",
                    environment_id=Ref("local.environment_id"),
                    **inside,
                    security_group_id=Ref("module.network.database_security_group_id"),
                    **{key: self.database[key] for key in keys},
                )
            )
        if self.cache:
            found.append(
                self._module(
                    "cache",
                    "cache",
                    **inside,
                    security_group_id=Ref("module.network.cache_security_group_id"),
                    node_type=self.cache["node_type"],
                    standby=bool(self.cache["standby"]),
                )
            )
        if self.buckets:
            wanted: dict[str, Value] = {
                n: {"public": bool(b.get("public"))} for n, b in self.buckets.items()
            }
            found.append(self._module("buckets", "buckets", buckets=wanted, allowed_origins=["*"]))
            found += [self._readable(n) for n, b in self.buckets.items() if b.get("public")]
        if self.folders:
            found.append(
                self._module(
                    "folders",
                    "folders",
                    folders=self.folders,
                    **inside,
                    security_group_id=Ref("module.network.folders_security_group_id"),
                    backups=bool(self.given.get("keep_folders")),
                )
            )
        return found

    def _readable(self, bucket: str) -> Block:
        statement: dict[str, Value] = {
            "Effect": "Allow",
            "Principal": {"Service": "cloudfront.amazonaws.com"},
            "Action": "s3:GetObject",
            "Resource": text(Ref(f'module.buckets.arns["{bucket}"]'), "/*"),
            "Condition": {"StringEquals": {"AWS:SourceArn": Ref("module.edge.distribution_arn")}},
        }
        return Block(
            "resource",
            ("aws_s3_bucket_policy", f"{_short(bucket)}_read_by_cloudfront"),
            {
                "bucket": Ref(f'module.buckets.names["{bucket}"]'),
                "policy": Call(
                    "jsonencode", ({"Version": "2012-10-17", "Statement": [statement]},)
                ),
            },
        )

    def _secrets(self) -> list[Block]:
        found = []
        if self.random:
            found.append(
                Block(
                    "resource",
                    ("random_password", "shared"),
                    {
                        "for_each": Call("toset", (self.random,)),
                        "length": 40,
                        "special": False,
                    },
                    remark="Made here, known to nobody, the same in every container that asks.",
                )
            )
        if hidden := self.hidden_texts():
            facts = self.facts() | self.hidden_facts()
            texts: dict[str, Value] = {k: self.fill(raw, facts) for k, raw in hidden.items()}
            found += [
                Block(
                    "resource",
                    ("aws_secretsmanager_secret", "wiring"),
                    {
                        "name": text("cloudpilot/", Ref("local.environment_id"), "/wiring"),
                        "description": "Addresses with passwords that a CloudPilot environment "
                        "put together",
                        "recovery_window_in_days": 0,
                    },
                    remark="A text with a password in it stands in no task definition: the "
                    "container\nreads it from here when it starts.",
                ),
                Block(
                    "resource",
                    ("aws_secretsmanager_secret_version", "wiring"),
                    {
                        "secret_id": Ref("aws_secretsmanager_secret.wiring.id"),
                        "secret_string": Call("jsonencode", (texts,)),
                    },
                ),
            ]
        return found

    # ───────────── containers
    def _container(self, name: str) -> dict[str, Value]:
        service = self.services[name]
        value: dict[str, Value] = {
            "image": Ref(f'var.images["{name}"]'),
            "cpu": service.get("cpu", 256),
            "memory": service.get("memory", 512),
            "min_tasks": service.get("min_tasks", 1),
            "max_tasks": service.get("max_tasks", 1),
        }
        own: dict[str, str] = dict(sorted((service.get("environment") or {}).items()))
        if service.get("wired"):
            value["wired"] = True
            value["balanced"] = name in self.listening
        elif name not in self.listening:
            value["balanced"] = False
        if name in self.public:
            value["public"] = True
            own_url = Ref(f"module.address_{_short(name)}.url")
            value["host"] = (
                Call("trimprefix", (own_url, "https://")) if name in self.own else Ref("local.host")
            )
        for key in (
            "port",
            "command",
            "job",
            "seen_as",
            "ports",
            "entrypoint",
            "health_command",
            "folders",
        ):
            if service.get(key):
                value[key] = service[key]
        used = [
            Ref(f'module.buckets.arns["{bucket}"]')
            for bucket in self.buckets
            if any(f"{{{{BUCKET_{_upper(bucket)}}}}}" in raw for raw in own.values())
        ]
        if used:
            value["buckets"] = used
        facts = self.facts()
        told: dict[str, Value] = {
            key: self.fill(raw, facts) if service.get("wired") else raw
            for key, raw in own.items()
            if not (service.get("wired") and self.is_hidden(raw))
        }
        if told:
            value["environment"] = told
        secrets: dict[str, Value] = {
            key: text(
                Ref("aws_secretsmanager_secret_version.wiring.arn"),
                f":{name}__{key}::",
                Ref("aws_secretsmanager_secret_version.wiring.version_id"),
            )
            for key, raw in own.items()
            if service.get("wired") and self.is_hidden(raw)
        }
        for key, source in sorted((service.get("secrets") or {}).items()):
            arn, version = Ref("var.app_secret.arn"), Ref("var.app_secret.version_id")
            secrets[key] = text(arn, f":{source}::", version)
        if secrets:
            value["secrets"] = secrets
        return value

    def _shared(self) -> Value:
        """What every container of an application without a description of its own is told."""
        together: list[Value] = []
        values: dict[str, Value] = {"APP_URL": Ref("module.edge.url")}
        if self.database:
            together.append(Ref("module.database.environment"))
        if self.cache:
            together.append(Ref("module.cache.environment"))
        if self.listening and len(self.services) > 1:
            values |= {
                f"{_upper(n)}_URL": text(
                    "http://", Ref("module.balancer.dns_name"), f":{self._port(n)}"
                )
                for n in self.listening
            }
        facts = self.facts()
        for name, raw in sorted((self.given.get("environment") or {}).items()):
            if not (self.database and raw in SECRET_FACTS):
                values[name] = self.fill(raw, facts)
        return Call("merge", (*together, values)) if together else values

    def _services(self) -> list[Block]:
        values: dict[str, Value] = {
            "environment_id": Ref("local.environment_id"),
            "region": str(self.given["region"]),
            "subnet_ids": Ref("module.network.task_subnet_ids"),
            "public_ip": Ref("module.network.task_public_ip"),
            "security_group_id": Ref("module.network.task_security_group_id"),
        }
        if self.listening:
            values["target_group_arns"] = Ref("module.balancer.target_group_arns")
        if self.wired:
            values["names"] = True
        if self.folders:
            values["file_system"] = {
                "id": Ref("module.folders.file_system_id"),
                "access_points": Ref("module.folders.access_points"),
            }
        if self.hidden_texts():
            values["more_secrets"] = True
            values["wiring_secret_arn"] = Ref("aws_secretsmanager_secret.wiring.arn")
        if self.database:
            values["database_secret"] = {"arn": Ref("module.database.secret_arn")}
            aliases = {
                name: raw.strip("{}")
                for name, raw in sorted((self.given.get("environment") or {}).items())
                if raw in SECRET_FACTS
            }
            if aliases:
                values["database_aliases"] = aliases
        if self.secret_names:
            values["app_secret"] = {
                "arn": Ref("var.app_secret.arn"),
                "version_id": Ref("var.app_secret.version_id"),
                "names": self.secret_names,
            }
        values |= {
            "log_retention_days": self.given.get("log_retention_days", 7),
            "permissions_boundary_arn": self.given.get("permissions_boundary_arn"),
            **({} if len(self.wired) == len(self.services) else {"environment": self._shared()}),
            "services": {name: self._container(name) for name in self.services},
        }
        return [self._module("services", "services", **values)]

    # ───────────── alarms
    def _alarms(self) -> list[Block]:
        limits = self.alarms or {}
        watched: dict[str, Value] = {}
        for name, service in self.services.items():
            if service.get("job"):
                continue
            for kind, metric in {"cpu": "CPUUtilization", "memory": "MemoryUtilization"}.items():
                watched[f"{kind}-{name}"] = {
                    "namespace": "AWS/ECS",
                    "metric": metric,
                    "dimensions": {
                        "ClusterName": Ref("module.services.cluster_name"),
                        "ServiceName": Ref(f'module.services.services["{name}"].service_name'),
                    },
                    "threshold": limits[f"{kind}_percent"],
                    "period": 60,
                    "periods": 10,
                    "needed": 8,
                }
        if self.database:
            which: Value = {"DBInstanceIdentifier": Ref("module.database.identifier")}
            first, most = self.database["storage_gb"], self.database["max_storage_gb"]
            watched["cpu-database"] = {
                "namespace": "AWS/RDS",
                "metric": "CPUUtilization",
                "dimensions": which,
                "threshold": limits["cpu_percent"],
            }
            watched["storage-database"] = {
                "namespace": "AWS/RDS",
                "metric": "FreeStorageSpace",
                "dimensions": which,
                "threshold": round(first * 1024**3 * (0.05 if most > first else 0.1)),
                "below": True,
                "periods": 2,
                "needed": 2,
            }
        if self.cache:
            watched["memory-cache"] = {
                "namespace": "AWS/ElastiCache",
                "metric": "DatabaseMemoryUsagePercentage",
                "dimensions": {"CacheClusterId": text(Ref("local.name"), "-cache-001")},
                "threshold": limits["memory_percent"],
            }
        rate: Value = {
            "distribution_id": Ref("module.edge.distribution_id"),
            "percent": limits["errors_percent"],
        }
        at_the_edge = self.given["region"] == "us-east-1"
        end = str(limits["endpoint"])
        found = []
        if watched or at_the_edge:
            more: dict[str, Value] = {"error_rate": rate} if at_the_edge else {}
            found.append(self._module("alarms", "alarms", endpoint=end, alarms=watched, **more))
        if not at_the_edge:
            found.append(
                self._module(
                    "edge_alarms",
                    "alarms",
                    providers={"aws": Ref("aws.edge")},
                    endpoint=end,
                    error_rate=rate,
                )
            )
        return found

    # ───────────── what comes out
    def _outputs(self) -> list[Block]:
        def output(name: str, value: Value, description: str) -> Block:
            return Block("output", (name,), {"description": description, "value": value})

        found = [output("url", Ref("module.edge.url"), "Address of the application.")]
        found += [
            output(f"url_{_short(n)}", Ref(f"module.address_{_short(n)}.url"), f"Address of {n}.")
            for n in self.own
        ]
        found.append(
            output(
                "cloudfront_domain",
                Ref("module.edge.cloudfront_domain"),
                "Where a DNS record of your own domain points to.",
            )
        )
        if self.services:
            found += [
                output("cluster_name", Ref("module.services.cluster_name"), "ECS cluster."),
                output("jobs", Ref("module.services.jobs"), "Tasks that run once at a release."),
                output("subnet_ids", Ref("module.network.task_subnet_ids"), "Subnets of tasks."),
                output(
                    "public_ip",
                    Ref("module.network.task_public_ip"),
                    "Whether a task needs a public address.",
                ),
                output(
                    "security_group_id",
                    Ref("module.network.task_security_group_id"),
                    "Security group of tasks.",
                ),
            ]
        return found

    def _moved(self) -> list[Block]:
        """The stack counts its blocks, and this code does not: OpenTofu is told that they are the
        same, so an environment that runs can be taken over as it is."""
        names = [
            *(["network", "services"] if self.services else []),
            *(["balancer"] if self.listening else []),
            *(["database"] if self.database else []),
            *(["cache"] if self.cache else []),
            *(["buckets"] if self.buckets else []),
            *(["folders"] if self.folders else []),
        ]
        if self.alarms:
            names += ["alarms"] if self.services or self.given["region"] == "us-east-1" else []
            names += ["edge_alarms"] if self.given["region"] != "us-east-1" else []
        pairs = {f"module.{name}[0]": f"module.{name}" for name in names}
        pairs |= {f'module.address["{n}"]': f"module.address_{_short(n)}" for n in self.own}
        policy = "aws_s3_bucket_policy"
        pairs |= {
            f'{policy}.read_by_cloudfront["{n}"]': f"{policy}.{_short(n)}_read_by_cloudfront"
            for n, bucket in self.buckets.items()
            if bucket.get("public")
        }
        return [Block("moved", values={"from": Ref(a), "to": Ref(b)}) for a, b in pairs.items()]


def root_module(given: Mapping[str, Any]) -> dict[str, str]:
    """The files of the root module by name, without the modules they use."""
    environment = Environment(given)
    return {name: write(*blocks) for name, blocks in environment.files() if blocks}


def modules_used(files: Mapping[str, str]) -> Sequence[str]:
    found = {m for body in files.values() for m in re.findall(r'"\./modules/([a-z]+)"', body)}
    return sorted(found)
