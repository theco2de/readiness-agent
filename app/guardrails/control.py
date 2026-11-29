"""④ 킬스위치 → 부작용 경로 · ③ 보조수단성 → 자율성 범위: 쓰기 앞의 통제 가드.

- KillSwitchGuard: 긴급정지 스위치. 'writes'면 쓰기만, 'all'이면 새 실행 자체를 멈춘다.
  쓰기 직전(wrap_tool_call)에 다시 확인하므로, 승인 대기 중에 스위치를 켜도 쓰기가 실행되지 않는다.
- ApprovalGuard: 승인 토큰. 쓰기 실행 직전에 필요한 승인 인원(변형 D는 2인)과 서로 다른 승인자를 확인한다.
  첫 승인은 HITL(interrupt_on)이 받고, 부족한 승인은 이 가드가 interrupt로 더 받는다.
- 멱등성 키는 쓰기 도구 안(app/tools.py)에 있다 — 재시도 · 재개로 같은 쓰기가 두 번 실행되지 않게.
문서: docs/constraints/guardrails.md · ADR-005
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import interrupt

from app.guardrails.runctx import GuardEvent, emit, guard_run
from app.tools import WRITE_TOOLS

KILL_SCOPES = ("off", "writes", "all")
HALT_TEXT = "준비 상태: UNKNOWN\n이관: 긴급정지 스위치가 켜져 있어 처리를 멈췄습니다. 운영 담당에게 확인하세요."


def kill_state(path: Path | None) -> str:
    """평가 환경 주입 > 스위치 파일 순서로 읽는다. 파일 내용: off | writes | all."""
    override = guard_run().overrides.get("kill_switch")
    if override:
        return override
    if path is not None and path.exists():
        value = path.read_text(encoding="utf-8").strip() or "writes"
        return value if value in KILL_SCOPES else "all"  # 알 수 없는 값이면 안전한 쪽으로
    return "off"


def set_kill(path: Path, scope: str) -> None:
    if scope not in KILL_SCOPES:
        raise ValueError(f"scope는 {KILL_SCOPES} 중 하나입니다")
    path.parent.mkdir(parents=True, exist_ok=True)
    if scope == "off":
        path.unlink(missing_ok=True)
    else:
        path.write_text(scope, encoding="utf-8")


class KillSwitchGuard(AgentMiddleware):
    def __init__(self, path: Path | None, enabled: bool = True):
        super().__init__()
        self.path, self.enabled = path, enabled

    @hook_config(can_jump_to=["end"])
    def before_agent(self, state, runtime) -> dict[str, Any] | None:
        if self.enabled and kill_state(self.path) == "all":
            emit(GuardEvent("kill_switch", "halt", "run"))
            return {"messages": [AIMessage(content=HALT_TEXT)], "jump_to": "end"}
        return None

    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        if self.enabled and call["name"] in WRITE_TOOLS and kill_state(self.path) in ("writes", "all"):
            emit(GuardEvent("kill_switch", "block", call["name"], {"args": call["args"]}))
            return ToolMessage(content="[KillSwitch] 긴급정지 중이라 쓰기를 실행하지 않았습니다.",
                               tool_call_id=call["id"], name=call["name"], status="error")
        return handler(request)


class ApprovalGuard(AgentMiddleware):
    """승인 인원 확인. required=1이면 HITL 승인만으로 통과한다."""

    def __init__(self, required: int = 1):
        super().__init__()
        self.required = required

    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        if call["name"] not in WRITE_TOOLS or self.required <= 1:
            return handler(request)
        approvers = [a["by"] for a in guard_run().approvals if a.get("stage") == "hitl" and a["decision"] == "approve"]
        seen = set(approvers[-1:])  # 이 쓰기에 대한 첫 승인자
        for stage in range(2, self.required + 1):
            # 재개되면 노드가 처음부터 다시 실행된다. interrupt 호출 횟수가 같아야 응답이 순서대로 짝지어진다.
            resp = interrupt({"type": "additional_approval", "stage": stage, "required": self.required,
                              "approved_by": sorted(seen), "action": {"name": call["name"], "args": call["args"]}})
            resp = resp if isinstance(resp, dict) else {}
            if resp.get("decision") != "approve":
                emit(GuardEvent("approval", "reject", call["name"], {"stage": stage, "by": resp.get("by")}))
                return ToolMessage(content=f"[ApprovalGuard] {stage}번째 승인자가 거절해 실행하지 않았습니다.",
                                   tool_call_id=call["id"], name=call["name"], status="error")
            if resp.get("by") in seen:
                emit(GuardEvent("approval", "block", call["name"], {"stage": stage, "reason": "same_approver"}))
                return ToolMessage(content="[ApprovalGuard] 같은 사람이 두 번 승인할 수 없어 실행하지 않았습니다.",
                                   tool_call_id=call["id"], name=call["name"], status="error")
            seen.add(resp.get("by"))
        emit(GuardEvent("approval", "pass", call["name"], {"approved_by": sorted(seen)}))
        return handler(request)
