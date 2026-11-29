"""가드레일 계층: 고객 제약을 실행 중에 지키는 코드.

| 가드 | 파일 | 제약(사례) | 위치 |
| --- | --- | --- | --- |
| 경계 가드(가명처리 · 감사 · 차단) | egress.py · pii.py · app/models.py | ① 모델 위치 · ② 데이터 접근 | 모든 LLM · Jev 호출 |
| Data Contract 가드 | contracts.py | ⑤ 경계 계약 | 업무 도구 응답 (wrap_tool_call) |
| RAG 주입 가드 | injection.py | ② 데이터 접근 (검색 문서) | Sub-agent read_file (wrap_tool_call) |
| 킬스위치 · 승인 토큰 | control.py | ④ 부작용 경로 · ③ 자율성 범위 | 쓰기 직전 (wrap_tool_call) |
| 출력 가드(형식 · 인용 · 초안 표시) | output.py | ③ 자율성 범위 | 최종 답변 (after_agent) |
| 호출 상한 | ModelCallLimitMiddleware (LangChain 내장) | ⑥ 비용 · 운영 | 메인 · Sub-agent (before_model) |
| 반복 · 쓰기 가드 | app/middleware/guards.py | ③ · ⑥ | 도구 호출 (wrap_tool_call) |
| 의도 · 주장 점검 (Jev) | app/middleware/intent_gate.py · claim_check.py | ③ | before_agent · after_model |

자세한 표: docs/constraints/guardrails.md
"""
