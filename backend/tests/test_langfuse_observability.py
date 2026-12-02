"""Unit tests for Langfuse observability wrapper."""

from unittest.mock import MagicMock

from backend.observability import langfuse as lf


def test_noop_when_disabled(monkeypatch):
    monkeypatch.setattr(lf, "LANGFUSE_ENABLED", False)
    monkeypatch.setattr(lf, "_client", None)
    monkeypatch.setattr(lf, "_client_initialized", False)

    assert lf.get_langfuse_client() is None
    with lf.start_trace("test.trace", session_id="s1") as trace:
        assert trace is None
        with lf.start_span("test.span") as span:
            assert span is None
            lf.record_generation(name="gen", model="m1", input="hi", output="hello")
            lf.record_event("evt")
    lf.flush_langfuse()
    lf.shutdown_langfuse()


def test_trace_span_generation_hierarchy(monkeypatch):
    mock_client = MagicMock()
    root_observation = MagicMock()
    agent_observation = MagicMock()
    generation_observation = MagicMock()
    event_observation = MagicMock()
    root_context = MagicMock()
    root_context.__enter__.return_value = root_observation
    agent_context = MagicMock()
    agent_context.__enter__.return_value = agent_observation
    generation_context = MagicMock()
    generation_context.__enter__.return_value = generation_observation
    mock_client.start_as_current_observation.side_effect = [
        root_context,
        agent_context,
        generation_context,
    ]
    mock_client.start_observation.return_value = event_observation

    monkeypatch.setattr(lf, "_client", mock_client)
    monkeypatch.setattr(lf, "_client_initialized", True)

    with lf.start_trace("coordinator.run", session_id="sess-1", input={"msg": "hi"}) as trace:
        assert trace is root_observation
        with lf.start_span("agent.booking", input={"api_key": "secret123"}) as span:
            assert span is agent_observation
            lf.record_generation(
                name="nvidia.chat.completions",
                model="nemotron",
                input=[{"role": "user", "content": "hi"}],
                output={"content": "hello"},
                usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            )
            lf.record_event("guardrail.check")

    root_call = mock_client.start_as_current_observation.call_args_list[0].kwargs
    assert root_call["as_type"] == "span"
    assert root_call["name"] == "coordinator.run"
    span_call = mock_client.start_as_current_observation.call_args_list[1].kwargs
    assert span_call["name"] == "agent.booking"
    assert span_call["input"] == {
        "api_key": "[REDACTED]",
    }
    generation_call = mock_client.start_as_current_observation.call_args_list[2].kwargs
    assert generation_call["as_type"] == "generation"
    assert generation_call["name"] == "nvidia.chat.completions"
    generation_observation.update.assert_called_once_with(
        output={"content": "hello"},
        usage_details={"input": 10, "output": 5, "total": 15},
    )
    mock_client.start_observation.assert_called_once_with(
        as_type="span",
        name="guardrail.check",
        input=None,
        metadata=None,
    )
    event_observation.end.assert_called_once()
