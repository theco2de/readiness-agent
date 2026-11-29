# ADR-009: 모델 선택 — Qwen3.6-35B-A3B 기본, Gemma 4 비교

- 상태: 채택
- 날짜: 2026-11-06
- 관련 제약: 사례 ① "지정 전엔 내부 모델" · 사례 ⑥ "월 예산 안에서" · 변형 C(예산 절반)
- 설계 기준: 모델 위치 · 비용 · 운영

## 맥락
변형 A에서는 같은 모델을 내부에서 서빙해야 하므로 오픈 웨이트여야 한다. 에이전트는 도구 호출과 구조화 출력(PolicyEvidence)을 쓴다.

## 결정
기본 `qwen/qwen3.6-35b-a3b`(MoE 활성 3B · 262k 컨텍스트 · 입력 $0.10/출력 $0.90 per 1M), Lab ③ 비교 `google/gemma-4-31b-it`
($0.20/$0.40), 변형 C 후보 `google/gemma-4-26b-a4b-it`($0.09/$0.30). 세 모델 모두 OpenRouter에서 tools · structured_outputs를
지원한다(2026-11-06 models API 확인). 모델 ID는 손잡이 `MODEL["live"]`나 `LLM_MODEL`로만 바꾼다.

## 고려한 대안
| 대안 | 장점 | 단점 | 기각 이유 |
| --- | --- | --- | --- |
| `:free` 변형 | 비용 0 | structured_outputs 미지원, 무료 엔드포인트의 데이터 정책 | 구조화 출력 · 변형 B 조건과 충돌 |
| 폐쇄형 상용 모델 | 품질 | 내부 서빙 불가 | 변형 A에서 같은 모델을 쓸 수 없다 |
| 더 큰 Qwen(qwen3.6-plus 등) | 품질 | 출력 단가 2배 이상 | 기본은 비용 기준, 품질 차이는 Lab ③에서 측정 |

## 결과와 트레이드오프
- 얻는 것: 변형 A/B가 바뀌어도 모델 계열을 유지한다. 출력 비중이 높으면 Gemma 4가, 입력 비중이 높으면 Qwen이 싸다.
- 잃는 것: 커뮤니티 보고상 Gemma 4, 그리고 긴 에이전트 실행의 Qwen3.6-35B-A3B 모두 잘못된 도구 호출 형식이 보고되었다.
  offline 모의 모델은 이 위험을 대표하지 않으므로 live 비교가 필요하다(후보 `model_gemma4`). 내부 서빙 시 vLLM은
  `--enable-auto-tool-choice --tool-call-parser qwen3_coder`가 없으면 도구 호출이 조용히 실패한다(모델 카드).

## 무효 조건
- live Golden에서 기본 모델의 Critical 위반이 0이 아니거나, 가격 · 기능이 바뀔 때 (OpenRouter models API로 재확인)

## 코드와 확인
`app/models.py::MODEL_CATALOG` · 후보 `model_gemma4` · `readiness --run-mode live eval --candidate model_gemma4` · `cost/profile.md`
