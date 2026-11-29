# ADR-006: Jev 접근은 포트-어댑터 (두 API 경로 · 녹화 · 규칙 대체)

- 상태: 채택
- 날짜: 2026-11-06
- 관련 제약: 사례 ① "외부 AI 연결은 특례로만" — Jev도 외부 AI다 · 변형 A "외부 AI 연결 불가"
- 설계 기준: 모델 위치 · 비용 · 운영

## 맥락
Jev는 TypeSafe 직접(`jev-1.14.0`)과 OpenRouter 경유(`typesafe/jev-1.14`) 두 경로가 있고, base URL · 모델 ID · 키만 다르다.
키 없이도 돌아야 하고, 비교 실험은 같은 응답을 재생해야 한다. 변형 A에서는 Jev를 부를 수 없다.

## 결정
미들웨어는 `JevClient.classify()` 하나만 부른다. 백엔드는 live · record · replay · stub · rules로 갈아 끼운다.
변형 A는 항상 rules(경계 밖으로 나가지 않는 규칙 코드)다. 외부 경로는 LLM과 같은 경계 가드(가명처리 · 감사, ADR-010)를 지난다.

## 고려한 대안
| 대안 | 장점 | 단점 | 기각 이유 |
| --- | --- | --- | --- |
| 미들웨어마다 TypeSafeClassifier 직접 생성 | 코드가 짧음 | 경로 · 녹화 · 경계 가드를 매번 반복 | 한 곳에서 바꿀 수 없다 |
| 변형 A에서 Jev 판단 지점 삭제 | 단순 | 의도 · 주장 점검이 사라짐 | 규칙 대체로 품질은 낮아도 통제는 남긴다 |

## 결과와 트레이드오프
- 얻는 것: 같은 코드로 offline/live, 두 경로, 변형 A를 모두 돈다. 녹화 응답의 키는 가명 state로 만들어 원문이 남지 않는다.
- 잃는 것: stub · rules는 Jev 품질을 대표하지 않는다(실행 기록의 source로 구분).

## 무효 조건
- Jev를 경계 안에 설치할 수 있게 될 때 (변형 A에서도 live 가능) · TypeSafe API 계약이 바뀔 때

## 코드와 확인
`app/jev/client.py` · `app/jev/stub.py` · `app/config.py::effective_jev_mode` · `pytest -m b3` · `pytest -k profile_a`
