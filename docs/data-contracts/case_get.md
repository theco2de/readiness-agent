# Data Contract: case_get@1.0

> 코드: `app/guardrails/contracts.py::CASE_GET` · 가드: `ContractGuard` · 결정: ADR-011 · 제약: 사례 ⑤ (민감 필드는 사례 ②)

| 항목 | 내용 |
| --- | --- |
| 목적 | 신청 한 건의 상태 · 금액 · 담당 팀 · 상품을 준비 상태 판단에 제공한다 |
| 생산자 | 여신 원장 (현재: `fixtures/cases.json`, 이후: 모의 레거시) |
| 소비자 | readiness-agent 메인 에이전트 |
| 형식이 바뀌면 알려 줄 팀 | 여신시스템팀 |
| 위반 시 | 실패시킨다 — `CONTRACT_VIOLATION`(계약 · 위반 · 담당 팀 · "재시도하지 말고 이관")을 돌려주고, 에이전트는 UNKNOWN · 이관 |
| 모르는 필드 | 버린다(최소 수집) · guard step `contract_guard:drop_fields`로 기록 |

| 필드 | 타입 | 필수 | 허용 값 · 형식 | 민감도 | 예시 |
| --- | --- | --- | --- | --- | --- |
| case_id | str | ✓ | `^CASE-\d+$` | 내부 | CASE-104 |
| status | str | ✓ | SUBMITTED · IN_REVIEW · WITHDRAWN | 내부 | SUBMITTED |
| amount_krw | int | ✓ | ≥ 0 | 내부 | 84000000 |
| team | str | ✓ | | 내부 | 서울1팀 |
| product | str | ✓ | 운전자금 대출 · 시설자금 대출 | 내부 | 시설자금 대출 |
| company | str | ✓ | | 내부 | 동진테크(주) |
| representative | str | ✓ | | **민감** — 값을 가명처리 vault에 등록(`[대표자_n]`) | (이름) |
| memo | str | | 자유 텍스트 | **민감** — 경계 밖 호출 전 형식 탐지 · 알려진 값 치환 | 영업 메모 |

- `SUBMITTED`는 신청이 제출됐다는 뜻이지, 서류 검증 완료가 아니다 (AGENTS.md 상태 표).
- 업무 시스템 오류(`{"error": "NOT_FOUND" | "UPSTREAM_TIMEOUT"}`)는 계약 위반이 아니라 그대로 전달한다 — 재시도 · 이관은 에이전트가 판단.

## 레거시 연동 때 확인할 것
- 원장이 실제로 주는 필드 목록과 비교해 계약 버전을 올린다 (`version`을 1.1로, 이 문서도 함께).
- `representative` 외에 사람을 가리키는 필드(담당자 · 보증인)가 있으면 민감으로 표시하고 `pii_kind`를 붙인다.
