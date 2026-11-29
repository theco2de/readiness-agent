# 배경 지식 읽는 순서

시작 전에 1~3과 [제약 문서](../constraints/README.md)를, 각 단계를 시작하기 전에 해당 문서를 읽는다.

| 순서 | 문서 | 언제 |
| --- | --- | --- |
| 1 | [01-jev.md](01-jev.md) — Jev란 무엇인가 | 시작 전 |
| 2 | [02-role-allocation.md](02-role-allocation.md) — 코드 · Jev · LLM · 사람 | 시작 전 |
| 3 | [03-deepagents.md](03-deepagents.md) — DeepAgents 기초와 함정 | 시작 전 · b1 |
| 4 | [05-context-isolation.md](05-context-isolation.md) — Sub-agent | b2 |
| 5 | [09-reproducibility.md](09-reproducibility.md) — 모의 모델 · stub · 녹화 | b3 |
| 6 | [07-thresholds.md](07-thresholds.md) — 확률을 행동으로 | b4 · Lab ③ |
| 7 | [04-middleware-hooks.md](04-middleware-hooks.md) — hook과 판단 지점 | b5 |
| 8 | [06-hitl.md](06-hitl.md) — 사람 승인과 Review Queue | b5 · Lab ② |
| 9 | [08-jev-as-judge.md](08-jev-as-judge.md) — Jev-as-Judge | b6 · Lab ② |
| 10 | [10-guardrails.md](10-guardrails.md) — 가드레일: 제약을 실행 중에 지키는 코드 | b7 · Lab ③ |
| 11 | [11-filesystem-rag.md](11-filesystem-rag.md) — 파일시스템 RAG | b2 |
| 12 | [12-openrouter-models.md](12-openrouter-models.md) — OpenRouter와 Qwen · Gemma | 시작 전 · live |
| – | [glossary.md](glossary.md) — 용어집 | 수시로 |

## 한 문단 요약

이 에이전트는 **고객 제약 위에서 LLM 앞뒤에 Jev 판단을, 경계 · 도구 · 출력에 가드레일을 둔다.** 요청이 들어오면 Jev가 의도를 고르고(①), 근거 수집 Sub-agent가 정책 파일을 읽을 때 Jev가 파일과 문장을 걸러(②③), LLM은 통과한 근거만 보고 판정한다. 답변이 나가기 전에 Jev가 근거 없는 완료 주장을 점검하고(④), 평가에서는 같은 좁은 질문을 Jev Judge가 확률과 함께 판정한다. 규칙으로 정해지는 판단은 코드가, 되돌리기 어려운 쓰기는 사람이 맡는다.
근거는 파일시스템 지식 저장소(루트 색인 → 분류 색인 → 한 줄 한 문장 문서)에서 찾고, LLM은 OpenRouter의 Qwen · Gemma를
모델 게이트웨이로 부른다. 회사 밖으로 나가는 모든 호출(LLM · Jev)은 가명처리 · 감사를 거치고, 검색 문서 속 지시문은 격리되며,
업무 시스템 응답은 Data Contract로 검증된다. 변형 카드(A~D)는 이 가드들의 강도와 허용 범위를 바꾼다.
