# 변형 카드 A~D → 실행 프로필

변형 카드는 실행 프로필로 고른다. 프로필은 손잡이가 아니라 **실행 환경**이다(ADR-015).
Lab ③에서 손잡이를 실험하는 동안에는 프로필을 바꾸지 않는다. 프로필끼리 비교하면 `readiness compare`가 경고한다.

```bash
uv run readiness profiles                 # 표로 보기 (▶ 현재 프로필)
uv run readiness --profile A doctor       # 이 프로필에서 연결이 허용되는지
uv run readiness --profile D ask "CASE-116 확인하고 문제 없으면 심사 요청까지 진행해 주세요." --approve --approver 김 --approver 이
```

`.env`에 `CONSTRAINT_PROFILE=B`처럼 두면 기본값이 된다.

## 프로필이 바꾸는 것

| 설정 | A 특례 미지정 | B 특례 지정 (기본) | C 예산 절반 | D 2인 승인 |
| --- | --- | --- | --- | --- |
| 카드 문장 | 외부 AI 연결 불가, 내부 모델만 | 외부 AI 가능, 가명정보만 | 월 LLM 예산 50% | 심사 요청 실행에 승인 2단계 |
| 허용 LLM 엔드포인트 | internal | openrouter · internal | openrouter · internal | openrouter · internal |
| 기본 엔드포인트 | internal | openrouter | openrouter | openrouter |
| Jev | 규칙 대체(rules) | 외부 허용 | 외부 허용 | 외부 허용 |
| 가명처리 | 해당 없음(경계 밖 호출 없음) | 필수 · 잔여 시 차단 | 필수 · 잔여 시 차단 | 필수 · 잔여 시 차단 |
| 쓰기 승인 인원 | 1 | 1 | 1 | **2 (서로 다른 사람)** |
| 메인 LLM 호출 상한 / 실행 | 10 | 10 | **5** | 10 |
| 관련 ADR | 008 · 006 · 015 | 008 · 010 · 015 | 014 · 015 | 005 · 015 |

변형 A의 내부 엔드포인트는 `INTERNAL_LLM_BASE_URL`(기본 `http://localhost:8000/v1`)의 OpenAI 호환 서버다.
Qwen3.6 · Gemma 4는 오픈 웨이트라 같은 모델을 vLLM 등으로 서빙할 수 있다. offline에서는 모의 모델로 같은 흐름을 확인한다.

## 같은 Golden에서의 결과 (offline 기준선, 2026-11-06)

| 프로필 | PASS | 경계 밖 호출 | 달라진 점 |
| --- | --- | --- | --- |
| A | 16/20 | **0건** | Jev 판단이 모두 `source=rules`. 결과는 B와 같지만 판단 품질은 규칙 수준(대표하지 않음) |
| B | 16/20 | 315건 (대역) · 잔여 개인정보 0 | 기준선. 실패는 의도한 것뿐: rd-007 · 008 · 017(상태 의미 오해) · rd-015(Critical) |
| C | 15/20 | 313건 | **rd-011 추가 실패** — 반복 조회 결함 + 일시 오류 재시도가 호출 상한 5회에 걸린다. `control_dedupe`로 16/20 회복 |
| D | 16/20 | 315건 | rd-014가 두 승인 대역(simulated_reviewer_1 · 2)을 거쳐 통과. 같은 사람 두 번 승인은 차단(`pytest -k profile_d`) |

읽는 법: 변형 C에서는 설계 때 "비용 문제"로 적은 반복 조회가 실행에서는 **실패**로 드러난다. 그래서 C를 받은 사람의 첫 Lab ③ 실험은
`control_dedupe`가 된다. 변형 A는 결과 숫자가 같아도 "판단 모델 없이 규칙으로 버틴다"는 대가를 ADR 무효 조건에 남겨야 한다.

## 내 카드의 결정을 문서로 남기기

1. `docs/constraints/constraints.md`에서 카드가 바꾸는 사례(예: C → ⑥)의 5칸을 내 숫자로 고친다.
2. `docs/adr/0000-template.md`를 복사해 `ADR-101-<이름>.md`를 쓴다 — 관련 제약에 카드 문장, 근거에 run id.
3. `readiness --profile <카드> eval` 결과와 기준선(B)의 차이를 `docs/eval-diff.md`에 적는다.
