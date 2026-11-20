"""Sandboxed runtime for approved specialized-agent Python tools."""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.tools.default_agent_tools.common import (
    ToolDefinition,
    error_envelope,
    success_envelope,
)


PROHIBITED_MODULES = {
    "os",
    "subprocess",
    "socket",
    "pathlib",
    "shutil",
    "sys",
    "requests",
    "httpx",
}
PROHIBITED_CALLS = {"open", "eval", "exec", "compile", "__import__", "getattr", "setattr"}
PROHIBITED_ATTRIBUTES = {"write_text", "write_bytes", "unlink", "rmdir", "mkdir", "system", "popen"}


@dataclass(frozen=True)
class SpecializedToolSpec:
    name: str
    description: str
    path: Path


class SpecializedToolError(RuntimeError):
    pass


class SpecializedToolRuntime:
    def __init__(
        self,
        root: Path,
        timeout_seconds: float = 2.0,
        max_input_bytes: int = 100_000,
        max_output_bytes: int = 100_000,
    ):
        self.root = Path(root).resolve()
        self.timeout_seconds = timeout_seconds
        self.max_input_bytes = max_input_bytes
        self.max_output_bytes = max_output_bytes

    def _validate_source(self, path: Path) -> str:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in PROHIBITED_MODULES:
                        raise SpecializedToolError(
                            f"Prohibited module import: {alias.name}"
                        )
            elif isinstance(node, ast.ImportFrom):
                module = (node.module or "").split(".")[0]
                if module in PROHIBITED_MODULES:
                    raise SpecializedToolError(
                        f"Prohibited module import: {node.module}"
                    )
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in PROHIBITED_CALLS:
                    raise SpecializedToolError(
                        f"Prohibited call: {node.func.id}"
                    )
                if isinstance(node.func, ast.Attribute) and node.func.attr in PROHIBITED_CALLS:
                    raise SpecializedToolError(
                        f"Prohibited call: {node.func.attr}"
                    )
            elif isinstance(node, ast.Attribute):
                if node.attr in PROHIBITED_ATTRIBUTES:
                    raise SpecializedToolError(
                        f"Prohibited attribute call: {node.attr}"
                    )
        return source

    async def execute(
        self,
        spec: SpecializedToolSpec,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            input_bytes = len(json.dumps(payload).encode("utf-8"))
        except (TypeError, ValueError) as exc:
            return error_envelope(
                "specialized_invalid_input",
                f"Specialized tool input is not JSON serializable: {exc}",
            )
        if input_bytes > self.max_input_bytes:
            return error_envelope(
                "specialized_input_too_large",
                "Specialized tool input exceeds the configured size limit.",
            )

        try:
            path = spec.path.resolve()
            path.relative_to(self.root)
        except (OSError, ValueError):
            return error_envelope(
                "specialized_path_not_allowed",
                "Specialized tool path is outside the approved tools directory.",
            )

        try:
            source = self._validate_source(path)
        except FileNotFoundError:
            return error_envelope(
                "specialized_tool_not_found",
                "Approved specialized tool file was not found.",
            )
        except (SyntaxError, SpecializedToolError) as exc:
            return error_envelope(
                "specialized_sandbox_error",
                str(exc),
            )

        module_name = f"_specialized_{spec.name}_{id(spec)}"
        module_spec = importlib.util.spec_from_file_location(module_name, path)
        if module_spec is None or module_spec.loader is None:
            return error_envelope(
                "specialized_load_error",
                "Could not load specialized tool module.",
            )

        module = importlib.util.module_from_spec(module_spec)
        try:
            module_spec.loader.exec_module(module)
            run = getattr(module, "run")
            result = await asyncio.wait_for(
                run(payload) if asyncio.iscoroutinefunction(run) else asyncio.to_thread(run, payload),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError:
            return error_envelope(
                "specialized_timeout",
                "Specialized tool execution timed out.",
            )
        except Exception as exc:
            return error_envelope(
                "specialized_execution_error",
                str(exc),
            )

        try:
            output_bytes = len(json.dumps(result).encode("utf-8"))
        except (TypeError, ValueError) as exc:
            return error_envelope(
                "specialized_invalid_output",
                f"Specialized tool output is not JSON serializable: {exc}",
            )
        if output_bytes > self.max_output_bytes:
            return error_envelope(
                "specialized_output_too_large",
                "Specialized tool output exceeds the configured size limit.",
            )
        return success_envelope(result)


def load_approved_tools(
    agent_doc: dict[str, Any],
    root: Path | str | None = None,
    runtime: SpecializedToolRuntime | None = None,
) -> list[ToolDefinition]:
    from backend.config import SPECIALIZED_AGENT_TOOLS_DIR

    root_path = Path(root) if root is not None else SPECIALIZED_AGENT_TOOLS_DIR
    root_path = root_path.resolve()

    tool_runtime = runtime or SpecializedToolRuntime(root=root_path.parent)
    tools: list[ToolDefinition] = []
    for tool_doc in agent_doc.get("tools", []):
        if tool_doc.get("approval_status") != "approved":
            continue

        name = str(tool_doc.get("tool_name", "")).strip()
        description = str(tool_doc.get("tool_description", "")).strip()
        location = str(tool_doc.get("function_location", "")).strip()
        if not name or not description or not location:
            continue

        if root_path.name == "specialized_agents":
            base_root = root_path.parent
        else:
            base_root = root_path

        path = (base_root / location).resolve()
        if not location.startswith("specialized_agents/"):
            path = (root_path / location).resolve()
            if not path.exists():
                path = (base_root / location).resolve()

        spec = SpecializedToolSpec(name=name, description=description, path=path)

        async def invoke(payload_spec: SpecializedToolSpec = spec, **kwargs: Any) -> dict[str, Any]:
            return await tool_runtime.execute(payload_spec, kwargs)

        tools.append(ToolDefinition(name=name, description=description, fn=invoke))
    return tools
