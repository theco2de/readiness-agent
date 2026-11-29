# ADR-008: 모델 위치 — 모델 게이트웨이와 OpenRouter · 내부 엔드포인트

- 상태: 채택
- 날짜: 2026-11-06
- 관련 제약: 사례 ① "외부 AI 연결은 혁신금융서비스 특례로만 됩니다. 아직 신청 중입니다." · 변형 A(특례 미지정) · 변형 B(특례 지정)
- 설계 기준: 모델 위치

## 맥락
설계 결정은 "모델 호출을 한 곳으로 모으고, 지정 전엔 내부 모델 · 지정 후엔 외부 모델로 교체"였다.
에이전트 안에는 LLM을 부르는 곳이 여럿이다: 메인, 근거 수집 Sub-agent, DeepAgents의 요약 미들웨어.

## 결정
모든 LLM 호출은 `GuardedChatModel`(app/models.py) 하나를 지난다. 연결은 OpenAI 호환 API 하나(`ChatOpenAI` + base_url)로,
엔드포인트는 OpenRouter(외부) 또는 내부 서버(vLLM 등)다. 변형 카드가 허용하지 않은 엔드포인트는 조립 단계에서 `EgressPolicyError`로 막는다.
OpenRouter에는 provider 라우팅 `data_collection: deny` · `require_parameters: true`를 보낸다(ZDR은 `OPENROUTER_ZDR=1`로 선택).

## 고려한 대안
| 대안 | 장점 | 단점 | 기각 이유 |
| --- | --- | --- | --- |
| `langchain-openrouter` 패키지 | OpenRouter 전용 기능 | Python 3.15에서 설치 불가(pydantic-core 고정 버전 빌드 실패) | 실행 환경(3.15)과 충돌 |
| 가드를 미들웨어(`wrap_model_call`)에 둠 | LangChain 방식 그대로 | Sub-agent는 미들웨어를 물려받지 않고, 요약 미들웨어의 호출은 지나가지 않음 | 빠지는 호출이 생긴다 |
| 모델별 공식 SDK 직접 호출 | 공급자 기능 전부 사용 | 모델 교체 = 코드 교체 | 사례 ① "교체" 결정과 반대 |
| ZDR 공급자만 기본 | 보존 위험 최소 | 오픈 웨이트 모델의 가용 공급자 감소 · 장애 시 대체 없음 | 기본은 data_collection deny, ZDR은 고객 요구 시 |

## 결과와 트레이드오프
- 얻는 것: 엔드포인트 교체가 설정 한 줄이다. 가명처리 · 감사 · 차단이 미들웨어 순서와 무관하게 모든 호출에 걸린다.
- 잃는 것: OpenRouter 전용 기능(자동 라우팅 등)은 extra_body로 직접 넣어야 한다. 내부 서버는 같은 모델이라도 응답 형식 차이를 따로 시험해야 한다.

## 무효 조건
- 특례 지정 결과가 바뀔 때(변형 A ↔ B) · 망분리 2단계 제도화(개인신용정보 처리 허용) 시 가명처리 범위 재결정
- OpenRouter 데이터 정책 · provider 라우팅 계약이 바뀔 때 (2026-11-06 확인)

## 코드와 확인
`app/models.py` · `app/constraints.py` · `tests/test_b7_gateway.py`(HTTP 요청을 가로채 provider 옵션 · 인증 · 가명처리 확인) ·
`readiness doctor` · `pytest -k profile_a`
