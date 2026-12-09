"""Benchmark metadata schema, generalization matrix, and data-leakage / overlap auditing."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import Field

from cloudpilot_ai.evaluation.schemas import StrictEvalModel, SupportLevel

GENERALIZATION_CATEGORIES: tuple[str, ...] = (
    "monorepo",
    "multi_service",
    "private_repo",
    "serverless",
    "event_driven",
    "kubernetes_eks",
    "multi_database",
    "multi_region",
    "existing_infra",
    "non_aws",
    "unsupported_framework",
)


class BenchmarkRepoEntry(StrictEvalModel):
    repository: str
    commit_sha: str = Field(pattern=r"^[0-9a-f]{7,40}$")
    primary_language: str
    frameworks: list[str] = Field(default_factory=list)
    infra_types: list[str] = Field(default_factory=list)
    difficulty: Literal["simple", "moderate", "complex", "ambiguous", "unsupported"]
    support_level: SupportLevel
    generalization_tags: list[str] = Field(default_factory=list)
    notes: str = ""


class GeneralizationEntry(StrictEvalModel):
    category: str
    support_level: SupportLevel
    rationale: str
    example_repositories: list[str] = Field(default_factory=list)


class BenchmarkMetadata(StrictEvalModel):
    benchmark_version: str
    created_date: str
    inclusion_criteria: list[str] = Field(min_length=1)
    exclusion_criteria: list[str] = Field(min_length=1)
    ambiguous_case_policy: str
    unsupported_repo_policy: str
    limitations: list[str] = Field(min_length=1)
    repositories: list[BenchmarkRepoEntry] = Field(min_length=1)
    generalization_matrix: list[GeneralizationEntry] = Field(default_factory=list)


class LeakageFinding(StrictEvalModel):
    repository: str
    file_path: str
    matched_token: str
    source_kind: Literal["prompt_or_code", "policy_corpus"]


class BenchmarkIntegrityReport(StrictEvalModel):
    valid: bool
    repository_count: int
    language_distribution: dict[str, int]
    framework_distribution: dict[str, int]
    infra_type_distribution: dict[str, int]
    difficulty_distribution: dict[str, int]
    support_level_distribution: dict[str, int]
    missing_generalization_categories: list[str] = Field(default_factory=list)
    leakage_findings: list[LeakageFinding] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


def audit_benchmark_integrity(
    metadata: BenchmarkMetadata,
    *,
    prompt_and_code_paths: list[Path] | None = None,
    policy_corpus_paths: list[Path] | None = None,
) -> BenchmarkIntegrityReport:
    """Validate benchmark metadata distributions, generalization coverage, and leakage overlap."""
    issues: list[str] = []
    seen_repos: set[str] = set()
    lang_counts: Counter[str] = Counter()
    fw_counts: Counter[str] = Counter()
    infra_counts: Counter[str] = Counter()
    diff_counts: Counter[str] = Counter()
    support_counts: Counter[str] = Counter()

    for repo in metadata.repositories:
        if repo.repository in seen_repos:
            issues.append(f"Duplicate repository entry: {repo.repository}")
        seen_repos.add(repo.repository)
        lang_counts[repo.primary_language] += 1
        for fw in repo.frameworks:
            fw_counts[fw] += 1
        for infra in repo.infra_types:
            infra_counts[infra] += 1
        diff_counts[repo.difficulty] += 1
        support_counts[repo.support_level.value] += 1

    covered_cats = {g.category for g in metadata.generalization_matrix}
    missing_cats = [c for c in GENERALIZATION_CATEGORIES if c not in covered_cats]
    if missing_cats:
        issues.append(f"Missing generalization matrix categories: {', '.join(missing_cats)}")

    leakage: list[LeakageFinding] = []
    repo_patterns = [
        (r.repository, re.compile(re.escape(r.repository), re.IGNORECASE))
        for r in metadata.repositories
    ]

    def _scan(paths: list[Path], kind: Literal["prompt_or_code", "policy_corpus"]) -> None:
        for p in paths:
            if not p.exists() or not p.is_file():
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for repo_name, pat in repo_patterns:
                if pat.search(text):
                    leakage.append(
                        LeakageFinding(
                            repository=repo_name,
                            file_path=str(p),
                            matched_token=repo_name,
                            source_kind=kind,
                        )
                    )

    if prompt_and_code_paths:
        _scan(prompt_and_code_paths, "prompt_or_code")
    if policy_corpus_paths:
        _scan(policy_corpus_paths, "policy_corpus")

    return BenchmarkIntegrityReport(
        valid=not issues,
        repository_count=len(metadata.repositories),
        language_distribution=dict(sorted(lang_counts.items())),
        framework_distribution=dict(sorted(fw_counts.items())),
        infra_type_distribution=dict(sorted(infra_counts.items())),
        difficulty_distribution=dict(sorted(diff_counts.items())),
        support_level_distribution=dict(sorted(support_counts.items())),
        missing_generalization_categories=missing_cats,
        leakage_findings=leakage,
        issues=issues,
    )
