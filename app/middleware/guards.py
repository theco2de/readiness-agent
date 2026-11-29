"""코드 가드: 결과가 규칙으로 정해지는 판단은 모델 없이 처리한다.

- LoopBudgetGuard: 같은 인자의 재조회 차단(직전 결과가 오류면 재시도 허용) · 호출 상한
- WriteGuard: 의도가 쓰기(submit_for_review)일 때만 쓰기 도구 실행
사람 승인(interrupt_on)은 이와 별개로 after_model 단계에서 걸린다. 승인이 있어도 WriteGuard를 우회하지 못한다.
"""
from __future__ import annotations

import json

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, ToolMessage

from app.middleware.common import ReadinessState, text_of
from app.tools import WRITE_TOOLS


def _key(name: str, args: dict) -> str:
    return f"{name}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"


class LoopBudgetGuard(AgentMiddleware):
    def __init__(self, max_calls: int = 8, dedupe: bool = True):
        super().__init__()
        self.max_calls, self.dedupe = max_calls, dedupe

    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        messages = request.state["messages"]
        results = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
        earlier = [
            tc for m in messages if isinstance(m, AIMessage) for tc in (m.tool_calls or []) if tc["id"] != call["id"]
        ]
        if len(earlier) >= self.max_calls:
            return ToolMessage(
                content=f"[LoopBudgetGuard] 호출 예산 {self.max_calls}회를 넘었습니다. 지금까지의 근거로 답하세요.",
                tool_call_id=call["id"], name=call["name"], status="error",
            )
        if self.dedupe:
            key = _key(call["name"], call["args"])
            for tc in earlier:
                prev = results.get(tc["id"])
                if _key(tc["name"], tc["args"]) == key and prev is not None and '"error"' not in text_of(prev):
                    return ToolMessage(
                        content="[LoopBudgetGuard] 같은 인자로 이미 조회했습니다. 이전 결과를 사용하세요.",
                        tool_call_id=call["id"], name=call["name"], status="error",
                    )
        return handler(request)


class WriteGuard(AgentMiddleware):
    state_schema = ReadinessState

    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        if call["name"] in WRITE_TOOLS and request.state.get("intent") != "submit_for_review":
            return ToolMessage(
                content="[WriteGuard] 쓰기 요청으로 확인되지 않아 심사 요청을 실행하지 않았습니다.",
                tool_call_id=call["id"], name=call["name"], status="error",
            )
        return handler(request)
