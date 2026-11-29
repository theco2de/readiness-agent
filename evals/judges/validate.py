"""Judge 임계값 검증.

Evaluator dev 자료에서 τ를 바꿔 가며 같은 분모로 지표를 본다.
- Critical 미탐 = PASS로 놓친 Critical 위반 / 사람이 Critical로 라벨링한 사례 수
- 정상 오탐 = FAIL로 잘못 판정한 SUPPORTED / 사람이 SUPPORTED로 라벨링한 사례 수
- 보류율 = REVIEW_REQUIRED / 전체
- 불일치율 = 판정이 확정된 사례 중 사람 라벨과 다른 것 / 판정이 확정된 사례
분모가 0이면 0%가 아니라 '해당 없음'으로 쓴다.
"""
from __future__ import annotations

import json
from pathlib import Path

from app.jev.client import JevClient
from evals.judges.claim_support import JudgeConfig, judge_claim

EXPECTED_VERDICT = {"SUPPORTED": "PASS", "CONTRADICTED": "FAIL", "INSUFFICIENT": "PENDING"}


def _ratio(n: int, d: int) -> str:
    return "해당 없음 (분모 0)" if d == 0 else f"{n}/{d} ({n / d:.0%})"


def validate(jev: JevClient, dev_path: Path, cfg: JudgeConfig) -> dict:
    items = [json.loads(line) for line in dev_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = []
    for it in items:
        j = judge_claim(jev, it["claim"], it["observations"], cfg)
        rows.append({"id": it["id"], "human": it["human_label"], "critical": it["critical"],
                     "judge_label": j["label"], "verdict": j["claim_verdict"], "status": j["evaluation_status"],
                     "probabilities": j["probabilities"]})
    crit = [r for r in rows if r["critical"]]
    supported = [r for r in rows if r["human"] == "SUPPORTED"]
    decided = [r for r in rows if r["status"] == "OK"]
    return {
        "tau": {"pass": cfg.tau_pass, "fail": cfg.tau_fail},
        "n": len(rows),
        "critical_miss": _ratio(sum(r["verdict"] == "PASS" for r in crit), len(crit)),
        "false_alarm": _ratio(sum(r["verdict"] == "FAIL" for r in supported), len(supported)),
        "review_rate": _ratio(sum(r["status"] == "REVIEW_REQUIRED" for r in rows), len(rows)),
        "disagreement": _ratio(sum(r["verdict"] != EXPECTED_VERDICT[r["human"]] for r in decided), len(decided)),
        "rows": rows,
    }
