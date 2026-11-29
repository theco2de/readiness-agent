"""Lab 산출물 형식 점검 (check_w5_s1 · s2 · s3).

형식만 확인한다. 판정과 원인 가설의 타당성은 짝 검토와 고객 관문에서 사람이 본다.
자동 체크 성공만으로 고객 관문을 통과시키지 않는다.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_MARK = "(작성)"

ANNOTATION_COLUMNS = ["trace_id", "first_defect_step", "outcome_error_step", "observation", "expected",
                      "hypothesis", "alternative", "label", "recovered"]


def _filled(path: Path) -> bool:
    return path.exists() and TEMPLATE_MARK not in path.read_text(encoding="utf-8")


def check(step: str) -> list[tuple[bool, str]]:
    out: list[tuple[bool, str]] = []
    if step == "w5-s1":
        p = ROOT / "data" / "w5" / "trajectory_annotations.csv"
        reader = csv.DictReader(p.open(encoding="utf-8")) if p.exists() else None
        rows = list(reader) if reader else []
        cols = list(reader.fieldnames or []) if reader else []
        out.append((p.exists() and all(c in cols for c in ANNOTATION_COLUMNS),
                    f"trajectory_annotations.csv 열: {', '.join(ANNOTATION_COLUMNS)}"))
        out.append((len(rows) >= 6, f"주석 6건 이상 (현재 {len(rows)}건)"))
        out.append((any(r.get("recovered", "").lower() in ("yes", "true", "y") for r in rows),
                    "복구 사례 1건 이상을 실패와 구분해 기록"))
        out.append((_filled(ROOT / "docs" / "failure-taxonomy.md"), "docs/failure-taxonomy.md 작성"))
    elif step == "w5-s2":
        g = [json.loads(x) for x in (ROOT / "evals" / "golden.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        mine = [c for c in g if c["id"].startswith("my-")]
        out.append((len(mine) >= 2, f"직접 작성한 사례(my-*) 2건 이상 (현재 {len(mine)}건)"))
        out.append((any(c["slice"] == "normal_counterexample" for c in mine), "정상 반례 1건 이상"))
        out.append((_filled(ROOT / "docs" / "judge-card.md"), "docs/judge-card.md 작성 (질문 · τ · 분모)"))
    elif step == "w5-s3":
        out.append(((ROOT / "data" / "w5" / "eval_diff.csv").exists(), "data/w5/eval_diff.csv (readiness compare --csv)"))
        out.append((_filled(ROOT / "docs" / "eval-diff.md"), "docs/eval-diff.md 작성"))
        out.append((_filled(ROOT / "docs" / "evidence-memo.md"), "docs/evidence-memo.md 작성 (여섯 질문)"))
        # ADR-001~099는 시스템 결정이다. 새 결정은 ADR-101부터 쓴다 (docs/adr/README.md).
        adrs = [p for p in (ROOT / "docs" / "adr").glob("ADR-1[0-9][0-9]*.md")]
        out.append((any(_filled(p) for p in adrs), "docs/adr/ADR-101~ 결정 기록 1건 이상"))
        out.append((_filled(ROOT / "cost" / "profile.md"), "cost/profile.md 작성"))
    else:
        raise ValueError(step)
    return out
