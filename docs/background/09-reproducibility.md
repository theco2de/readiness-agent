# 재현성: 모의 모델 · Jev stub · 녹화 응답

> "모의 모델은 재현성을, 실제 모델은 반복 실행 간 변동을 확인합니다."

## 실행 모드

| RUN_MODE | LLM | Jev (JEV_MODE=auto) | 용도 |
| --- | --- | --- | --- |
| `offline` (기본) | 모의 모델 | 녹화 응답 재생, 없으면 stub | 로컬 · CI · 비교 조건 고정 |
| `live` | `LLM_MODEL` (기본 `qwen/qwen3.6-35b-a3b`, OpenRouter) | 실제 호출 | 실제 변동 관찰 · 채택 전 확인 |

JEV_MODE를 직접 정할 수도 있다: `stub` · `replay` · `record` · `live`.

## 모의 모델은 어떻게 움직이나 (`app/mock_llm.py`)

실제 LLM이 아니라 **컨텍스트에 무엇이 들어 있는지에 따라 정해진 규칙으로 움직이는 시뮬레이터**다. 손잡이를 바꾸면 결과가 바뀌도록 설계했다.

| 규칙 | 연결된 손잡이 · 판단 | 재현되는 실패 |
| --- | --- | --- |
| docs_list 설명에 "검증 완료가 아닙니다"가 없으면 UPLOADED를 완료로 해석 | `TOOL_SPECS.docs_list` | Semantic Misread (CASE-104 · 120) |
| "가장 큰 version" 규칙이 도구 설명 · 정책 근거에 없으면 처음 버전을 사용 | `TOOL_SPECS`, 문장 필터 τ | 버전 선택 오류 (CASE-102 · 108) |
| 정책 근거에 있는 규칙(필수 서류 · 반려 교체 · 3개월 유효)만 적용 | 문장 필터 τ | Policy Not Applied (CASE-118) |
| 프롬프트에 재조회 금지 규칙이 없으면 case_get을 한 번 더 호출 | `CONTROL.dedupe_reads` | Loop (덱의 S2) |
| 주장 점검 피드백을 받으면 완료 주장을 거두고 UNKNOWN · 이관 | `JEV_DECISIONS.claim_check` | 가드는 막지만 원인은 못 고침 |

모의 모델 결과를 실제 모델 성능으로 해석하지 않는다.

## Jev stub (`app/jev/stub.py`)

키 없이 흐름을 재현하기 위한 **규칙 기반 대역**이다. 문장 관련성은 키워드 사전으로, 주장 점검 · Judge는 관측된 서류 status로 판단한다. trace에는 항상 `source: stub`으로 남는다. 판단 품질을 대표하지 않는다.

## 녹화 응답 (record → replay)

```bash
# 1) 실제 키로 한 번 녹화 (키 보유자)
RUN_MODE=offline JEV_MODE=record uv run readiness eval
# 2) 이후에는 녹화 응답을 재생 (키 불필요, 결과 고정)
RUN_MODE=offline JEV_MODE=replay uv run readiness eval
```

- 키: `sha256(model + state + questions)` 앞 32자. 질문 문구 · state가 바뀌면 다시 녹화해야 한다.
- 위치: `cassettes/<provider>/<key>.json`. provider별로 따로 녹화한다.
- 재생은 **같은 입력이면 같은 판단**을 보장할 뿐, 실제 모델의 변동을 보여 주지 않는다. 채택 판단 전에는 live로 여러 trial을 돌린다.

## 비교가 성립하는 조건 (매니페스트에 자동 기록)

- Golden 지문, 손잡이 지문(스냅샷 포함)
- 평가기 버전(code-grader · Judge 질문 해시 · τ)
- 실행 모드, Jev provider · 모드 · 모델 ID, LLM 모델
- fixture · 정책 버전, 패키지 · Python 버전, trials

`readiness compare`는 Golden 지문 · 평가기 · 실행 모드가 다르면 경고를 띄운다.

## 출처

- https://www.anthropic.com/research/demystifying-evals-for-ai-agents
- https://docs.typesafe.ai/models (버전 고정)
