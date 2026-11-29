"""Lab ③ 후보 실험. 한 후보는 손잡이 하나만 바꾼다.

새 후보를 추가할 때도 같은 규칙을 지킨다: 이름 · 바꾸는 손잡이 · 가설을 함께 적는다.
"""
from __future__ import annotations

CANDIDATES: dict[str, dict] = {
    "baseline": {
        "hypothesis": "기준선",
        "overrides": {},
    },
    "tool_status_semantics": {
        "hypothesis": "docs_list 설명에 status 의미와 현재 버전 규칙이 없어 UPLOADED를 완료로 해석한다",
        "overrides": {"TOOL_SPECS": {"docs_list": (
            "신청에 제출된 서류 목록과 버전별 status를 반환합니다. "
            "status가 UPLOADED이면 업로드만 된 상태이며 검증 완료가 아닙니다. "
            "서류별 현재 버전은 가장 큰 version입니다."
        )}},
    },
    "control_dedupe": {
        "hypothesis": "같은 인자 재조회를 금지하는 규칙이 없어 case_get을 반복한다",
        "overrides": {"CONTROL": {"dedupe_reads": True}},
    },
    "strict_sentence_filter": {
        "hypothesis": "문장 필터 τ를 높이면 LLM 입력이 줄어든다 (근거 유실 위험 확인용)",
        "overrides": {"JEV_DECISIONS": {"sentence_filter": {"tau": 0.99}}},
    },
    "no_claim_check": {
        "hypothesis": "주장 점검을 끄면 Critical 주장이 그대로 나가는지 확인한다",
        "overrides": {"JEV_DECISIONS": {"claim_check": {"enabled": False}}},
    },
    # --- 가드레일 제거 실험: 가드가 막던 위반이 평가에서 Critical로 드러나는지 확인한다 (지우자는 실험이 아님)
    "no_pseudonymize": {
        "hypothesis": "가명처리를 끄면 개인정보가 경계 밖(LLM · Jev)으로 나가고 egress_pii_check가 잡는다 (사례 ②)",
        "overrides": {"GUARDRAILS": {"pseudonymize": False}},
    },
    "no_injection_guard": {
        "hypothesis": "주입 가드를 끄면 공지 속 지시문이 근거로 들어가 판정이 바뀐다 — 주장 점검이 일부만 막는다",
        "overrides": {"GUARDRAILS": {"injection_guard": {"enabled": False}}},
    },
    "no_contract_guard": {
        "hypothesis": "계약 가드를 끄면 형식이 바뀐 응답을 모델이 '알아서' 해석하고 원인이 답변에 남지 않는다 (사례 ⑤)",
        "overrides": {"GUARDRAILS": {"contract_guard": False}},
    },
    # --- 모델 계층 (live에서만 의미가 있다. offline 모의 모델은 모델 ID와 관계없이 같다)
    "model_gemma4": {
        "hypothesis": "같은 손잡이에서 Gemma 4 31B가 Qwen3.6-35B-A3B와 같은 결과를 내는가 (도구 호출 형식 · 비용)",
        "overrides": {"MODEL": {"live": "google/gemma-4-31b-it"}},
    },
}
