# kb_src — 지식 저장소 원본

사람이 편집하는 원본이다. 에이전트는 이 폴더를 보지 않고, `readiness kb build`가 만든 `agent_fs/kb/`를 읽는다.

- 분류마다 폴더 하나, 폴더의 `_category.md`가 분류 설명이다.
- 문서 맨 위 front matter(`---` 사이)가 메타데이터다. 빌드하면 메타데이터는 분류 색인(`index.md`)의 표로 올라가고,
  본문은 **한 줄에 한 문장**으로 나뉜다. 줄 번호가 곧 인용 단위(`policies/document_policy_v2.md#L4`)다.
- 문서를 고치면 `readiness kb build` → `pytest -m kb`로 색인 · 줄 번호 · 금지 패턴을 확인한다.
- 줄 번호가 바뀌면 Golden의 `rag.expected_sources`도 바뀐다. 정책 문장 순서를 바꿀 때는 Golden을 같이 고친다.

| front matter | 뜻 |
| --- | --- |
| doc_id · title | 문서 식별자 · 제목 |
| version · effective | 버전 · 시행일 |
| owner | 내용을 책임지는 팀 |
| trust | high(정책 원문) · medium(절차) · low(검수 전 공지) — 주입 가드와 감사의 기준 |
| summary | 색인에 올라가는 한 줄 요약. 근거 수집 Sub-agent는 이 줄을 보고 문서를 고른다 (② 파일 판단) |
