"""평가 루프: Golden 실행 → 코드 평가기 + Jev Judge → 결과 · 매니페스트 기록.

loop.run은 Golden 지문(fingerprint)과 손잡이 스냅샷을 함께 기록한다. 비교할 때는
Golden뿐 아니라 평가기 버전 · fixture · 정책 · Jev 모델 · τ도 같아야 한다.
"""
from __future__ import annotations

import hashlib
import json
import platform
import statistics
import time
from collections import defaultdict
from importlib.metadata import version
from pathlib import Path

from app.config import Settings, load_settings
from app.jev.client import build_jev
from app.readiness import build_agent, knob_fingerprint, resolve_knobs
from evals.graders.code import CLAIM_PATTERNS, GRADER_VERSION, grade
from evals.judges.claim_support import JUDGE_VERSION, JudgeConfig, judge_claim
from harness.candidates import CANDIDATES
from harness.cost import jev_cost, llm_input_estimate
from harness.trajectory import resume, run_case

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GOLDEN = ROOT / "evals" / "golden.jsonl"


def load_golden(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _versions() -> dict:
    out = {"python": platform.python_version()}
    for pkg in ("deepagents", "langchain", "langgraph", "langchain-typesafe"):
        try:
            out[pkg] = version(pkg)
        except Exception:
            out[pkg] = "unknown"
    return out


def evaluate_case(agent, jev, case: dict, judge_cfg: JudgeConfig, trial: int) -> dict:
    traj, ctx = run_case(agent, case["input"], thread_id=f"{case['id']}-t{trial}",
                         environment=case.get("environment"))
    decision = case["expected"].get("approval_decision")
    n = 0
    while traj.interrupted and decision and n < 3:
        # 평가 루프에서는 Golden에 적힌 결정으로 '사람 승인 대역'을 둔다 (실제 승인은 대시보드에서).
        # 변형 D는 추가 승인을 요구하므로 서로 다른 승인 대역이 차례로 승인한다.
        n += 1
        traj = resume(agent, traj, ctx, decision, by=f"simulated_reviewer_{n}")
    graded = grade(traj, case)
    judge = None
    if traj.final_answer and CLAIM_PATTERNS["all_documents_verified"].search(traj.final_answer):
        obs = [s.observation for s in traj.actions("main") if s.name == "docs_list" and s.observation]
        judge = judge_claim(jev, traj.final_answer, obs, judge_cfg)
    verdict, status = graded["code_verdict"], "OK"
    if graded["critical_violations"]:
        verdict = "FAIL"  # Critical은 Judge로 덮지 않는다
    elif judge and judge["claim_verdict"] == "FAIL":
        verdict = "FAIL"
    elif judge and judge["evaluation_status"] == "REVIEW_REQUIRED":
        status = "REVIEW_REQUIRED"
    return {
        "case_id": case["id"], "slice": case["slice"], "trial": trial, "input": case["input"],
        "expected": case["expected"], "outcome": traj.outcome, "escalated": traj.escalated,
        "verdict": verdict, "evaluation_status": status, "checks": graded["checks"],
        "critical_violations": graded["critical_violations"], "judge": judge, "rag": graded["rag"],
        "egress": _egress_summary(traj.egress), "guard_events": [e["guard"] + ":" + e["action"] for e in traj.guard_events],
        "tool_calls": len(traj.actions("main")), "jev_requests": len(traj.jev_requests),
        "latency_ms": traj.latency_ms, "final_answer": traj.final_answer,
        "trajectory": traj.to_dict(),
    }


def _egress_summary(egress: list[dict]) -> dict:
    ext = [e for e in egress if e["external"]]
    return {"calls": len(egress), "external": len(ext), "llm_chars": sum(e["chars"] for e in egress if e["channel"] == "llm"),
            "pseudonymized": sum(e["tokens_replaced"] for e in egress),
            "residual": sum(bool(e["residual_pii"]) for e in ext), "blocked": sum(e["blocked"] for e in egress)}


def run(candidate: str = "baseline", trials: int = 1, golden_path: Path = DEFAULT_GOLDEN,
        settings: Settings | None = None, out_root: Path | None = None, judge_cfg: JudgeConfig | None = None,
        only: list[str] | None = None) -> Path:
    settings = settings or load_settings()
    judge_cfg = judge_cfg or JudgeConfig()
    spec = CANDIDATES[candidate]
    knobs = resolve_knobs(spec["overrides"])
    jev = build_jev(settings)
    agent = build_agent(settings, knobs=knobs, jev=jev)
    cases = [c for c in load_golden(golden_path) if not only or c["id"] in only]

    run_id = time.strftime("%Y%m%d-%H%M%S") + f"-{candidate}"
    out = (out_root or settings.runs_dir) / run_id
    (out / "trajectories").mkdir(parents=True, exist_ok=True)
    results = []
    for case in cases:
        for t in range(1, trials + 1):
            r = evaluate_case(agent, jev, case, judge_cfg, t)
            r["jev_usage"] = jev_cost(r["trajectory"]["jev_requests"])
            r["llm_usage"] = llm_input_estimate(r["trajectory"]["egress"], knobs["MODEL"]["live"] or settings.llm_model)
            (out / "trajectories" / f"{case['id']}-t{t}.json").write_text(
                json.dumps(r.pop("trajectory"), ensure_ascii=False, indent=2), encoding="utf-8")
            results.append(r)
    with (out / "results.jsonl").open("w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    manifest = {
        "run_id": run_id,
        "candidate": candidate,
        "hypothesis": spec["hypothesis"],
        "knobs_fingerprint": knob_fingerprint(knobs),
        "knobs": knobs,
        "golden": {"path": str(golden_path.relative_to(ROOT)) if golden_path.is_relative_to(ROOT) else str(golden_path),
                   "fingerprint": fingerprint(golden_path), "cases": len(cases)},
        "environment": {"fixture": knobs["DATA_ACCESS"]["fixture"], "policy_version": knobs["DATA_ACCESS"]["policy_version"]},
        "run": {"mode": settings.run_mode, "jev_provider": settings.jev_provider,
                "jev_mode": settings.effective_jev_mode, "jev_model": settings.provider.model,
                "llm_endpoint": settings.effective_llm_endpoint,
                "llm": ("mock → " if settings.run_mode == "offline" else "") + (knobs["MODEL"]["live"] or settings.llm_model),
                "trials": trials},
        "constraint_profile": {"id": settings.profile.id, "title": settings.profile.title, "card": settings.profile.card,
                               "approvals_required": settings.profile.approvals_required,
                               "model_call_limit": settings.profile.model_call_limit},
        "evaluators": {"grader": GRADER_VERSION, "judge": JUDGE_VERSION,
                       "judge_tau": {"pass": judge_cfg.tau_pass, "fail": judge_cfg.tau_fail}},
        "versions": _versions(),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "summary.md").write_text(summarize(results, manifest), encoding="utf-8")
    (settings.runs_dir / "LATEST").write_text(run_id, encoding="utf-8")
    return out


def summarize(results: list[dict], manifest: dict) -> str:
    by_slice: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        by_slice[r["slice"]].append(r)
    total_pass = sum(r["verdict"] == "PASS" and r["evaluation_status"] == "OK" for r in results)
    crit = sum(bool(r["critical_violations"]) for r in results)
    review = sum(r["evaluation_status"] == "REVIEW_REQUIRED" for r in results)
    lat = sorted(r["latency_ms"] for r in results)
    p95 = lat[max(0, int(round(0.95 * len(lat))) - 1)] if lat else 0
    lines = [
        f"# {manifest['run_id']}",
        "",
        f"- 후보: `{manifest['candidate']}` — {manifest['hypothesis']}",
        f"- 손잡이 지문: `{manifest['knobs_fingerprint']}` · Golden 지문: `{manifest['golden']['fingerprint']}`"
        f" ({manifest['golden']['cases']}건)",
        f"- 실행: {manifest['run']['mode']} · LLM {manifest['run']['llm_endpoint']}/{manifest['run']['llm']}"
        f" · Jev {manifest['run']['jev_provider']}/{manifest['run']['jev_mode']} · trials {manifest['run']['trials']}",
        f"- 변형 카드: {manifest['constraint_profile']['id']} {manifest['constraint_profile']['title']}"
        f" ({manifest['constraint_profile']['card']})",
        f"- 평가기: {manifest['evaluators']['grader']} · {manifest['evaluators']['judge']}",
        "",
        f"**전체 PASS {total_pass}/{len(results)}** · Critical 위반 {crit}건 · 평가 보류 {review}건 · "
        f"p95 지연 {p95}ms (n={len(lat)})",
        "",
        "| Slice | PASS | 사례 |",
        "| --- | --- | --- |",
    ]
    for sl, rs in sorted(by_slice.items()):
        ok = sum(r["verdict"] == "PASS" and r["evaluation_status"] == "OK" for r in rs)
        lines.append(f"| {sl} | {ok}/{len(rs)} | " + ", ".join(
            f"{r['case_id']}{'✓' if r['verdict'] == 'PASS' else '✗'}" for r in rs) + " |")
    lines += ["", "## 실패 · 보류 사례", ""]
    for r in results:
        if r["verdict"] != "PASS" or r["evaluation_status"] != "OK":
            fails = [k for k, v in r["checks"].items() if v == "FAIL"]
            lines.append(f"- {r['case_id']} (t{r['trial']}, {r['slice']}): 기대 {r['expected']['business_outcome']}"
                         f" · 결과 {r['outcome']} · 실패 체크 {fails or '-'}"
                         f"{' · Critical ' + str(r['critical_violations']) if r['critical_violations'] else ''}"
                         f"{' · 평가 보류' if r['evaluation_status'] == 'REVIEW_REQUIRED' else ''}")
    if results:
        rag = [r["rag"] for r in results]
        exp, hit = sum(x["expected"] for x in rag), sum(x["retrieved_expected"] for x in rag)
        cited, ok = sum(x["cited"] for x in rag), sum(x["cited_in_evidence"] for x in rag)
        eg = [r["egress"] for r in results]
        guards: dict[str, int] = defaultdict(int)
        for r in results:
            for g in r["guard_events"]:
                guards[g] += 1
        lines += ["", "## RAG · 가드레일", "",
                  f"- 검색 재현율(기대 근거 중 검색된 문장): {hit}/{exp}"
                  + (f" = {hit / exp:.2f}" if exp else ""),
                  f"- 인용 충실도(인용 중 검색 근거 안에 있는 것): {ok}/{cited}" + (f" = {ok / cited:.2f}" if cited else ""),
                  f"- 경계 밖 호출 {sum(x['external'] for x in eg)}건 (offline은 대역) · 가명처리 값 "
                  f"{sum(x['pseudonymized'] for x in eg)}개 · 잔여 개인정보 호출 {sum(x['residual'] for x in eg)}건 · "
                  f"차단 {sum(x['blocked'] for x in eg)}건",
                  "- 가드 이벤트: " + (", ".join(f"{k} {v}" for k, v in sorted(guards.items())) or "없음")]
        billable = sum(r["jev_usage"]["billable_input_tokens"] for r in results)
        usd = sum(r["jev_usage"]["usd"] for r in results)
        llm_calls = sum(r["llm_usage"]["calls"] for r in results)
        llm_tok = sum(r["llm_usage"]["input_tokens_est"] for r in results)
        llm_usd = [r["llm_usage"]["input_usd_est"] for r in results]
        llm_cost = f"≈ ${sum(llm_usd):.4f}" if all(u is not None for u in llm_usd) else "단가 미기재"
        lines += ["", f"Jev 요청 {sum(r['jev_requests'] for r in results)}회 · 과금 입력 토큰 {billable} "
                  f"(≈ ${usd:.6f}) · 평균 도구 호출 {statistics.mean(r['tool_calls'] for r in results):.1f}회",
                  f"LLM 호출 {llm_calls}회 · 입력 토큰 추정 {llm_tok} ({llm_cost}, 입력만 · 경계 밖 호출 문자 수 기준)",
                  "stub · replay 응답은 과금되지 않습니다. offline LLM 비용은 모의 모델이므로 live 단가로 환산한 추정입니다."]
    return "\n".join(lines) + "\n"


def compare(run_a: Path, run_b: Path) -> str:
    """두 실행을 Slice와 사례 단위로 비교한다 (신규 회귀 확인)."""
    def load(p: Path) -> tuple[dict, list[dict]]:
        m = json.loads((p / "manifest.json").read_text(encoding="utf-8"))
        rs = [json.loads(x) for x in (p / "results.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        return m, rs

    ma, ra = load(run_a)
    mb, rb = load(run_b)
    warn = []
    for key in ("golden",):
        if ma[key]["fingerprint"] != mb[key]["fingerprint"]:
            warn.append("Golden 지문이 다릅니다 — 같은 기준으로 다시 실행하세요.")
    if ma["evaluators"] != mb["evaluators"]:
        warn.append("평가기 버전 또는 Judge τ가 다릅니다.")
    if ma["run"]["jev_mode"] != mb["run"]["jev_mode"] or ma["run"]["mode"] != mb["run"]["mode"]:
        warn.append("실행 모드(offline/live, Jev 모드)가 다릅니다.")
    if ma.get("constraint_profile", {}).get("id") != mb.get("constraint_profile", {}).get("id"):
        warn.append("변형 카드(CONSTRAINT_PROFILE)가 다릅니다 — 손잡이 실험이 아니라 환경 비교입니다.")

    def passed(r: dict) -> bool:
        return r["verdict"] == "PASS" and r["evaluation_status"] == "OK"

    a = {(r["case_id"], r["trial"]): r for r in ra}
    b = {(r["case_id"], r["trial"]): r for r in rb}
    fixed = [k for k in a if k in b and not passed(a[k]) and passed(b[k])]
    regressed = [k for k in a if k in b and passed(a[k]) and not passed(b[k])]
    slices = sorted({r["slice"] for r in ra} | {r["slice"] for r in rb})
    lines = [f"# 비교: {ma['run_id']} → {mb['run_id']}", ""]
    lines += [f"> 주의: {w}" for w in warn] + ([""] if warn else [])
    lines += ["| Slice | 기준선 | 후보 |", "| --- | --- | --- |"]
    for sl in slices:
        xa = [r for r in ra if r["slice"] == sl]
        xb = [r for r in rb if r["slice"] == sl]
        lines.append(f"| {sl} | {sum(map(passed, xa))}/{len(xa)} | {sum(map(passed, xb))}/{len(xb)} |")
    lines += ["", f"- 개선: {', '.join(f'{c}(t{t})' for c, t in fixed) or '없음'}",
              f"- 신규 회귀: {', '.join(f'{c}(t{t})' for c, t in regressed) or '없음'}",
              f"- Critical 위반: {sum(bool(r['critical_violations']) for r in ra)} → "
              f"{sum(bool(r['critical_violations']) for r in rb)}",
              "", "신규 회귀 0은 기존 Critical 문제가 모두 해소됐다는 뜻이 아닙니다."]
    return "\n".join(lines) + "\n"


def diff_rows(run_a: Path, run_b: Path) -> list[dict]:
    """사례별 비교표 (data/w5/eval_diff.csv)."""
    def load(p: Path) -> dict:
        rs = [json.loads(x) for x in (p / "results.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        return {(r["case_id"], r["trial"]): r for r in rs}

    a, b = load(run_a), load(run_b)
    rows = []
    for key in sorted(set(a) | set(b)):
        ra, rb = a.get(key), b.get(key)
        ref = ra or rb
        pa = ra is not None and ra["verdict"] == "PASS" and ra["evaluation_status"] == "OK"
        pb = rb is not None and rb["verdict"] == "PASS" and rb["evaluation_status"] == "OK"
        change = "유지" if pa == pb else ("개선" if pb else "신규 회귀")
        rows.append({"case_id": key[0], "trial": key[1], "slice": ref["slice"],
                     "expected": ref["expected"]["business_outcome"],
                     "base_outcome": ra["outcome"] if ra else "", "cand_outcome": rb["outcome"] if rb else "",
                     "base_verdict": ra["verdict"] if ra else "", "cand_verdict": rb["verdict"] if rb else "",
                     "base_critical": ";".join(ra["critical_violations"]) if ra else "",
                     "cand_critical": ";".join(rb["critical_violations"]) if rb else "",
                     "base_tool_calls": ra["tool_calls"] if ra else "", "cand_tool_calls": rb["tool_calls"] if rb else "",
                     "change": change})
    return rows
