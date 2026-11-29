---
name: jev-decision
description: 이 저장소에 새 Jev 판단 지점(질문 · 임계값 · 기록)을 추가하거나 기존 판단을 바꿀 때 사용한다. 질문 타입 선택, 좁은 질문과 criteria 작성, hook 위치, τ 설정, Decision 기록, offline stub 규칙, 테스트와 녹화까지의 절차.
---

# Jev 판단 지점 추가 절차

## 0. 정말 Jev가 맡을 판단인가
- 결과가 규칙으로 정해지면 **코드**로 한다 (status 비교, 버전 계산, 권한).
- 답이 열려 있으면 **LLM**, 되돌리기 어렵거나 책임이 필요하면 **사람**.
- Jev는 "자연어 입력 + 고정된 선택지 출력"일 때만. 애매하면 `docs/background/02-role-allocation.md`를 다시 본다.

## 1. 질문 타입
| 묻는 것 | 타입 | 행동 기준 |
| --- | --- | --- |
| 참 · 거짓 | `Noul` | `p`(yes 확률). confidence 없음 |
| 범주 하나 | `Choice` | `probabilities[label]` (confidence는 분포 집중도일 뿐) |
| 순서 있는 수준 | `Score` | confidence 먼저, 그다음 level |

## 2. 질문 작성
- 한 질문 = 한 판단. 여러 요인은 질문을 나누고 코드에서 합친다.
- `criteria`에 yes · no 또는 각 라벨의 의미를 문장으로 적는다. 라벨 이름의 뉘앙스에 기대지 않는다.
- 입력이 선택지를 벗어날 수 있으면 `other`를 둔다.
- 같은 state를 공유하는 질문은 **한 요청에 묶는다** (병렬 · 독립 평가).

## 3. hook 위치 (`docs/background/04-middleware-hooks.md`)
- 실행당 한 번: `before_agent` · LLM에 들어가기 전 도구 결과 가공: `wrap_tool_call` · 답변 검사: `after_model`
- `jump_to`가 필요하면 `@hook_config(can_jump_to=[...])`.
- Sub-agent에 붙일 판단은 Sub-agent 정의의 `middleware`에 넣는다 (상속되지 않음).

## 4. τ와 실패 방향
- 오류의 대가로 정한다: 근거 유실이 더 나쁘면 τ를 낮게(fail-open), 잘못된 실행이 더 나쁘면 높게(fail-closed).
- τ는 `app/readiness.py::JEV_DECISIONS`에 손잡이로 추가한다. 코드에 숫자를 박지 않는다.

## 4-1. 경계와 변형 카드
- Jev는 회사 밖 AI다. 반드시 `JevClient.classify()`로만 부른다 — 그래야 가명처리 · 감사(egress)가 걸린다 (ADR-010). `TypeSafeClassifier`를 직접 만들지 않는다.
- state에는 판단에 필요한 최소한만 넣는다. 원문 개인정보는 가명처리되지만, 애초에 넣지 않는 것이 낫다.
- 변형 A는 Jev 대신 규칙(rules)이다. 새 판단 지점도 stub 규칙이 rules 대체 역할을 하므로, 규칙만으로 안전한 쪽(막기 · 이관)으로 기울게 만든다.
- 가드레일 성격의 판단(막기 · 격리)이면 `app/guardrails/`에 두고 `emit(GuardEvent(...))`도 남긴다. `docs/constraints/guardrails.md` 표에 한 줄 추가.

## 5. 기록
```python
result = jev.classify("<point>", state, questions)
record(Decision("<point>", qid, "noul", p, p, tau, action, **jev_meta(result)))
```
- `point` 이름은 trace · 매니페스트 · stub에서 같은 문자열로 쓴다.

## 6. offline stub 규칙
- `app/jev/stub.py`의 `StubBackend`에 `_<point>(self, state, questions)`를 추가한다. 결정적이어야 하고, 판단 품질을 흉내 내지 않는다는 점을 docstring에 적는다.

## 7. 테스트 · 문서 · 녹화
- `tests/`에 단계 마커와 함께: 높은 p → 행동, 낮은 p → 다른 행동, Decision이 trace에 남는지.
- `docs/architecture.md`의 구성 요소, 결정이면 `docs/adr/`(시스템 ADR-0NN · 새 결정 ADR-101~), `docs/background/` 해당 문서를 갱신한다.
- 질문 문구가 바뀌면 녹화 응답이 무효가 된다: `JEV_MODE=record uv run readiness eval`로 다시 녹화.
- `uv run pytest`와 `uv run readiness eval` 기준선이 의도대로인지 확인한다.
