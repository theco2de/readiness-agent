# 결정 기록 (ADR)

고객 제약을 설계 기준으로 바꾸며 쓴 ADR을, 에이전트가 **어떻게 구현했는지**까지 이어 적은 기록이다.
양식은 (상태 · 날짜 · 관련 제약 · 설계 기준 / 맥락 / 결정 / 고려한 대안 / 결과와 트레이드오프 / 무효 조건),
이고, 마지막에 **코드와 확인**(파일 · 테스트 · 평가 후보)을 붙인다.

- ADR-001~099: 시스템 결정 (이 저장소의 출발점)
- ADR-101~: 새 결정 — `0000-template.md`를 복사해 쓴다 (`readiness check w5-s3`가 확인)

| ADR | 제목 | 설계 기준 | 사례 | 상태 |
| --- | --- | --- | --- | --- |
| [001](ADR-001-role-allocation.md) | 판단 담당 배분: 코드 · Jev · LLM · 사람 | 자율성 범위 | ③ | 채택 |
| [002](ADR-002-jev-in-middleware.md) | Jev 판단은 미들웨어 hook 안에서만 | 자율성 범위 · 비용 · 운영 | ③ ⑥ | 채택 |
| [003](ADR-003-filesystem-rag.md) | 파일시스템 RAG: 지식 저장소 + 근거 수집 Sub-agent | 데이터 접근 | ② | 채택 |
| [004](ADR-004-filter-recall-first.md) | 줄 필터는 재현율 우선 (τ=0.30, fail-open) | 데이터 접근 · 비용 | ② ⑥ | 채택 |
| [005](ADR-005-write-control.md) | 쓰기 통제: 사람 승인 · 승인 토큰 · 킬스위치 · 멱등성 키 | 부작용 경로 · 자율성 범위 | ③ ④ | 채택 |
| [006](ADR-006-jev-port-adapter.md) | Jev 접근은 포트-어댑터 (두 API 경로 · 녹화 · 규칙 대체) | 모델 위치 · 운영 | ① | 채택 |
| [007](ADR-007-eval-code-first.md) | 평가: 코드 평가기 우선, Jev-as-Judge는 좁은 질문 하나 | 비용 · 운영 | ⑥ | 채택 |
| [008](ADR-008-model-gateway.md) | 모델 위치: 모델 게이트웨이와 OpenRouter · 내부 엔드포인트 | 모델 위치 | ① | 채택 |
| [009](ADR-009-model-choice.md) | 모델 선택: Qwen3.6-35B-A3B 기본, Gemma 4 비교 | 모델 위치 · 비용 | ① ⑥ | 채택 |
| [010](ADR-010-pseudonymization.md) | 경계 밖 호출의 가명처리와 감사 | 데이터 접근 | ② | 채택 |
| [011](ADR-011-data-contract.md) | 업무 시스템 응답의 Data Contract | 경계 계약 | ⑤ | 채택 |
| [012](ADR-012-rag-injection-guard.md) | 검색 문서 속 지시문 격리 (RAG 주입 가드) | 데이터 접근 | ② | 채택 |
| [013](ADR-013-output-guard.md) | 출력 가드: 형식 · 인용 충실도 · 초안 표시 | 자율성 범위 | ③ | 채택 |
| [014](ADR-014-call-budget.md) | 실행 단위 LLM 호출 상한 | 비용 · 운영 | ⑥ | 채택 |
| [015](ADR-015-constraint-profiles.md) | 변형 카드를 실행 프로필로 (CONSTRAINT_PROFILE) | 전 기준 | 변형 A~D | 채택 |

읽는 순서: 제약 문서([../constraints/](../constraints/README.md)) → 008 · 010 · 011 → 005 · 013 · 014 → 003 · 012 → 015.
