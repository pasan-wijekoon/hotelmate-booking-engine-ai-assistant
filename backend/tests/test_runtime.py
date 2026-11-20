from unittest.mock import MagicMock, patch

from backend import runtime


def test_configure_asyncio_for_subprocesses_selects_windows_proactor_policy():
    current_policy = MagicMock()
    proactor_policy_type = type("FakeProactorPolicy", (), {})

    with (
        patch.object(runtime.sys, "platform", "win32"),
        patch.object(runtime.asyncio, "WindowsProactorEventLoopPolicy", proactor_policy_type),
        patch.object(runtime.asyncio, "get_event_loop_policy", return_value=current_policy),
        patch.object(runtime.asyncio, "set_event_loop_policy") as set_policy,
    ):
        runtime.configure_asyncio_for_subprocesses()

    set_policy.assert_called_once()
    assert isinstance(set_policy.call_args.args[0], proactor_policy_type)


def test_configure_asyncio_for_subprocesses_does_not_change_non_windows_policy():
    with (
        patch.object(runtime.sys, "platform", "linux"),
        patch.object(runtime.asyncio, "set_event_loop_policy") as set_policy,
    ):
        runtime.configure_asyncio_for_subprocesses()

    set_policy.assert_not_called()


def test_should_enable_reload_disables_windows_reload():
    with patch.object(runtime.sys, "platform", "win32"):
        assert runtime.should_enable_reload() is False


def test_should_enable_reload_allows_non_windows_reload():
    with patch.object(runtime.sys, "platform", "linux"):
        assert runtime.should_enable_reload() is True
