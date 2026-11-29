# ADR-014: 실행 단위 LLM 호출 상한

- 상태: 채택
- 날짜: 2026-11-06
- 관련 제약: 사례 ⑥ "월 예산 안에서 돌립니다." · 변형 C(월 LLM 예산 50%)
- 설계 기준: 비용 · 운영

## 맥락
에이전트 비용은 호출 횟수 × 입력 길이다. 반복 조회 결함(같은 인자 재조회)이나 재작성 루프는 비용을 조용히 늘린다.

## 결정
LangChain 내장 `ModelCallLimitMiddleware(run_limit, exit_behavior="end")`를 메인(B · D: 10회, C: 5회)과 Sub-agent(6회)에 둔다.
상한에 걸리면 출력 가드가 UNKNOWN · 이관으로 바꾸고 guard step(budget)을 남긴다. 도구 호출은 `LoopBudgetGuard`가 따로 센다.

## 고려한 대안
| 대안 | 장점 | 단점 | 기각 이유 |
| --- | --- | --- | --- |
| 월 비용 누적 차단만 | 예산과 직접 대응 | 한 실행의 폭주를 못 막음 · offline 측정 불가 | 실행 단위 상한이 먼저, 월 누적은 운영 모니터링 |
| exit_behavior="error" | 확실한 중단 | 사용자에게 오류만 남음 | 업무 계약(UNKNOWN · 이관)으로 끝내야 한다 |

## 결과와 트레이드오프
- 얻는 것: 변형 C에서 반복 조회 결함이 비용이 아니라 **실패**로 드러난다(rd-011) → `control_dedupe`가 C의 전제 조건이 된다.
- 잃는 것: 정상이지만 긴 경로(재시도 + 재작성)가 상한에 걸릴 수 있다.

## 무효 조건
- 월 예산 · 모델 단가가 바뀔 때 · 평균 호출 수가 상한의 70%를 넘을 때 (평가 요약의 평균 도구 호출로 확인)

## 코드와 확인
`app/readiness.py::build_middleware` · `app/constraints.py` · `pytest -k profile_c` · `readiness --profile C eval --candidate control_dedupe`
