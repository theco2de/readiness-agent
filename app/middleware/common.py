"""미들웨어 공용 도우미."""
from __future__ import annotations

from typing import Any, NotRequired

from langchain.agents.middleware import AgentState
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage


class ReadinessState(AgentState):
    """의도 게이트가 정한 처리 경로를 다른 미들웨어(WriteGuard)가 읽을 수 있게 상태에 둔다."""

    intent: NotRequired[str]


def text_of(msg: BaseMessage) -> str:
    c = msg.content
    if isinstance(c, str):
        return c
    parts = []
    for block in c:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
        elif isinstance(block, str):
            parts.append(block)
    return "".join(parts)


def first_request(messages: list[BaseMessage]) -> str:
    for m in messages:
        if isinstance(m, HumanMessage):
            return text_of(m)
    return ""


def tool_outputs(messages: list[BaseMessage], names: tuple[str, ...]) -> list[str]:
    return [text_of(m) for m in messages if isinstance(m, ToolMessage) and m.name in names]


def last_ai(messages: list[BaseMessage]) -> AIMessage | None:
    for m in reversed(messages):
        if isinstance(m, AIMessage):
            return m
    return None


def jev_meta(result: Any) -> dict:
    return {
        "model": result.model,
        "provider": result.provider,
        "source": result.source,
        "request_id": result.request_id,
        "input_tokens": result.input_tokens,
    }
