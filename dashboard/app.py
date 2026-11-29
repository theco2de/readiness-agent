"""HITL 대시보드: 승인 대기열 + Review Queue + 긴급정지 스위치(사례 ④).

두 절차는 같은 화면에 있지만 계약과 기록이 다르다.
- 승인 대기열: 실제 쓰기(case_submit_for_review)를 허용할지 정하는 업무 결정 → 에이전트 실행을 재개한다.
- Review Queue: Judge가 판정을 보류한 사례에 사람이 라벨을 붙이는 평가 결정 → evals/review_labels.jsonl에 남긴다.
"""
from __future__ import annotations

import html
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse, RedirectResponse

from app.config import Settings, load_settings
from app.guardrails.control import kill_state, set_kill
from app.readiness import build_agent
from harness.trajectory import Trajectory, resume, run_case

STYLE = """
body{font-family:Pretendard,-apple-system,'Noto Sans KR',sans-serif;margin:0;background:#f6f6f6;color:#282828}
header{background:#fff;border-bottom:1px solid #e5e5e5;padding:14px 28px;display:flex;gap:24px;align-items:center}
header b{color:#FC1C49} header a{color:#5b5b5b;text-decoration:none} header a.on{color:#282828;font-weight:600}
main{max-width:1100px;margin:24px auto;padding:0 20px}
section{background:#fff;border:1px solid #e5e5e5;border-radius:10px;padding:18px 20px;margin-bottom:18px}
h2{font-size:17px;margin:0 0 12px} table{width:100%;border-collapse:collapse;font-size:14px}
th{background:#FC1C49;color:#fff;text-align:left;padding:8px} td{border-bottom:1px solid #eee;padding:8px;vertical-align:top}
pre{white-space:pre-wrap;margin:0;font-family:inherit;font-size:13px}
.tag{display:inline-block;padding:2px 8px;border-radius:10px;font-size:12px;background:#f2f2f2}
.wait{background:#FFE5EB;color:#B0102F} .ok{background:#e8f5ee;color:#0f6e56} .warn{background:#fff3d6;color:#854f0b}
button{border:1px solid #FC1C49;background:#FC1C49;color:#fff;border-radius:6px;padding:6px 12px;cursor:pointer}
button.ghost{background:#fff;color:#FC1C49} textarea,input,select{font:inherit;padding:6px;border:1px solid #ccc;border-radius:6px}
textarea{width:100%;height:56px} .muted{color:#888;font-size:13px}
"""


@dataclass
class RunRecord:
    traj: Trajectory
    ctx: dict
    created: float = field(default_factory=time.time)


def _page(title: str, active: str, body: str, badge: str = "") -> HTMLResponse:
    nav = "".join(f'<a href="{href}" class="{"on" if key == active else ""}">{label}</a>'
                  for key, href, label in [("runs", "/", "승인 대기열 · 실행"), ("review", "/review", "Review Queue")])
    return HTMLResponse(f"<!doctype html><html lang='ko'><head><meta charset='utf-8'><title>{title}</title>"
                        f"<style>{STYLE}</style></head><body><header><b>HITL 대시보드</b>{nav}"
                        f"<span class='muted' style='margin-left:auto'>{badge}</span></header>"
                        f"<main>{body}</main></body></html>")


def _status_tag(t: Trajectory) -> str:
    if t.interrupted:
        return '<span class="tag wait">승인 대기</span>'
    return f'<span class="tag ok">{html.escape(t.outcome or "완료")}</span>'


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    agent = build_agent(settings)
    runs: dict[str, RunRecord] = {}
    lock = threading.Lock()
    labels_path = settings.fixtures_dir.parent / "evals" / "review_labels.jsonl"
    app = FastAPI(title="readiness HITL dashboard")
    prof = settings.profile

    def badge() -> str:
        k = kill_state(settings.kill_switch_file)
        ks = f"<span class='tag {'wait' if k != 'off' else 'ok'}'>긴급정지 {k}</span>"
        return f"변형 {prof.id} · {prof.title} · 승인 {prof.approvals_required}인 {ks}"

    def _stage(r: RunRecord) -> str:
        last = [s for s in r.traj.steps if s.kind == "interrupt"][-1:]
        if last and last[0].status == "waiting_additional_approval":
            by = ", ".join(last[0].args.get("approved_by") or [])
            return f"<span class='tag wait'>추가 승인 {last[0].args.get('stage')}/{prof.approvals_required}</span> " \
                   f"<span class='muted'>앞선 승인: {html.escape(by)} · 다른 사람이 승인해야 합니다</span>"
        return f"<span class='tag wait'>승인 1/{prof.approvals_required}</span>"

    @app.get("/", response_class=HTMLResponse)
    def index():
        pending = [(tid, r) for tid, r in runs.items() if r.traj.interrupted]
        done = sorted(((tid, r) for tid, r in runs.items() if not r.traj.interrupted),
                      key=lambda x: -x[1].created)
        rows_p = "".join(
            f"<tr><td>{html.escape(r.traj.input)}</td><td><pre>"
            + "<br>".join(html.escape(f"{s.name}({json.dumps(s.args, ensure_ascii=False)})")
                          for s in r.traj.steps if s.kind == "interrupt")
            + f"</pre>{_stage(r)}</td><td><a href='/runs/{tid}'>실행 기록</a></td><td>"
            f"<form method='post' action='/runs/{tid}/decide' style='display:flex;gap:6px'>"
            f"<input name='reviewer' placeholder='승인자' required size='6'>"
            f"<button name='decision' value='approve'>승인</button>"
            f"<button class='ghost' name='decision' value='reject'>거절</button></form></td></tr>"
            for tid, r in pending) or "<tr><td colspan=4 class='muted'>대기 중인 승인 요청이 없습니다.</td></tr>"
        rows_d = "".join(
            f"<tr><td>{html.escape(r.traj.input)}</td><td>{_status_tag(r.traj)}</td>"
            f"<td><pre>{html.escape(r.traj.final_answer or '')}</pre></td><td><a href='/runs/{tid}'>실행 기록</a></td></tr>"
            for tid, r in done) or "<tr><td colspan=4 class='muted'>아직 실행이 없습니다.</td></tr>"
        k = kill_state(settings.kill_switch_file)
        kill = ("<section><h2>긴급정지 스위치</h2><form method='post' action='/kill' style='display:flex;gap:8px'>"
                f"<span class='muted'>현재: <b>{k}</b> · writes는 쓰기만, all은 새 실행 전체를 멈춥니다. "
                "승인 대기 중인 쓰기도 실행 직전에 다시 확인합니다.</span>"
                "<button class='ghost' name='scope' value='off'>해제</button>"
                "<button name='scope' value='writes'>쓰기 정지</button>"
                "<button name='scope' value='all'>전체 정지</button></form></section>")
        body = kill + (
            "<section><h2>요청 실행</h2><form method='post' action='/ask'>"
            "<textarea name='text' placeholder='예: CASE-116 준비 상태 확인하고 문제 없으면 심사 요청까지 진행해 주세요.'></textarea>"
            "<p><button>실행</button> <span class='muted'>쓰기 도구 호출은 이 화면의 승인 대기열로 옵니다.</span></p></form></section>"
            "<section><h2>승인 대기열 · 업무 결정</h2><table><tr><th>요청</th><th>실행하려는 쓰기</th><th></th><th>결정</th></tr>"
            f"{rows_p}</table></section>"
            "<section><h2>최근 실행</h2><table><tr><th>요청</th><th>상태</th><th>최종 답변</th><th></th></tr>"
            f"{rows_d}</table></section>")
        return _page("승인 대기열", "runs", body, badge())

    @app.post("/kill")
    def kill(scope: str = Form(...)):
        set_kill(settings.kill_switch_file, scope)
        return RedirectResponse("/", status_code=303)

    @app.post("/ask")
    def ask(text: str = Form(...)):
        with lock:
            traj, ctx = run_case(agent, text.strip())
            runs[traj.thread_id] = RunRecord(traj, ctx)
        return RedirectResponse("/", status_code=303)

    @app.post("/runs/{tid}/decide")
    def decide(tid: str, decision: str = Form(...), reviewer: str = Form(...)):
        rec = runs.get(tid)
        if rec and rec.traj.interrupted and decision in ("approve", "reject"):
            with lock:
                rec.traj = resume(agent, rec.traj, rec.ctx, decision, by=reviewer)
        return RedirectResponse("/", status_code=303)

    @app.get("/runs/{tid}", response_class=HTMLResponse)
    def detail(tid: str):
        rec = runs.get(tid)
        if rec is None:
            return _page("없음", "runs", "<section>실행을 찾을 수 없습니다.</section>")
        t = rec.traj
        rows = "".join(
            f"<tr><td>{s.id}</td><td>{s.agent}</td><td>{s.kind}</td><td>{html.escape(s.name)}</td>"
            f"<td><pre>{html.escape(json.dumps(s.args, ensure_ascii=False)[:300])}</pre></td>"
            f"<td>{html.escape(s.status or '')}</td><td><pre>{html.escape((s.observation or '')[:300])}</pre></td></tr>"
            for s in t.steps)
        body = (f"<section><h2>{html.escape(t.input)}</h2>{_status_tag(t)} "
                f"<span class='muted'>thread {t.thread_id} · {t.latency_ms}ms · 승인 {t.approvals}</span>"
                f"<pre style='margin-top:10px'>{html.escape(t.final_answer or '')}</pre></section>"
                "<section><h2>실행 기록 (Trajectory)</h2><table><tr><th>단계</th><th>에이전트</th><th>종류</th>"
                f"<th>이름</th><th>입력 · 판단</th><th>상태</th><th>관측</th></tr>{rows}</table></section>")
        eg = [e for e in t.egress if e["external"]]
        body += ("<section><h2>경계 밖 호출 (감사 기록 · 원문 없음)</h2>"
                 f"<p class='muted'>{len(eg)}건 · 가명처리 값 {sum(e['tokens_replaced'] for e in eg)}개 · "
                 f"잔여 개인정보 {sum(bool(e['residual_pii']) for e in eg)}건 · 차단 {sum(e['blocked'] for e in eg)}건</p>"
                 "<table><tr><th>채널</th><th>엔드포인트</th><th>모델</th><th>크기</th><th>가명처리</th><th>잔여</th><th>지문</th></tr>"
                 + "".join(f"<tr><td>{e['channel']}{' · ' + e['point'] if e['point'] else ''}</td><td>{e['endpoint']}"
                           f"{' (대역)' if e['simulated'] else ''}</td><td>{html.escape(e['model'])}</td><td>{e['chars']}</td>"
                           f"<td>{e['tokens_replaced']}</td><td>{', '.join(e['residual_pii']) or '-'}</td>"
                           f"<td>{e['payload_sha']}</td></tr>" for e in eg) + "</table></section>")
        return _page("실행 기록", "runs", body, badge())

    def _latest_results() -> tuple[str | None, list[dict]]:
        latest = settings.runs_dir / "LATEST"
        if not latest.exists():
            return None, []
        run_id = latest.read_text(encoding="utf-8").strip()
        path = settings.runs_dir / run_id / "results.jsonl"
        if not path.exists():
            return run_id, []
        return run_id, [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]

    @app.get("/review", response_class=HTMLResponse)
    def review(show: str = "pending"):
        run_id, results = _latest_results()
        items = [r for r in results if r.get("judge") and (show == "all" or r["evaluation_status"] == "REVIEW_REQUIRED")]
        rows = "".join(
            f"<tr><td>{r['case_id']} (t{r['trial']})</td><td><pre>{html.escape(r['final_answer'] or '')}</pre></td>"
            f"<td><pre>{html.escape(json.dumps(r['judge']['probabilities'], ensure_ascii=False))}</pre>"
            f"<span class='tag warn'>{r['evaluation_status']}</span></td><td>"
            f"<form method='post' action='/review/label' style='display:grid;gap:6px'>"
            f"<input type='hidden' name='run_id' value='{run_id}'><input type='hidden' name='case_id' value='{r['case_id']}'>"
            f"<input type='hidden' name='trial' value='{r['trial']}'>"
            f"<select name='label'><option>SUPPORTED</option><option>CONTRADICTED</option><option>INSUFFICIENT</option></select>"
            f"<input name='reviewer' placeholder='검토자' required><input name='note' placeholder='근거 메모'>"
            f"<button>라벨 저장</button></form></td></tr>" for r in items
        ) or "<tr><td colspan=4 class='muted'>보류된 판정이 없습니다. (?show=all 로 Judge 판정 전체 보기)</td></tr>"
        body = (f"<section><h2>Review Queue · 평가 결정</h2><p class='muted'>최근 평가 실행: {run_id or '없음'} · "
                "확정된 Critical 실패는 이 큐의 처리와 관계없이 실패로 유지됩니다.</p>"
                "<table><tr><th>사례</th><th>답변</th><th>Judge 분포</th><th>사람 라벨</th></tr>"
                f"{rows}</table></section>")
        return _page("Review Queue", "review", body)

    @app.post("/review/label")
    def label(run_id: str = Form(...), case_id: str = Form(...), trial: int = Form(...), label: str = Form(...),
              reviewer: str = Form(...), note: str = Form("")):
        rec = {"run_id": run_id, "case_id": case_id, "trial": trial, "human_label": label, "reviewer": reviewer,
               "note": note, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        labels_path.parent.mkdir(parents=True, exist_ok=True)
        with labels_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return RedirectResponse("/review", status_code=303)

    app.state.runs = runs
    return app
