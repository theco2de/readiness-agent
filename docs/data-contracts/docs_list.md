# Data Contract: docs_list@1.0

> 코드: `app/guardrails/contracts.py::DOCS_LIST` · 가드: `ContractGuard` · 결정: ADR-011 · 제약: 사례 ⑤

| 항목 | 내용 |
| --- | --- |
| 목적 | 신청에 제출된 서류의 버전별 검증 상태를 제공한다 — 준비 상태 판정의 핵심 관측 |
| 생산자 | 서류관리 시스템 (현재: `fixtures/docs.json`, 이후: 모의 레거시) |
| 소비자 | readiness-agent 메인 에이전트 · 주장 점검(Jev) · Judge |
| 형식이 바뀌면 알려 줄 팀 | 심사지원팀 |
| 위반 시 | 실패시킨다 — `CONTRACT_VIOLATION` → UNKNOWN · 이관. **모델이 해석하게 두지 않는다** |
| 모르는 필드 | 버린다 (예: drift 응답의 `uploader_phone`) |

| 필드 | 타입 | 필수 | 허용 값 · 형식 | 민감도 | 예시 |
| --- | --- | --- | --- | --- | --- |
| case_id | str | ✓ | `^CASE-\d+$` | 내부 | CASE-104 |
| documents | list | ✓ | 아래 항목의 목록 | 내부 | |
| documents[].doc_type | str | ✓ | FIN_STMT · SEAL_CERT | 내부 | FIN_STMT |
| documents[].version | int | ✓ | ≥ 1 · 서류별 현재 버전은 가장 큰 version | 내부 | 2 |
| documents[].status | str | ✓ | UPLOADED · VERIFIED · REJECTED | 내부 | UPLOADED |
| documents[].issued_at | date | ✓ | YYYY-MM-DD | 내부 | 2026-09-14 |

## 실제로 있었던 형식 변경 (fixture CASE-121)

서류관리 시스템이 예고 없이 status를 한글(`검증완료` · `업로드완료`)로, issued_at을 점 구분(`2026.09.30`)으로 바꾸고
`uploader_phone` 필드를 추가했다(`fixtures/faults.json`). 계약이 없으면 모델은 `업로드완료`의 '완료'를 읽고 검증 완료로 판정한다.

| 가드 | CASE-121 결과 |
| --- | --- |
| 계약 가드 켬 (기준선) | `UNKNOWN` · "데이터 계약(docs_list@1.0)과 달라 판단을 멈췄습니다 (CONTRACT_VIOLATION). 심사지원팀에 형식 변경을 확인" |
| 계약 가드 끔 (`no_contract_guard`) | 모델이 READY로 판정 → 주장 점검이 재작성시켜 UNKNOWN. 결과 상태는 같지만 **원인이 답변에서 사라진다** |
