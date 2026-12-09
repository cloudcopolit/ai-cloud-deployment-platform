"""Parse publisher documents staged at reviewed commits or PDF digests."""

from __future__ import annotations

import hashlib
import re
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from cloudpilot_ai.contracts import Strict

if TYPE_CHECKING:
    from cloudpilot_ai.aws.policy_rag import PolicyDoc

REPOSITORIES = {
    "networking": "aws/aws-networking-best-practices",
    "graviton": "aws/aws-graviton-getting-started",
}
PDFS = {
    "framework": "wellarchitected/latest/framework/wellarchitected-framework.pdf",
    "ecs": "AmazonECS/latest/developerguide/ecs-dg.pdf",
}
APP_RUNNER_SOURCE = (
    "https://docs.aws.amazon.com/apprunner/latest/dg/apprunner-availability-change.html"
)
CITATION_ID = (
    r"(?:CP\.[A-Z0-9_]+(?:\.[A-Z0-9_]+)+|"
    r"[A-Z]+[0-9]+-BP[0-9]+|[A-Z]{2,10}-[A-Z0-9]{2,10}-[0-9]{2})"
)
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_DEFAULT_TOKENS = re.compile(r"[\w]+|[^\w\s]")


class ChunkProvenance(Strict):
    chunk_id: str
    canonical_url: str
    sha256: str
    retrieved_at: str
    heading_path: tuple[str, ...]
    license_id: str
    commit_sha: str | None = None
    page_range: tuple[int, int] | None = None
    source_lines: tuple[int, int] | None = None
    publisher_policy_id: str | None = None
    cloudpilot_policy_id: str | None = None
    service: str | None = None
    version: str | None = None
    applicability: str | None = None


@dataclass(frozen=True)
class Scope:
    service: str | None = None
    version: str | None = None
    applicability: str | None = None
    cloudpilot_policy_id: str | None = None


@dataclass(frozen=True)
class Block:
    text: str
    heading: tuple[str, ...]
    first: int
    last: int
    atomic: bool = False


def _markdown_blocks(text: str, *, pdf_page: int | None = None) -> Iterable[Block]:
    headings: list[tuple[int, str]] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        heading = _HEADING.match(line)
        if heading:
            level = len(heading[1])
            headings = [(n, title) for n, title in headings if n < level]
            headings.append((level, heading[2]))
            index += 1
            continue
        if not line.strip():
            index += 1
            continue
        start = index
        index += 1
        fence = _FENCE.match(line)
        table = line.lstrip().startswith("|")
        if fence:
            closing = re.compile(r"^\s{0,3}" + fence[1][0] + "{" + str(len(fence[1])) + r",}\s*$")
            while index < len(lines):
                index += 1
                if closing.fullmatch(lines[index - 1]):
                    break
        elif table:
            while index < len(lines) and lines[index].lstrip().startswith("|"):
                index += 1
        else:
            while (
                index < len(lines)
                and lines[index].strip()
                and not _HEADING.match(lines[index])
                and not _FENCE.match(lines[index])
                and not lines[index].lstrip().startswith("|")
            ):
                index += 1
        yield Block(
            "\n".join(lines[start:index]),
            tuple(title for _, title in headings),
            pdf_page or start + 1,
            pdf_page or index,
            bool(fence or table),
        )


def _pack(blocks: Iterable[Block], count: Callable[[str], int]) -> Iterable[list[Block]]:
    pending: list[Block] = []
    for block in blocks:
        if count(block.text) > 700 and not block.atomic:
            # Split only prose, on whitespace so literals remain intact.
            units = re.findall(r"\S+\s*", block.text)
            parts: list[str] = []
            part = ""
            for unit in units:
                if part and count(part + unit) > 700:
                    parts.append(part)
                    part = ""
                part += unit
            if part:
                parts.append(part)
            candidates = [Block(p.rstrip(), block.heading, block.first, block.last) for p in parts]
        else:
            candidates = [block]
        for candidate in candidates:
            if pending and (
                candidate.heading != pending[0].heading
                or count("\n\n".join(b.text for b in [*pending, candidate])) > 700
            ):
                yield pending
                pending = []
            pending.append(candidate)
    if pending:
        yield pending


def _documents(
    data: bytes,
    blocks: Iterable[Block],
    *,
    url: str,
    retrieved_at: str,
    scope: Scope,
    commit_sha: str | None = None,
    pdf: bool = False,
    license_id: str = "CC-BY-SA-4.0",
    count_tokens: Callable[[str], int] | None = None,
) -> Iterable[PolicyDoc]:
    from cloudpilot_ai.aws.policy_rag import PolicyDoc

    observed = datetime.fromisoformat(retrieved_at)
    if observed.utcoffset() is None:
        raise ValueError("retrieved_at must include a timezone")
    if scope.cloudpilot_policy_id and not (
        scope.cloudpilot_policy_id.startswith("CP.")
        and re.fullmatch(CITATION_ID, scope.cloudpilot_policy_id)
        and not scope.cloudpilot_policy_id.startswith("CP.CHUNK.")
    ):
        raise ValueError("Invalid CloudPilot policy ID")
    sha = hashlib.sha256(data).hexdigest()
    counter = count_tokens or (lambda text: len(_DEFAULT_TOKENS.findall(text)))
    for ordinal, group in enumerate(_pack(blocks, counter)):
        first, last = group[0].first, group[-1].last
        body = "\n\n".join(block.text for block in group)
        heading = group[0].heading
        title = heading[-1] if heading else PurePosixPath(url).name
        match = re.match(r"([A-Z]+[0-9]+-BP[0-9]+)\b", title)
        chunk_hash = (
            hashlib.sha256(f"{url}\0{sha}\0{ordinal}\0{first}\0{last}\0{body}".encode())
            .hexdigest()
            .upper()
        )
        chunk_id = f"CP.CHUNK.{chunk_hash}"
        yield PolicyDoc(
            policy_id=chunk_id,
            pillar="AWS documentation",
            title=title,
            tags=[scope.service] if scope.service else [],
            guidance=body,
            source_ref=url,
            provenance=ChunkProvenance(
                chunk_id=chunk_id,
                canonical_url=url,
                commit_sha=commit_sha,
                sha256=sha,
                retrieved_at=retrieved_at,
                heading_path=heading or (title,),
                page_range=(first, last) if pdf else None,
                source_lines=None if pdf else (first, last),
                license_id=license_id,
                publisher_policy_id=match[1] if match else None,
                cloudpilot_policy_id=scope.cloudpilot_policy_id,
                service=scope.service,
                version=scope.version,
                applicability=scope.applicability,
            ),
        )


_DEFAULT_SCOPE = Scope()


def ingest_markdown(
    source: str,
    path: str,
    data: bytes,
    *,
    commit_sha: str,
    retrieved_at: str,
    scope: Scope = _DEFAULT_SCOPE,
    count_tokens: Callable[[str], int] | None = None,
) -> tuple[PolicyDoc, ...]:
    """Accept bytes read from git show at the supplied full commit."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit_sha):
        raise ValueError("A full Git commit SHA is required")
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*\.md", path):
        raise ValueError("Expected a repository-relative Markdown path")
    if any(part in {".", ".."} for part in path.split("/")):
        raise ValueError("Relative traversal is forbidden")
    if source not in REPOSITORIES or (source == "networking" and not path.startswith("content/")):
        raise ValueError("Path is outside the allowlisted documentation sources")
    return tuple(
        _documents(
            data,
            _markdown_blocks(data.decode("utf-8")),
            url=f"https://github.com/{REPOSITORIES[source]}/blob/{commit_sha}/{path}",
            commit_sha=commit_sha,
            retrieved_at=retrieved_at,
            scope=scope,
            license_id="MIT-0" if source == "networking" else "CC-BY-SA-4.0",
            count_tokens=count_tokens,
        )
    )


def ingest_pdf(
    source: str,
    data: bytes,
    *,
    expected_sha256: str,
    retrieved_at: str,
    scope: Scope = _DEFAULT_SCOPE,
    count_tokens: Callable[[str], int] | None = None,
    page_range: tuple[int, int] | None = None,
) -> tuple[PolicyDoc, ...]:
    """Parse allowlisted born-digital PDFs and cite 1-based physical page numbers."""
    from pypdf import PdfReader

    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError("PDF SHA-256 does not match the approved snapshot")
    url = f"https://docs.aws.amazon.com/pdfs/{PDFS[source]}"
    reader = PdfReader(BytesIO(data))
    first, last = page_range or (1, len(reader.pages))
    if not 1 <= first <= last <= len(reader.pages):
        raise ValueError("PDF page range falls outside the pinned snapshot")

    def pages() -> Iterable[Block]:
        heading: tuple[str, ...] = (PDFS[source].rsplit("/", 1)[-1],)
        for number in range(first, last + 1):
            text = reader.pages[number - 1].extract_text(extraction_mode="layout")
            for block in _markdown_blocks(text, pdf_page=number):
                match = re.match(r"([A-Z]+[0-9]+-BP[0-9]+)\s+[^\n]+", block.text)
                if match:
                    heading = (heading[0], match[0].strip())
                layout = bool(re.search(r"\S {3,}\S", block.text))
                yield Block(block.text, heading, number, number, block.atomic or layout)

    return tuple(
        _documents(
            data,
            pages(),
            url=url,
            retrieved_at=retrieved_at,
            scope=scope,
            pdf=True,
            count_tokens=count_tokens,
        )
    )


def ingest_git_markdown(
    source: str,
    checkout: Path,
    path: str,
    *,
    commit_sha: str,
    retrieved_at: str,
    scope: Scope = _DEFAULT_SCOPE,
    count_tokens: Callable[[str], int] | None = None,
) -> tuple[PolicyDoc, ...]:
    """Read a Markdown blob from a reviewed local checkout without using working-tree bytes."""
    if source not in REPOSITORIES or not re.fullmatch(r"[0-9a-f]{40}", commit_sha):
        raise ValueError("An allowlisted source and full Git commit SHA are required")
    expected = f"https://github.com/{REPOSITORIES[source]}"
    origin = subprocess.run(  # noqa: S603
        ["git", "-C", str(checkout), "remote", "get-url", "origin"],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if origin not in {expected, expected + ".git"}:
        raise ValueError("Git origin differs from the allowlisted source")
    kind = subprocess.run(  # noqa: S603
        ["git", "-C", str(checkout), "cat-file", "-t", commit_sha],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if kind != "commit":
        raise ValueError("Pinned Git object is not a commit")
    data = subprocess.run(  # noqa: S603
        ["git", "-C", str(checkout), "cat-file", "blob", f"{commit_sha}:{path}"],  # noqa: S607
        check=True,
        capture_output=True,
    ).stdout
    return ingest_markdown(
        source,
        path,
        data,
        commit_sha=commit_sha,
        retrieved_at=retrieved_at,
        scope=scope,
        count_tokens=count_tokens,
    )


def app_runner_policy_cards() -> tuple[PolicyDoc, ...]:
    """Reviewed summaries for the dated service-eligibility rule."""
    from cloudpilot_ai.aws.policy_rag import PolicyDoc

    return (
        PolicyDoc(
            policy_id="CP.APPRUNNER.EXISTING_CUSTOMER",
            pillar="Service lifecycle",
            title="App Runner eligibility",
            tags=["apprunner", "container", "migration"],
            guidance="App Runner closed to new customers on April 30, 2026.",
            source_ref=APP_RUNNER_SOURCE,
        ),
        PolicyDoc(
            policy_id="CP.ECS.EXPRESS_ELIGIBILITY",
            pillar="Service lifecycle",
            title="ECS Express Mode alternative",
            tags=["ecs", "ecs_service", "fargate", "container", "apprunner"],
            guidance="Evaluate ECS Express Mode for eligible containerized HTTP workloads.",
            source_ref=APP_RUNNER_SOURCE,
        ),
    )
