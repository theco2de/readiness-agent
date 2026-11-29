"""Lab ①용 Trace Corpus 만들기와 실행 기록 보기.

  readiness corpus            → data/w5/traces/T01.json … (기준선 + 결함을 일부러 넣은 후보 실행을 섞음)
  readiness trace T07         → 타임라인 출력 (python -m harness.trajectory T01과 같은 용도)
  readiness trace rd-007      → 최근 평가 실행의 해당 사례

_key.json에는 어떤 후보에서 나온 기록인지 적혀 있다. 정답 키이므로 분석 전에는 보지 않는다.
"""
from __future__ import annotations

import csv
import json
import random
from pathlib import Path

from app.config import Settings
from harness.loop import run

ROOT = Path(__file__).resolve().parent.parent
TRACE_DIR = ROOT / "data" / "w5" / "traces"
CORPUS_CANDIDATES = ("baseline", "strict_sentence_filter", "no_claim_check")


def build_corpus(settings: Settings, seed: int = 5) -> Path:
    TRACE_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for cand in CORPUS_CANDIDATES:
        out = run(cand, settings=settings)
        for line in (out / "results.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            traj = json.loads((out / "trajectories" / f"{r['case_id']}-t{r['trial']}.json").read_text(encoding="utf-8"))
            items.append((cand, r, traj))
    random.Random(seed).shuffle(items)
    key, index = {}, []
    for i, (cand, r, traj) in enumerate(items, 1):
        tid = f"T{i:02d}"
        (TRACE_DIR / f"{tid}.json").write_text(json.dumps(
            {"trace_id": tid, "input": r["input"], "slice": r["slice"], "expected": r["expected"],
             "trajectory": traj}, ensure_ascii=False, indent=2), encoding="utf-8")
        key[tid] = {"candidate": cand, "case_id": r["case_id"], "verdict": r["verdict"]}
        index.append({"trace_id": tid, "slice": r["slice"], "input": r["input"]})
    (TRACE_DIR / "_key.json").write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")
    with (TRACE_DIR / "index.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["trace_id", "slice", "input"])
        w.writeheader()
        w.writerows(index)
    return TRACE_DIR


def load_trace(ref: str, settings: Settings) -> dict:
    p = TRACE_DIR / f"{ref}.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    latest = (settings.runs_dir / "LATEST").read_text(encoding="utf-8").strip()
    tdir = settings.runs_dir / latest / "trajectories"
    match = sorted(tdir.glob(f"{ref}-t*.json"))
    if not match:
        raise FileNotFoundError(f"{ref}: data/w5/traces 또는 최근 실행({latest})에 없습니다")
    return {"trace_id": match[0].stem, "trajectory": json.loads(match[0].read_text(encoding="utf-8"))}


def format_timeline(trace: dict) -> str:
    t = trace["trajectory"]
    lines = [f"# {trace['trace_id']} · {t['input']}"]
    if trace.get("expected"):
        lines.append(f"기대: {json.dumps(trace['expected'], ensure_ascii=False)}")
    for s in t["steps"]:
        if s["kind"] == "jev":
            a = s["args"]
            detail = f"{a['question_id']} → {a['answer']} (p={a['p']}, τ={a['threshold']}, {a['source']})"
        elif s["kind"] == "action":
            detail = json.dumps(s["args"], ensure_ascii=False)[:80]
            if s.get("observation"):
                detail += "  ⇒ " + s["observation"].replace("\n", " ")[:110]
        else:
            detail = (s.get("observation") or json.dumps(s["args"], ensure_ascii=False))[:140]
        lines.append(f"{s['id']:>4} {s['agent']:<18} {s['kind']:<9} {s['name']:<22} {s.get('status') or '':<14} {detail}")
    lines.append(f"\n최종 답변:\n{t.get('final_answer') or '(승인 대기 중)'}")
    return "\n".join(lines)
