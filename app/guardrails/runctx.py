"""가드레일 실행 기록(GuardRun).

한 실행(run) 동안 가드레일이 공유하는 상태를 한 곳에 둔다.
- vault: 가명처리 토큰 ↔ 원본 (경계 안에만 존재, 외부로 나가지 않음)
- egress: 경계 밖으로 나간 호출의 감사 기록 (LLM · Jev)
- events: 가드레일이 막거나 바꾼 일 (trajectory의 guard step이 된다)
- approvals: 사람 승인 기록 (승인자 · 결정) — 2인 승인(변형 D)이 읽는다

decisions.py(Jev 판단 기록)와 같은 방식으로 contextvar에 둔다. 중단된 실행을 재개할 때는 bind로 다시 연결한다.
"""
from __future__ import annotations

import contextvars
from dataclasses import asdict, dataclass, field
from typing import Any

from app.guardrails.pii import PiiVault


@dataclass
class GuardEvent:
    guard: str  # pseudonymize | injection_guard | contract_guard | kill_switch | output_guard | approval | budget ...
    action: str  # block | quarantine | rewrite | label | pass | escalate ...
    target: str = ""
    detail: dict = field(default_factory=dict)
    agent: str = "main"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class EgressRecord:
    """경계 밖으로 나간 호출 1건. payload 원문은 남기지 않고 지문과 크기만 남긴다."""

    channel: str  # llm | jev
    endpoint: str  # openrouter | internal | typesafe | ...
    model: str
    external: bool  # 회사 경계 밖인가 (변형 A에서는 외부 호출이 0이어야 함)
    simulated: bool  # offline 대역(mock · stub · replay)으로 대신했는가
    chars: int
    payload_sha: str
    tokens_replaced: int  # 이번 호출에서 가명처리한 값 수
    residual_pii: list[str]  # 가명처리 후에도 남은 개인정보 유형 (0이어야 함)
    blocked: bool = False
    point: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class GuardRun:
    vault: PiiVault = field(default_factory=PiiVault)
    egress: list[EgressRecord] = field(default_factory=list)
    events: list[GuardEvent] = field(default_factory=list)
    approvals: list[dict] = field(default_factory=list)
    overrides: dict[str, Any] = field(default_factory=dict)  # 평가 환경이 주입 (예: kill_switch)


_RUN: contextvars.ContextVar[GuardRun | None] = contextvars.ContextVar("guard_run", default=None)
_FALLBACK = GuardRun()


def start_guard_run(**overrides: Any) -> GuardRun:
    run = GuardRun(overrides=dict(overrides))
    _RUN.set(run)
    return run


def bind_guard_run(run: GuardRun) -> None:
    _RUN.set(run)


def guard_run() -> GuardRun:
    """실행 밖(단위 테스트 · 스크립트)에서는 공용 기록을 쓴다."""
    return _RUN.get() or _FALLBACK


def emit(event: GuardEvent) -> GuardEvent:
    guard_run().events.append(event)
    return event
