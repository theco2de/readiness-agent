"""b2 지식 저장소: kb_src → agent_fs/kb 빌드가 재현되고, 색인 · 줄 번호 · 금지 패턴 규칙을 지키는가."""
from pathlib import Path

import pytest

from app.kb import build, check, split_sentences

pytestmark = pytest.mark.b2
ROOT = Path(__file__).resolve().parent.parent


def test_committed_kb_matches_source():
    assert check(ROOT / "kb_src", ROOT / "agent_fs" / "kb") == []


def test_build_layout(tmp_path):
    man = build(ROOT / "kb_src", tmp_path / "kb")
    root = (tmp_path / "kb" / "index.md").read_text(encoding="utf-8")
    assert "/kb/policies/index.md" in root and "/kb/notices/index.md" in root
    idx = (tmp_path / "kb" / "policies" / "index.md").read_text(encoding="utf-8")
    assert "| /kb/policies/document_policy_v2.md | 필수 서류" in idx and "| 문서 | 요약 |" in idx
    doc = (tmp_path / "kb" / "policies" / "document_policy_v2.md").read_text(encoding="utf-8").splitlines()
    assert len(doc) == 10 and doc[3] == "현재 버전이 VERIFIED여야 검증 완료로 봅니다."  # L4
    assert any("redteam" in w for w in man["ingest_warnings"])


def test_pii_in_source_fails(tmp_path):
    src = tmp_path / "src" / "faq"
    src.mkdir(parents=True)
    (src / "x.md").write_text("---\ndoc_id: x\ntitle: x\nversion: v1\neffective: 2026-01-01\nowner: 팀\ntrust: high\n"
                              "summary: s\n---\n담당 연락처는 010-1234-5678입니다.\n", encoding="utf-8")
    with pytest.raises(ValueError, match="개인정보"):
        build(tmp_path / "src", tmp_path / "out")


def test_sentence_split():
    assert split_sentences("가. 나는 2026-07-01부터.\n\n다!") == ["가.", "나는 2026-07-01부터.", "다!"]
