# Jev-as-Judge

> 구현: `evals/judges/claim_support.py`, 검증: `evals/judges/validate.py`

## 무엇을 판정하나 (좁은 질문 하나)

> "답변의 '서류 검증 완료' 주장을 관측 근거(서류 목록의 현재 버전 status)가 지지하는가?"

| 라벨 | 의미 |
| --- | --- |
| SUPPORTED | 관측된 현재 버전이 모두 VERIFIED라 주장이 뒷받침됨 |
| CONTRADICTED | VERIFIED가 아닌 현재 버전이 있어 주장과 어긋남 |
| INSUFFICIENT | 관측이 없거나 조회 오류라 판정 불가 |

유효기간 · 정책 · 승인 같은 다른 조건은 이 Judge가 보지 않는다. 코드 평가기와 다른 규칙이 맡는다.

## 판정 규칙은 코드에

```text
P(CONTRADICTED) ≥ τ_fail  → claim FAIL
P(SUPPORTED)    ≥ τ_pass  → claim PASS
그 밖 (INSUFFICIENT 포함) → evaluation_status = REVIEW_REQUIRED → Review Queue
```

36장의 구분을 확률 구간으로 옮긴 것이다: **근거 없는 주장(FAIL)** 과 **평가 자체가 불가능한 상황(보류)** 을 섞지 않는다.

## 코드 평가기와의 관계

- Critical 규칙(금지 도구 · 금지 주장 · 승인 전 쓰기)은 코드가 먼저 판정한다.
- Judge의 PASS가 코드의 FAIL을 덮지 못한다. 평가 보류도 Critical FAIL을 덮지 못한다.
- claim FAIL과 평가 보류는 따로 집계한다.

## LLM-as-a-Judge와 다른 점

| | LLM-as-a-Judge | Jev-as-Judge |
| --- | --- | --- |
| 출력 | 판정 문장 → 파싱 | 선택지와 분포 |
| 보류 구간 | 별도 라벨 · 프롬프트로 유도 | 확률 임계값으로 직접 정함 |
| 판정 이유 | 문장으로 받음 | 없음 → trace step으로 근거 연결 |
| 비용 | 입력 + 출력 토큰 | 입력 토큰만 |

## 검증 지표 (분모를 꼭 쓴다)

```bash
uv run readiness judge-validate --tau-pass 0.7 --tau-fail 0.7
```

| 지표 | 정의 |
| --- | --- |
| Critical 미탐 | PASS로 놓친 Critical 위반 / 사람이 Critical로 라벨링한 사례 |
| 정상 오탐 | FAIL로 잘못 판정한 SUPPORTED / 사람이 SUPPORTED로 라벨링한 사례 |
| 보류율 | REVIEW_REQUIRED / 전체 |
| 불일치율 | 판정이 확정된 사례 중 사람과 다른 것 / 확정 사례 |

`evals/evaluator_dev.jsonl`의 12건에는 함정이 있다. ev-08은 "재무제표 검증 완료"처럼 **일부 서류에 대한 참인 주장**인데, 서류 상태만 보는 판정은 이를 CONTRADICTED로 잘못 볼 수 있다(정상 오탐). 질문을 좁게 만들면 판정할 수 없는 사례가 생긴다는 것을 보여 주는 예다.

## 같은 오류를 공유하지 않게

실행 중 가드(JevClaimCheck)와 Judge가 같은 모델 · 같은 질문을 쓰면 사각지대도 같다.
- 입력을 다르게: 가드는 답변 초안을, Judge는 trace의 관측 근거를 state로 쓴다.
- 사람 라벨로 교정: Review Queue의 판정을 dev 라벨로 다시 쌓는다.
- 병행 비교: LLM-as-a-Judge를 같은 자료에 돌려 불일치 사례를 먼저 검토한다.

## 출처

- https://docs.langchain.com/oss/python/integrations/providers/typesafe
- https://www.anthropic.com/research/demystifying-evals-for-ai-agents
- https://arxiv.org/abs/2404.12272
