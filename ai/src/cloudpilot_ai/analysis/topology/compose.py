"""Compose files as one description of the application: which of them belong together, merged the
way Compose merges them, with the values of the ``.env`` beside them. Text in, nothing runs."""

from __future__ import annotations

import re
import shlex
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import yaml

from cloudpilot_ai.analysis.detect_infra import PACKAGES
from cloudpilot_ai.analysis.facts import Facts, directory_of, line_of
from cloudpilot_ai.analysis.files import Kind, in_non_service_dir
from cloudpilot_ai.analysis.topology.raw import GAP, Gaps, Mount, Raw, closed, inside, is_secret

Spec = dict[str, Any]
MAIN = re.compile(r"^(docker-)?compose\.ya?ml$", re.I)
PRODUCTION = re.compile(r"[.-](prod|production|deploy|deployment|release|live)\b", re.I)
BASE = re.compile(r"[.-](base|common|core|shared)\b", re.I)
# not what runs for visitors; still offered when somebody wants one of them
SPECIAL = re.compile(
    r"[.-](dev|develop|development|local|tests?|testing|e2e|ci|debug|override|middleware|template|"
    r"examples?|sample|build|bench\w*|perf|lint|docs?|tools?|staging)\b",
    re.I,
)
ENV_EXAMPLES = ("{}.example", "{}.sample", "{}.template", "{}.dist", "{}.defaults")
_UNITS = {"b": 1 / 1048576, "k": 1 / 1024, "m": 1, "g": 1024}
_PROBED = re.compile(
    r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1?\])(?::(\d+))?(/[\w./-]*)?"
)
_LISTS = ("ports", "expose", "volumes", "env_file", "tmpfs")


class Loader(yaml.SafeLoader):
    """safe_load plus Compose's own tags (!reset, !override), which load as plain values."""


def _tagged(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> Any:
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_scalar(node)  # type: ignore[arg-type]


Loader.add_multi_constructor("!", _tagged)


def load_yaml(text: str) -> list[Any]:
    """Every document of a file; an empty list for what is not YAML."""
    try:
        return list(yaml.load_all(text, Loader=Loader))
    except (yaml.YAMLError, ValueError, RecursionError):
        return []


@dataclass(frozen=True)
class FileSet:
    """Files that are started together: ``docker compose -f a -f b up``."""

    files: tuple[str, ...]
    only: str | None = None  # the services of this file, and what they need

    @property
    def label(self) -> str:
        return " + ".join(self.files)


def _name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _services(facts: Facts, path: str) -> dict[str, Spec]:
    text = facts.snapshot.text(path)
    data = next(iter(load_yaml(text)), None) if text else None
    services = data.get("services") if isinstance(data, dict) else None
    if not isinstance(services, dict):
        return {}
    return {str(n): s for n, s in services.items() if isinstance(s, dict)}


def _complete(services: Mapping[str, Spec]) -> bool:
    """Every service says what it runs, and what it waits for is there."""
    return all(
        (s.get("image") or s.get("build") or s.get("extends"))
        and all(d in services for d in _mapping(s.get("depends_on")))
        for s in services.values()
    )


def _of_a_package(service: Spec) -> bool:
    """Built from a folder that a package manager fills, as Laravel Sail does: a workplace for
    developers, whose files are not even in the repository."""
    build = service.get("build")
    context = build.get("context") if isinstance(build, dict) else build
    return PACKAGES.match(str(context or "")) is not None


def file_sets(facts: Facts) -> list[FileSet]:
    """The ways to start this application, the one for visitors first."""
    found: list[tuple[tuple[int, int, str], FileSet]] = []
    folders: dict[str, list[str]] = {}
    for path in facts.snapshot.of_kind(Kind.COMPOSE):
        if not in_non_service_dir(path) or directory_of(path) in {"deploy", "docker"}:
            folders.setdefault(directory_of(path), []).append(path)
    for folder, paths in folders.items():
        depth = 0 if folder == "." else folder.count("/") + 1
        main = next((p for p in paths if MAIN.match(_name(p))), None)
        base = [p for p in paths if BASE.search(_name(p))]
        for path in paths:
            if path in base:
                continue
            own = _services(facts, path)
            if not own or any(_of_a_package(s) for s in own.values()):
                continue
            special = bool(SPECIAL.search(_name(path)))
            below = [*base, *([main] if main and main != path else [])]
            files: tuple[str, ...] = (path,)
            together = dict(own)
            for lower in below:
                if _complete(together):
                    break
                under = _services(facts, lower)
                together = {
                    **under,
                    **{n: _merged(under.get(n, {}), s) for n, s in together.items()},
                }
                files = (*(f for f in below if f == lower), *files)
            if path != main and main and main not in files and not PRODUCTION.search(_name(path)):
                files = (main, *files)  # an extra that is laid over the main file
            kind = 0 if PRODUCTION.search(_name(path)) else 1 if path == main else 2
            only = path if PRODUCTION.search(_name(path)) and path != main else None
            found.append(((3 if special else kind, depth, path), FileSet(files, only)))
    ordered = [s for _, s in sorted(found, key=lambda f: (f[0][0] == 3, f[0][1], f[0]))]
    return ordered


# ───────────────────────── one description out of several files ─────────────────────────
def _mapping(value: Any) -> dict[str, Any]:
    """``a: 1`` and ``- a=1`` mean the same in Compose; a name alone has no value."""
    if isinstance(value, dict):
        return {str(k): v for k, v in value.items()}
    if isinstance(value, list):
        pairs = (str(item).partition("=") for item in value)
        return {name.strip(): text if sign else None for name, sign, text in pairs if name.strip()}
    return {}


def _merged(below: Spec, above: Spec) -> Spec:
    out = dict(below)
    for key, value in above.items():
        if key in {"environment", "depends_on", "labels"}:
            out[key] = {**_mapping(below.get(key)), **_mapping(value)}
        elif key in _LISTS:
            before = below.get(key) or []
            before = before if isinstance(before, list) else [before]
            out[key] = [*before, *(value if isinstance(value, list) else [value] if value else [])]
        elif key == "build":
            first, second = _build(below.get(key)), _build(value)
            args = {**_mapping(first.get("args")), **_mapping(second.get("args"))}
            out[key] = {**first, **second, "args": args}
        elif key in {"healthcheck", "deploy"} and isinstance(value, dict):
            out[key] = {**(below.get(key) or {}), **value}
        else:
            out[key] = value
    return out


def _build(value: Any) -> Spec:
    if isinstance(value, dict):
        return dict(value)
    return {"context": str(value)} if value else {}


@dataclass
class _Read:
    """The services of a set of files, and where each was written."""

    services: dict[str, Spec]
    where: dict[str, tuple[str, int]]
    bases: dict[str, str]  # folder from which the paths of a service count


def _read(facts: Facts, files: Iterable[str], seen: frozenset[str] = frozenset()) -> _Read:
    out = _Read({}, {}, {})
    for path in files:
        text = facts.snapshot.text(path)
        data = next(iter(load_yaml(text)), None) if text else None
        if not isinstance(data, dict) or path in seen:
            continue
        for item in data.get("include") or []:
            named = item.get("path") if isinstance(item, dict) else item
            for one in named if isinstance(named, list) else [named]:
                inner = inside(directory_of(path), str(one))
                if inner:
                    more = _read(facts, [inner], seen | {path})
                    out.services.update(more.services)
                    out.where.update(more.where)
                    out.bases.update(more.bases)
        services = data.get("services")
        for name, spec in services.items() if isinstance(services, dict) else []:
            if not isinstance(spec, dict):
                continue
            name, spec = str(name), _extended(facts, path, spec, services or {})
            line = re.search(rf"(?m)^[ \t]+[\"']?{re.escape(name)}[\"']?:", text or "")
            out.services[name] = _merged(out.services.get(name, {}), spec)
            out.where[name] = (path, line_of(text or "", line.start()) if line else 1)
            out.bases.setdefault(name, directory_of(path))
    return out


def _extended(facts: Facts, path: str, spec: Spec, siblings: Mapping[str, Any]) -> Spec:
    said = spec.get("extends")
    if not said:
        return spec
    other = said.get("service") if isinstance(said, dict) else said
    file = said.get("file") if isinstance(said, dict) else None
    source: Mapping[str, Any] = siblings
    if file:
        named = inside(directory_of(path), str(file))
        source = _services(facts, named) if named else {}
    base = source.get(str(other))
    own = {k: v for k, v in spec.items() if k != "extends"}
    return _merged({k: v for k, v in base.items() if k != "extends"}, own) if base else own


def parse_env(text: str) -> dict[str, str]:
    values = {}
    for line in text.splitlines():
        match = re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*[=:]\s*(.*?)\s*$", line)
        if not match or line.lstrip().startswith("#"):
            continue
        value = match[2]
        if value[:1] in {'"', "'"} and value.endswith(value[0]) and len(value) > 1:
            value = value[1:-1]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
            value = "" if value.startswith("#") else value
        values[match[1]] = value
    return values


def _env_file(facts: Facts, path: str) -> dict[str, str]:
    """The file itself, or the example from which people are told to make it."""
    snap = facts.snapshot
    names = [path, *(form.format(path) for form in ENV_EXAMPLES)]
    folder = directory_of(path)
    if _name(path) == ".env":
        names += [
            n if folder == "." else f"{folder}/{n}"
            for n in ("env.example", "example.env", ".env.dist")
        ]
    for name in names:
        text = snap.text(name) if snap.exists(name) else None
        if text is not None:
            return parse_env(text)
    return {}


def _scope(facts: Facts, folder: str) -> Gaps:
    """What Compose fills the gaps with: the ``.env`` beside the file, and what the example of one
    says for a file that nobody commits."""
    beside = "" if folder == "." else f"{folder}/"
    snap, examples = facts.snapshot, {}

    def values(name: str) -> dict[str, str]:
        path = f"{beside}{name}"
        return parse_env(snap.text(path) or "") if snap.exists(path) else {}

    for name in ("example.env", "env.example", ".env.template", ".env.sample", ".env.example"):
        examples.update(values(name))
    return Gaps(values(".env"), examples)


def _wanted(read: _Read, only: str | None, facts: Facts, gaps: Gaps) -> list[str]:
    """The services that start, and those they need."""
    active = {p.strip() for p in gaps.settled("${COMPOSE_PROFILES:-}").split(",")}

    def starts(spec: Spec) -> bool:
        profiles = [str(p) for p in spec.get("profiles") or []]
        return not profiles or bool(active & set(profiles))

    first = _services(facts, only) if only else read.services
    chosen = [n for n in read.services if n in first and starts(read.services[n])]
    texts = {
        n: str(s.get("environment", "")) + str(s.get("command", ""))
        for n, s in read.services.items()
    }
    for name in chosen:  # grows while it is read
        spec = read.services[name]
        needs = {
            n
            for n, how in _mapping(spec.get("depends_on")).items()
            if not (isinstance(how, dict) and how.get("required") is False)
        }
        called = {
            n
            for n in read.services
            if re.search(rf"(?<![\w.-]){re.escape(n)}(?::\d|[/\"'\s]|$)", texts[name])
        }
        for other in read.services:
            if other in chosen or other not in needs | (
                called if starts(read.services[other]) else set()
            ):
                continue
            chosen.append(other)
    return chosen


# ───────────────────────── one container ─────────────────────────
def _words(value: Any, gaps: Gaps) -> tuple[list[str] | None, set[str]]:
    """A command as a list. A secret in it stays a variable that a shell reads when it starts."""
    if value in (None, "", []):
        return None, set()
    opened = [gaps.opened(v) for v in value] if isinstance(value, list) else gaps.opened(value)
    if isinstance(opened, str):
        try:
            words = shlex.split(opened, posix=True)
        except ValueError:
            words = opened.split()
    else:
        words = opened
    names = {m[1] for word in words for m in GAP.finditer(word)}
    if names:
        line = " ".join(shlex.quote(w) if not GAP.search(w) else f'"{w}"' for w in words)
        shell = (
            words[2] if words[:2] in (["sh", "-c"], ["bash", "-c"]) and len(words) == 3 else line
        )
        words = ["sh", "-c", GAP.sub(lambda m: f"${{{m[1]}}}", shell)]
    return [closed(w) for w in words], names


def _port(text: str) -> int | None:
    return int(text) if text.isdigit() and 0 < int(text) < 65536 else None


def _ports(spec: Spec, gaps: Gaps) -> tuple[list[int], dict[int, int]]:
    """Ports of the container, and those that somebody outside is meant to reach."""
    ports: list[int] = []
    published: dict[int, int] = {}
    for item in [*(spec.get("ports") or []), *(spec.get("expose") or [])]:
        if isinstance(item, dict):
            number = _port(gaps.settled(item.get("target", "")))
            outside = gaps.settled(item.get("published", ""))
            udp = str(item.get("protocol", "tcp")) == "udp"
        else:
            text, _, protocol = gaps.settled(item).partition("/")
            head, _, last = text.rpartition(":")
            number, outside, udp = _port(last), head.rpartition(":")[2], protocol == "udp"
        if number and not udp:
            if number not in ports:
                ports.append(number)
            if outside:
                published[_port(outside) or number] = number
    return ports, published


def _mounts(facts: Facts, base: str, spec: Spec, gaps: Gaps) -> list[Mount]:
    found = []
    for item in spec.get("volumes") or []:
        if isinstance(item, dict):
            source, target = str(item.get("source") or ""), str(item.get("target") or "")
            if item.get("type") == "tmpfs":
                continue
        else:
            parts = gaps.settled(item).split(":")
            if len(parts) < 2:
                continue  # a folder of its own that ends with the container
            source, target = parts[0], parts[1]
        source, target = gaps.settled(source), gaps.settled(target)
        if not source or not target.startswith("/"):
            continue
        if not source.startswith((".", "/", "~")):
            found.append(Mount(source, target, "volume"))
            continue
        path = inside(base, source)
        if path is None or source.startswith(("/", "~")):
            found.append(Mount(source, target, "other"))
        elif facts.snapshot.exists(path) or any(
            p.startswith(f"{path}/") for p in facts.snapshot.kinds
        ):
            found.append(Mount(path, target, "file"))
        else:  # a folder that the container fills
            name = re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")
            found.append(Mount(name, target, "volume"))
    return found


def _memory(spec: Spec, gaps: Gaps) -> int | None:
    deploy = spec.get("deploy") if isinstance(spec.get("deploy"), dict) else {}
    resources = deploy.get("resources") if isinstance(deploy, dict) else None
    limits = resources.get("limits") if isinstance(resources, dict) else None
    said = (limits.get("memory") if isinstance(limits, dict) else None) or spec.get("mem_limit")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([bkmg])?(?:i?b)?", gaps.settled(said or "").lower())
    if not match:
        return None
    return max(1, round(float(match[1]) * _UNITS[match[2] or "b"]))


def _health(spec: Spec, gaps: Gaps) -> tuple[list[str] | None, str | None, int | None]:
    """The check as the container runs it, and the path and the port when it asks over HTTP."""
    check = spec.get("healthcheck")
    test = check.get("test") if isinstance(check, dict) and not check.get("disable") else None
    if not test:
        return None, None, None
    words = (
        [gaps.opened(w) for w in test]
        if isinstance(test, list)
        else ["CMD-SHELL", gaps.opened(test)]
    )
    if words[0] not in {"CMD", "CMD-SHELL"}:
        return None, None, None
    asked = _PROBED.search(" ".join(words))
    path = (asked[2] or "/") if asked else None
    port = int(asked[1] or 80) if asked else None
    if any(GAP.search(w) for w in words):
        if words[0] == "CMD":
            return None, path, port
        words = [GAP.sub(lambda m: f"${{{m[1]}}}", w) for w in words]
    return [closed(w) for w in words][:60], path, port


def read_compose(facts: Facts, chosen: FileSet) -> tuple[list[Raw], Gaps]:
    folder = directory_of(chosen.files[0])
    gaps = _scope(facts, folder)
    read = _read(facts, chosen.files)
    containers = []
    for name in _wanted(read, chosen.only, facts, gaps):
        spec, (path, line) = read.services[name], read.where[name]
        base = read.bases[name]
        raw = Raw(name, facts.evidence(path, "compose_service", line))
        build = _build(spec.get("build"))
        if build:
            context = inside(base, gaps.settled(build.get("context", ".")) or ".")
            if context is None:
                continue
            raw.context = context
            named = gaps.settled(build.get("dockerfile") or "Dockerfile")
            raw.dockerfile = inside(context, named)
            raw.target = gaps.settled(build.get("target") or "") or None
            for arg, value in _mapping(build.get("args")).items():
                text = gaps.opened(value if value is not None else f"${{{arg}:-}}")
                if text and not GAP.search(text):
                    raw.build_args[arg] = closed(text)
        else:
            raw.image = gaps.settled(spec.get("image") or "") or None
        if raw.image is None and raw.context is None:
            continue
        raw.command, in_command = _words(spec.get("command"), gaps)
        raw.entrypoint, in_entrypoint = _words(spec.get("entrypoint"), gaps)
        files = spec.get("env_file") or []
        for item in files if isinstance(files, list) else [files]:
            named = gaps.settled(item.get("path", "") if isinstance(item, dict) else item)
            if inner := inside(base, named):
                values = _env_file(facts, inner)
                own = gaps.inside(values)
                for key, value in values.items():
                    raw.environment[key] = _own(key, value, own)
        for key, value in _mapping(spec.get("environment")).items():
            if value is None:
                known = gaps.values.get(key, gaps.examples.get(key))
                if known is None:
                    raw.accepts.add(key)
                else:
                    raw.environment[key] = _own(key, known, gaps)
            else:
                text = str(value).lower() if isinstance(value, bool) else str(value)
                raw.environment[key] = _own(key, text, gaps)
        for key in in_command | in_entrypoint:
            raw.environment.setdefault(key, f"${{{key}}}")
        raw.health, raw.health_path, probed = _health(spec, gaps)
        ports, raw.outside = _ports(spec, gaps)
        raw.published = bool(raw.outside)
        if probed and probed not in ports:
            ports.append(probed)
        raw.ports = {port: port for port in ports}
        raw.after = {
            n: str(how.get("condition", "service_started"))
            if isinstance(how, dict)
            else "service_started"
            for n, how in _mapping(spec.get("depends_on")).items()
        }
        raw.mounts = _mounts(facts, base, spec, gaps)
        raw.memory_mb = _memory(spec, gaps)
        raw.ends = spec.get("restart") in {False, "no", "on-failure"} or "restart" not in spec
        raw.aliases = {gaps.settled(spec[k]) for k in ("container_name", "hostname") if spec.get(k)}
        networks = spec.get("networks")
        for network in networks.values() if isinstance(networks, dict) else []:
            raw.aliases |= {str(a) for a in (network or {}).get("aliases") or []}
        containers.append(raw)
    return containers, gaps


def _own(name: str, value: str, gaps: Gaps) -> str:
    """A value of an environment. One that is a secret itself becomes a gap with its name."""
    text = gaps.opened(value)
    connection = "://" in text or re.search(r"(?i)\b(host|server|data source)=", text)
    if text and "${" not in text and not connection and is_secret(name, text):
        gaps.literal.setdefault(text, name)
        gaps.with_default.add(gaps.literal[text])
        return f"${{{gaps.literal[text]}}}"
    return closed(text)
