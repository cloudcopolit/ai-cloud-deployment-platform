from types import SimpleNamespace

from eval.run_eval import Totals, score_repo


def make_report(services):
    return SimpleNamespace(
        services=services,
        data_stores=[],
        recommendation=None,
    )


def make_service(path, framework=None, port=None):
    return SimpleNamespace(
        path=path,
        framework=framework,
        port=port,
    )


def test_framework_scoring_detects_frameworks_assigned_to_wrong_services():
    label = {
        "services": [
            {"path": "api", "framework": "FastAPI"},
            {"path": "web", "framework": "Flask"},
        ],
        "data_stores": [],
    }

    report = make_report(
        [
            make_service("api", framework="Flask"),
            make_service("web", framework="FastAPI"),
        ]
    )

    totals = Totals()
    score_repo(report, label, totals)

    assert totals.frameworks.tp == 0
    assert totals.frameworks.fp == 2
    assert totals.frameworks.fn == 2
    assert totals.frameworks.precision == 0.0
    assert totals.frameworks.recall == 0.0


def test_port_scoring_counts_missing_service_as_incorrect():
    label = {
        "services": [
            {"path": "api", "framework": "FastAPI", "port": 8000},
            {"path": "worker", "framework": None, "port": 9000},
        ],
        "data_stores": [],
    }

    report = make_report(
        [
            make_service("api", framework="FastAPI", port=8000),
        ]
    )

    totals = Totals()
    detail = score_repo(report, label, totals)

    assert totals.ports.right == 1
    assert totals.ports.total == 2
    assert totals.ports.value == 0.5
    assert detail["port_misses"] == ["worker: predicted None, expected 9000"]
