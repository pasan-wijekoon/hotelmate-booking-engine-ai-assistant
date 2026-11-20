
"""Runtime compatibility configuration for the backend process."""

import asyncio
import sys


def should_enable_reload() -> bool:
    """Disable Uvicorn reload on Windows because it selects a selector loop."""
    return sys.platform != "win32"


def configure_asyncio_for_subprocesses() -> None:
    """Use a Windows event loop policy that supports asyncio subprocesses."""
    if sys.platform != "win32":
        return

    policy_type = getattr(asyncio, "WindowsProactorEventLoopPolicy", None)
    if policy_type is None:
        return

    if not isinstance(asyncio.get_event_loop_policy(), policy_type):
        asyncio.set_event_loop_policy(policy_type())
