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


def test_plan_says_what_stops_a_deployment(
    bench: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        bench, "corpus", lambda: {"ready": {}, "asks": {}, "static": {}, "gone": {}}
    )
    app = "from fastapi import FastAPI\napp = FastAPI()\n"
    stores = {"ready": "", "asks": "import sqlite3\nsqlite3.connect('a.db')\n"}
    for name, extra in stores.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "main.py").write_text(app + extra)
        packages = "fastapi==0.115.0\nuvicorn==0.30.0\n"
        (tmp_path / name / "requirements.txt").write_text(packages)
    (tmp_path / "static").mkdir()
    (tmp_path / "static" / "package.json").write_text('{"dependencies": {"react": "18.3.1"}}')
    lines = bench.plan(tmp_path).splitlines()
    assert [line.split()[:2] for line in lines[:3]] == [
        ["yes", "ready"],
        ["asks", "asks"],
        ["no", "static"],
    ]
    assert lines[3] == "1 of 3 without a question, 2 after its answer"


def test_too_few_results_never_pass_the_gate(bench: ModuleType, tmp_path: Path) -> None:
    _, rate = bench.summarize(results(tmp_path, None, LIMIT, LIMIT))
    assert rate == 0.0
