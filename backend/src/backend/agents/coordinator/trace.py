"""Private ReAct execution trace; log rendering deliberately excludes payloads."""

from dataclasses import dataclass, field
import logging

from backend.agents.default.coordinator.observation import Observation, safe_text

logger = logging.getLogger(__name__)


@dataclass
class ReActStep:
    index: int
    thought: str
    actions: list[dict[str, str]]
    observations: list[Observation] = field(default_factory=list)
    elapsed_ms: int = 0
    children: list["ReActTrace"] = field(default_factory=list)


@dataclass
class ReActTrace:
    session_id: str
    steps: list[ReActStep] = field(default_factory=list)
    agent_name: str | None = None
    parent_step: ReActStep | None = field(default=None, repr=False)
    pending_children: list["ReActTrace"] = field(default_factory=list, repr=False)

    def child(self, agent_name: str) -> "ReActTrace":
        """Create an agent-level trace nested under the current coordinator trace."""
        parent = self.steps[-1] if self.steps else None
        child = ReActTrace(
            session_id=self.session_id,
            agent_name=agent_name,
            parent_step=parent,
        )
        if parent is not None:
            parent.children.append(child)
        else:
            self.pending_children.append(child)
        return child

    def add(
        self,
        index: int,
        thought: str,
        actions: list[dict[str, str]],
        observations: list[Observation],
        elapsed_ms: int,
    ) -> ReActStep:
        step = ReActStep(
            index=index,
            thought=safe_text(thought),
            actions=actions,
            observations=observations,
            elapsed_ms=elapsed_ms,
        )
        if self.pending_children:
            step.children.extend(self.pending_children)
            self.pending_children.clear()
        self.steps.append(step)
        logger.info("%s", self.to_log(step))
        return step

    def last_observation(self) -> Observation | None:
        for step in reversed(self.steps):
            if step.observations:
                return step.observations[-1]
        return None

    def to_log(self, step: ReActStep | None = None) -> str:
        selected = [step] if step is not None else self.steps
        parts = []
        for item in selected:
            parts.append(
                "session_id=%s step=%s thought=%r tools=%s kinds=%s elapsed_ms=%s"
                % (
                    self.session_id,
                    item.index,
                    item.thought[:200],
                    ",".join(action["tool"] for action in item.actions),
                    ",".join(
                        observation.kind or ("ok" if observation.ok else "unknown")
                        for observation in item.observations
                    ),
                    item.elapsed_ms,
                )
            )
        return " | ".join(parts)

