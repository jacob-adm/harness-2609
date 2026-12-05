"""Turn-level policies. The loop calls each one before every model call."""
from __future__ import annotations

from dataclasses import dataclass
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
