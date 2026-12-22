"""The bench's own arithmetic: a number people quote has to mean what it says."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

LIMIT = "toomanyrequests: Data limit exceeded"


@pytest.fixture(scope="module")
def bench() -> ModuleType:
    path = Path(__file__).parents[1] / "eval" / "dockerfile_bench.py"
    spec = importlib.util.spec_from_file_location("dockerfile_bench", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def results(folder: Path, *details: str | None) -> Path:
    for i, detail in enumerate(details):
        service = {"service": "app", "ok": detail is None, "stage": "build", "detail": detail or ""}
        text = json.dumps({"name": f"repo-{i}", "services": [service]})
        (folder / f"{i}.json").write_text(text)
    return folder


def test_a_registry_limit_is_no_result_and_a_broken_build_is(
    bench: ModuleType, tmp_path: Path
) -> None:
    text, rate = bench.summarize(results(tmp_path, None, None, None, LIMIT, "syntax error"))
    assert rate == 0.75
    assert "3 of 4 repositories work" in text
    assert "1 had no result." in text


def test_too_few_results_never_pass_the_gate(bench: ModuleType, tmp_path: Path) -> None:
    _, rate = bench.summarize(results(tmp_path, None, LIMIT, LIMIT))
    assert rate == 0.0
