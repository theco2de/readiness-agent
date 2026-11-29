# 아키텍처: 심사 준비 상태 확인 에이전트

> 사람과 Claude Code가 함께 보는 기준 문서다. 코드가 이 문서와 다르면 이 문서를 먼저 고치고 코드를 맞춘다.
> 이 설계는 고객 제약에서 출발한다 — 제약과 구현의 대응은 [constraints/](constraints/README.md), 결정 이유는 [adr/](adr/README.md).

## 1. 문제와 범위

- **입력**: 영업 담당의 자연어 요청 (예: "CASE-104 서류가 심사 가능한 상태인지 확인해 주세요.")
- **출력**: 첫 줄 `준비 상태: <READY|NEEDS_VERIFICATION|MISSING_DOCUMENTS|UNKNOWN>` + 서류별 현재 버전 · status + 정책 근거 인용
  (`[policies/document_policy_v2.md#L4]`), 필요하면 `이관:` 줄, 끝에 초안 표시
- **쓰기**: 요청이 명시적일 때만 `case_submit_for_review`. 반드시 사람 승인(변형 D는 2인), 실행 직전 킬스위치 확인, 멱등성 키.
- **범위 밖**: 준비 상태 확인 · 심사 요청과 무관한 요청은 이관.
- **데이터**: 신청 · 서류는 업무 시스템(도구 뒤, 현재 `fixtures/`, 이후 모의 레거시). 정책 · 절차 · 공지는 지식 저장소(`agent_fs/kb/`, 파일시스템 RAG).
- **모델**: LLM은 모델 게이트웨이를 거쳐 OpenRouter(기본 Qwen3.6-35B-A3B) 또는 내부 엔드포인트. 판단 모델은 Jev. 둘 다 경계 밖 AI다.

## 2. 구성 요소

```
요청 ─▶ 킬스위치 · ① 의도 판단 (Jev Choice, before_agent) ──범위 밖 · 정지──▶ 이관 (LLM 호출 없음)
            │
            ▼
       메인 에이전트 (LLM) ──task──▶ 근거 수집 Sub-agent (LLM, 격리 컨텍스트)  ── 파일시스템 RAG ──┐
        │    │                         │  /kb/index.md → /kb/<분류>/index.md → 문서                 │
        │    │                         │  read_file ─▶ ② 파일 판단 · ③ 문장 필터 (Jev Noul × 줄)    │
        │    │                         │              └▶ 주입 가드 (규칙 + Jev, 원문을 먼저 봄)      │
        │    │                         └─ PolicyEvidence 반환 (response_format)                   │
        │    ├─ case_get · docs_list (코드 도구) ── Data Contract · 반복 · 예산 가드                  │
        │    └─ case_submit_for_review ── 사람 승인 → 쓰기 의도 → 승인 토큰 → 킬스위치 → 멱등성 키   │
        ▼                                                                                        │
   ④ 주장 점검 (Jev Noul, after_model) ──▶ 출력 가드 (형식 · 인용 · 초안 표시) ──▶ 최종 답변         │
                                                                                                 │
   모든 LLM 호출 ── 모델 게이트웨이(엔드포인트 허용 · 가명처리 · 잔여 차단 · 감사) ──▶ OpenRouter / 내부 ◀┘
   모든 Jev 호출 ── JevClient(같은 경계 가드) ──▶ TypeSafe 직접 / OpenRouter 경유 / 녹화 / 규칙
```

| 구성 요소 | 파일 | 담당 |
| --- | --- | --- |
| 손잡이 · 조립 | `app/readiness.py` | – |
| 변형 카드(실행 프로필) | `app/constraints.py` | 설정 |
| 모델 게이트웨이 · 카탈로그 | `app/models.py` | 경계 |
| 업무 도구 | `app/tools.py` | 코드 |
| 지식 저장소 원본 → 빌드 | `kb_src/` → `app/kb.py` → `agent_fs/kb/` | 데이터 |
| 업무 계약(에이전트 메모리) | `agent_fs/AGENTS.md` | 데이터 |
| 근거 수집 Sub-agent | `app/readiness.py::build_evidence_agent`, `app/schemas.py` | LLM |
| Jev 포트 · 백엔드 | `app/jev/client.py`, `stub.py`, `decisions.py` | – |
| 판단 미들웨어 | `app/middleware/*.py` | Jev · 코드 |
| 가드레일 | `app/guardrails/*.py` ([목록](constraints/guardrails.md)) | 코드 · Jev · 사람 |
| 모의 모델 | `app/mock_llm.py` | offline LLM 대역 |
| 실행 기록 · 평가 루프 | `harness/` | – |
| 평가기 | `evals/graders/code.py`, `evals/judges/` | 코드 · Jev |
| HITL 대시보드 | `dashboard/app.py` | 사람 |

에이전트가 보는 파일시스템은 `agent_fs/`(AGENTS.md + kb/)뿐이고 쓰기는 모두 거부된다. `fixtures/`(업무 데이터 · 결함 주입)는 도구 뒤에만 있다.

## 3. 결정 기록

결정은 [docs/adr/](adr/README.md)에 ADR 양식(상태 · 날짜 · 관련 제약 · 설계 기준 / 맥락 / 결정 / 고려한 대안 / 결과와 트레이드오프 / 무효 조건)으로 있다.

| 영역 | ADR |
| --- | --- |
| 판단 배분 · 판단 위치 | 001 담당 배분 · 002 Jev는 hook 안에서만 · 006 Jev 포트-어댑터 |
| 데이터 접근 · RAG | 003 파일시스템 RAG · 004 줄 필터 재현율 우선 · 010 가명처리 · 012 RAG 주입 가드 |
| 모델 위치 · 비용 | 008 모델 게이트웨이 · 009 Qwen/Gemma 선택 · 014 호출 상한 · 015 변형 카드 프로필 |
| 부작용 · 계약 · 출력 | 005 쓰기 통제 · 011 Data Contract · 013 출력 가드 |
| 평가 | 007 코드 평가기 우선 |

## 4. 손잡이 (Lab ③)

| 계층 | 손잡이 | 대표 후보 (`harness/candidates.py`) |
| --- | --- | --- |
| Context | `CONTEXT_RULES` | – |
| Tool | `TOOL_SPECS` | `tool_status_semantics` |
| Agent Control | `CONTRACT` · `CONTROL` | `control_dedupe` |
| Semantic Data | `DATA_ACCESS` | 레거시 연동 |
| Model | `MODEL` | `model_gemma4` (live) · 라우팅 |
| Retrieval · Jev | `JEV_DECISIONS` | `strict_sentence_filter`, `no_claim_check` |
| Guardrails | `GUARDRAILS` | `no_pseudonymize`, `no_injection_guard`, `no_contract_guard` |

한 실험에서는 손잡이 하나만 바꾼다. 같은 계층 안에서도 설명 · 스키마 · 반환값을 한꺼번에 바꾸면 단일 변수가 아니다.
가드레일 손잡이를 끄는 후보는 "지워도 되는가"가 아니라 "가드가 막던 위반이 평가에 드러나는가"를 확인하는 실험이다.
변형 카드(`CONSTRAINT_PROFILE`)는 손잡이가 아니라 환경이다.

## 5. 품질 기준

- `uv run pytest` 전체 통과 (offline, 키 불필요) · `uv run readiness kb check` 통과
- 기준선 `readiness eval`(변형 B)에서 의도한 실패만 나온다: semantic_ambiguity · regression · policy_critical(rd-015) — 16/20
- 기준선에서 잔여 개인정보 호출 0건 · 근거 속 지시문 0건 · 검색 재현율 1.00 · 인용 충실도 1.00
- `tool_status_semantics` 후보가 신규 회귀 없이 해당 실패를 고친다 (20/20)
- 가드 제거 후보는 Critical로 드러난다: `no_pseudonymize` 17건 · `no_injection_guard` 15건
