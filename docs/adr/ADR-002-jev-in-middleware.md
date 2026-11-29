# ADR-002: Jev 판단은 미들웨어 hook 안에서만

- 상태: 채택
- 날짜: 2026-11-06
- 관련 제약: 사례 ⑥ "AI 책무는 책무구조도에 넣고, 월 예산 안에서 돌립니다." — 판단 위치를 감사 가능하게
- 설계 기준: 자율성 범위 · 비용 · 운영

## 맥락
Jev를 LLM 도구로 주면 LLM이 부를지 말지를 정한다. 그러면 판단 위치가 실행마다 달라지고, trace에서 찾기 어렵다.

## 결정
Jev는 고정된 hook에서만 부른다: 의도(before_agent) · 파일 · 문장 필터와 주입 가드(Sub-agent wrap_tool_call) · 주장 점검(after_model).
모든 판단은 DecisionLog(질문 id · 답 · p · τ · 모델 · provider · source)를 거쳐 trajectory에 남는다.

## 고려한 대안
| 대안 | 장점 | 단점 | 기각 이유 |
| --- | --- | --- | --- |
| Jev를 LLM의 도구로 노출 | LLM이 필요할 때만 호출 | 호출 여부가 확률적, 위치가 바뀜 | 감사 · 실험 비교가 안 된다 |
| 프롬프트에 판단 기준을 넣어 LLM이 판단 | Jev 의존 없음 | 확률이 없어 τ로 보류 구간을 정할 수 없음 | 보류 · 이관 설계 불가 |

## 결과와 트레이드오프
- 얻는 것: 판단 위치가 고정되어 LLM 프롬프트와 따로 실험한다(`JEV_DECISIONS` 손잡이).
- 잃는 것: hook 순서가 설계가 된다. 순서를 바꾸면 결과가 바뀐다 (docs/constraints/guardrails.md 배치도).

## 무효 조건
- DeepAgents · LangChain 미들웨어 hook 계약이 바뀔 때 (현재 deepagents 0.7.34 · langchain 1.4.9)

## 코드와 확인
`app/middleware/*.py` · `app/guardrails/injection.py` · `app/jev/decisions.py` · `pytest -m b5`
