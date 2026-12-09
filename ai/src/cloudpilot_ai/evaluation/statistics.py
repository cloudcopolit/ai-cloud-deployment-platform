"""Statistical summaries, paired significance tests, sensitivity, and selective trade-offs."""

from __future__ import annotations

import math
import statistics as stats
from collections import defaultdict
from collections.abc import Callable, Sequence
from typing import TypeVar

from pydantic import Field

from cloudpilot_ai.evaluation.schemas import StrictEvalModel

T = TypeVar("T")

# Two-sided 95% Student-t critical values for df = 1..29 (for df >= 30, 1.96 is used).
_T_CRIT_95: dict[int, float] = {
    1: 12.706,
    2: 4.303,
    3: 3.182,
    4: 2.776,
    5: 2.571,
    6: 2.447,
    7: 2.365,
    8: 2.306,
    9: 2.262,
    10: 2.228,
    11: 2.201,
    12: 2.179,
    13: 2.160,
    14: 2.145,
    15: 2.131,
    16: 2.120,
    17: 2.110,
    18: 2.101,
    19: 2.093,
    20: 2.086,
    21: 2.080,
    22: 2.074,
    23: 2.069,
    24: 2.064,
    25: 2.060,
    26: 2.056,
    27: 2.052,
    28: 2.048,
    29: 2.045,
}


class MetricSummary(StrictEvalModel):
    n: int = Field(ge=0)
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    ci_95_low: float | None = None
    ci_95_high: float | None = None
    min_value: float | None = None
    max_value: float | None = None
    small_sample_warning: str | None = None


class PairedComparison(StrictEvalModel):
    n: int = Field(ge=0)
    baseline_mean: float | None = None
    proposed_mean: float | None = None
    mean_difference: float | None = None
    cohens_d: float | None = None
    sign_test_p_value: float | None = None
    significant_at_0_05: bool = False
    small_sample_warning: str | None = None


class SensitivityResult(StrictEvalModel):
    n_full: int
    n_trimmed: int
    full_mean: float | None
    trimmed_mean: float | None
    mean_shift: float | None
    full_median: float | None
    trimmed_median: float | None


class ArmSample(StrictEvalModel):
    repository: str
    correct: bool
    ambiguous: bool = False
    unresolved: bool = False
    llm_calls: int = Field(default=0, ge=0)
    tokens: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    cost_usd: float = Field(default=0.0, ge=0.0)


class TradeoffPoint(StrictEvalModel):
    arm: str
    accuracy: float
    mean_llm_calls: float
    mean_tokens: float
    mean_latency_ms: float
    mean_cost_usd: float


class SelectiveTradeoffReport(StrictEvalModel):
    sample_size: int
    llm_calls_avoided: int
    llm_call_reduction_pct: float
    token_reduction_pct: float
    latency_reduction_pct: float
    cost_reduction_pct: float
    accuracy_det_only: float
    accuracy_selective: float
    accuracy_always_llm: float
    accuracy_delta_vs_det: float
    accuracy_delta_vs_always: float
    unresolved_cases: int
    ambiguous_cases: int
    deterministic_only_failures: list[str] = Field(default_factory=list)
    tradeoff_curve: list[TradeoffPoint] = Field(default_factory=list)


def _t_critical_95(df: int) -> float:
    if df <= 0:
        return 0.0
    return _T_CRIT_95.get(df, 1.96)


def summarize_metric(values: Sequence[float]) -> MetricSummary:
    """Compute sample size, mean, median, std, 95% CI, and explicit small-sample warnings."""
    n = len(values)
    if n == 0:
        return MetricSummary(n=0, small_sample_warning="Empty sample (n=0); no statistics valid.")
    nums = [float(v) for v in values]
    mean_v = stats.fmean(nums)
    median_v = stats.median(nums)
    min_v = min(nums)
    max_v = max(nums)
    if n == 1:
        return MetricSummary(
            n=1,
            mean=round(mean_v, 6),
            median=round(median_v, 6),
            std=None,
            ci_95_low=None,
            ci_95_high=None,
            min_value=round(min_v, 6),
            max_value=round(max_v, 6),
            small_sample_warning="n=1; variance and confidence interval are undefined.",
        )
    std_v = stats.stdev(nums)
    se = std_v / math.sqrt(n)
    margin = _t_critical_95(n - 1) * se
    warning = (
        f"Small sample (n={n} < 30); 95% CI uses Student-t(df={n - 1}) and has wide uncertainty."
        if n < 30
        else None
    )
    return MetricSummary(
        n=n,
        mean=round(mean_v, 6),
        median=round(median_v, 6),
        std=round(std_v, 6),
        ci_95_low=round(mean_v - margin, 6),
        ci_95_high=round(mean_v + margin, 6),
        min_value=round(min_v, 6),
        max_value=round(max_v, 6),
        small_sample_warning=warning,
    )


def _exact_two_sided_binomial_p(k: int, n: int) -> float:
    """Exact two-sided binomial p-value under p=0.5 (used for sign test and McNemar)."""
    if n <= 0:
        return 1.0
    tail = min(k, n - k)
    prob = sum(math.comb(n, i) for i in range(tail + 1)) / (2**n)
    return min(1.0, 2.0 * prob)


def mcnemar_exact_p(only_baseline_correct: int, only_proposed_correct: int) -> float:
    """Exact two-sided McNemar test p-value for paired binary outcomes."""
    discordant = only_baseline_correct + only_proposed_correct
    if discordant == 0:
        return 1.0
    return round(_exact_two_sided_binomial_p(only_proposed_correct, discordant), 6)


def holm_bonferroni_adjust(p_values: dict[str, float]) -> dict[str, float]:
    """Apply Holm-Bonferroni step-down multiple-comparison adjustment to named p-values."""
    m = len(p_values)
    if m == 0:
        return {}
    ordered = sorted(p_values.items(), key=lambda kv: kv[1])
    adjusted: dict[str, float] = {}
    running_max = 0.0
    for rank, (name, raw_p) in enumerate(ordered):
        adj = min(1.0, max(running_max, raw_p * (m - rank)))
        running_max = adj
        adjusted[name] = round(adj, 6)
    return adjusted


def compare_paired_samples(
    baseline: Sequence[float],
    proposed: Sequence[float],
) -> PairedComparison:
    """Compute paired mean difference, Cohen's d, and exact two-sided sign test p-value."""
    if len(baseline) != len(proposed):
        raise ValueError("Paired comparison requires equal-length baseline and proposed samples.")
    n = len(baseline)
    if n == 0:
        return PairedComparison(n=0, small_sample_warning="Empty paired sample (n=0).")

    b_vals = [float(x) for x in baseline]
    p_vals = [float(x) for x in proposed]
    diffs = [p - b for b, p in zip(b_vals, p_vals, strict=True)]
    mean_diff = stats.fmean(diffs)
    pos = sum(1 for d in diffs if d > 0)
    neg = sum(1 for d in diffs if d < 0)
    non_zero = pos + neg
    p_val = _exact_two_sided_binomial_p(pos, non_zero) if non_zero > 0 else 1.0

    cohens_d: float | None = None
    if n >= 2:
        sd_diff = stats.stdev(diffs)
        cohens_d = round(mean_diff / sd_diff, 6) if sd_diff > 0 else 0.0

    warning = f"Small paired sample (n={n} < 30); statistical power is limited." if n < 30 else None
    return PairedComparison(
        n=n,
        baseline_mean=round(stats.fmean(b_vals), 6),
        proposed_mean=round(stats.fmean(p_vals), 6),
        mean_difference=round(mean_diff, 6),
        cohens_d=cohens_d,
        sign_test_p_value=round(p_val, 6),
        significant_at_0_05=p_val < 0.05,
        small_sample_warning=warning,
    )


def stratify_metric[T](
    items: Sequence[T],
    *,
    category_fn: Callable[[T], str],
    value_fn: Callable[[T], float],
) -> dict[str, MetricSummary]:
    """Compute per-category MetricSummary breakdowns."""
    buckets: dict[str, list[float]] = defaultdict(list)
    for item in items:
        buckets[category_fn(item)].append(float(value_fn(item)))
    return {cat: summarize_metric(vals) for cat, vals in sorted(buckets.items())}


def sensitivity_analysis(values: Sequence[float], *, drop_each_side: int = 1) -> SensitivityResult:
    """Measure sensitivity to outlier repositories by trimming lowest/highest k observations."""
    n = len(values)
    if n == 0:
        return SensitivityResult(
            n_full=0,
            n_trimmed=0,
            full_mean=None,
            trimmed_mean=None,
            mean_shift=None,
            full_median=None,
            trimmed_median=None,
        )
    ordered = sorted(float(v) for v in values)
    full_mean = stats.fmean(ordered)
    full_median = stats.median(ordered)
    trimmed = ordered if n <= 2 * drop_each_side else ordered[drop_each_side : n - drop_each_side]
    t_mean = stats.fmean(trimmed)
    t_median = stats.median(trimmed)
    return SensitivityResult(
        n_full=n,
        n_trimmed=len(trimmed),
        full_mean=round(full_mean, 6),
        trimmed_mean=round(t_mean, 6),
        mean_shift=round(t_mean - full_mean, 6),
        full_median=round(full_median, 6),
        trimmed_median=round(t_median, 6),
    )


def _pct_reduction(always_total: float, selective_total: float) -> float:
    if always_total <= 0:
        return 0.0
    return round(((always_total - selective_total) / always_total) * 100.0, 2)


def analyze_selective_tradeoff(
    det_only: Sequence[ArmSample],
    selective: Sequence[ArmSample],
    always_llm: Sequence[ArmSample],
) -> SelectiveTradeoffReport:
    """Quantify quality vs. resource trade-offs across deterministic, selective, and always-LLM."""
    if not (len(det_only) == len(selective) == len(always_llm)) or len(det_only) == 0:
        raise ValueError("All three arms must have identical non-empty sample counts.")
    n = len(det_only)

    def _point(name: str, samples: Sequence[ArmSample]) -> TradeoffPoint:
        return TradeoffPoint(
            arm=name,
            accuracy=round(sum(1 for s in samples if s.correct) / n, 4),
            mean_llm_calls=round(stats.fmean(s.llm_calls for s in samples), 4),
            mean_tokens=round(stats.fmean(s.tokens for s in samples), 2),
            mean_latency_ms=round(stats.fmean(s.latency_ms for s in samples), 2),
            mean_cost_usd=round(stats.fmean(s.cost_usd for s in samples), 6),
        )

    p_det = _point("deterministic_only", det_only)
    p_sel = _point("selective_llm", selective)
    p_all = _point("always_llm", always_llm)

    always_calls = sum(s.llm_calls for s in always_llm)
    sel_calls = sum(s.llm_calls for s in selective)
    always_tokens = sum(s.tokens for s in always_llm)
    sel_tokens = sum(s.tokens for s in selective)
    always_lat = sum(s.latency_ms for s in always_llm)
    sel_lat = sum(s.latency_ms for s in selective)
    always_cost = sum(s.cost_usd for s in always_llm)
    sel_cost = sum(s.cost_usd for s in selective)

    return SelectiveTradeoffReport(
        sample_size=n,
        llm_calls_avoided=max(0, always_calls - sel_calls),
        llm_call_reduction_pct=_pct_reduction(float(always_calls), float(sel_calls)),
        token_reduction_pct=_pct_reduction(float(always_tokens), float(sel_tokens)),
        latency_reduction_pct=_pct_reduction(always_lat, sel_lat),
        cost_reduction_pct=_pct_reduction(always_cost, sel_cost),
        accuracy_det_only=p_det.accuracy,
        accuracy_selective=p_sel.accuracy,
        accuracy_always_llm=p_all.accuracy,
        accuracy_delta_vs_det=round(p_sel.accuracy - p_det.accuracy, 4),
        accuracy_delta_vs_always=round(p_sel.accuracy - p_all.accuracy, 4),
        unresolved_cases=sum(1 for s in selective if s.unresolved),
        ambiguous_cases=sum(1 for s in selective if s.ambiguous),
        deterministic_only_failures=[s.repository for s in det_only if not s.correct],
        tradeoff_curve=[p_det, p_sel, p_all],
    )
