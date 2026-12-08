"""Reproducible human evaluation schema, inter-rater agreement, and export utilities.

Never fabricates participant responses: empty sessions are explicitly marked
`status='uncollected_no_participants'`.
"""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Literal

from pydantic import Field

from cloudpilot_ai.evaluation.schemas import StrictEvalModel
from cloudpilot_ai.evaluation.statistics import MetricSummary, summarize_metric

LIKERT_DIMENSIONS: tuple[str, ...] = (
    "correctness",
    "usefulness",
    "clarity",
    "trustworthiness",
    "actionability",
    "citation_quality",
    "deployment_readiness",
)


class HumanRatingItem(StrictEvalModel):
    """One blinded evaluation rating submitted by an experienced cloud engineer."""

    task_id: str
    repository_code: str  # anonymized repository identifier
    blinded_arm_code: str  # e.g. ARM_X / ARM_Y (unblinded only after scoring)
    rater_id: str  # anonymized rater identifier
    experience_years: int = Field(ge=0, le=60)
    correctness: int = Field(ge=1, le=5)
    usefulness: int = Field(ge=1, le=5)
    clarity: int = Field(ge=1, le=5)
    trustworthiness: int = Field(ge=1, le=5)
    actionability: int = Field(ge=1, le=5)
    citation_quality: int = Field(ge=1, le=5)
    deployment_readiness: int = Field(ge=1, le=5)
    time_to_review_seconds: float = Field(gt=0.0)
    willing_to_approve: bool
    free_text_feedback: str = Field(default="", max_length=2000)


class HumanEvaluationSession(StrictEvalModel):
    protocol_version: str = "1.0"
    protocol_doc: str = "docs/research/HUMAN_EVALUATION_PROTOCOL.md"
    blinded: bool = True
    min_experience_years: int = 3
    ratings: list[HumanRatingItem] = Field(default_factory=list)


class HumanEvaluationSummary(StrictEvalModel):
    status: Literal["uncollected_no_participants", "completed"]
    total_ratings: int = Field(ge=0)
    unique_raters: int = Field(ge=0)
    unique_tasks: int = Field(ge=0)
    approval_rate: float | None = None
    review_time_seconds: MetricSummary | None = None
    dimension_summaries: dict[str, MetricSummary] = Field(default_factory=dict)
    inter_rater_alpha_ordinal: dict[str, float | None] = Field(default_factory=dict)


def compute_cohens_kappa(rater_a: Sequence[int | bool], rater_b: Sequence[int | bool]) -> float:
    """Compute exact Cohen's kappa between two raters on paired categorical ratings."""
    if len(rater_a) != len(rater_b) or len(rater_a) == 0:
        raise ValueError("Cohen's kappa requires equal-length non-empty rating sequences.")
    n = len(rater_a)
    po = sum(1 for a, b in zip(rater_a, rater_b, strict=True) if a == b) / n
    ca = Counter(rater_a)
    cb = Counter(rater_b)
    categories = set(ca) | set(cb)
    pe = sum((ca[c] / n) * (cb[c] / n) for c in categories)
    if pe >= 1.0:
        return 1.0 if po == 1.0 else 0.0
    return round((po - pe) / (1.0 - pe), 6)


def compute_krippendorffs_alpha_ordinal(
    ratings_by_item: dict[str, list[int]],
) -> float | None:
    """Compute Krippendorff's alpha (ordinal squared distance) for multi-rater Likert data."""
    valid_items = [vals for vals in ratings_by_item.values() if len(vals) >= 2]
    if not valid_items:
        return None
    all_vals = [v for vals in valid_items for v in vals]
    n_total = len(all_vals)
    if n_total < 2:
        return None

    # Observed disagreement Do
    do_num = 0.0
    for vals in valid_items:
        m = len(vals)
        pair_sum = 0.0
        for i in range(m):
            for j in range(m):
                if i != j:
                    pair_sum += (vals[i] - vals[j]) ** 2
        do_num += pair_sum / (m - 1)
    do = do_num / n_total

    # Expected disagreement De
    de_num = 0.0
    for i in range(n_total):
        for j in range(n_total):
            if i != j:
                de_num += (all_vals[i] - all_vals[j]) ** 2
    de = de_num / (n_total * (n_total - 1))
    if de == 0.0:
        return 1.0 if do == 0.0 else 0.0
    return round(1.0 - (do / de), 6)


def summarize_human_evaluation(session: HumanEvaluationSession) -> HumanEvaluationSummary:
    """Summarize human evaluation ratings; never fabricates results when no ratings exist."""
    if not session.ratings:
        return HumanEvaluationSummary(
            status="uncollected_no_participants",
            total_ratings=0,
            unique_raters=0,
            unique_tasks=0,
        )

    raters = {r.rater_id for r in session.ratings}
    tasks = {r.task_id for r in session.ratings}
    approval_rate = round(
        sum(1 for r in session.ratings if r.willing_to_approve) / len(session.ratings), 4
    )
    time_summary = summarize_metric([r.time_to_review_seconds for r in session.ratings])

    dim_summaries: dict[str, MetricSummary] = {}
    alphas: dict[str, float | None] = {}
    for dim in LIKERT_DIMENSIONS:
        vals = [int(getattr(r, dim)) for r in session.ratings]
        dim_summaries[dim] = summarize_metric(vals)
        by_task: dict[str, list[int]] = defaultdict(list)
        for r in session.ratings:
            by_task[f"{r.task_id}:{r.blinded_arm_code}"].append(int(getattr(r, dim)))
        alphas[dim] = compute_krippendorffs_alpha_ordinal(by_task)

    return HumanEvaluationSummary(
        status="completed",
        total_ratings=len(session.ratings),
        unique_raters=len(raters),
        unique_tasks=len(tasks),
        approval_rate=approval_rate,
        review_time_seconds=time_summary,
        dimension_summaries=dim_summaries,
        inter_rater_alpha_ordinal=alphas,
    )


def export_human_eval_csv(session: HumanEvaluationSession) -> str:
    """Export human evaluation ratings as deterministic RFC-4180 CSV."""
    buf = io.StringIO()
    fields = [
        "task_id",
        "repository_code",
        "blinded_arm_code",
        "rater_id",
        "experience_years",
        *LIKERT_DIMENSIONS,
        "time_to_review_seconds",
        "willing_to_approve",
        "free_text_feedback",
    ]
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for r in session.ratings:
        writer.writerow(r.model_dump(mode="json"))
    return buf.getvalue()
