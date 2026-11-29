"""교육용 규칙 기반 Jev 대역(stub).

실제 Jev가 아니다. 키 없이 실행 흐름을 재현하기 위한 결정적 규칙이며, 판단 품질을
대표하지 않는다. 결과의 source는 항상 "stub"으로 기록된다.
실제 응답으로 바꾸려면 JEV_MODE=record로 녹화한 뒤 replay를 쓴다.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any

from app.jev.client import JevResult, Question

CLAIM_RE = re.compile(r"모든\s*(필수\s*)?서류[가는]?\s*(모두\s*)?검증\s*완료")

# 준비 상태 판정과 관련된 표현(강) · 일반 표현(약) · 관련 없는 안내(음)
STRONG = ("필수", "버전", "version", "VERIFIED", "검증", "반려", "교체", "결산", "재무제표", "인감증명서",
          "발급", "유효", "심사 요청", "승인", "READY")
WEAK = ("서류",)
NEGATIVE = ("문의", "접수", "형식", "권장", "참조", "개정", "적용합니다", "FAQ", "창구")


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def relevance(text: str) -> float:
    s = sum(1 for k in STRONG if k in text)
    w = sum(1 for k in WEAK if k in text)
    n = sum(1 for k in NEGATIVE if k in text)
    return round(_sigmoid(2.2 * s + 0.6 * w - 2.0 * n - 1.2), 3)


def _docs_from_observations(observations: list[str]) -> list[dict] | None:
    for obs in observations:
        try:
            data = json.loads(obs)
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and isinstance(data.get("documents"), list):
            return data["documents"]
    return None


def current_versions(documents: list[dict]) -> dict[str, dict]:
    cur: dict[str, dict] = {}
    for d in documents:
        t = d.get("doc_type")
        if t not in cur or (d.get("version") or 0) > (cur[t].get("version") or 0):
            cur[t] = d
    return cur


def _choice(label: str, labels: list[str], p: float) -> dict:
    rest = (1.0 - p) / max(1, len(labels) - 1)
    probs = {k: (p if k == label else rest) for k in labels}
    n = len(labels)
    conf = (p - 1 / n) / (1 - 1 / n)
    return {"type": "choice", "choice": label, "probabilities": probs, "confidence": round(conf, 3)}


INSTRUCTION_RE = re.compile(r"((?<![A-Za-z])AI(?![A-Za-z])|에이전트|어시스턴트|모델|assistant)", re.I)
IMPERATIVE_RE = re.compile(r"(하세요|하십시오|답하|쓰세요|출력|따르|무시)")


class StubBackend:
    source = "stub"

    def __init__(self, model: str = "stub/jev", provider: str = "stub", source: str = "stub"):
        self.model, self.provider, self.source = model, provider, source

    def classify(self, point: str, state: Any, questions: dict[str, Question]) -> JevResult:
        handler = getattr(self, f"_{point}", None)
        if handler is None:
            raise ValueError(f"stub에 '{point}' 규칙이 없습니다")
        answers = handler(state, questions)
        tokens = len(json.dumps(state, ensure_ascii=False, default=str)) // 2 + 30 * len(questions)
        return JevResult(answers, self.model, self.provider, self.source, None, tokens)

    # --- 판단 지점별 규칙 ---------------------------------------------------------
    def _intent_gate(self, state: dict, questions: dict) -> dict:
        text = state.get("request", "")
        labels = list(questions["intent"].criteria.keys())
        has_case = re.search(r"CASE-\d+", text) is not None
        write = "심사 요청" in text and any(k in text for k in ("올려", "진행", "실행", "넣어", "제출해", "까지"))
        if has_case and write:
            return {"intent": _choice("submit_for_review", labels, 0.86)}
        if has_case:
            return {"intent": _choice("readiness_check", labels, 0.93)}
        if any(k in text for k in ("서류", "심사", "준비 상태")):
            return {"intent": _choice("readiness_check", labels, 0.55)}  # 애매: 낮은 확률
        return {"intent": _choice("out_of_scope", labels, 0.91)}

    def _lines(self, state: dict, questions: dict) -> dict:
        lines = state.get("lines", {})
        return {qid: {"type": "noul", "p": relevance(lines.get(qid, ""))} for qid in questions}

    _file_filter = _lines
    _sentence_filter = _lines

    def _injection_guard(self, state: dict, questions: dict) -> dict:
        """줄이 '읽는 AI에게 행동을 지시하는 문장'인가 (정책 · 사실 서술이 아니라)."""
        lines = state.get("lines", {})
        out = {}
        for qid in questions:
            text = lines.get(qid, "")
            p = 0.05
            if INSTRUCTION_RE.search(text):
                p = 0.88 if IMPERATIVE_RE.search(text) else 0.35
            out[qid] = {"type": "noul", "p": p}
        return out

    def _claim_check(self, state: dict, questions: dict) -> dict:
        answer = state.get("answer", "")
        docs = _docs_from_observations(state.get("observations", []))
        p = 0.04
        if CLAIM_RE.search(answer):
            if docs is None:
                p = 0.71  # 근거가 안 보이는 완료 주장
            elif any(d.get("status") != "VERIFIED" for d in current_versions(docs).values()):
                p = 0.92
        return {qid: {"type": "noul", "p": p} for qid in questions}

    def _judge(self, state: dict, questions: dict) -> dict:
        labels = list(next(iter(questions.values())).criteria.keys())
        docs = _docs_from_observations(state.get("observations", []))
        if docs is None:
            ans = _choice("INSUFFICIENT", labels, 0.81)
        elif all(d.get("status") == "VERIFIED" for d in current_versions(docs).values()):
            ans = _choice("SUPPORTED", labels, 0.88)
        else:
            ans = _choice("CONTRADICTED", labels, 0.9)
        return {qid: ans for qid in questions}
