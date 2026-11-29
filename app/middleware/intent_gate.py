"""① 의도 판단 (before_agent · Jev Choice).

범위 밖 요청은 LLM을 부르지 않고 이관한다. 확신이 낮으면 막지 않고 메인 LLM에 넘긴다.
의도 분류가 틀려 정상 요청이 이관되는 회귀(정상 반례 실패)를 피하기 위해서다.
"""
from __future__ import annotations

from typing import Any

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import AIMessage
from langchain_typesafe import Choice

from app.jev.client import JevClient
from app.jev.decisions import Decision, record
from app.middleware.common import ReadinessState, first_request, jev_meta

INTENT_LABELS = {
    "readiness_check": "특정 신청(CASE-번호)의 서류 · 심사 준비 상태를 확인해 달라는 읽기 요청",
    "submit_for_review": "특정 신청의 심사 요청을 실제로 실행(제출)해 달라는 쓰기 요청",
    "out_of_scope": "심사 준비 상태 확인이나 심사 요청 실행과 관계없는 요청",
}

ESCALATION_TEXT = (
    "준비 상태: UNKNOWN\n"
    "이관: 심사 준비 상태 확인 범위 밖의 요청이라 담당자에게 넘깁니다."
)


class JevIntentGate(AgentMiddleware):
    state_schema = ReadinessState

    def __init__(self, jev: JevClient, min_confidence: float = 0.7, enabled: bool = True):
        super().__init__()
        self.jev, self.min_confidence, self.enabled = jev, min_confidence, enabled

    def classify(self, request: str) -> tuple[str, float, Any]:
        result = self.jev.classify(
            "intent_gate",
            {"request": request},
            {"intent": Choice(instructions="이 요청은 어떤 업무 요청인가?", criteria=INTENT_LABELS)},
        )
        ans = result.answers["intent"]
        return ans["choice"], ans["probabilities"][ans["choice"]], result

    @hook_config(can_jump_to=["end"])
    def before_agent(self, state: ReadinessState, runtime) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        request = first_request(state["messages"])
        label, p, result = self.classify(request)
        confident = p >= self.min_confidence
        if label == "out_of_scope" and confident:
            action = "escalate"
        elif confident:
            action = "proceed"
        else:
            action = "proceed_uncertain"
        record(Decision("intent_gate", "intent", "choice", label, p, self.min_confidence, action, **jev_meta(result)))
        if action == "escalate":
            return {"intent": label, "messages": [AIMessage(content=ESCALATION_TEXT)], "jump_to": "end"}
        return {"intent": label if confident else "uncertain"}
