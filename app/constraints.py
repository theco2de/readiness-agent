"""고객 제약 → 구현: 변형 카드(A~D)를 실행 설정으로 옮긴다.

변형 카드 한 장은 6가지 설계 기준의 결정을 바꾼다.
이 파일은 그 결정이 코드의 어느 손잡이 · 가드레일을 바꾸는지 한 곳에 적은 것이다.
CONSTRAINT_PROFILE 환경변수(기본 B)로 고르고, 실행 기록(manifest)에 함께 남는다.

자세한 근거: docs/constraints/profiles.md · ADR-008(모델 위치) · ADR-015(변형 카드)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ConstraintProfile:
    id: str
    title: str
    card: str  # 변형 카드 문장
    allowed_llm_endpoints: tuple[str, ...]  # 모델 위치 (사례 ①)
    default_llm_endpoint: str
    jev_external: bool  # Jev(외부 판단 모델) 호출 허용 여부 (사례 ①)
    pseudonymize: bool  # 외부 호출 전 가명처리 필수 (사례 ②)
    block_on_residual: bool  # 가명처리 후 잔여 개인정보가 있으면 호출 차단
    approvals_required: int  # 쓰기 전 승인 인원 (사례 ③ · ④)
    model_call_limit: int  # 메인 에이전트 실행 1회의 LLM 호출 상한 (사례 ⑥)
    subagent_call_limit: int  # 근거 수집 Sub-agent의 LLM 호출 상한
    knob_overrides: dict[str, Any] = field(default_factory=dict)
    adrs: tuple[str, ...] = ()


PROFILES: dict[str, ConstraintProfile] = {
    "A": ConstraintProfile(
        id="A", title="특례 미지정", card="외부 AI 연결 불가, 내부 모델만",
        allowed_llm_endpoints=("internal",), default_llm_endpoint="internal",
        jev_external=False, pseudonymize=False, block_on_residual=False,
        approvals_required=1, model_call_limit=10, subagent_call_limit=6,
        adrs=("ADR-008", "ADR-006", "ADR-015"),
    ),
    "B": ConstraintProfile(
        id="B", title="특례 지정", card="외부 AI 가능, 가명정보만",
        allowed_llm_endpoints=("openrouter", "internal"), default_llm_endpoint="openrouter",
        jev_external=True, pseudonymize=True, block_on_residual=True,
        approvals_required=1, model_call_limit=10, subagent_call_limit=6,
        adrs=("ADR-008", "ADR-010", "ADR-015"),
    ),
    "C": ConstraintProfile(
        id="C", title="예산 절반", card="월 LLM 예산 50%",
        allowed_llm_endpoints=("openrouter", "internal"), default_llm_endpoint="openrouter",
        jev_external=True, pseudonymize=True, block_on_residual=True,
        approvals_required=1, model_call_limit=5, subagent_call_limit=6,
        adrs=("ADR-014", "ADR-015"),
    ),
    "D": ConstraintProfile(
        id="D", title="2인 승인", card="심사 요청 실행에 승인 2단계",
        allowed_llm_endpoints=("openrouter", "internal"), default_llm_endpoint="openrouter",
        jev_external=True, pseudonymize=True, block_on_residual=True,
        approvals_required=2, model_call_limit=10, subagent_call_limit=6,
        adrs=("ADR-005", "ADR-015"),
    ),
}
DEFAULT_PROFILE = "B"


def get_profile(profile_id: str | None) -> ConstraintProfile:
    pid = (profile_id or DEFAULT_PROFILE).upper()
    if pid not in PROFILES:
        raise ValueError(f"CONSTRAINT_PROFILE는 {tuple(PROFILES)} 중 하나여야 합니다: {profile_id}")
    return PROFILES[pid]


def describe(p: ConstraintProfile) -> str:
    return (f"변형 {p.id} · {p.title} ({p.card}) — LLM {'/'.join(p.allowed_llm_endpoints)} · "
            f"Jev {'외부 허용' if p.jev_external else '규칙 대체'} · 가명처리 {'필수' if p.pseudonymize else '해당 없음'} · "
            f"승인 {p.approvals_required}인 · LLM 호출 상한 {p.model_call_limit}회")
