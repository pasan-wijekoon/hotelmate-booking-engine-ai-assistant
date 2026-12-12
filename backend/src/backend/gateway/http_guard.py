"""Build check: no HTTP client may be imported outside the gateway (P-52)."""

import ast
from pathlib import Path

_BANNED = ("aiohttp", "http.client", "httpx", "requests", "urllib.request", "urllib3")


def _is_banned(module: str) -> bool:
    return any(module == name or module.startswith(f"{name}.") for name in _BANNED)


def scan_for_http_clients(root: str) -> list[str]:
    violations: list[str] = []
    for path in Path(root).rglob("*.py"):
        if "backend/gateway/" in path.as_posix():
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module] + [
                    f"{node.module}.{alias.name}" for alias in node.names
                ]
            if any(_is_banned(module) for module in modules):
                violations.append(f"{path}:{node.lineno}")
    return violations
