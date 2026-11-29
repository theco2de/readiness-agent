"""비용 가정과 계산.

- Jev: 공개 가격(입력 백만 토큰당 $0.042, 출력 무료) (docs.typesafe.ai/models, 2026-11-06 확인).
- LLM: app/models.py의 MODEL_CATALOG(OpenRouter models API, 2026-11-06 확인)에서 모델별 단가를 읽는다.
  offline에서는 실제 토큰 수가 없으므로 경계 밖 호출 감사 기록(egress)의 문자 수로 입력 토큰을 **추정**한다
  (한국어 · JSON 혼합 기준 약 2.5자 = 1토큰). 출력 토큰은 잴 수 없어 비용에서 뺀다 — 요약에 '추정'으로 표시한다.
"""
from __future__ import annotations

from app.models import MODEL_CATALOG

PRICES_USD_PER_MTOK = {"jev": {"input": 0.042, "output": 0.0}}
CHARS_PER_TOKEN = 2.5


def jev_cost(requests: list[dict]) -> dict:
    tokens = sum(r.get("input_tokens") or 0 for r in requests)
    paid = sum(r.get("input_tokens") or 0 for r in requests if r.get("source") in ("live", "record"))
    return {
        "requests": len(requests),
        "input_tokens": tokens,
        "billable_input_tokens": paid,  # stub · replay는 실제 과금이 없다
        "usd": round(paid / 1_000_000 * PRICES_USD_PER_MTOK["jev"]["input"], 6),
    }


def llm_input_estimate(egress: list[dict], model: str) -> dict:
    """LLM 입력 토큰 · 비용 추정 (경계 밖 호출 기록 기준). 단가를 모르는 모델이면 usd=None."""
    calls = [e for e in egress if e["channel"] == "llm"]
    tokens = int(sum(e["chars"] for e in calls) / CHARS_PER_TOKEN)
    card = MODEL_CATALOG.get(model)
    usd = round(tokens / 1_000_000 * card.usd_in_per_m, 6) if card else None
    return {"calls": len(calls), "input_tokens_est": tokens, "input_usd_est": usd}
