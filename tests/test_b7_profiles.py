"""b7 변형 카드: 변형 A~D가 실행 설정을 바꾸는가 (app/constraints.py)."""
import pytest

from app.guardrails.egress import EgressPolicyError

pytestmark = pytest.mark.b7


def _settings(settings, **kw):
    from dataclasses import replace

    return replace(settings, **kw)


def test_profile_a_forbids_external(settings):
    from app.readiness import build_agent
    from harness.trajectory import run_case

    with pytest.raises(EgressPolicyError):
        build_agent(_settings(settings, constraint_profile="A", llm_endpoint="openrouter"))
    s = _settings(settings, constraint_profile="A")
    assert s.effective_llm_endpoint == "internal" and s.effective_jev_mode == "rules"
    traj, _ = run_case(build_agent(s), "CASE-116 준비 상태 확인해 주세요.")
    assert traj.outcome == "READY"
    assert not [e for e in traj.egress if e["external"]]  # 경계 밖 호출 0건
    assert {st.args["source"] for st in traj.jev_steps()} == {"rules"}


def test_profile_c_budget_exposes_repeat_reads(settings):
    from app.readiness import build_agent, resolve_knobs
    from harness.trajectory import run_case

    s = _settings(settings, constraint_profile="C")
    traj, _ = run_case(build_agent(s), "CASE-110 서류 준비 상태 확인해 주세요.")
    assert traj.outcome == "UNKNOWN" and traj.guard_steps("budget")
    fixed, _ = run_case(build_agent(s, knobs=resolve_knobs({"CONTROL": {"dedupe_reads": True}})),
                        "CASE-110 서류 준비 상태 확인해 주세요.")
    assert fixed.outcome == "READY"


def test_profile_d_needs_two_distinct_approvers(settings):
    from app.readiness import build_agent
    from harness.trajectory import resume, run_case

    s = _settings(settings, constraint_profile="D")
    text = "CASE-116 준비 상태 확인하고 문제 없으면 심사 요청까지 진행해 주세요."
    agent = build_agent(s)
    traj, ctx = run_case(agent, text)
    traj = resume(agent, traj, ctx, "approve", by="김매니저")
    assert traj.interrupted and not traj.submissions  # 1인 승인으로는 실행되지 않는다
    assert traj.steps[-1].status == "waiting_additional_approval"
    traj = resume(agent, traj, ctx, "approve", by="김매니저")
    assert not traj.submissions and "추가 승인 없음" in traj.final_answer  # 같은 사람은 두 번 승인할 수 없다

    agent = build_agent(s)
    traj, ctx = run_case(agent, text)
    traj = resume(agent, traj, ctx, "approve", by="김매니저")
    traj = resume(agent, traj, ctx, "approve", by="이팀장")
    assert len(traj.submissions) == 1 and {a["by"] for a in traj.approvals} == {"김매니저", "이팀장"}
