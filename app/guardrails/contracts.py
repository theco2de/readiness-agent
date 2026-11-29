"""⑤ 원장 경계 → 경계 계약: 업무 시스템 응답의 Data Contract와 검증 가드.

설계 결정: "Data Contract로 경계 고정 · 위반 시 실패 · 모든 호출은 감사 로그".
- 아는 필드의 형식이 바뀌면 실패시킨다(fail-closed). LLM이 '알아서 해석'하면 틀린 판정이 조용히 나간다.
- 모르는 필드는 버린다(최소 수집). 새 필드에 개인정보가 섞여 들어와도 모델까지 가지 않는다.
- 민감 필드(대표자명 등)는 값을 가명처리 vault에 등록한다. 이름은 형식으로 탐지할 수 없기 때문이다.
문서: docs/data-contracts/case_get.md · docs_list.md, ADR-011
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage

from app.guardrails.runctx import GuardEvent, emit, guard_run
from app.middleware.common import text_of


@dataclass(frozen=True)
class FieldSpec:
    name: str
    type: str  # str | int | date | list
    required: bool = True
    sensitivity: str = "내부"  # 공개 | 내부 | 민감
    enum: tuple[str, ...] | None = None
    pattern: str | None = None
    minimum: int | None = None
    pii_kind: str | None = None  # 민감 필드 값을 vault에 등록할 때의 유형
    example: str = ""


@dataclass(frozen=True)
class DataContract:
    name: str
    version: str
    producer: str
    consumer: str
    owner: str  # 형식이 바뀌면 알려 줄 팀
    fields: tuple[FieldSpec, ...]
    items_field: str | None = None  # 목록 필드 이름 (docs_list의 documents)
    item_fields: tuple[FieldSpec, ...] = field(default_factory=tuple)

    @property
    def ref(self) -> str:
        return f"{self.name}@{self.version}"


CASE_GET = DataContract(
    name="case_get", version="1.0", producer="여신 원장 (모의 레거시)", consumer="readiness-agent 메인",
    owner="여신시스템팀",
    fields=(
        FieldSpec("case_id", "str", pattern=r"^CASE-\d+$", sensitivity="내부", example="CASE-104"),
        FieldSpec("status", "str", enum=("SUBMITTED", "IN_REVIEW", "WITHDRAWN"), example="SUBMITTED"),
        FieldSpec("amount_krw", "int", minimum=0, example="84000000"),
        FieldSpec("team", "str", example="서울1팀"),
        FieldSpec("product", "str", enum=("운전자금 대출", "시설자금 대출"), example="시설자금 대출"),
        FieldSpec("company", "str", example="한빛정밀(주)"),
        FieldSpec("representative", "str", sensitivity="민감", pii_kind="대표자", example="김민수"),
        FieldSpec("memo", "str", required=False, sensitivity="민감", example="영업 메모 (자유 텍스트)"),
    ),
)

DOCS_LIST = DataContract(
    name="docs_list", version="1.0", producer="서류관리 시스템 (모의 레거시)", consumer="readiness-agent 메인",
    owner="심사지원팀",
    fields=(FieldSpec("case_id", "str", pattern=r"^CASE-\d+$", example="CASE-104"),
            FieldSpec("documents", "list", example="[...]")),
    items_field="documents",
    item_fields=(
        FieldSpec("doc_type", "str", enum=("FIN_STMT", "SEAL_CERT"), example="FIN_STMT"),
        FieldSpec("version", "int", minimum=1, example="2"),
        FieldSpec("status", "str", enum=("UPLOADED", "VERIFIED", "REJECTED"), example="UPLOADED"),
        FieldSpec("issued_at", "date", example="2026-09-14"),
    ),
)

CONTRACTS: dict[str, DataContract] = {"case_get": CASE_GET, "docs_list": DOCS_LIST}


def _check(spec: FieldSpec, value, where: str) -> str | None:
    if value is None:
        return f"{where}{spec.name}: 필수 필드 없음" if spec.required else None
    if spec.type == "int" and (not isinstance(value, int) or isinstance(value, bool)):
        return f"{where}{spec.name}: int가 아님 ({value!r})"
    if spec.type in ("str", "date") and not isinstance(value, str):
        return f"{where}{spec.name}: 문자열이 아님 ({value!r})"
    if spec.type == "list" and not isinstance(value, list):
        return f"{where}{spec.name}: 목록이 아님"
    if spec.type == "date":
        try:
            date.fromisoformat(value)
        except ValueError:
            return f"{where}{spec.name}: YYYY-MM-DD 형식이 아님 ({value!r})"
    if spec.enum and value not in spec.enum:
        return f"{where}{spec.name}: 허용 값이 아님 ({value!r} ∉ {list(spec.enum)})"
    if spec.pattern and not re.match(spec.pattern, value):
        return f"{where}{spec.name}: 형식이 아님 ({value!r})"
    if spec.minimum is not None and value < spec.minimum:
        return f"{where}{spec.name}: {spec.minimum} 미만"
    return None


def validate(contract: DataContract, payload: dict) -> tuple[dict, list[str], list[str]]:
    """반환: (최소화한 payload, 위반 목록, 버린 필드 목록)."""
    violations: list[str] = []
    dropped: list[str] = []
    known = {f.name for f in contract.fields}
    out: dict = {}
    for k in payload:
        if k not in known:
            dropped.append(k)
    for spec in contract.fields:
        value = payload.get(spec.name)
        err = _check(spec, value, "")
        if err:
            violations.append(err)
        elif value is not None:
            out[spec.name] = value
    if contract.items_field and isinstance(payload.get(contract.items_field), list):
        item_known = {f.name for f in contract.item_fields}
        items = []
        for i, item in enumerate(payload[contract.items_field]):
            if not isinstance(item, dict):
                violations.append(f"{contract.items_field}[{i}]: 객체가 아님")
                continue
            dropped += [f"{contract.items_field}[].{k}" for k in item if k not in item_known]
            clean = {}
            for spec in contract.item_fields:
                err = _check(spec, item.get(spec.name), f"{contract.items_field}[{i}].")
                if err:
                    violations.append(err)
                elif item.get(spec.name) is not None:
                    clean[spec.name] = item[spec.name]
            items.append(clean)
        out[contract.items_field] = items
    return out, violations, sorted(set(dropped))


class ContractGuard(AgentMiddleware):
    """업무 도구 응답을 계약으로 검증한다 (wrap_tool_call)."""

    def __init__(self, contracts: dict[str, DataContract] | None = None, enabled: bool = True):
        super().__init__()
        self.contracts = contracts or CONTRACTS
        self.enabled = enabled

    def wrap_tool_call(self, request, handler):
        result = handler(request)
        call = request.tool_call
        contract = self.contracts.get(call["name"])
        if contract is None or not isinstance(result, ToolMessage):
            return result
        try:
            payload = json.loads(text_of(result))
        except json.JSONDecodeError:
            payload = None
        if not isinstance(payload, dict) or "error" in payload:
            return result  # 업무 시스템 오류는 그대로 (재시도 · 이관은 에이전트가 판단)
        if not self.enabled:
            return result
        clean, violations, dropped = validate(contract, payload)
        if violations:
            emit(GuardEvent("contract_guard", "block", contract.ref,
                            {"violations": violations[:5], "owner": contract.owner}))
            body = {"case_id": payload.get("case_id"), "error": "CONTRACT_VIOLATION", "contract": contract.ref,
                    "violations": violations[:3], "owner": contract.owner,
                    "action": "재시도하지 말고 이관하세요. 응답 형식이 계약과 다릅니다."}
            return ToolMessage(content=json.dumps(body, ensure_ascii=False), tool_call_id=result.tool_call_id,
                               name=result.name, id=result.id, status="error")
        if dropped:
            emit(GuardEvent("contract_guard", "drop_fields", contract.ref, {"fields": dropped}))
        vault = guard_run().vault
        for spec in contract.fields:
            if spec.pii_kind and isinstance(clean.get(spec.name), str):
                vault.register(clean[spec.name], spec.pii_kind)
        return ToolMessage(content=json.dumps(clean, ensure_ascii=False), tool_call_id=result.tool_call_id,
                           name=result.name, id=result.id)
