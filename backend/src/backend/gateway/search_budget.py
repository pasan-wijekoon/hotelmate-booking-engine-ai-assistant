"""Alternatives search budget for one guest message (BL-09, P-24)."""

import asyncio
import hashlib
import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class StopReason(StrEnum):
    BUDGET_CHECKS = "BUDGET_CHECKS"
    BUDGET_CANDIDATES = "BUDGET_CANDIDATES"
    BUDGET_STEPS = "BUDGET_STEPS"
    DEADLINE = "DEADLINE"


@dataclass(frozen=True, slots=True)
class SearchLimits:
    agent_steps: int = 8
    check_calls: int = 3
    candidates_per_call: int = 5
    candidates_per_message: int = 12
    candidates_per_session: int = 30
    deadline_seconds: float = 4.0


def candidate_id(candidate: Mapping[str, Any]) -> str:
    """Stable id from rooms and dates only, so a repeat is recognised."""
    rooms = sorted(
        json.dumps(
            [
                str(room["roomTypeId"]),
                int(room["adults"]),
                sorted(int(age) for age in room.get("children", ())),
            ]
        )
        for room in candidate["rooms"]
    )
    key = json.dumps([str(candidate["checkIn"]), str(candidate["checkOut"]), rooms])
    return hashlib.sha256(key.encode()).hexdigest()[:16]


@dataclass(slots=True)
class SearchBudget:
    limits: SearchLimits = field(default_factory=SearchLimits)
    clock: Callable[[], float] = time.monotonic
    steps: int = 0
    check_calls: int = 0
    checked: set[str] = field(default_factory=set)
    started_at: float | None = None
    stop_reason: StopReason | None = None
    # Parallel tool calls must not both pass the check before either is charged.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def fresh(self, candidates: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Candidates not yet checked in this message, keyed by id."""
        result: dict[str, Any] = {}
        for candidate in candidates:
            key = candidate_id(candidate)
            if key not in self.checked:
                result[key] = candidate
        return result

    def problem(self, batch_size: int, fresh_count: int) -> StopReason | None:
        limits = self.limits
        if (
            self.started_at is not None
            and self.clock() - self.started_at >= limits.deadline_seconds
        ):
            return StopReason.DEADLINE
        if self.steps >= limits.agent_steps:
            return StopReason.BUDGET_STEPS
        if self.check_calls >= limits.check_calls:
            return StopReason.BUDGET_CHECKS
        if (
            batch_size > limits.candidates_per_call
            or len(self.checked) + fresh_count > limits.candidates_per_message
        ):
            return StopReason.BUDGET_CANDIDATES
        return None

    def charge(self, keys: Sequence[str]) -> None:
        if self.started_at is None:
            self.started_at = self.clock()
        self.steps += 1
        self.check_calls += 1
        self.checked.update(keys)
