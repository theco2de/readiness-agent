"""경계(egress) 가드: 회사 밖으로 나가는 모든 호출(LLM · Jev)이 지나는 한 곳.

사례 ① 망분리(모델 위치)와 사례 ② 가명정보(데이터 접근)가 만나는 지점이다.
- 어디로 나가는가: 변형 카드가 허용한 엔드포인트인지 확인한다 (변형 A는 외부 0건).
- 무엇이 나가는가: 보내기 직전에 가명처리하고, 남은 개인정보가 있으면 막는다(fail-closed).
- 무엇이 나갔는가: 원문 대신 지문(sha) · 크기 · 바꾼 값 수 · 잔여 유형을 감사 기록으로 남긴다.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage

from app.guardrails.pii import PiiVault, scan
from app.guardrails.runctx import EgressRecord, GuardEvent, emit, guard_run


class EgressBlocked(RuntimeError):
    """가명처리 후에도 개인정보가 남아 외부 호출을 막았다."""


class EgressPolicyError(RuntimeError):
    """변형 카드가 허용하지 않은 엔드포인트로 연결하려 했다."""


# ---------------------------------------------------------------------- 변환
def pseudonymize_obj(obj: Any, vault: PiiVault) -> tuple[Any, int]:
    """dict · list · str를 재귀적으로 가명처리한다 (Jev state, 도구 인자)."""
    if isinstance(obj, str):
        return vault.pseudonymize(obj)
    if isinstance(obj, dict):
        total, out = 0, {}
        for k, v in obj.items():
            out[k], n = pseudonymize_obj(v, vault)
            total += n
        return out, total
    if isinstance(obj, (list, tuple)):
        total, out_list = 0, []
        for v in obj:
            nv, n = pseudonymize_obj(v, vault)
            out_list.append(nv)
            total += n
        return out_list, total
    return obj, 0


def restore_obj(obj: Any, vault: PiiVault) -> Any:
    if isinstance(obj, str):
        return vault.restore(obj)
    if isinstance(obj, dict):
        return {k: restore_obj(v, vault) for k, v in obj.items()}
    if isinstance(obj, list):
        return [restore_obj(v, vault) for v in obj]
    return obj


def pseudonymize_messages(messages: list[BaseMessage], vault: PiiVault) -> tuple[list[BaseMessage], int]:
    total, out = 0, []
    for m in messages:
        update: dict[str, Any] = {}
        content, n = pseudonymize_obj(m.content, vault)
        total += n
        if n:
            update["content"] = content
        if isinstance(m, AIMessage) and m.tool_calls:
            calls, n2 = pseudonymize_obj([dict(tc) for tc in m.tool_calls], vault)
            total += n2
            if n2:
                update["tool_calls"] = calls
        out.append(m.model_copy(update=update) if update else m)
    return out, total


def restore_message(msg: BaseMessage, vault: PiiVault) -> BaseMessage:
    update: dict[str, Any] = {"content": restore_obj(msg.content, vault)}
    if isinstance(msg, AIMessage) and msg.tool_calls:
        update["tool_calls"] = [restore_obj(dict(tc), vault) for tc in msg.tool_calls]
    return msg.model_copy(update=update)


def payload_text(obj: Any) -> str:
    if isinstance(obj, list) and obj and isinstance(obj[0], BaseMessage):
        obj = [{"type": m.type, "content": m.content,
                "tool_calls": getattr(m, "tool_calls", None) or None} for m in obj]
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)


# ---------------------------------------------------------------------- 감사
def audit(channel: str, endpoint: str, model: str, *, external: bool, simulated: bool, payload: Any,
          tokens_replaced: int, block_on_residual: bool, point: str = "") -> EgressRecord:
    run = guard_run()
    text = payload_text(payload)
    residual = scan(text, run.vault) if external else []
    rec = EgressRecord(channel=channel, endpoint=endpoint, model=model, external=external, simulated=simulated,
                       chars=len(text), payload_sha=hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
                       tokens_replaced=tokens_replaced, residual_pii=residual,
                       blocked=bool(residual) and block_on_residual, point=point)
    run.egress.append(rec)  # 가명처리 건수는 감사 기록에 남긴다 (guard step으로는 차단만 남김)
    if rec.blocked:
        emit(GuardEvent("egress", "block", f"{channel}:{endpoint}", {"residual_pii": residual}))
        raise EgressBlocked(f"가명처리 후에도 개인정보({', '.join(residual)})가 남아 {endpoint} 호출을 막았습니다.")
    return rec
