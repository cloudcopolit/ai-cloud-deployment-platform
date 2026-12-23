"""Refreshes data/python_wheels.json: up to which Python release each version of a popular compiled
package has a ready-made Linux build. Without one, pip compiles from source and usually fails, so
the Dockerfile generator prefers a Python version that every pinned package supports.

    python tools/refresh_python_wheels.py

The file maps a package to change points: ["2.9.10", "3.13"] means "from 2.9.10 on, up to 3.13".
``null`` means there is no upper limit (abi3 or pure Python builds)."""

from __future__ import annotations

import concurrent.futures
import json
import re
from pathlib import Path
from typing import Any

import httpx
from packaging.version import InvalidVersion, Version

OUTPUT = (
    Path(__file__).resolve().parents[1]
    / "src/cloudpilot_ai/deployment/dockerfile/data/python_wheels.json"
)
COMPILED = [
    "aiohttp",
    "argon2-cffi-bindings",
    "asyncpg",
    "bcrypt",
    "brotli",
    "cffi",
    "confluent-kafka",
    "contourpy",
    "cryptography",
    "cython",
    "duckdb",
    "faiss-cpu",
    "fiona",
    "frozenlist",
    "gevent",
    "greenlet",
    "grpcio",
    "grpcio-tools",
    "h5py",
    "hiredis",
    "httptools",
    "kiwisolver",
    "lightgbm",
    "llvmlite",
    "lxml",
    "matplotlib",
    "msgpack",
    "multidict",
    "numba",
    "numpy",
    "onnxruntime",
    "opencv-python",
    "opencv-python-headless",
    "orjson",
    "pandas",
    "pillow",
    "polars",
    "propcache",
    "protobuf",
    "psutil",
    "psycopg-binary",
    "psycopg2-binary",
    "pyarrow",
    "pydantic-core",
    "pynacl",
    "pyyaml",
    "pyzmq",
    "rapidfuzz",
    "regex",
    "safetensors",
    "scikit-learn",
    "scipy",
    "sentencepiece",
    "shapely",
    "spacy",
    "statsmodels",
    "tensorflow",
    "thinc",
    "tiktoken",
    "tokenizers",
    "torch",
    "torchvision",
    "ujson",
    "uvloop",
    "xgboost",
    "yarl",
    "zstandard",
]
# Pure Python packages that pin one exact version of a compiled one.
PINS_COMPILED = {"pydantic": "pydantic-core"}
# Same source as a compiled package, published without builds.
SAME_AS = {"psycopg2": "psycopg2-binary"}
# Python releases are documented per version, and older versions break on newer Python.
CLASSIFIED = ("django",)

Points = list[list[str | None]]


def get(client: httpx.Client, path: str) -> dict[str, Any]:
    body: dict[str, Any] = (
        client.get(f"https://pypi.org/pypi/{path}/json").raise_for_status().json()
    )
    return body


def stable(releases: dict[str, Any]) -> list[Version]:
    found = []
    for text, files in releases.items():
        try:
            version = Version(text)
        except InvalidVersion:
            continue
        if files and not version.is_prerelease and not all(f.get("yanked") for f in files):
            found.append(version)
    return sorted(found)


def wheel_limit(files: list[dict[str, Any]]) -> tuple[bool, str | None]:
    """(has Linux builds, newest CPython minor release they cover or None for "all")."""
    minors = []
    for file in files:
        name = str(file["filename"])
        if not name.endswith(".whl"):
            continue
        python, abi, platform = name.removesuffix(".whl").rsplit("-", 3)[-3:]
        if platform != "any" and not re.search(r"linux.*x86_64", platform):
            continue
        if "abi3" in abi or python.startswith("py3") or python == "py2.py3":
            return True, None
        minors += [int(m) for m in re.findall(r"cp3(\d+)(?!\d)", python)]
    return bool(minors), f"3.{max(minors)}" if minors else None


def compress(limits: list[tuple[str, str | None]]) -> Points:
    points: Points = []
    for version, limit in limits:
        if not points or points[-1][1] != limit:
            points.append([version, limit])
    return points


def compiled(client: httpx.Client, package: str) -> Points:
    releases = get(client, package)["releases"]
    limits = []
    for version in stable(releases):
        found, limit = wheel_limit(releases.get(str(version)) or releases.get(version.public) or [])
        if found:
            limits.append((str(version), limit))
    return compress(limits)


def lookup(points: Points, version: str) -> str | None:
    limit: str | None = None
    for start, value in points:
        if Version(str(start)) <= Version(version):
            limit = value
    return limit


def through_pin(client: httpx.Client, package: str, target: str, points: Points) -> Points:
    limits = []
    for version in stable(get(client, package)["releases"]):
        for requirement in get(client, f"{package}/{version}")["info"]["requires_dist"] or []:
            match = re.match(rf"{target}\s*\(?==\s*([\d.]+)", requirement.replace("_", "-"))
            if match:
                limits.append((str(version), lookup(points, match.group(1))))
    return compress(limits)


def classified(client: httpx.Client, package: str) -> Points:
    limits: list[tuple[str, str | None]] = []
    for version in stable(get(client, package)["releases"]):
        classifiers = get(client, f"{package}/{version}")["info"]["classifiers"] or []
        minors = [int(m) for c in classifiers for m in re.findall(r"Python :: 3\.(\d+)$", c)]
        if minors:
            limits.append((str(version), f"3.{max(minors)}"))
    newest = limits[-1][1]  # the current release gets support for new Python releases in patches
    return compress([(v, None if limit == newest else limit) for v, limit in limits])


def main() -> None:
    transport = httpx.HTTPTransport(retries=3)
    with (
        httpx.Client(timeout=60, transport=transport) as client,
        concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool,
    ):
        table = dict(zip(COMPILED, pool.map(lambda p: compiled(client, p), COMPILED), strict=True))
        for package, target in PINS_COMPILED.items():
            table[package] = through_pin(client, package, target, table[target])
        for package in CLASSIFIED:
            table[package] = classified(client, package)
    for package, target in SAME_AS.items():
        table[package] = table[target]
    lines = [f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(table.items())]
    OUTPUT.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")


if __name__ == "__main__":
    main()
