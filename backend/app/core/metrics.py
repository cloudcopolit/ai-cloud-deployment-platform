"""Numbers about CloudPilot itself, as log lines in CloudWatch's embedded metric format (ADR-060).

CloudWatch makes metrics out of these lines by itself, so no process needs AWS credentials, a
library or a collector for it. Elsewhere they are ordinary log lines."""

from __future__ import annotations

import json
import sys
import time
from typing import Literal

from app.core.config import settings

NAMESPACE = "CloudPilot"
Unit = Literal["Count", "Milliseconds", "Seconds"]


def emit(values: dict[str, tuple[float, Unit]], **dimensions: str) -> None:
    """One line with some metrics. ``dimensions`` say what they are about; every combination of
    them costs money each month, so never an id, an address or a team."""
    if not settings.metrics_enabled:
        return
    line = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": NAMESPACE,
                    "Dimensions": [sorted(dimensions)],
                    "Metrics": [{"Name": name, "Unit": unit} for name, (_, unit) in values.items()],
                }
            ],
        },
        **dimensions,
        **{name: value for name, (value, _) in values.items()},
    }
    print(json.dumps(line, separators=(",", ":")), file=sys.stdout, flush=True)
