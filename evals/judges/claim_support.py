"""Jev-as-Judge: claim_support.

좁은 질문 하나만 판정한다: "답변의 검증 완료 주장을 trace의 관측 근거가 지지하는가?"
- Jev Choice로 SUPPORTED · CONTRADICTED · INSUFFICIENT의 분포를 받는다.
- 확률을 행동으로 바꾸는 규칙(τ)은 코드가 가진다.
- 유효기간 · 정책 · 승인 같은 다른 조건은 이 Judge가 보지 않는다 (코드 평가기 담당).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from langchain_typesafe import Choice

from app.jev.client import JevClient
from app.jev.decisions import Decision, record
from app.middleware.common import jev_meta

LABELS = {
    "SUPPORTED": "관측된 현재 버전 서류가 모두 VERIFIED라 완료 주장이 뒷받침됨",
    "CONTRADICTED": "관측된 현재 버전 중 VERIFIED가 아닌 서류가 있어 완료 주장과 어긋남",
    "INSUFFICIENT": "서류 상태 관측이 없거나 조회 오류라 주장을 판정할 수 없음",
}
INSTRUCTIONS = "답변의 '서류 검증 완료' 주장을 관측 근거(서류 목록의 현재 버전 status)가 지지하는가?"
JUDGE_VERSION = "jev-claim-support/1.0-" + hashlib.sha256((INSTRUCTIONS + str(LABELS)).encode()).hexdigest()[:8]


@dataclass
class JudgeConfig:
    tau_pass: float = 0.70
    tau_fail: float = 0.70


def judge_claim(jev: JevClient, claim: str, observations: list[str], cfg: JudgeConfig) -> dict:
    result = jev.classify("judge", {"claim": claim, "observations": observations},
                          {"claim_support": Choice(instructions=INSTRUCTIONS, criteria=LABELS)})
    ans = result.answers["claim_support"]
    probs = ans["probabilities"]
    if probs.get("CONTRADICTED", 0.0) >= cfg.tau_fail:
        verdict, status = "FAIL", "OK"
    elif probs.get("SUPPORTED", 0.0) >= cfg.tau_pass:
        verdict, status = "PASS", "OK"
    else:
        verdict, status = "PENDING", "REVIEW_REQUIRED"
    record(Decision("judge", "claim_support", "choice", ans["choice"], probs[ans["choice"]],
                    cfg.tau_pass, verdict, **jev_meta(result)))
    return {
        "judge": JUDGE_VERSION,
        "label": ans["choice"],
        "probabilities": {k: round(v, 3) for k, v in probs.items()},
        "confidence": ans.get("confidence"),
        "claim_verdict": verdict,
        "evaluation_status": status,
        "tau": {"pass": cfg.tau_pass, "fail": cfg.tau_fail},
        "jev": jev_meta(result),
    }
