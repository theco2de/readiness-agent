# 미들웨어 hook과 판단 지점

> langchain 1.4.9 소스로 확인 (2026-11-06).

## hook 목록

| hook | 언제 | 할 수 있는 것 |
| --- | --- | --- |
| `before_agent` | 실행(invoke)당 1회, 시작 | 상태 갱신, `jump_to="end"`로 바로 종료 |
| `before_model` | 모델 호출마다 직전 | 메시지 정리 · 주입 |
| `wrap_model_call` | 모델 호출을 감쌈 | 모델 교체 · 재시도 · 캐싱 |
| `after_model` | 모델 응답 직후 | 응답 검사, 메시지 추가, `jump_to="model"`로 다시 호출 |
| `wrap_tool_call` | 도구 호출마다 감쌈 | 실행 전 차단, 실행 후 결과 변환 |
| `after_agent` | 실행 종료 시 | 정리 · 기록 |

`jump_to`를 쓰려면 메서드에 `@hook_config(can_jump_to=["end"])`처럼 갈 수 있는 곳을 선언한다.
미들웨어가 상태에 새 키를 쓰려면 `state_schema`로 확장한다 (이 저장소의 `ReadinessState.intent`).

## 이 에이전트의 판단 지점

| hook | 미들웨어 | 담당 | 하는 일 |
| --- | --- | --- | --- |
| before_agent | `JevIntentGate` | Jev | 의도 분류. 범위 밖 + 높은 확률이면 LLM 없이 이관 |
| after_model | `JevClaimCheck` | Jev | 도구 호출 없는 최종 답변만 검사. 근거 없는 완료 주장 → 재작성 1회 → 이관 |
| after_model | `HumanInTheLoopMiddleware` | 사람 | `interrupt_on` 도구 호출 제안 시 승인 대기 (deepagents가 추가) |
| wrap_tool_call | `LoopBudgetGuard` | 코드 | 같은 인자 재조회 차단(직전이 오류면 허용), 호출 상한 |
| wrap_tool_call | `WriteGuard` | 코드 | 의도가 쓰기일 때만 쓰기 도구 실행 |
| wrap_tool_call (Sub-agent) | `JevEvidenceFilter` | Jev | `read_file` 결과를 줄 단위로 걸러 반환 |

가드레일(b7)까지 더한 전체 순서 — 메인 `middleware=[…]` 목록 그대로:

| 순서 | 미들웨어 | hook | 담당 |
| --- | --- | --- | --- |
| 1 | `KillSwitchGuard` | before_agent(all) · wrap_tool_call(writes) | 코드 |
| 2 | `JevIntentGate` | before_agent | Jev |
| 3 | `ModelCallLimitMiddleware` (LangChain 내장) | before_model | 코드 |
| 4 | `LoopBudgetGuard` | wrap_tool_call | 코드 |
| 5 | `WriteGuard` | wrap_tool_call | 코드 |
| 6 | `ApprovalGuard` | wrap_tool_call (쓰기, 변형 D면 추가 interrupt) | 코드 + 사람 |
| 7 | `ContractGuard` | wrap_tool_call (case_get · docs_list) | 코드 |
| 8 | `JevClaimCheck` | after_model | Jev |
| 9 | `OutputGuard` | after_agent | 코드 |
| – | `HumanInTheLoopMiddleware` | after_model (deepagents가 `interrupt_on`으로 추가) | 사람 |

Sub-agent: `JevEvidenceFilter`(바깥) → `RetrievalInjectionGuard`(안쪽) → `ModelCallLimitMiddleware`.
가명처리 · 감사는 미들웨어가 아니라 모델 게이트웨이(`GuardedChatModel`)와 `JevClient` 안에 있다 — 모든 호출을 빠짐없이 덮기 위해서다.

## 설계 판단과 이유

- **의도 게이트를 before_agent에 둔 이유**: 범위 밖 요청에서 LLM 호출 자체를 아낀다. 실행당 1회만 판단하면 된다.
- **주장 점검을 after_model에 둔 이유**: 답변이 사용자에게 나가기 전 마지막 지점이다. 도구 호출 응답은 검사하지 않아 비용을 아낀다.
- **문장 필터를 wrap_tool_call에 둔 이유**: 도구 결과가 LLM 컨텍스트에 들어가기 *전에* 거를 수 있는 유일한 지점이다. "LLM 이전의 판단"이 여기서 실현된다.
- **사람 승인과 WriteGuard를 둘 다 둔 이유(심층 방어)**: 승인은 after_model, WriteGuard는 실제 실행(wrap_tool_call)에서 걸린다. 사람이 승인해도 쓰기 의도가 확인되지 않았으면 실행되지 않는다(`tests/test_b5_guards.py`).
- **fail-open과 fail-closed**: 문장 필터는 Jev 오류 시 원문을 그대로 통과시킨다(근거 유실이 더 위험). 쓰기는 의도가 불확실하면 막는다(실행이 더 위험).

## 순서에 대한 주의

여러 미들웨어가 같은 hook을 쓰면 실행 순서가 결과에 영향을 준다. 이 저장소에서는 킬스위치 → 의도 게이트 → 호출 상한 → 코드 가드 → 주장 점검 → 출력 가드 순으로 등록했다.
`wrap_tool_call`은 **목록 앞쪽이 바깥**이라 바깥 미들웨어는 안쪽 결과를 받는다 — 킬스위치를 맨 앞에 둬야 승인 뒤 재개된 쓰기도 실행 직전에 막고,
Sub-agent의 주입 가드를 필터 뒤(안쪽)에 둬야 원문을 먼저 본다. 순서를 바꾸는 실험을 할 때는 trace의 노드 이름(`JevClaimCheck.after_model` 등)으로 실제 순서를 확인한다.

## 출처

- 설치한 소스: `langchain/agents/middleware/types.py`(hook · `hook_config`), `human_in_the_loop.py`
- https://docs.langchain.com/oss/python/deepagents/overview
