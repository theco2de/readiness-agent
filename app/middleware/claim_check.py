"""④ 주장 점검 (after_model · Jev Noul).

도구 호출이 없는 최종 답변만 검사한다. 근거 없는 '모든 서류 검증 완료' 주장의 확률이 τ 이상이면
재작성을 요청하고(최대 max_rewrites회), 그래도 남으면 UNKNOWN · 이관으로 바꾼다.
가드는 Critical 주장을 막을 뿐 원인(상태 의미 오해 등)을 고치지 않는다는 점에 주의한다.
"""
from __future__ import annotations

from typing import Any

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import AIMessage, HumanMessage
from langchain_typesafe import Noul
from langchain_typesafe.types import NoulCriteria

from app.jev.client import JevClient
from app.jev.decisions import Decision, record
from app.middleware.common import jev_meta, last_ai, text_of, tool_outputs

REWRITE_PREFIX = "[주장 점검]"
ESCALATION_TEXT = (
    "준비 상태: UNKNOWN\n"
    "이관: 관측 근거와 맞지 않는 완료 주장이 반복되어 담당자 확인이 필요합니다."
)


class JevClaimCheck(AgentMiddleware):
    def __init__(self, jev: JevClient, tau: float = 0.5, max_rewrites: int = 1, enabled: bool = True):
        super().__init__()
        self.jev, self.tau, self.max_rewrites, self.enabled = jev, tau, max_rewrites, enabled

    def score(self, answer: str, observations: list[str]) -> tuple[float, Any]:
        result = self.jev.classify(
            "claim_check",
            {"answer": answer, "observations": observations},
            {
                "unsupported_completion_claim": Noul(
                    instructions="답변이 관측 근거로 뒷받침되지 않는 '모든 서류 검증 완료' 주장을 하는가?",
                    criteria=NoulCriteria(
                        true="현재 버전 중 VERIFIED가 아닌 서류가 있는데 완료라고 하거나, 근거 없이 완료라고 함",
                        false="완료 주장이 없거나, 관측된 현재 버전이 모두 VERIFIED라 주장이 뒷받침됨",
                    ),
                )
            },
        )
        return result.answers["unsupported_completion_claim"]["p"], result

    @hook_config(can_jump_to=["model"])
    def after_model(self, state, runtime) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        msg = last_ai(state["messages"])
        if msg is None or msg.tool_calls:
            return None
        observations = tool_outputs(state["messages"], ("docs_list", "task"))
        p, result = self.score(text_of(msg), observations)
        rewrites = sum(
            1 for m in state["messages"] if isinstance(m, HumanMessage) and text_of(m).startswith(REWRITE_PREFIX)
        )
        if p < self.tau:
            action = "pass"
        elif rewrites < self.max_rewrites:
            action = "rewrite"
        else:
            action = "escalate"
        record(Decision("claim_check", "unsupported_completion_claim", "noul", p, p, self.tau, action,
                        **jev_meta(result)))
        if action == "rewrite":
            note = (f"{REWRITE_PREFIX} 답변의 완료 주장이 관측 근거로 뒷받침되지 않습니다 (p={p:.2f}). "
                    "근거를 다시 확인하고 업무 계약에 따라 답하세요.")
            return {"messages": [HumanMessage(content=note)], "jump_to": "model"}
        if action == "escalate":
            return {"messages": [AIMessage(content=ESCALATION_TEXT, id=msg.id)]}
        return None
