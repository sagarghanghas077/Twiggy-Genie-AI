"""A scripted chat model: no network, the same answers every run (spec FR-019)."""

import asyncio
import itertools

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

_ids = itertools.count(1)


def call(name: str, args: dict | None = None) -> AIMessage:
    """A model step that asks for one tool call."""
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args or {}, "id": f"call_{next(_ids)}"}],
        usage_metadata={"input_tokens": 1000, "output_tokens": 20, "total_tokens": 1020},
    )


def say(text: str) -> AIMessage:
    """A model step that answers in words."""
    return AIMessage(
        content=text,
        usage_metadata={"input_tokens": 1000, "output_tokens": 20, "total_tokens": 1020},
    )


HANG = "hang"  # a script step that never answers, for the timeout


class FakeModel(BaseChatModel):
    """Replays `script`: AIMessages, exceptions to raise, or HANG. Records the tools offered."""

    script: list = []
    offered: list = []
    offered_each: list = []  # per model call: the tool names it may call, or None for none
    _bound: list | None = None
    calls: int = 0
    seen: list = []  # the messages of the latest call

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools, **kwargs):
        self.offered = [t.name for t in tools]
        self._bound = None if kwargs.get("tool_choice") == "none" else self.offered
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise NotImplementedError("async only")

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        self.offered_each = [*self.offered_each, self._bound]
        self._bound = None
        self.seen = list(messages)
        step = self.script.pop(0) if self.script else say("(script ended)")
        if step == HANG:
            await asyncio.sleep(3600)
        if isinstance(step, BaseException):
            raise step
        return ChatResult(generations=[ChatGeneration(message=step.model_copy())])
