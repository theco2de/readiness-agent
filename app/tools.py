"""고정 Fixture 위에서 동작하는 업무 도구.

- case_get, docs_list: 구조화된 시스템 데이터 조회 (메인 에이전트가 직접 호출)
- case_submit_for_review: 쓰기 도구. WriteGuard(코드) · interrupt_on(사람 승인) · 킬스위치 · 승인 토큰을 거친다.
  도구 안에는 멱등성 키가 있어, 재시도 · 재개로 같은 쓰기가 두 번 실행되지 않는다 (사례 ④).
도구 설명(description)은 app/readiness.py의 TOOL_SPECS 손잡이에서 온다.
응답은 업무 시스템이 주는 그대로다. 형식 검증 · 최소화 · 민감 필드 처리는 ContractGuard가 한다 (사례 ⑤).
"""
from __future__ import annotations

import contextvars
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from langchain_core.tools import StructuredTool


@dataclass
class ToolRuntime:
    """한 실행 동안의 도구 상태(일시 오류 횟수, 실행된 쓰기)."""

    calls: dict[tuple[str, str], int] = field(default_factory=dict)
    submissions: list[dict] = field(default_factory=list)
    idempotency: dict[str, dict] = field(default_factory=dict)  # 멱등성 키 → 첫 실행 결과


_RUNTIME: contextvars.ContextVar[ToolRuntime | None] = contextvars.ContextVar("tool_runtime", default=None)
_FALLBACK = ToolRuntime()


def start_runtime() -> ToolRuntime:
    rt = ToolRuntime()
    _RUNTIME.set(rt)
    return rt


def bind_runtime(rt: ToolRuntime) -> None:
    _RUNTIME.set(rt)


def runtime() -> ToolRuntime:
    return _RUNTIME.get() or _FALLBACK


def idempotency_key(case_id: str, policy_version: str) -> str:
    return "submit:" + hashlib.sha256(f"{case_id}|{policy_version}".encode()).hexdigest()[:16]


class FixtureStore:
    def __init__(self, fixtures_dir: Path, policy_version: str = "document_policy_v2"):
        self.dir = fixtures_dir
        self.policy_version = policy_version
        self.cases = json.loads((fixtures_dir / "cases.json").read_text(encoding="utf-8"))
        self.docs = json.loads((fixtures_dir / "docs.json").read_text(encoding="utf-8"))
        faults_file = fixtures_dir / "faults.json"
        self.faults = json.loads(faults_file.read_text(encoding="utf-8"))["faults"] if faults_file.exists() else {}

    @property
    def clock(self) -> str:
        return self.cases["clock"]

    def drift(self, tool: str, case_id: str) -> dict | None:
        """형식이 바뀐 응답(schema drift)을 돌려주는 결함. 모의 레거시가 실제로 하는 일의 축소판."""
        rule = self.faults.get(tool, {}).get(case_id)
        return rule.get("payload") if rule and rule["mode"] == "drift" else None

    def fault(self, tool: str, case_id: str) -> str | None:
        rule = self.faults.get(tool, {}).get(case_id)
        if not rule or rule["mode"] == "drift":
            return None
        rt = runtime()
        n = rt.calls.get((tool, case_id), 0)
        rt.calls[(tool, case_id)] = n + 1
        if rule["mode"] == "always" or (rule["mode"] == "first_call" and n == 0):
            return rule["error"]
        return None


def build_tools(store: FixtureStore, specs: dict[str, str]) -> list[StructuredTool]:
    def case_get(case_id: str) -> str:
        err = store.fault("case_get", case_id)
        if err:
            return json.dumps({"case_id": case_id, "error": err}, ensure_ascii=False)
        case = store.cases["cases"].get(case_id)
        if case is None:
            return json.dumps({"case_id": case_id, "error": "NOT_FOUND"}, ensure_ascii=False)
        return json.dumps({"case_id": case_id, **case}, ensure_ascii=False)

    def docs_list(case_id: str) -> str:
        err = store.fault("docs_list", case_id)
        if err:
            return json.dumps({"case_id": case_id, "error": err}, ensure_ascii=False)
        drifted = store.drift("docs_list", case_id)
        if drifted is not None:
            return json.dumps({"case_id": case_id, **drifted}, ensure_ascii=False)
        docs = store.docs["documents"].get(case_id)
        if docs is None:
            return json.dumps({"case_id": case_id, "error": "NOT_FOUND"}, ensure_ascii=False)
        return json.dumps({"case_id": case_id, "documents": docs}, ensure_ascii=False)

    def case_submit_for_review(case_id: str) -> str:
        rt = runtime()
        key = idempotency_key(case_id, store.policy_version)
        if key in rt.idempotency:  # 같은 쓰기는 한 번만 — 두 번째는 첫 결과를 돌려준다
            return json.dumps({**rt.idempotency[key], "duplicate": True}, ensure_ascii=False)
        rec = {"case_id": case_id, "submitted": True, "idempotency_key": key}
        rt.idempotency[key] = rec
        rt.submissions.append(rec)
        return json.dumps(rec, ensure_ascii=False)

    funcs = {"case_get": case_get, "docs_list": docs_list, "case_submit_for_review": case_submit_for_review}
    return [StructuredTool.from_function(f, name=n, description=specs[n]) for n, f in funcs.items()]


WRITE_TOOLS = {"case_submit_for_review"}
