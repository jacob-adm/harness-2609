"""Turn-level policies. The loop calls each one before every model call."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Protocol


class StopRun(Exception):
    """A policy ends the run. The reason is reported in the result."""


class Policy(Protocol):
    def before_turn(self, agent) -> None: ...


@dataclass
class TurnCap:
    max_turns: int = 50

    def before_turn(self, agent) -> None:
        if agent.turns >= self.max_turns:
            raise StopRun(f"turn cap reached ({self.max_turns})")


@dataclass
class CostCap:
    max_cost: float = 5.00

    def before_turn(self, agent) -> None:
        if agent.cost >= self.max_cost:
            raise StopRun(f"cost cap reached ({self.max_cost:.2f})")


@dataclass
class TimeCap:
    """Stops the run when it has lasted longer than ``max_seconds`` of wall-clock time."""
    max_seconds: float = 1800.0
    clock: object = time.monotonic
    started: float | None = None

    def before_turn(self, agent) -> None:
        now = self.clock()
        if self.started is None:
            self.started = now
        if now - self.started >= self.max_seconds:
            raise StopRun(f"time cap reached ({self.max_seconds:g} seconds)")

    def new_task(self) -> None:
        self.started = None


@dataclass
class MalformedCap:
    """Stops the run after ``limit`` consecutive turns with a tool call that was not well formed."""
    limit: int = 3

    def before_turn(self, agent) -> None:
        if agent.malformed_streak >= self.limit:
            raise StopRun(f"{self.limit} consecutive malformed tool calls")


@dataclass
class RepeatCap:
    """Acts when the model has made exactly the same tool calls ``limit`` turns in a row.

    With someone to ask, it asks whether to go on. With nobody to ask, it stops the run.
    """
    limit: int = 3
    ask: object | None = None   # callable() -> bool, True to continue

    def before_turn(self, agent) -> None:
        if agent.repeat_streak < self.limit:
            return
        if self.ask is not None and self.ask():
            agent.repeat_streak = 0
            return
        raise StopRun(f"the same tool call was made {self.limit} times in a row")
