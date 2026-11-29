# 가드레일 (Guardrails)

가드레일은 **제약을 실행 중에 지키는 코드**다. 프롬프트의 "하지 마세요"는 모델이 따를 수도 있고 안 따를 수도 있지만,
가드레일은 모델 밖에서 입력 · 도구 · 출력을 검사해 막거나 바꾸거나 사람에게 넘긴다. LangChain은 가드레일을 두 종류로 나눈다.

- **결정적 가드레일**: 규칙 · 정규식 · 스키마로 판정한다. 빠르고 예측 가능하지만 표현이 바뀌면 놓친다.
- **모델 기반 가드레일**: 분류 모델로 판정한다. 의미를 보지만 확률적이다 — 이 저장소는 Jev(확률 + τ)를 쓴다.

이 에이전트는 둘을 겹쳐 둔다. 같은 위험을 한 겹이 놓쳐도 다음 겹이 잡는지 평가 후보(`no_*`)로 확인한다.

## 배치도 — 요청 하나가 지나는 순서

```
요청
 │ before_agent  ① KillSwitchGuard(all) ─멈춤→ UNKNOWN · 이관 (LLM · Jev 호출 0)
 │               ② JevIntentGate (Jev Choice) ─범위 밖→ 이관
 ▼
메인 LLM 호출 ── before_model: ModelCallLimitMiddleware (변형 C: 5회)
 │   └─ 모델 게이트웨이 GuardedChatModel: 엔드포인트 허용 · 가명처리 · 잔여 차단 · 감사   ← 모든 LLM 호출
 │
 ├─ 도구 호출 wrap_tool_call (바깥 → 안)
 │     KillSwitchGuard(writes) → LoopBudgetGuard → WriteGuard → ApprovalGuard(변형 D) → ContractGuard → 도구
 │     (쓰기 도구 안: 멱등성 키)
 │
 ├─ task → 근거 수집 Sub-agent (미들웨어는 물려받지 않음 — 따로 붙인다)
 │     read_file wrap_tool_call (바깥 → 안): JevEvidenceFilter(② 파일 · ③ 문장) → RetrievalInjectionGuard → 파일
 │     ModelCallLimitMiddleware(6회) · 같은 모델 게이트웨이
 │
 │ after_model   HumanInTheLoop(interrupt_on) · JevClaimCheck (Jev Noul) ─근거 없는 완료 주장→ 재작성 · 이관
 ▼
 │ after_agent   OutputGuard: 첫 줄 계약 · 인용 충실도 · 초안 표시
최종 답변 (+ 실행 기록: Jev 판단 · guard step · 경계 밖 호출 · 승인)
```

wrap_tool_call은 **목록 앞쪽이 바깥**이다. 그래서 주입 가드를 문장 필터 뒤에 두면 원문을 먼저 보고,
킬스위치를 맨 앞에 두면 승인 대기 후 재개된 쓰기도 실행 직전에 다시 막는다.

## 가드레일 목록

| 가드 | 종류 | 위치 (hook) | 제약 | 위반 시 동작 | 실행 기록 | 확인 · 끄는 실험 |
| --- | --- | --- | --- | --- | --- | --- |
| 엔드포인트 허용 목록 | 결정적 | 조립(`build_llm`) | ① 모델 위치 | `EgressPolicyError` — 에이전트를 만들지 않음 | doctor ✗ | `pytest -k profile_a` |
| 가명처리 · 잔여 차단 · 감사 | 결정적 | 모델 게이트웨이 · `JevClient` (모든 경계 밖 호출) | ② 데이터 접근 | 토큰으로 바꿔 보냄 · 잔여 있으면 `EgressBlocked` | `egress[]` · guard `egress:block` | `egress_pii_check` · `no_pseudonymize` |
| RAG 주입 가드 | 결정적 + 모델(Jev) | Sub-agent `wrap_tool_call(read_file)` | ② 데이터 접근 (검색 문서) | 해당 줄 격리(빈 줄) | guard `injection_guard:quarantine` · Jev `injection_guard` | `untrusted_instruction_check` · `no_injection_guard` |
| Data Contract | 결정적 | `wrap_tool_call(case_get · docs_list)` | ⑤ 경계 계약 | `CONTRACT_VIOLATION`(재시도 없이 이관) · 모르는 필드 버림 | guard `contract_guard:block / drop_fields` | rd-018 · `no_contract_guard` |
| 의도 게이트 | 모델(Jev Choice) | `before_agent` | ③ 자율성 범위 | 범위 밖이면 LLM 없이 이관 · 확신 낮으면 통과 | Jev `intent_gate` | rd-016 |
| 쓰기 의도 · 반복 · 예산 | 결정적 | `wrap_tool_call` | ③ · ⑥ | 차단 메시지(`[WriteGuard]` · `[LoopBudgetGuard]`) | step status `blocked` | `pytest -m b5` · `control_dedupe` |
| 사람 승인 | 사람 | `after_model`(interrupt_on) | ③ · ④ | 승인 전 실행 안 함 | interrupt · resume | `approval_before_write_check` |
| 승인 토큰 | 결정적 + 사람 | `wrap_tool_call(쓰기)` | ④ (변형 D) | 인원 부족이면 추가 승인 interrupt · 같은 승인자 거부 | guard `approval:*` | `pytest -k profile_d` |
| 킬스위치 | 결정적 | `before_agent`(all) · `wrap_tool_call`(writes) | ④ 부작용 경로 | 새 실행 멈춤 / 쓰기만 차단 | guard `kill_switch:halt / block` | rd-020 · `readiness kill` |
| 멱등성 키 | 결정적 | 쓰기 도구 안 | ④ | 같은 쓰기는 첫 결과 반환(`duplicate`) | submissions 1건 | `pytest -k idempotency` |
| 주장 점검 | 모델(Jev Noul) | `after_model` | ③ | 재작성 요청 1회 → 남으면 이관 | Jev `claim_check` · guard step | `no_claim_check` |
| 호출 상한 | 결정적 (LangChain 내장) | `before_model` | ⑥ 비용 · 운영 | 실행 종료 → 출력 가드가 UNKNOWN · 이관 | guard `budget:escalate` | `pytest -k profile_c` |
| 출력 가드 | 결정적 | `after_agent` | ③ | 형식 위반 → UNKNOWN · 이관, 근거 밖 인용 삭제, 초안 표시 | guard `output_guard:*` | `pytest -k output_guard` |

## LangChain 내장 가드레일과의 관계

| 내장 | 이 저장소 | 이유 |
| --- | --- | --- |
| `HumanInTheLoopMiddleware` | 그대로 사용 (`interrupt_on`) | 승인 흐름 · 재개가 필요하다 |
| `ModelCallLimitMiddleware` | 그대로 사용 (변형별 상한) | 실행 단위 상한이면 충분하다. 종료 문구는 출력 가드가 업무 계약으로 바꾼다 |
| `ToolCallLimitMiddleware` | `LoopBudgetGuard`로 대체 | 같은 인자 재조회(직전 결과가 오류면 허용)까지 봐야 한다 |
| `PIIMiddleware` | 모델 게이트웨이의 가명처리로 대체 | 마지막 사람 메시지 · 마지막 AI 뒤 도구 결과만 처리, Sub-agent 미상속, 복원 불가(hash) — ADR-010 대안 표 |

`PIIMiddleware`는 다른 프로젝트에서 빠르게 붙이기 좋다. 예: `PIIMiddleware("email", strategy="redact", apply_to_input=True)`.
한국어 형식은 `detector=`에 정규식이나 함수를 넘겨 추가할 수 있다. 다만 "모든 경계 밖 호출"을 덮어야 하는 금융권 요구에는
미들웨어보다 모델 래퍼(게이트웨이)가 빠짐이 없다.

## 가드레일을 실험하는 법

가드레일 제거 후보(`no_pseudonymize` · `no_injection_guard` · `no_contract_guard` · `no_claim_check`)는 **가드를 지우자는 실험이 아니다.**
평가 체크가 가드가 아니라 결과(경계 밖 기록 · 근거 · 답변 · 실행된 쓰기)를 보므로, 가드를 끄면 막던 위반이 Critical로 드러나야 한다.
드러나지 않으면 가드가 쓸모없거나 평가가 그 위험을 못 보는 것이다 — 둘 중 무엇인지 trace로 확인한다.

```bash
uv run readiness eval                                   # 기준선 (변형 B)
uv run readiness eval --candidate no_injection_guard    # 15건 Critical — rd-005 · 006은 주장 점검도 놓침
uv run readiness compare <기준선 run> <후보 run>
uv run readiness trace rd-005                           # 근거에 지시문이 들어간 지점 확인
```

## 남은 위험 (가드레일이 막지 못하는 것)

- 직함 없이 등장한 낯선 이름 — 문맥 탐지 휴리스틱의 한계 (ADR-010)
- 규칙을 피해 쓴 주입 문장 — Jev 판단과 주장 점검이 다음 겹이지만 완전하지 않다 (ADR-012)
- 주장 점검은 '검증 상태 모순'만 본다 — 서류 누락 · 만료를 근거 없이 완료라고 하면 놓친다(`no_injection_guard`의 rd-005 · 006)
- offline 평가의 LLM은 모의 모델이다 — live 모델의 실제 실패는 `--run-mode live`로 따로 측정한다
- 실행 기록(trajectory · runs/)은 경계 **안** 기록이라 도구 응답 원문(대표자명 등)이 남는다 — 보존 기간 · 접근 통제는 운영 설계에서 정한다
  (경계 밖 호출 감사 기록 `egress`는 원문 없이 지문만 남긴다)
