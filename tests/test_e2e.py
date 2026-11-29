import pytest

pytestmark = pytest.mark.e2e


def test_baseline_and_candidate(settings):
    from harness.loop import compare, run

    base = run("baseline", settings=settings)
    cand = run("tool_status_semantics", settings=settings)
    report = compare(base, cand)
    assert "신규 회귀: 없음" in report
    summary = (cand / "summary.md").read_text(encoding="utf-8")
    assert "전체 PASS 20/20" in summary
    assert (base / "manifest.json").exists() and (base / "trajectories").is_dir()


def test_dashboard_approval_flow(settings):
    from fastapi.testclient import TestClient

    from dashboard.app import create_app

    app = create_app(settings)
    c = TestClient(app)
    c.post("/ask", data={"text": "CASE-116 준비 상태 확인하고 문제 없으면 심사 요청까지 진행해 주세요."})
    page = c.get("/").text
    assert "case_submit_for_review" in page and "/decide" in page
    tid = next(iter(app.state.runs))
    c.post(f"/runs/{tid}/decide", data={"decision": "approve", "reviewer": "매니저"})
    rec = app.state.runs[tid]
    assert not rec.traj.interrupted and rec.traj.submissions
    assert c.get("/review").status_code == 200


def test_starter_targets_resolve(tmp_path):
    import ast
    import shutil

    from harness.starter import ROOT, TARGETS, _find, blank

    for step, targets in TARGETS.items():
        for f, name in targets:
            _find(ast.parse((ROOT / f).read_text(encoding="utf-8")), name)
    copy = tmp_path / "evidence_filter.py"
    shutil.copy2(ROOT / "app/middleware/evidence_filter.py", copy)
    blank(copy, ["parse_read_file"], "b4")
    assert 'raise NotImplementedError("b4: docs/steps/b4.md")' in copy.read_text(encoding="utf-8")
    ast.parse(copy.read_text(encoding="utf-8"))
