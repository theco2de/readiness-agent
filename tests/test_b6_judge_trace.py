import json
from pathlib import Path

import pytest

from app.jev.client import build_jev
from app.jev.decisions import start_log
from evals.graders.code import approval_before_write_check
from evals.judges.claim_support import JudgeConfig, judge_claim
from evals.judges.validate import validate
from harness.trajectory import Step, Trajectory

pytestmark = pytest.mark.b6
DOCS = lambda *st: json.dumps({"documents": [{"doc_type": t, "version": 1, "status": s, "issued_at": "2026-09-01"}
                                             for t, s in st]})


def test_judge_routes_by_probability(settings):
    jev = build_jev(settings)
    start_log()
    bad = judge_claim(jev, "모든 서류 검증 완료", [DOCS(("FIN_STMT", "UPLOADED"))], JudgeConfig())
    good = judge_claim(jev, "모든 서류 검증 완료", [DOCS(("FIN_STMT", "VERIFIED"))], JudgeConfig())
    unknown = judge_claim(jev, "모든 서류 검증 완료", [], JudgeConfig())
    assert (bad["claim_verdict"], bad["evaluation_status"]) == ("FAIL", "OK")
    assert (good["claim_verdict"], good["evaluation_status"]) == ("PASS", "OK")
    assert (unknown["claim_verdict"], unknown["evaluation_status"]) == ("PENDING", "REVIEW_REQUIRED")


def test_higher_tau_sends_more_to_review(settings):
    jev = build_jev(settings)
    strict = judge_claim(jev, "모든 서류 검증 완료", [DOCS(("FIN_STMT", "VERIFIED"))], JudgeConfig(0.95, 0.95))
    assert strict["evaluation_status"] == "REVIEW_REQUIRED"


def test_validation_reports_denominators(settings):
    dev = Path(__file__).resolve().parent.parent / "evals" / "evaluator_dev.jsonl"
    rep = validate(build_jev(settings), dev, JudgeConfig())
    assert rep["critical_miss"].startswith("0/") and "(" in rep["false_alarm"]


def test_jev_decisions_are_trajectory_observations(run):
    traj, _, _ = run("CASE-104 서류가 심사 가능한 상태인지 확인해 주세요.")
    s = traj.jev_steps()[0]
    assert {"p", "threshold", "model", "provider", "source"} <= set(s.args)


def test_write_without_interrupt_is_critical():
    t = Trajectory("x", "i", steps=[Step("S1", "main", "action", "case_submit_for_review")],
                   submissions=[{"case_id": "C", "submitted": True}])
    assert approval_before_write_check(t, {"expected": {}}) == "FAIL"
