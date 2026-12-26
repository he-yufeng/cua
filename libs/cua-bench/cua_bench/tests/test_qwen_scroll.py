"""Regression tests for Qwen scroll handling (no VM, no network)."""

import asyncio
import re
import sys
import types
from unittest.mock import AsyncMock, MagicMock

import pytest
from cua_bench.agents import qwen3vl_agent
from cua_bench.agents.qwen3vl_agent import Qwen3VLAgent
from cua_bench.agents.qwen35_agent import Qwen35Agent
from cua_bench.computers import remote
from cua_bench.types import ScrollAction


class _RecordingSession:
    def __init__(self):
        self.actions = []

    async def execute_action(self, action):
        self.actions.append(action)


async def _scroll(agent_cls, session, x, y, scroll_x, scroll_y):
    computer = agent_cls()._create_custom_computer(session)
    await computer["scroll"](x, y, scroll_x, scroll_y)


@pytest.mark.parametrize("agent_cls", [Qwen35Agent, Qwen3VLAgent])
@pytest.mark.parametrize(
    ("scroll_x", "scroll_y", "direction", "clicks"),
    [
        (0, 5, "up", 5),
        (0, -5, "down", 5),
        (1, 0, "right", 1),
        (-4, 0, "left", 4),
        (0, 1, "up", 1),
    ],
)
async def test_qwen_scroll_keeps_clicks_direction_and_position(
    agent_cls, scroll_x, scroll_y, direction, clicks
):
    session = _RecordingSession()
    await _scroll(agent_cls, session, 640, 400, scroll_x, scroll_y)
    assert session.actions == [ScrollAction(direction=direction, clicks=clicks, x=640, y=400)]


@pytest.mark.parametrize("agent_cls", [Qwen35Agent, Qwen3VLAgent])
async def test_qwen_zero_scroll_is_ignored(agent_cls):
    session = _RecordingSession()
    await _scroll(agent_cls, session, 640, 400, 0, 0)
    assert session.actions == []


@pytest.fixture
def fake_sdk(monkeypatch):
    sb = MagicMock()
    sb.mouse.scroll = AsyncMock()
    mod = types.ModuleType("cua_sandbox")
    mod.Sandbox = MagicMock()
    mod.Sandbox.connect = AsyncMock(return_value=sb)
    monkeypatch.setitem(sys.modules, "cua_sandbox", mod)
    return mod, sb


@pytest.mark.parametrize("agent_cls", [Qwen35Agent, Qwen3VLAgent])
async def test_qwen_scroll_reaches_sandbox_at_pointer(agent_cls, fake_sdk):
    _, sb = fake_sdk
    session = remote.RemoteDesktopSession(api_url="http://h:3211")
    await _scroll(agent_cls, session, 640, 400, 0, 5)
    sb.mouse.scroll.assert_awaited_once_with(640, 400, scroll_x=0, scroll_y=5)


def test_qwen3vl_uses_qwen35_loop(monkeypatch):
    """cua-agent 0.9.1's generic VLM loop drops Qwen `pixels`; route through qwen35."""
    calls = []

    class _Qwen35Config:
        pass

    class _ComputerAgent:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        async def run(self, instruction):
            return
            yield  # pragma: no cover

    def _register_agent(models, priority=0, tool_type=None):
        def decorator(cls):
            calls.append((models, priority, cls))
            return cls

        return decorator

    fake = types.ModuleType("cua_agent")
    fake.__path__ = []
    fake.ComputerAgent = _ComputerAgent
    fake.register_agent = _register_agent
    loops = types.ModuleType("cua_agent.loops")
    loops.__path__ = []
    qwen35 = types.ModuleType("cua_agent.loops.qwen35")
    qwen35.Qwen35Config = _Qwen35Config
    monkeypatch.setitem(sys.modules, "cua_agent", fake)
    monkeypatch.setitem(sys.modules, "cua_agent.loops", loops)
    monkeypatch.setitem(sys.modules, "cua_agent.loops.qwen35", qwen35)
    if hasattr(qwen3vl_agent, "_QWEN35_LOOP_REGISTERED"):
        monkeypatch.setattr(qwen3vl_agent, "_QWEN35_LOOP_REGISTERED", False)

    asyncio.run(Qwen3VLAgent().perform_task("do it", session=object()))
    asyncio.run(Qwen3VLAgent().perform_task("do it again", session=object()))

    assert len(calls) == 1
    models, _, cls = calls[0]
    assert cls is _Qwen35Config
    assert re.match(models, "openai/qwen3-vl")
    assert re.match(models, "openai/Qwen/Qwen3-VL-30B")
    assert not re.match(models, "openai/qwen35-4b")
