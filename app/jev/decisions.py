"""Jev 판단 기록(DecisionLog).

Jev 판단도 trajectory의 관측(Observation)이다. 미들웨어가 판단을 내릴 때마다
여기에 남기고, harness가 실행 기록에 합친다.
"""
from __future__ import annotations

import contextvars
import itertools
from dataclasses import asdict, dataclass, field
from typing import Any

_SEQ = itertools.count(1)


@dataclass
class Decision:
    point: str  # intent_gate | file_filter | sentence_filter | claim_check | judge
    question_id: str
    qtype: str  # noul | choice | score
    answer: Any  # noul: p, choice: 선택 라벨
    p: float  # 행동 기준이 된 확률 (noul 값 또는 선택 라벨의 확률)
    threshold: float | None
    action: str  # keep | drop | proceed | escalate | rewrite | pass ...
    model: str
    provider: str
    source: str  # live | replay | stub | record
    request_id: str | None = None
    input_tokens: int | None = None
    extra: dict = field(default_factory=dict)
    seq: int = field(default_factory=lambda: next(_SEQ))

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class JevRequest:
    """요청 단위 사용량(비용 계산용). 한 요청에 질문이 여러 개여도 한 번만 기록한다."""

    point: str
    questions: int
    input_tokens: int | None
    source: str
    model: str
    provider: str


_LOG: contextvars.ContextVar[list[Decision] | None] = contextvars.ContextVar("jev_decisions", default=None)
_REQ: contextvars.ContextVar[list[JevRequest] | None] = contextvars.ContextVar("jev_requests", default=None)


def start_log() -> list[Decision]:
    """한 실행(run)의 판단 기록을 시작한다. 반환된 리스트에 판단이 쌓인다."""
    log: list[Decision] = []
    _LOG.set(log)
    _REQ.set([])
    return log


def bind(log: list[Decision], requests: list[JevRequest]) -> None:
    """중단된 실행을 재개할 때 같은 기록 리스트를 다시 연결한다."""
    _LOG.set(log)
    _REQ.set(requests)


def current_requests() -> list[JevRequest]:
    reqs = _REQ.get()
    return reqs if reqs is not None else []


def record_request(req: JevRequest) -> None:
    reqs = _REQ.get()
    if reqs is not None:
        reqs.append(req)


def current_log() -> list[Decision] | None:
    return _LOG.get()


def record(decision: Decision) -> Decision:
    log = _LOG.get()
    if log is not None:
        log.append(decision)
    return decision
