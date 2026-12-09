"""Tests for snapshot skip-reason categorization and AnalysisMeta propagation."""

from __future__ import annotations

from cloudpilot_ai.analysis.snapshot import take_snapshot
from cloudpilot_ai.errors import Budget

from tests.fakes import MemoryRepo


def test_snapshot_tracks_all_three_skip_reasons() -> None:
    repo = MemoryRepo(
        {
            "app.py": "from fastapi import FastAPI\napp = FastAPI()\n",
            "Dockerfile": "FROM python:3.12-slim\nEXPOSE 8000\n",
            # 1. binary_or_generated
            "node_modules/pkg/index.js": "module.exports = 1\n",
            "logo.png": "fakepngbytes",
            # 2. low_signal (not in READ_PRIORITY, e.g. LICENSE / docs / txt)
            "LICENSE": "MIT License\n",
            "docs/guide.txt": "documentation text\n",
            # 3. budget_or_unreadable (exceeds max_files=2)
            "requirements.txt": "fastapi\n",
        }
    )
    snap = take_snapshot(repo, budget=Budget(seconds=10), max_files=2, max_total_bytes=100_000)
    assert snap.skipped == sum(snap.skip_reasons.values())
    assert snap.skip_reasons.get("binary_or_generated", 0) == 2
    assert snap.skip_reasons.get("low_signal", 0) >= 1
    assert snap.skip_reasons.get("budget_or_unreadable", 0) >= 1
    assert "logo.png" in snap.skipped_samples.get("binary_or_generated", [])
