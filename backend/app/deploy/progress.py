"""How far a change in somebody's account is, read from what OpenTofu writes while it works.

A first deployment waits several minutes for AWS. Whoever watches should see what for."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from typing import Any

logger = logging.getLogger("cloudpilot.deploy")

_PLAN = re.compile(r"^Plan: (\d+) to add, (\d+) to change, (\d+) to destroy")
_LINE = re.compile(
    r"^(?P<address>\S+): (?P<what>Creating|Modifying|Destroying|"
    r"Creation complete|Modifications complete|Destruction complete)"
)
_STILL = re.compile(r"^\S+: Still ")
# under an error: "  with module.database[0].aws_db_instance.this,", in a frame or without one
_REFUSED = re.compile(r"^[│|\s]*with (?P<address>[\w.\[\]\"/-]+),$")
LOG_LINES = 20


class Progress:
    """Takes the lines one by one, and shows the state at most every few seconds."""

    def __init__(
        self,
        show: Callable[[dict[str, Any]], None],
        *,
        total: int | None = None,
        every_s: float = 3,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._show, self._every_s, self._clock = show, every_s, clock
        self._total, self._done = total, 0
        self._open: dict[str, None] = {}  # in the order they began
        self._finished: dict[str, None] = {}
        self._refused: dict[str, None] = {}
        self._log: list[str] = []
        self._shown_at = float("-inf")
        self._news = False

    def __call__(self, line: str) -> None:
        if plan := _PLAN.match(line):
            self._total = sum(int(number) for number in plan.groups())
        elif step := _LINE.match(line):
            address = step["address"]
            if step["what"].endswith("complete"):
                self._open.pop(address, None)
                self._finished[address] = None
                self._done += 1
            else:
                self._open[address] = None
        elif refused := _REFUSED.match(line):
            self._refused[refused["address"]] = None
        if line.strip() and not _STILL.match(line):
            self._log = [*self._log, line][-LOG_LINES:]
            self._news = True
        if self._news and self._clock() - self._shown_at >= self._every_s:
            self._shown_at, self._news = self._clock(), False
            try:
                self._show(self.state())
            except Exception:  # what is shown must never stop what is done
                logger.exception("the progress of a change could not be shown")

    def state(self) -> dict[str, Any]:
        return {
            "done": self._done,
            "of": self._total,
            "working_on": list(self._open),
            # whoever draws the parts of the application has to know which of them are there
            "finished": list(self._finished),
            "refused": list(self._refused),
            "log_tail": self._log,
        }
