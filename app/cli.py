"""readiness CLI.

  readiness doctor [--live]            환경 점검
  readiness ask "요청" [--approve|--reject] [--trace]
  readiness eval [--candidate 이름] [--trials N] [--only rd-007,rd-015]
  readiness compare <기준선 run> <후보 run> [--csv data/w5/eval_diff.csv]
  readiness corpus                     Lab ①용 Trace Corpus 생성 (data/w5/traces)
  readiness trace <T07|rd-007>         실행 기록 타임라인
  readiness check <w5-s1|w5-s2|w5-s3>  Lab 산출물 형식 점검
  readiness judge-validate [--tau-pass 0.7 --tau-fail 0.7]
  readiness dashboard [--port 8000]
  readiness starter <b1..b7> | --restore
  readiness kb build|check             지식 저장소 빌드 (kb_src/ → agent_fs/kb/) · 원본과 일치 확인
  readiness kill on|off|status [--scope writes|all]   긴급정지 스위치 (사례 ④)
  readiness profiles                   변형 카드 A~D가 바꾸는 설정 표
공통: --profile A|B|C|D · --run-mode offline|live · --llm-endpoint openrouter|internal · --llm-model ID
      --jev-provider typesafe|openrouter · --jev-mode auto|stub|replay|record|live|rules
"""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", message=".*beta.*")


def _settings(args):
    from app.config import load_settings

    return load_settings(run_mode=args.run_mode, jev_provider=args.jev_provider, jev_mode=args.jev_mode,
                         constraint_profile=args.profile, llm_endpoint=args.llm_endpoint, llm_model=args.llm_model)


def _run_path(settings, ref: str) -> Path:
    p = Path(ref)
    if p.exists():
        return p
    if ref == "latest":
        ref = (settings.runs_dir / "LATEST").read_text(encoding="utf-8").strip()
    return settings.runs_dir / ref


def cmd_doctor(args) -> int:
    import platform
    from importlib.metadata import version

    from app.config import JEV_PROVIDERS

    s = _settings(args)
    ok = True

    def line(flag: bool, msg: str) -> None:
        nonlocal ok
        ok = ok and flag
        print(("  ✓ " if flag else "  ✗ ") + msg)

    print("[환경]")
    py = tuple(int(x) for x in platform.python_version().split(".")[:2])
    line(py >= (3, 14), f"Python {platform.python_version()} (권장 3.15, 최소 3.14)")
    for pkg in ("deepagents", "langchain-typesafe", "langchain", "langgraph"):
        try:
            line(True, f"{pkg} {version(pkg)}")
        except Exception:
            line(False, f"{pkg} 미설치 → uv sync")
    line((s.fixtures_dir / "cases.json").exists(), f"fixtures: {s.fixtures_dir}")
    from app.kb import check as kb_check

    problems = kb_check(s.kb_src_dir, s.agent_fs_dir / "kb")
    line(not problems, "지식 저장소 agent_fs/kb = kb_src 빌드 결과" + (f" ({problems[0]})" if problems else ""))
    print("[제약 · 모델]")
    from app.constraints import describe
    from app.guardrails.egress import EgressPolicyError
    from app.models import MODEL_CATALOG

    print(f"  {describe(s.profile)}")
    ep_ok = s.effective_llm_endpoint in s.profile.allowed_llm_endpoints
    line(ep_ok, f"LLM 엔드포인트 {s.effective_llm_endpoint} — 변형 {s.profile.id}에서 "
                f"{'허용' if ep_ok else '금지 (EgressPolicyError)'}")
    card = MODEL_CATALOG.get(s.llm_model)
    print(f"  LLM 모델 {s.llm_model}" + (f" · {card.family} · ${card.usd_in_per_m}/${card.usd_out_per_m} per 1M"
                                       if card else " (카탈로그에 없음 — app/models.py에 추가하세요)"))
    print("[Jev]")
    print(f"  RUN_MODE={s.run_mode} · JEV_PROVIDER={s.jev_provider} · JEV_MODE={s.jev_mode}"
          f" (실제 {s.effective_jev_mode}) · Jev 모델 {s.provider.model}")
    for name, p in JEV_PROVIDERS.items():
        from app.config import Settings

        has = Settings(jev_provider=name).jev_api_key() is not None
        n = len(list((s.cassette_dir / name).glob("*.json"))) if (s.cassette_dir / name).exists() else 0
        print(f"  {'✓' if has else '·'} {name}: 키 {'있음' if has else '없음'} ({' / '.join(p.key_envs)}) · 녹화 응답 {n}개")
    if s.run_mode == "live":
        import os

        from app.models import llm_endpoints

        ep = llm_endpoints()[s.effective_llm_endpoint]
        line(bool(os.environ.get(ep.key_env)) or not ep.external, f"LLM 키 {ep.key_env} ({ep.name})")
        if s.effective_jev_mode != "rules":
            line(s.jev_api_key() is not None, f"Jev 키 ({s.jev_provider})")
    print("[offline 연기 시험]")
    try:
        from app.config import load_settings
        from app.readiness import build_agent
        from harness.trajectory import run_case

        t, _ = run_case(build_agent(load_settings(run_mode="offline", jev_mode="stub", constraint_profile=s.profile.id,
                                                  llm_endpoint=s.llm_endpoint)),
                        "CASE-116의 서류 준비 상태를 확인해 주세요.")
        leaks = sum(bool(e["residual_pii"]) for e in t.egress if e["external"])
        line(t.outcome == "READY", f"CASE-116 → {t.outcome} (도구 {len(t.actions())}회, Jev 판단 {len(t.jev_steps())}건)")
        line(leaks == 0, f"경계 밖 호출 {sum(e['external'] for e in t.egress)}건 · 잔여 개인정보 {leaks}건")
    except EgressPolicyError as exc:
        line(False, f"변형 카드 위반: {exc}")
    except Exception as exc:  # pragma: no cover - 진단용
        line(False, f"에이전트 실행 실패: {exc}")
    if args.live and s.run_mode == "live":
        print("[LLM live 호출]")
        try:
            from langchain_core.messages import HumanMessage

            from app.models import build_llm
            from app.readiness import resolve_knobs

            r = build_llm(s, resolve_knobs()).invoke([HumanMessage(content="한 단어로 답하세요: 준비")])
            line(True, f"{s.effective_llm_endpoint}/{s.llm_model}: {str(r.content)[:40]!r}")
        except Exception as exc:
            line(False, f"LLM 호출 실패: {exc}")
    if args.live:
        print("[Jev live 호출]")
        from langchain_typesafe import Noul

        from app.config import Settings
        from app.jev.client import TypeSafeBackend

        for name in JEV_PROVIDERS:
            st = Settings(jev_provider=name)
            if not st.jev_api_key():
                print(f"  · {name}: 키 없음, 건너뜀")
                continue
            try:
                r = TypeSafeBackend(st).classify("doctor", "CASE-104 서류 확인 요청",
                                                 {"q": Noul(instructions="이 문장은 서류 확인 요청인가?")})
                line(True, f"{name}: model={r.model} p={r.answers['q']['p']:.2f} request_id={r.request_id}")
            except Exception as exc:
                line(False, f"{name}: {exc}")
    print("\n결과:", "준비 완료" if ok else "확인 필요 (docs/setup.md)")
    return 0 if ok else 1


def cmd_ask(args) -> int:
    from app.readiness import build_agent, resolve_knobs
    from harness.candidates import CANDIDATES
    from harness.trajectory import resume, run_case

    s = _settings(args)
    agent = build_agent(s, knobs=resolve_knobs(CANDIDATES[args.candidate]["overrides"]))
    t, ctx = run_case(agent, args.text)
    approvers = list(args.approver or ["cli"])
    while t.interrupted:
        print("⏸ 사람 승인 대기:", [st.args for st in t.steps if st.kind == "interrupt"][-1:])
        if not (args.approve or args.reject):
            print("  --approve 또는 --reject로 재개하거나, 대시보드에서 처리하세요.")
            break
        by = approvers.pop(0) if approvers else f"cli-{len(t.approvals) + 1}"
        t = resume(agent, t, ctx, "approve" if args.approve else "reject", by=by)
    if args.trace:
        for st in t.steps:
            if st.kind == "jev" and not args.jev:
                continue
            extra = st.args if st.kind != "action" else {k: v for k, v in st.args.items() if k != "description"}
            print(f"  {st.id:>4} {st.agent:<18} {st.kind:<9} {st.name:<24} {st.status or '':<16} {json.dumps(extra, ensure_ascii=False)[:90]}")
    if t.final_answer:
        print("\n" + t.final_answer)
    return 0


def cmd_eval(args) -> int:
    from evals.judges.claim_support import JudgeConfig
    from harness.loop import run

    s = _settings(args)
    out = run(candidate=args.candidate, trials=args.trials, settings=s,
              judge_cfg=JudgeConfig(args.tau_pass, args.tau_fail),
              only=args.only.split(",") if args.only else None)
    print((out / "summary.md").read_text(encoding="utf-8"))
    print(f"결과: {out}")
    return 0


def cmd_compare(args) -> int:
    from harness.loop import compare, diff_rows

    s = _settings(args)
    a, b = _run_path(s, args.base), _run_path(s, args.candidate)
    print(compare(a, b))
    if args.csv:
        import csv

        rows = diff_rows(a, b)
        Path(args.csv).parent.mkdir(parents=True, exist_ok=True)
        with open(args.csv, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(f"저장: {args.csv}")
    return 0


def cmd_corpus(args) -> int:
    from harness.corpus import build_corpus

    path = build_corpus(_settings(args))
    print(f"Trace Corpus: {path} (_key.json은 정답 키 — 분석 전에 보지 않는다)")
    return 0


def cmd_trace(args) -> int:
    from harness.corpus import format_timeline, load_trace

    print(format_timeline(load_trace(args.ref, _settings(args))))
    return 0


def cmd_check(args) -> int:
    from harness.checks import check

    results = check(args.step)
    for ok, msg in results:
        print(("  ✓ " if ok else "  ✗ ") + msg)
    passed = all(ok for ok, _ in results)
    print("형식 점검 통과 · 내용은 짝 검토와 고객 관문에서 확인합니다." if passed else "보완이 필요합니다.")
    return 0 if passed else 1


def cmd_judge_validate(args) -> int:
    from app.jev.client import build_jev
    from evals.judges.claim_support import JudgeConfig
    from evals.judges.validate import validate

    s = _settings(args)
    rep = validate(build_jev(s), Path(args.dev), JudgeConfig(args.tau_pass, args.tau_fail))
    print(f"τ_pass={rep['tau']['pass']} τ_fail={rep['tau']['fail']} · n={rep['n']}")
    for k, label in [("critical_miss", "Critical 미탐"), ("false_alarm", "정상 오탐"), ("review_rate", "보류율"),
                     ("disagreement", "사람과 불일치(확정 사례)")]:
        print(f"  {label:<16} {rep[k]}")
    for r in rep["rows"]:
        print(f"  {r['id']} 사람={r['human']:<12} Jev={r['judge_label']:<12} 판정={r['verdict']:<7} {r['status']}")
    return 0


def cmd_dashboard(args) -> int:
    import uvicorn

    from dashboard.app import create_app

    uvicorn.run(create_app(_settings(args)), host=args.host, port=args.port)
    return 0


def cmd_kb(args) -> int:
    from app.kb import build, check

    s = _settings(args)
    if args.action == "build":
        man = build(s.kb_src_dir, s.agent_fs_dir / "kb", s.fixtures_dir.parent / "data" / "kb_manifest.json")
        print(f"지식 저장소: 문서 {len(man['docs'])}개 · 파일 {len(man['files'])}개 → {s.agent_fs_dir / 'kb'}")
        for w in man["ingest_warnings"]:
            print(f"  ! {w}")
        return 0
    problems = check(s.kb_src_dir, s.agent_fs_dir / "kb")
    for p in problems:
        print(f"  ✗ {p}")
    print("지식 저장소가 원본과 같습니다." if not problems else "readiness kb build 로 다시 만드세요.")
    return 0 if not problems else 1


def cmd_kill(args) -> int:
    from app.guardrails.control import kill_state, set_kill

    s = _settings(args)
    if args.action == "on":
        set_kill(s.kill_switch_file, args.scope)
    elif args.action == "off":
        set_kill(s.kill_switch_file, "off")
    print(f"긴급정지: {kill_state(s.kill_switch_file)} ({s.kill_switch_file})")
    return 0


def cmd_profiles(args) -> int:
    from app.constraints import PROFILES, describe

    s = _settings(args)
    for p in PROFILES.values():
        print(("▶ " if p.id == s.profile.id else "  ") + describe(p) + f" · ADR {', '.join(p.adrs)}")
    print("\n바꾸려면 .env의 CONSTRAINT_PROFILE 또는 --profile (docs/constraints/profiles.md)")
    return 0


def cmd_starter(args) -> int:
    from harness.starter import restore, strip_step

    if args.restore:
        return restore()
    return strip_step(args.step)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="readiness", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--profile", choices=["A", "B", "C", "D"], help="변형 카드 (기본: CONSTRAINT_PROFILE 또는 B)")
    p.add_argument("--run-mode", choices=["offline", "live"])
    p.add_argument("--llm-endpoint", choices=["openrouter", "internal"])
    p.add_argument("--llm-model")
    p.add_argument("--jev-provider", choices=["typesafe", "openrouter"])
    p.add_argument("--jev-mode", choices=["auto", "stub", "replay", "record", "live", "rules"])
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("doctor")
    d.add_argument("--live", action="store_true", help="키가 있는 Jev 경로(와 live면 LLM)에 실제 요청 1회")
    d.set_defaults(fn=cmd_doctor)

    a = sub.add_parser("ask")
    a.add_argument("text")
    a.add_argument("--candidate", default="baseline")
    g = a.add_mutually_exclusive_group()
    g.add_argument("--approve", action="store_true")
    g.add_argument("--reject", action="store_true")
    a.add_argument("--approver", action="append", help="승인자 이름 (변형 D는 두 번: --approver 김 --approver 이)")
    a.add_argument("--trace", action="store_true")
    a.add_argument("--jev", action="store_true", help="--trace에 Jev 판단 줄도 표시")
    a.set_defaults(fn=cmd_ask)

    e = sub.add_parser("eval")
    e.add_argument("--candidate", default="baseline")
    e.add_argument("--trials", type=int, default=1)
    e.add_argument("--only")
    e.add_argument("--tau-pass", type=float, default=0.70)
    e.add_argument("--tau-fail", type=float, default=0.70)
    e.set_defaults(fn=cmd_eval)

    c = sub.add_parser("compare")
    c.add_argument("base")
    c.add_argument("candidate")
    c.add_argument("--csv")
    c.set_defaults(fn=cmd_compare)

    sub.add_parser("corpus").set_defaults(fn=cmd_corpus)
    tr = sub.add_parser("trace")
    tr.add_argument("ref")
    tr.set_defaults(fn=cmd_trace)
    ck = sub.add_parser("check")
    ck.add_argument("step", choices=["w5-s1", "w5-s2", "w5-s3"])
    ck.set_defaults(fn=cmd_check)

    j = sub.add_parser("judge-validate")
    j.add_argument("--dev", default=str(Path(__file__).resolve().parent.parent / "evals" / "evaluator_dev.jsonl"))
    j.add_argument("--tau-pass", type=float, default=0.70)
    j.add_argument("--tau-fail", type=float, default=0.70)
    j.set_defaults(fn=cmd_judge_validate)

    db = sub.add_parser("dashboard")
    db.add_argument("--host", default="127.0.0.1")
    db.add_argument("--port", type=int, default=8000)
    db.set_defaults(fn=cmd_dashboard)

    kb = sub.add_parser("kb")
    kb.add_argument("action", choices=["build", "check"])
    kb.set_defaults(fn=cmd_kb)
    k = sub.add_parser("kill")
    k.add_argument("action", choices=["on", "off", "status"])
    k.add_argument("--scope", choices=["writes", "all"], default="writes")
    k.set_defaults(fn=cmd_kill)
    sub.add_parser("profiles").set_defaults(fn=cmd_profiles)

    st = sub.add_parser("starter")
    st.add_argument("step", nargs="?", choices=["b1", "b2", "b3", "b4", "b5", "b6", "b7"])
    st.add_argument("--restore", action="store_true")
    st.set_defaults(fn=cmd_starter)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
