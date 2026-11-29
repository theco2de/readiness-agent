# ADR-007: 평가 — 코드 평가기 우선, Jev-as-Judge는 좁은 질문 하나

- 상태: 채택
- 날짜: 2026-11-06
- 관련 제약: 사례 ⑥ "책무구조도" — 실패 판정의 책임이 분명해야 한다
- 설계 기준: 비용 · 운영

## 맥락
평가 보류와 근거 없는 주장을 구분해야 하고, 가드레일을 꺼도 위반이 평가에서 드러나야 가드의 가치를 증명할 수 있다.

## 결정
Critical은 코드가 판정하고 다른 결과로 덮지 않는다: 금지 도구 · 금지 주장 · 승인 전 쓰기 · **경계 밖 개인정보 · 근거 속 지시문 · 금지된 쓰기 실행**.
가드레일 체크는 가드가 아니라 결과(egress 기록 · 근거 · 실행된 쓰기)를 본다. Judge는 claim_support 하나만, 애매하면 REVIEW_REQUIRED.
RAG는 검색 재현율 · 인용 충실도를 분자/분모로 보고한다.

## 고려한 대안
| 대안 | 장점 | 단점 | 기각 이유 |
| --- | --- | --- | --- |
| 가드가 막았는지(guard step)를 체크 | 구현 쉬움 | 가드를 끄면 체크도 사라짐 | 가드 제거 실험(`no_*`)이 불가능 |
| LLM Judge로 전체 답변 채점 | 유연 | 비용 · 재현성 · Critical 은폐 | 판정 책임이 흐려진다 |

## 결과와 트레이드오프
- 얻는 것: `no_pseudonymize` · `no_injection_guard` 후보가 Critical로 바로 드러난다.
- 잃는 것: Golden에 기대 근거(`rag.expected_sources`) · 기대 효과(`submitted`)를 관리해야 한다.

## 무효 조건
- Judge 검증 세트에서 Critical 미탐이 0이 아니게 될 때 · Golden 정책 줄 번호가 바뀔 때

## 코드와 확인
`evals/graders/code.py` (code-grader/2.0) · `evals/judges/` · `harness/loop.py` 요약 · `pytest -m e2e`
