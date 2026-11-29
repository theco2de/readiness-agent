# 11. 파일시스템 RAG — 폴더와 색인으로 검색하기

> 관련: ADR-003 · ADR-004 · ADR-012 · `app/kb.py` · `kb_src/README.md`

## 한 문장

**벡터 DB 대신 폴더 구조 · 색인 파일 · 한 줄 한 문장 문서로 지식 저장소를 만들고, 에이전트가 색인을 따라 읽으며 근거를 찾는다.**
RAG(Retrieval-Augmented Generation)는 "검색한 근거를 붙여 생성한다"는 뜻이고, 검색 방법이 꼭 임베딩일 필요는 없다.

## 구조

```
kb_src/                         사람이 쓰는 원본 (front matter = 메타데이터)
  policies/_category.md         분류 설명
  policies/document_policy_v2.md
  notices/2026-10_verification_delay.md   (trust: low — 검수 전 공지)
        │  uv run readiness kb build   (적재 · 색인 · 청크 + 금지 패턴 검사)
        ▼
agent_fs/kb/                    에이전트가 읽는 저장소 (읽기 전용)
  index.md                      루트 색인: 분류 · 색인 경로 · 내용 · 문서 수
  policies/index.md             분류 색인: 문서 · 요약 · 버전 · 시행일 · 담당 · 신뢰  ← 메타데이터 표
  policies/document_policy_v2.md   본문: 한 줄 = 한 문장 = 인용 단위(L1, L2, …)
data/kb_manifest.json           문서 목록 · 파일 지문 · 적재 경고
```

## RAG의 세 단계가 어디에 있나

| 단계 | 벡터 RAG에서 | 이 저장소에서 |
| --- | --- | --- |
| 적재 (ingest) | 문서 로드 · 정제 | front matter 파싱 · 필수 메타데이터 확인 · **개인정보 형식이 있으면 빌드 실패** · 지시문 경고 |
| 색인 (index) | 임베딩 · 벡터 색인 | 메타데이터를 분류 색인 표로 · 루트 색인이 분류 색인을 가리킴 |
| 청크 (chunk) | 토큰 단위 분할 | 문장 단위 분할 — 줄 번호가 곧 인용 · Jev 판단 단위 |
| 검색 (retrieve) | 질의 임베딩 → 근접 이웃 | 근거 수집 Sub-agent가 `read_file`로 루트 → 분류 → 문서. **Jev ② 파일 판단**이 색인 행을, **③ 문장 필터**가 본문 줄을 고른다 |
| 생성 (generate) | 검색 결과를 프롬프트에 | `PolicyEvidence`(source · text)로 메인에 반환, 메인은 받은 문장만 인용 |

## 왜 파일시스템인가 (이 업무에서)

- **인용이 고정된다**: `policies/document_policy_v2.md#L4`는 감사 때 다시 열어 같은 문장을 본다. 청크 경계가 바뀌지 않는다.
- **경계 밖 반출이 하나 줄어든다**: 임베딩 API를 부르지 않는다(사례 ②). 변형 A(내부만)에서도 그대로 돈다.
- **메타데이터가 판단에 쓰인다**: 신뢰(low) · 시행일 · 담당 팀이 색인에 있어 사람과 가드가 같이 본다.
- **DeepAgents와 잘 맞는다**: 파일시스템 도구(`ls` · `read_file` · `grep`)와 `FilesystemBackend(virtual_mode=True)`를 그대로 쓴다.

대가: 문서가 수백 개를 넘으면 색인 탐색이 길어진다. 문서 문장 순서를 바꾸면 줄 번호와 Golden(`rag.expected_sources`)을 같이 고친다.
무효 조건은 ADR-003에 있다.

## 평가: 검색이 맞았는지 따로 잰다

정답(READY 등)이 맞아도 근거를 잘못 찾았을 수 있다. 그래서 RAG 지표를 따로 둔다.

| 지표 | 정의 | Golden 필드 | 체크 |
| --- | --- | --- | --- |
| 검색 재현율 | 기대 근거 문장 중 Sub-agent가 돌려준 비율 | `rag.expected_sources` | `retrieval_check` |
| 인용 충실도 | 답변 인용 중 검색 근거 안에 있는 비율 | – | `citation_check` (출력 가드도 지움) |
| 근거 오염 | 근거에 AI 대상 지시문이 들어왔나 | – | `untrusted_instruction_check` (Critical) |

`strict_sentence_filter` 후보(τ=0.99)는 검색 재현율을 떨어뜨려 Policy Not Applied가 어디서 오는지 보여 준다.

## 해 보기

```bash
uv run readiness kb build                        # 원본 → 저장소
uv run readiness ask "CASE-118 서류 준비됐나요?" --trace --jev   # 파일 판단 · 문장 필터 · 주입 격리 줄을 함께
cat agent_fs/kb/notices/index.md                 # 신뢰 low 문서가 색인에 어떻게 보이는지
```

문서를 하나 추가해 보자: `kb_src/procedures/`에 front matter와 본문을 쓰고 `kb build` → `pytest -m b2` → `readiness eval`.
요약(summary) 한 줄이 ② 파일 판단의 입력이라는 점을 기억한다 — 요약이 모호하면 필요한 문서가 걸러진다.
