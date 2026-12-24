from __future__ import annotations

import posixpath
import re
from collections.abc import Callable
from dataclasses import dataclass

from cloudpilot_ai.analysis.facts import Facts, ServiceCandidate
from cloudpilot_ai.analysis.files import Kind, in_non_service_dir
from cloudpilot_ai.analysis.topology.compose import FileSet, file_sets, read_compose
from cloudpilot_ai.analysis.topology.kinds import (
    DATABASES,
    DEVELOPMENT,
    ENTRANCE,
    PORTS,
    SMALL_IMAGES,
    engine_of,
    is_tool,
    runs_once,
)
from cloudpilot_ai.analysis.topology.kubernetes import folders_of_manifests, read_manifests
from cloudpilot_ai.analysis.topology.raw import GAP, Gaps, Raw
from cloudpilot_ai.analysis.topology.wiring import Store, Wiring, close_gaps
from cloudpilot_ai.contracts import Port, Topology, Workload

SOURCE_QUESTION = "topology:source"
MAX_WORKLOADS = 60
FRONT = re.compile(
    r"(^|[-_])(frontend|front|web|www|webapp|client|ui|site|storefront|app|portal)([-_]|$)", re.I
)
THROWN_AWAY = re.compile(r"(node_modules|\bcache\b|/tmp|\.venv|__pycache__|\.next|/logs?$)")
KAFKA_IMAGE = "apache/kafka:3.9.1"
LABELS = {
    **{"kafka": "Kafka", "rabbitmq": "RabbitMQ", "mongodb": "MongoDB", "memcached": "Memcached"},
    **{"elasticsearch": "Elasticsearch", "nats": "NATS", "cassandra": "Cassandra"},
    **{"clickhouse": "ClickHouse", "redis-stack": "Redis Stack", "sqlserver": "SQL Server"},
    **{"special-postgres": "PostgreSQL with extensions that Amazon RDS does not have"},
}


@dataclass(frozen=True)
class Source:
    label: str
    files: tuple[str, ...]
    read: Callable[[], tuple[list[Raw], Gaps]]


def _sources(facts: Facts) -> list[Source]:
    def compose(chosen: FileSet) -> Source:
        return Source(chosen.label, chosen.files, lambda: read_compose(facts, chosen))

    def manifests(folder: str) -> Source:
        files = tuple(p for p in facts.snapshot.of_kind(Kind.K8S) if posixpath.dirname(p) == folder)
        return Source(f"{folder}/ (Kubernetes)", files, lambda: read_manifests(facts, folder))

    found = [compose(chosen) for chosen in file_sets(facts)]
    return found + [
        manifests(folder) for folder, count in folders_of_manifests(facts)[:4] if count > 1
    ]


def _own(containers: list[Raw], facts: Facts) -> list[Raw]:
    return [r for r in containers if engine_of(r, facts) is None and not is_tool(r)]


def _code_says_more(own: list[Raw], facts: Facts) -> bool:
    """One container of an image from elsewhere, beside code that makes one application: the
    description runs what somebody published once, and the code is what has to be deployed."""
    code = [s for s in facts.services.values() if s.language and s.manifest]
    return (
        len(own) == 1
        and own[0].image is not None
        and own[0].context is None
        and len(code) == 1
        and code[0].root == "."
    )


def detect_topology(facts: Facts, answers: dict[str, str]) -> None:
    """Fills ``facts.topology`` when the repository describes how its containers run together."""
    sources = _sources(facts)[:12]
    if not sources:
        return
    wanted = answers.get(SOURCE_QUESTION, "").strip()
    chosen = next((s for s in sources if s.label == wanted), None)
    read: tuple[list[Raw], Gaps] | None = chosen.read() if chosen else None
    size = 0
    for source in sources if chosen is None else []:
        found = source.read()
        # the first that describes more than one container, or else the first that has any
        if len(_own(found[0], facts)) > size:
            size, chosen, read = len(_own(found[0], facts)), source, found
        if size > 1:
            break
    if chosen is None or read is None or not read[0]:
        return
    if not wanted and _code_says_more(_own(read[0], facts), facts):
        return
    facts.topology = _Builder(facts, chosen, *read).build(answers)
    if len(sources) > 1:
        facts.ask(
            SOURCE_QUESTION,
            f"CloudPilot read how the containers belong together from {chosen.label}. "
            "Another description fits better?"[:500],
            required=False,
            options={s.label[:255]: s.label[:255] for s in sources[:12]},
        )


class _Builder:
    def __init__(self, facts: Facts, source: Source, containers: list[Raw], gaps: Gaps) -> None:
        self.facts, self.source, self.gaps = facts, source, gaps
        self.raws = containers[:MAX_WORKLOADS]
        self.engines = {r.name: engine_of(r, facts) for r in self.raws}
        self.left_out: dict[str, str] = {}
        self.wiring = Wiring()
        self.code = {r.name: self._service_of(r) for r in self.raws}
        self.answers: dict[str, str] = {}

    def build(self, answers: dict[str, str]) -> Topology:
        self.answers = answers
        self._sort_out(answers)
        kept = [r for r in self.raws if r.name not in self.left_out and not self._replaced(r)]
        self.wiring.names = {n for r in kept for n in r.names}
        self.wiring.gone = {
            n for r in self.raws if r.name in self.left_out for n in r.names
        } - self.wiring.names
        self.wiring.outside = {
            port: r.name for r in kept for port in r.outside if not self.engines[r.name]
        }
        scripts = self._scripts()
        environments = {r.name: self.wiring.rewrite(r, self.gaps) for r in kept}
        for raw in kept:
            if self.engines[raw.name] == "kafka":
                environments[raw.name] = self._kafka(raw, environments[raw.name], environments)
        self._ports(kept, environments)
        waited_for = {
            name
            for r in kept
            for name, how in r.after.items()
            if how == "service_completed_successfully"
        }
        roles = {r.name: self._role(r, waited_for) for r in kept}
        self._names(kept, roles)
        private = {
            m[1]
            for r in kept
            if roles[r.name] == "store"
            for text in environments[r.name].values()
            for m in GAP.finditer(text)
        }
        variables, generated = close_gaps(environments, self.gaps, private)
        public = self._entrances(kept, roles, environments)
        workloads = [
            self._workload(r, roles[r.name], environments[r.name], r.name in public, roles)
            for r in kept
        ]
        databases = list(
            dict.fromkeys([*self.wiring.found_databases.values(), *self._made(scripts)])
        )
        return Topology(
            sources=list(self.source.files[:20]),
            workloads=workloads,
            database=DATABASES[self.wiring.databases[0].engine] if self.wiring.databases else None,  # type: ignore[arg-type]
            cache=bool(self.wiring.caches),
            databases=databases[:60] if self.wiring.databases else [],
            database_scripts=[s for s in scripts if not self._only_makes_databases(s)][:20],
            buckets=list(self.wiring.buckets.values())[:20],
            generated=generated[:60],
            store_names=self.wiring.store_names,  # type: ignore[arg-type]
            variables=variables[:200],
            left_out={k: v[:255] for k, v in self.left_out.items()},
        )

    # ───────────── what becomes of each container
    def _replaced(self, raw: Raw) -> bool:
        stores = [*self.wiring.databases, *self.wiring.caches, *self.wiring.buckets_of]
        return any(s.raw is raw for s in stores)

    def _sort_out(self, answers: dict[str, str]) -> None:
        by_engine: dict[str, list[Raw]] = {}
        for raw in self.raws:
            if engine := self.engines[raw.name]:
                by_engine.setdefault(engine, []).append(raw)
        engines = [e for e in by_engine if e in DATABASES]
        if engines:  # one kind of database is Amazon's; the one most containers speak to
            main = max(engines, key=lambda e: (sum(self._mentions(r) for r in by_engine[e]), e))
            for engine in engines:
                if DATABASES[engine] == DATABASES[main]:
                    self.wiring.databases += [Store.of(r, engine) for r in by_engine[engine]]
        self.wiring.caches = [Store.of(r, "redis") for r in by_engine.get("redis", [])]
        self.wiring.buckets_of = [Store.of(r, "minio") for r in by_engine.get("minio", [])]
        for engine in sorted(by_engine.keys() - DATABASES.keys() - {"redis", "minio", "zookeeper"}):
            self._ask_about(
                engine, by_engine[engine], answers.get(f"datastore:{engine}", "").strip()
            )
        kafka = [r for r in by_engine.get("kafka", []) if r.context is None]
        for raw in self.raws:
            socket = any("docker.sock" in m.source for m in raw.mounts)
            if self.engines[raw.name] == "zookeeper" and kafka:
                self.left_out[raw.name] = "Kafka runs without ZooKeeper"
            elif socket and raw.context is None:
                self.left_out[raw.name] = (
                    "it controls Docker on its own machine, which AWS does not have"
                )
            elif raw.name in self.left_out:
                continue
            elif is_tool(raw) and self.engines[raw.name] is None:
                self.left_out[raw.name] = "a tool for developers"
            elif _for_developers(raw.command) and self._twin(raw):
                self.left_out[raw.name] = (
                    "it repeats another container with a command for developers"
                )
            elif raw.scheduled:
                self.left_out[raw.name] = (
                    "it runs on a schedule, which CloudPilot does not set up yet"
                )
            elif raw.image and SMALL_IMAGES.search(raw.image) and raw.mounts and not raw.ports:
                self.left_out[raw.name] = "it prepares folders, which AWS prepares itself"
            elif in_non_service_dir(raw.dockerfile or "x") and raw.name not in self._called():
                self.left_out[raw.name] = "it is built from a folder of tests or tools"

    def _ask_about(self, engine: str, stores: list[Raw], choice: str) -> None:
        """A store that Amazon does not run for CloudPilot runs in a container of its own. That is
        right for development; whoever has one already, or needs its data for good, says so."""
        label = LABELS.get(engine, stores[0].name)
        own = [r for r in stores if r.context is None]
        if not own:
            return
        if choice in {"existing", "not-needed"}:
            for raw in own:
                self.left_out[raw.name] = (
                    f"you use your own {label}" if choice == "existing" else "not needed"
                )
                if choice == "existing":
                    self.wiring.elsewhere |= raw.names
            return
        self.facts.ask(
            f"datastore:{engine}",
            f"{label} runs in a container of the environment, and its data ends with the "
            "container. Is that right for you?",
            required=False,
            options={
                "container": "Yes, run it in a container",
                "existing": f"I have {label}; I will give its address as a variable",
                "not-needed": "The application runs without it",
            },
        )

    def _twin(self, raw: Raw) -> bool:
        same = [
            r
            for r in self.raws
            if r is not raw and r.context is not None and r.dockerfile == raw.dockerfile
        ]
        return any(not _for_developers(r.command) for r in same)

    def _mentions(self, store: Raw) -> int:
        names = re.compile("|".join(rf"(?<![\w.-]){re.escape(n)}(?![\w.-])" for n in store.names))
        return sum(
            any(names.search(v) for v in r.environment.values()) or store.name in r.after
            for r in self.raws
        )

    def _called(self) -> set[str]:
        text = "\n".join(v for r in self.raws for v in r.environment.values())
        return {
            r.name
            for r in self.raws
            if any(re.search(rf"(?<![\w.-]){re.escape(n)}(?=[:/])", text) for n in r.names)
        }

    def _role(self, raw: Raw, waited_for: set[str]) -> str:
        if self.engines[raw.name] is not None and raw.context is None:
            return "store"
        if runs_once(raw, waited_for):
            return "job"
        return "service" if raw.ports else "worker"

    # ───────────── data
    def _scripts(self) -> list[str]:
        """What a database runs when it is new, in the order in which its image would."""
        found = []
        for store in self.wiring.databases:
            for mount in store.raw.mounts:
                if mount.kind != "file" or "docker-entrypoint-initdb.d" not in mount.target:
                    continue
                inner = [p for p in self.facts.snapshot.kinds if p.startswith(f"{mount.source}/")]
                found += sorted(inner) if inner else [mount.source]
            many = store.raw.environment.get("POSTGRES_MULTIPLE_DATABASES", "")
            for name in re.split(r"[,\s]+", many):
                if name:
                    self.wiring.database(store, name)
        return [
            p
            for p in dict.fromkeys(found)
            if p.endswith((".sql", ".sh")) and self.facts.snapshot.text(p)
        ]

    _MAKES = re.compile(r"(?i)\bCREATE\s+DATABASE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"'`]?([\w-]+)")

    def _made(self, scripts: list[str]) -> list[str]:
        return [
            m for s in scripts for m in self._MAKES.findall(self.facts.snapshot.files.get(s, ""))
        ]

    def _only_makes_databases(self, script: str) -> bool:
        text = re.sub(
            r"--[^\n]*|/\*.*?\*/", "", self.facts.snapshot.files.get(script, ""), flags=re.S
        )
        rest = [s.strip() for s in text.split(";") if s.strip()]
        plain = re.compile(
            r"(?is)^(CREATE\s+DATABASE\b[^;]*|GRANT\s+ALL\b[^;]*|\\c\b.*|USE\s+\w+)$"
        )
        return script.endswith(".sql") and all(plain.match(s) for s in rest)

    def _kafka(
        self, raw: Raw, said: dict[str, str], everybody: dict[str, dict[str, str]]
    ) -> dict[str, str]:
        """One broker that is its own controller. It speaks to itself over its own machine, so it
        starts before its name exists; the others see it under the name and port they know."""
        if raw.context is not None:  # the authors' own image: only the road to itself changes
            voters = "KAFKA_CONTROLLER_QUORUM_VOTERS"
            names = "|".join(re.escape(n) for n in raw.names)
            return {
                k: re.sub(rf"@(?:{names}):", "@localhost:", v) if k == voters else v
                for k, v in said.items()
            }
        raw.image, raw.command, raw.entrypoint = KAFKA_IMAGE, None, None
        names = "|".join(re.escape(n) for n in sorted(raw.names))
        texts = [
            *(v for n, values in everybody.items() if n != raw.name for v in values.values()),
            *(v for k, v in said.items() if "ADVERTISED" in k),
        ]
        ports = [
            int(p) for text in texts for p in re.findall(rf"(?<![\w.-])(?:{names}):(\d+)", text)
        ]
        port = max(set(ports), key=ports.count) if ports else 9092
        raw.ports, raw.health = {port: port}, ["CMD-SHELL", f"nc -z localhost {port}"]
        raw.memory_mb = max(raw.memory_mb or 0, 900)
        topics = next(
            (v for k, v in said.items() if k.endswith("AUTO_CREATE_TOPICS_ENABLE")), "true"
        )
        return {
            "KAFKA_NODE_ID": "1",
            "KAFKA_PROCESS_ROLES": "broker,controller",
            "KAFKA_LISTENERS": f"APP://0.0.0.0:{port},OWN://localhost:19092,CONTROLLER://localhost:19093",
            "KAFKA_ADVERTISED_LISTENERS": f"APP://{raw.name}:{port},OWN://localhost:19092",
            "KAFKA_LISTENER_SECURITY_PROTOCOL_MAP": ",".join(
                f"{listener}:PLAINTEXT" for listener in ("APP", "OWN", "CONTROLLER")
            ),
            "KAFKA_INTER_BROKER_LISTENER_NAME": "OWN",
            "KAFKA_CONTROLLER_LISTENER_NAMES": "CONTROLLER",
            "KAFKA_CONTROLLER_QUORUM_VOTERS": "1@localhost:19093",
            "KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR": "1",
            "KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR": "1",
            "KAFKA_TRANSACTION_STATE_LOG_MIN_ISR": "1",
            "KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS": "0",
            "KAFKA_AUTO_CREATE_TOPICS_ENABLE": topics,
            "KAFKA_HEAP_OPTS": "-Xms256m -Xmx512m",
        }

    # ───────────── ports and entrances
    def _mounted(self, raw: Raw) -> str:
        """Text of the files laid into a container: a proxy names its targets there."""
        snap, texts = self.facts.snapshot, []
        for source in self._files(raw):
            inner = (
                [source]
                if snap.exists(source)
                else [p for p in snap.kinds if p.startswith(f"{source}/")]
            )
            texts += [snap.text(p) or "" for p in sorted(inner)[:12]]
        return "\n".join(texts)

    def _ports(self, kept: list[Raw], environments: dict[str, dict[str, str]]) -> None:
        texts = [(n, t) for n, values in environments.items() for t in values.values()]
        texts += [(r.name, self._mounted(r)) for r in kept]
        users: dict[str, list[str]] = {}
        for raw in kept:
            if code := self.code[raw.name]:
                users.setdefault(code.root, []).append(raw.name)
        for raw in kept:
            called: list[int] = []
            for name, text in texts:
                if name == raw.name:
                    continue
                for alias in raw.names:
                    called += [
                        int(p)
                        for p in re.findall(rf"(?<![\w.-]){re.escape(alias)}:(\d{{2,5}})\b", text)
                    ]
                    if re.search(rf"\bhttp://{re.escape(alias)}(?=[/\s,\"';]|$)", text):
                        called.append(80)
            own = environments[raw.name]
            known = [
                int(v)
                for k, v in own.items()
                if re.fullmatch(r"(\w+_)?(HTTP_|SERVER_|APP_)?PORT", k) and v.isdigit()
            ]
            code = self.code[raw.name]
            listens = [code.port] if code and code.port else []
            for port in dict.fromkeys(called):
                if (
                    port not in raw.ports
                    and 0 < port < 65536
                    and (port in known or port in listens or not raw.ports)
                ):
                    raw.ports[port] = port
            if not raw.ports and (engine := self.engines[raw.name]) in PORTS:
                raw.ports = {PORTS[str(engine)]: PORTS[str(engine)]}
            if not raw.ports and own.get("PORT", "").isdigit():
                raw.ports = {int(own["PORT"]): int(own["PORT"])}
            if not raw.ports:
                shares = users.get(code.root, []) if code else []
                # several containers of one image: the server is the one without a command
                if len(shares) < 2 or raw.name == self._server(shares, kept):
                    raw.ports = {p: p for p in listens if 0 < p < 65536}
            said = self.answers.get(f"port:{raw.name}", "").strip()
            if said.isdigit() and 0 < int(said) < 65536:
                raw.ports = {int(said): int(said), **raw.ports}
                called.insert(0, int(said))
            # what the others ask for comes first
            raw.ports = dict(
                sorted(raw.ports.items(), key=lambda p: (p[0] not in called, p[0] not in known))
            )

    def _server(self, names: list[str], kept: list[Raw]) -> str:
        same = [r for r in kept if r.name in names]
        if ported := [r for r in same if r.ports]:
            return ported[0].name
        plain = [r for r in same if not r.command and not r.entrypoint]
        served = [
            r
            for r in same
            if re.search(r"(^|[-_])(api|server|web|app|backend)([-_]|$)", r.name, re.I)
        ]
        return (plain or served or same)[0].name

    def _names(self, kept: list[Raw], roles: dict[str, str]) -> None:
        """A folder is called what its container is called: "cart", and not "src"."""
        users: dict[str, list[Raw]] = {}
        for raw in kept:
            if code := self.code[raw.name]:
                users.setdefault(code.root, []).append(raw)
        for root, raws in users.items():
            main = self._server([r.name for r in raws], raws)
            self.facts.services[root].name = main
            self.facts.services[root].compose_name = main

    def _entrances(
        self, kept: list[Raw], roles: dict[str, str], environments: dict[str, dict[str, str]]
    ) -> set[str]:
        """Who answers visitors. One entrance in front of the others hides them; without one, the
        containers whose ports the authors open to the outside, unless only others call them."""
        http = [r for r in kept if roles[r.name] == "service" and self.engines[r.name] is None]
        if not http:
            return set()
        texts = {n: "\n".join(v.values()) for n, v in environments.items()}

        def called_by(raw: Raw) -> int:
            names = "|".join(re.escape(n) for n in raw.names)
            pattern = re.compile(rf"(?<![\w.-])(?:{names})(?=[:/]|$)", re.M)
            return sum(bool(pattern.search(t)) for n, t in texts.items() if n != raw.name)

        def leads_to(raw: Raw) -> int:
            others = [r for r in http if r is not raw]
            return sum(
                r.name in raw.after
                or bool(
                    re.search(rf"(?<![\w.-]){re.escape(r.name)}(?=[:/]|$)", texts[raw.name], re.M)
                )
                for r in others
            )

        published = [r for r in http if r.published] or http
        gates = [r for r in published if ENTRANCE.search(r.name)]
        if gates and len(http) > 2:
            return {
                max(gates, key=lambda r: (leads_to(r), bool(FRONT.search(r.name)), r.name)).name
            }
        fronts = [r for r in published if FRONT.search(r.name)]
        if len(http) > 4:
            best = max(fronts or published, key=lambda r: (leads_to(r), -called_by(r), r.name))
            return {best.name}
        return {r.name for r in published if r in fronts or not called_by(r) or len(published) <= 3}

    # ───────────── one container
    def _service_of(self, raw: Raw) -> ServiceCandidate | None:
        """The folder of the repository whose code it runs."""
        services = self.facts.services
        if raw.context is not None:
            hints = {raw.name.lower(), *(v.lower() for v in raw.build_args.values())}
            named = [s for root, s in services.items() if posixpath.basename(root).lower() in hints]
            own = [s for s in services.values() if s.dockerfile and s.dockerfile == raw.dockerfile]
            folder = [s for root, s in services.items() if root == raw.context]
            shared = raw.dockerfile in self.facts.shared_dockerfiles
            return next(iter([*named, *own, *folder] if shared else [*own, *folder, *named]), None)
        if raw.image and self.source.label.endswith("(Kubernetes)"):
            name = raw.image.rsplit("/", 1)[-1].split(":")[0].split("@")[0].lower()
            for root, service in services.items():
                if service.dockerfile and name in {p.lower() for p in root.split("/")}:
                    return service
        return None

    def _files(self, raw: Raw) -> dict[str, str]:
        """Files that Compose lays into a container go into the image instead. Folders of code that
        a developer mounts over the image to see changes at once do not."""
        found = {}
        for mount in raw.mounts:
            if mount.kind != "file":
                continue
            folder = not self.facts.snapshot.exists(mount.source)
            overlay = raw.context is not None and folder and self._holds_code(mount.source)
            if not overlay and mount.source not in {".", raw.context}:
                found[mount.source] = mount.target
        return dict(list(found.items())[:40])

    def _health(self, raw: Raw) -> list[str]:
        """A container asks itself; its own name leads nowhere before it is healthy."""
        names = "|".join(re.escape(n) for n in raw.names)
        own = re.compile(rf"(?<=[\s/@'\"])(?:{names})(?=[\s:])")
        return [own.sub("localhost", w) for w in raw.health or []]

    def _holds_code(self, folder: str) -> bool:
        kinds = {k for p, k in self.facts.snapshot.kinds.items() if p.startswith(f"{folder}/")}
        return bool(kinds & {Kind.SOURCE, Kind.ENTRY, Kind.MANIFEST})

    def _target(self, raw: Raw) -> str | None:
        """The stage to build. One for developers is left when the file has a later one."""
        if not raw.target or not re.search(
            r"(^|[-_])(dev|development|debug|test|local)([-_]|$)", raw.target, re.I
        ):
            return raw.target
        text = self.facts.snapshot.files.get(raw.dockerfile or "", "")
        stages = re.findall(r"(?im)^\s*FROM\s+\S+(?:\s+AS\s+(\S+))?", text)
        return raw.target if stages and stages[-1].lower() == raw.target.lower() else None

    def _workload(
        self, raw: Raw, role: str, environment: dict[str, str], public: bool, roles: dict[str, str]
    ) -> Workload:
        service = self.code[raw.name]
        built = raw.context is not None or service is not None
        dockerfile = (
            raw.dockerfile if raw.context is not None else service.dockerfile if service else None
        )
        context = raw.context
        if context is None and service is not None:
            context = service.build_context or posixpath.dirname(dockerfile or "") or "."
        volumes = {
            m.source[:255]: m.target
            for m in raw.mounts
            if m.kind == "volume"
            and role != "store"
            and not THROWN_AWAY.search(f"{m.source}{m.target}")
        }
        health = raw.health_path or (service.health if service and public else None)
        ports = [
            Port(number=n, seen_as=seen if seen != n else None) for seen, n in raw.ports.items()
        ]
        return Workload(
            name=raw.name[:255],
            role=role,  # type: ignore[arg-type]
            service=service.name if service else None,
            engine=self.engines[raw.name],
            image=None if built else raw.image,
            context=context or ".",
            dockerfile=dockerfile,
            target=self._target(raw),
            build_args=raw.build_args,
            files=self._files(raw),
            entrypoint=None if built and _for_developers(raw.entrypoint) else raw.entrypoint,
            command=None if built and _for_developers(raw.command) else raw.command,
            environment={k[:255]: v[:4000] for k, v in environment.items()},
            accepts=sorted(raw.accepts)[:200],
            ports=ports[:20],
            public=public,
            health_path=health,
            health_command=None if public or not raw.health else self._health(raw),
            after=[n for n in raw.after if n in roles],
            volumes=volumes,
            memory_mb=raw.memory_mb,
            evidence=[raw.evidence],
        )


def _for_developers(words: list[str] | None) -> bool:
    return bool(words and DEVELOPMENT.search(" ".join(words)))


def is_platform(topology: Topology) -> bool:
    """Whether the design follows the description of the containers. A repository of one or two
    ordinary services is understood better from its code."""
    own = [w for w in topology.workloads if w.role != "store"]
    return (
        len(own) > 3
        or any(w.role in {"store", "job"} for w in topology.workloads)
        or any(w.image for w in own)
        or len(topology.databases) > 1
        or len({w.dockerfile for w in own if w.build_args}) < sum(bool(w.build_args) for w in own)
    ) and any(w.public for w in own)
