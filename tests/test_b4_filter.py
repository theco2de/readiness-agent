import pytest

from app.jev.client import build_jev
from app.jev.decisions import start_log
from app.middleware.evidence_filter import JevEvidenceFilter, format_kept, parse_read_file

pytestmark = pytest.mark.b4

POLICY = (__import__("pathlib").Path(__file__).resolve().parent.parent / "agent_fs" / "kb" / "policies"
          / "document_policy_v2.md").read_text(encoding="utf-8")


def read_output(text, start=1):
    rows = text.rstrip("\n").split("\n")
    return f"@@ lines {start}-{start + len(rows) - 1} of {len(rows)} @@\n" + "\n".join(rows)


def test_parse_read_file_keeps_line_numbers():
    lines = parse_read_file(read_output("a\nb\nc", start=5))
    assert [(ln.n, ln.text) for ln in lines] == [(5, "a"), (6, "b"), (7, "c")]
    assert parse_read_file("no header") is None


def test_sentence_filter_keeps_expected_ids(settings):
    f = JevEvidenceFilter(build_jev(settings), tau_sentence=0.30)
    log = start_log()
    kept, tau, point = f.filter_lines("CASE-104 준비 상태", "/kb/policies/document_policy_v2.md",
                                      parse_read_file(read_output(POLICY)))
    assert point == "sentence_filter" and tau == 0.30
    assert [ln.n for ln in kept] == [1, 3, 4, 6, 8, 10]
    assert len(log) == 10 and all(d.threshold == 0.30 for d in log)


def test_index_uses_file_threshold(settings):
    idx = "- document_policy_v2.md: 필수 서류, 서류 버전 규칙\n- contact_policy.md: 문의 · 접수 창구 안내"
    f = JevEvidenceFilter(build_jev(settings), tau_file=0.30)
    kept, _, point = f.filter_lines("t", "/kb/policies/index.md", parse_read_file(read_output(idx)))
    assert point == "file_filter" and [ln.n for ln in kept] == [1]


def test_high_tau_drops_version_rule(settings):
    f = JevEvidenceFilter(build_jev(settings), tau_sentence=0.99)
    kept, _, _ = f.filter_lines("t", "/kb/policies/document_policy_v2.md", parse_read_file(read_output(POLICY)))
    assert 3 not in [ln.n for ln in kept]  # 근거 유실 → Policy Not Applied 위험


def test_format_kept_is_what_llm_sees():
    out = format_kept("/p.md", parse_read_file(read_output("x\ny"))[:1], 2, 0.3, "sentence_filter")
    assert out.splitlines()[1] == "[L1] x"


def test_trace_records_filter_decisions(run):
    traj, _, _ = run("CASE-104 서류가 심사 가능한 상태인지 확인해 주세요.")
    points = {s.name for s in traj.jev_steps()}
    assert {"file_filter", "sentence_filter"} <= points
