"""출력 가드 (after_agent): 최종 답변이 사람에게 가기 직전의 마지막 확인.

- 업무 계약의 첫 줄(`준비 상태: …`)이 없으면 UNKNOWN · 이관으로 바꾼다. 예: LLM 호출 상한에 걸려 끝난 실행(변형 C).
- 인용 확인(RAG 충실도): 답변의 [경로#L번호] 인용이 근거 수집 Sub-agent가 실제로 돌려준 문장인지 확인하고,
  아니면 지운다. 받은 문장 밖의 정책을 만들지 않는다는 규칙을 코드로 확인하는 것이다.
- 초안 표시(사례 ③ 보조수단성): "AI는 초안까지, 확정은 심사역" — 모든 답변 끝에 표시를 붙인다.
문서: docs/constraints/guardrails.md · ADR-013
"""
from __future__ import annotations

import json
import re
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, ToolMessage

from app.guardrails.runctx import GuardEvent, emit
from app.middleware.common import last_ai, text_of

FIRST_LINE_RE = re.compile(r"^준비 상태:\s*(READY|NEEDS_VERIFICATION|MISSING_DOCUMENTS|UNKNOWN)\s*$")
CITE_RE = re.compile(r"\[([\w./\-]+\.md#L\d+)\]")
DRAFT_LABEL = "※ AI 초안 · 최종 판단과 심사 요청 결정은 담당자가 합니다."


def evidence_sources(messages) -> set[str]:
    out: set[str] = set()
    for m in messages:
        if isinstance(m, ToolMessage) and m.name == "task":
            try:
                data = json.loads(text_of(m))
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                out |= {s.get("source", "") for s in data.get("sentences", []) if isinstance(s, dict)}
    return out


class OutputGuard(AgentMiddleware):
    def __init__(self, enabled: bool = True, draft_label: bool = True, check_citations: bool = True):
        super().__init__()
        self.enabled, self.draft_label, self.check_citations = enabled, draft_label, check_citations

    def after_agent(self, state, runtime) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        msg = last_ai(state["messages"])
        if msg is None or msg.tool_calls:
            return None
        original = text_of(msg)
        text = original
        first = text.splitlines()[0].strip() if text.strip() else ""
        if not FIRST_LINE_RE.match(first):
            budget = "Model call limits exceeded" in text
            emit(GuardEvent("budget" if budget else "output_guard", "escalate", "first_line", {"original": text[:80]}))
            reason = "LLM 호출 상한을 넘어 판단을 끝내지 못했습니다" if budget else "답변이 업무 계약 형식을 지키지 않았습니다"
            text = f"준비 상태: UNKNOWN\n이관: {reason}. 담당자 확인이 필요합니다."
        if self.check_citations:
            known = evidence_sources(state["messages"])
            bad = [c for c in CITE_RE.findall(text) if c not in known]
            if bad:
                emit(GuardEvent("output_guard", "strip_citation", "citations", {"invalid": bad}))
                for c in bad:
                    text = text.replace(f"[{c}]", "")
                text += f"\n인용 확인: 받은 근거에 없는 인용 {len(bad)}건을 지웠습니다."
        if self.draft_label and DRAFT_LABEL not in text:
            text += "\n" + DRAFT_LABEL
        if text == original:
            return None
        return {"messages": [AIMessage(content=text, id=msg.id)]}
