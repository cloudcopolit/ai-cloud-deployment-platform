"""Refresh the catalog of runtimes and base images the Dockerfile generator may use.

    python ai/tools/refresh_base_images.py            rewrite the catalog
    python ai/tools/refresh_base_images.py --print    also print it between markers (CI logs)

Reads support dates from endoflife.date's repository and image digests from the registries,
with anonymous pulls only. The generator never touches the network: it reads this catalog.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import yaml

CATALOG = (
    Path(__file__).resolve().parents[1]
    / "src/cloudpilot_ai/deployment/dockerfile/data/catalog.json"
)
EOL_SOURCE = "https://raw.githubusercontent.com/endoflife-date/endoflife.date/master/products"

# runtime -> (endoflife product, minimum age in days of a release before it becomes the default)
RUNTIMES = {
    "node": ("nodejs", 180),
    "python": ("python", 540),
    "go": ("go", 90),
    "java": ("eclipse-temurin", 180),
    "ruby": ("ruby", 180),
    "php": ("php", 360),
    "dotnet": ("dotnet", 0),
    "rust": ("rust", 0),
}
# runtime -> image templates per role; {c} is the release cycle
RUNTIME_IMAGES = {
    "node": {
        "build": "public.ecr.aws/docker/library/node:{c}-trixie",
        "runtime": "public.ecr.aws/docker/library/node:{c}-trixie-slim",
    },
    "python": {
        "build": "public.ecr.aws/docker/library/python:{c}-trixie",
        "runtime": "public.ecr.aws/docker/library/python:{c}-slim-trixie",
    },
    "go": {"build": "public.ecr.aws/docker/library/golang:{c}-trixie"},
    "java": {
        "build": "public.ecr.aws/docker/library/eclipse-temurin:{c}-jdk-noble",
        "runtime": "public.ecr.aws/docker/library/eclipse-temurin:{c}-jre-noble",
        "maven": "public.ecr.aws/docker/library/maven:3-eclipse-temurin-{c}-noble",
        "gradle": "public.ecr.aws/docker/library/gradle:jdk{c}-noble",
    },
    "ruby": {
        "build": "public.ecr.aws/docker/library/ruby:{c}-trixie",
        "runtime": "public.ecr.aws/docker/library/ruby:{c}-slim-trixie",
    },
    "php": {"build": "public.ecr.aws/docker/library/php:{c}-apache-trixie"},
    "dotnet": {
        "build": "mcr.microsoft.com/dotnet/sdk:{c}.0-noble",
        "runtime": "mcr.microsoft.com/dotnet/aspnet:{c}.0-noble",
    },
    "rust": {"build": "public.ecr.aws/docker/library/rust:{c}-trixie"},
}
# built and run on one image, or run as one file on a shared image
ONE_IMAGE = {"go", "php", "rust"}
SHARED_IMAGES = {
    "static": "public.ecr.aws/nginx/nginx-unprivileged:stable-trixie",
    "distroless-static": "gcr.io/distroless/static-debian13:nonroot",
    "debian-slim": "public.ecr.aws/docker/library/debian:trixie-slim",
    "composer": "public.ecr.aws/docker/library/composer:2",
    # what CloudPilot runs next to an application on a customer's own server
    "server-proxy": "public.ecr.aws/docker/library/caddy:2-alpine",
    "server-postgres": "public.ecr.aws/docker/library/postgres:17-trixie",
    "server-mysql": "public.ecr.aws/docker/library/mysql:8.4",
    "server-cache": "public.ecr.aws/valkey/valkey:8-trixie",
}
REQUIRED_PLATFORMS = {"linux/amd64", "linux/arm64"}
MANIFEST_TYPES = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    ]
)


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def supported_cycles(releases: list[dict[str, Any]], today: date) -> dict[str, dict[str, Any]]:
    """Released cycles that still get security fixes, keyed by cycle."""
    cycles: dict[str, dict[str, Any]] = {}
    for release in releases:
        released, eol = _as_date(release.get("releaseDate")), release.get("eol")
        if released is None or released > today:
            continue
        if eol is True or ((eol_date := _as_date(eol)) and eol_date <= today):
            continue
        lts = release.get("lts")
        lts_date = _as_date(lts)
        cycles[str(release["releaseCycle"])] = {
            "released": released.isoformat(),
            "eol": eol_date.isoformat() if (eol_date := _as_date(eol)) else None,
            "lts": lts is True or bool(lts_date and lts_date <= today),
            "latest": str(release.get("latest", "")),
        }
    return cycles


def default_cycle(cycles: dict[str, dict[str, Any]], today: date, min_age_days: int) -> str:
    """Newest LTS cycle (newest cycle when the runtime has no LTS) that has had time to settle."""
    pool = {c: v for c, v in cycles.items() if v["lts"]} or cycles
    settled = [
        c
        for c, v in pool.items()
        if date.fromisoformat(v["released"]) <= today - timedelta(days=min_age_days)
    ]
    return max(settled or pool, key=lambda c: [int(x) for x in re.findall(r"\d+", c)])


def _token(client: httpx.Client, challenge: str) -> str:
    fields = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
    realm = fields.pop("realm")
    response = client.get(realm, params=fields)
    response.raise_for_status()
    body = response.json()
    return str(body.get("token") or body.get("access_token"))


# Images are pulled from Amazon ECR Public: Docker Hub limits anonymous pulls, which breaks builds
# in customers' accounts. The copy of an official image is trusted only when Docker Hub knows the
# same digest. public.ecr.aws/nginx belongs to NGINX itself, which builds for each registry.
ORIGIN = {"public.ecr.aws/docker/library/": "docker.io/library/"}


def published_by_origin(client: httpx.Client, reference: str, digest: str) -> bool:
    for copy, origin in ORIGIN.items():
        if reference.startswith(copy):
            repository = reference.replace(copy, origin, 1).rsplit(":", 1)[0]
            return resolve(client, f"{repository}@{digest}") is not None
    return True


def resolve(client: httpx.Client, reference: str) -> dict[str, Any] | None:
    """Digest and platforms of one tag or digest, or None when it does not exist."""
    registry, rest = reference.split("/", 1)
    repository, tag = rest.split("@") if "@" in rest else rest.rsplit(":", 1)
    host = "registry-1.docker.io" if registry == "docker.io" else registry
    url = f"https://{host}/v2/{repository}/manifests/{tag}"
    headers = {"Accept": MANIFEST_TYPES}
    for attempt in range(8):
        response = client.get(url, headers=headers)
        if response.status_code == 401:
            token = _token(client, response.headers["www-authenticate"])
            headers["Authorization"] = f"Bearer {token}"
        elif response.status_code == 429:
            time.sleep(2 + attempt * 2)  # anonymous callers get about one request a second
        else:
            break
    if response.status_code == 404:
        return None
    response.raise_for_status()
    platforms = sorted(
        f"{m['platform']['os']}/{m['platform']['architecture']}"
        for m in response.json().get("manifests", [])
        if m.get("platform", {}).get("os") == "linux"
    )
    return {
        "digest": f"sha256:{hashlib.sha256(response.content).hexdigest()}",
        "platforms": sorted(set(platforms)),
    }


def patch_tags(client: httpx.Client, repository: str) -> set[str]:
    """Every tag of a Docker Hub repository."""
    url: str | None = f"https://registry-1.docker.io/v2/{repository}/tags/list?n=1000"
    headers: dict[str, str] = {}
    tags: set[str] = set()
    while url:
        response = client.get(url, headers=headers)
        if response.status_code == 401:
            token = _token(client, response.headers["www-authenticate"])
            headers["Authorization"] = f"Bearer {token}"
            continue
        response.raise_for_status()
        tags |= set(response.json()["tags"])
        following = response.links.get("next", {}).get("url")
        url = str(response.url.join(following)) if following else None
    return tags


def build_catalog(client: httpx.Client, today: date) -> dict[str, Any]:
    runtimes: dict[str, Any] = {}
    images: dict[str, Any] = {}

    def add(reference: str) -> bool:
        found = resolve(client, reference)
        if found is None:
            return False
        if not set(found["platforms"]) >= REQUIRED_PLATFORMS:
            print(f"skip {reference}: platforms {found['platforms']}", file=sys.stderr)
            return False
        if not published_by_origin(client, reference, found["digest"]):
            raise SystemExit(f"{reference}: the publisher does not know {found['digest']}")
        images[reference] = found
        return True

    for runtime, (product, min_age) in RUNTIMES.items():
        text = client.get(f"{EOL_SOURCE}/{product}.md").raise_for_status().text
        releases = yaml.safe_load(text.split("---")[1])["releases"]
        cycles = supported_cycles(releases, today)
        kept: dict[str, Any] = {}
        for cycle, info in cycles.items():
            roles = {
                role: template.format(c=cycle)
                for role, template in RUNTIME_IMAGES[runtime].items()
                if add(template.format(c=cycle))
            }
            if "build" in roles and ("runtime" in roles or runtime in ONE_IMAGE):
                kept[cycle] = {**info, "images": roles}
        if runtime == "ruby":  # Bundler refuses to run on another patch release
            tags = patch_tags(client, "library/ruby")
            for cycle, entry in kept.items():
                entry["patches"] = {}
                for tag in sorted(t for t in tags if re.fullmatch(rf"{cycle}\.\d+-trixie", t)):
                    version = tag.removesuffix("-trixie")
                    pair = {
                        "build": f"public.ecr.aws/docker/library/ruby:{version}-trixie",
                        "runtime": f"public.ecr.aws/docker/library/ruby:{version}-slim-trixie",
                    }
                    if version != entry["latest"] and all(add(r) for r in pair.values()):
                        entry["patches"][version] = pair
        runtimes[runtime] = {"default": default_cycle(kept, today, min_age), "cycles": kept}
    shared = {name: ref for name, ref in SHARED_IMAGES.items() if add(ref)}
    missing = set(SHARED_IMAGES) - set(shared)
    if missing:
        raise SystemExit(f"shared images not found: {sorted(missing)}")
    return {
        "schema_version": 1,
        "generated_on": today.isoformat(),
        "sources": [EOL_SOURCE, "registry manifests"],
        "runtimes": runtimes,
        "shared": shared,
        "images": dict(sorted(images.items())),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--print", action="store_true", dest="echo")
    args = parser.parse_args()
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        catalog = build_catalog(client, datetime.now(UTC).date())
    text = json.dumps(catalog, indent=2) + "\n"
    CATALOG.parent.mkdir(parents=True, exist_ok=True)
    CATALOG.write_text(text, encoding="utf-8")
    if args.echo:
        print("CATALOG_BEGIN")
        print(json.dumps(catalog, separators=(",", ":")))
        print("CATALOG_END")
    print(f"{len(catalog['images'])} images", file=sys.stderr)


if __name__ == "__main__":
    main()
