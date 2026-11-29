import json

import pytest

from app.middleware.evidence_filter import JevEvidenceFilter
from app.readiness import build_evidence_agent, resolve_knobs
from app.schemas import PolicyEvidence

pytestmark = pytest.mark.b2


def test_evidence_agent_contract(settings):
    from app.jev.client import build_jev

    spec = build_evidence_agent(build_jev(settings), resolve_knobs())
    assert spec["name"] == "evidence-collector"
    assert spec["tools"] == []  # 메인 도구를 물려받지 않는다
    assert spec["response_format"] is PolicyEvidence
    assert any(isinstance(m, JevEvidenceFilter) for m in spec["middleware"])


def test_policy_evidence_returns_structured_sentences(run):
    traj, _, _ = run("CASE-104 서류가 심사 가능한 상태인지 확인해 주세요.")
    task = next(s for s in traj.actions("main") if s.name == "task")
    ev = json.loads(task.observation)
    sources = [s["source"] for s in ev["sentences"]]
    assert "policies/document_policy_v2.md#L1" in sources  # 출처는 /kb/ 기준 상대 경로
    assert all("#L" in s for s in sources)


def test_context_isolation(run):
    traj, _, _ = run("CASE-104 서류가 심사 가능한 상태인지 확인해 주세요.")
    assert "read_file" not in {s.name for s in traj.actions("main")}
    assert "read_file" in {s.name for s in traj.actions("evidence-collector")}
