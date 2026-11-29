# Jev란 무엇인가

> 확인일: 2026-11-06. 출시 두 달이 안 된 모델이라 수치와 정책이 자주 바뀐다. 사용 전에 출처를 다시 확인한다.

## 한 줄 정의

Jev는 TypeSafe AI가 만든 **결정 모델(decision model)** 이다. 자연어 · JSON 입력을 읽지만 텍스트를 생성하지 않고, 미리 정한 형식의 답(선택지 · 확률 · 점수)만 돌려준다. TypeSafe는 이것을 "System One 모델"이라고 부른다. 대니얼 카너먼이 빠르고 직관적인 판단을 가리킨 용어에서 따왔다. 느리고 숙고하는 추론(System Two)은 LLM에 맡기고, Jev는 빠른 판단을 맡는다는 구도다.

## 왜 이런 모델이 나왔나

LLM으로 분류 · 라우팅 · 검증을 하면 보통 이렇게 된다.

1. LLM이 "이 요청은 결제 문의로 보입니다"라는 **문장**을 쓴다.
2. 코드가 그 문장을 파싱해 `billing`이라는 **결정**으로 바꾼다.

결정이 필요한 곳에서 문장을 먼저 쓰는 것은 시간과 비용 낭비이고, 파싱 실패 · 형식 이탈이라는 새 실패 지점도 생긴다. Jev는 2단계를 건너뛴다. 코드가 질문과 선택지를 정의하면, 모델은 그중 하나와 확률을 돌려준다. TypeSafe CEO Diogo Almeida는 "컴퓨터는 사람 말을 하지 않는다"는 문제의식을 출시 배경으로 설명했다.

## 누가 · 언제

| 항목 | 내용 |
| --- | --- |
| 회사 | TypeSafe AI (샌프란시스코, 2024년 설립, 2년간 비공개 개발) |
| 대표 | Diogo Almeida — OpenAI InstructGPT 논문의 주요 저자 |
| 출시 | 2026-09-15 early access, 시드 4,000만 달러(DCVC 주도) |
| 후속 | 2026-10 Bloomberg 보도: 약 8.7억 달러 투자 유치(기업가치 75억 달러, a16z 주도) |
| 반응 | Vercel AI Gateway 유료 팀의 약 13%가 출시 24시간 안에 사용(9/25까지 무료였으므로 '시험 사용' 수치) |
| 경쟁 | 이후 OpenAI · AWS · Cloudflare도 결정 모델을 내놓았다 |

## 요청 구조: state + questions

```python
classifier.invoke({
    "state": {"request": "CASE-104 서류가 심사 가능한 상태인지 확인해 주세요."},
    "questions": {
        "intent": Choice(instructions="이 요청은 어떤 업무 요청인가?",
                         criteria={"readiness_check": "...", "submit_for_review": "...", "out_of_scope": "..."}),
    },
})
```

- **state**: 판단 대상 데이터. 텍스트, JSON, 이미지(현재 문서 기준. 1.13은 텍스트 · JSON만 지원했다).
- **questions**: 질문 id → 타입이 있는 질문. 여러 타입을 한 요청에 섞을 수 있다.
- 한 요청의 질문들은 **같은 state를 공유하면서 서로 독립적으로, 병렬로** 평가된다. 그래서 질문을 늘려도 응답 시간이 거의 늘지 않고, 질문끼리 영향을 주는 '컨텍스트 오염'도 없다. 이 프로젝트의 문장 필터가 문장 10개를 질문 10개로 한 번에 보내는 이유다.

## 프리미티브(질문 타입)

| 타입 | 묻는 것 | 돌려주는 것 | 이 프로젝트에서 |
| --- | --- | --- | --- |
| **Noul** | 이 진술이 참인가? | `noul`: yes 확률(0~1). confidence 없음 | 파일 · 문장 관련성, 근거 없는 완료 주장 |
| **Choice** | 목록에서 하나 고르기 | `choice` · 라벨별 `probabilities` · `confidence` | 요청 의도, Judge의 claim_support |
| **Score** | 순서 있는 척도의 어디인가 | `score`(기댓값, 소수 가능) · 분포 · confidence | 사용하지 않음 |
| **Box** | 이미지의 어디인가 | 좌표 · confidence | 사용하지 않음 |

- Choice는 최대 255개 선택지까지 받는다. 선택지가 입력을 모두 덮지 못할 수 있으면 `other` · `none_of_the_above`를 넣으라고 권한다.
- Noul에는 `criteria.true` · `criteria.false`로 yes · no의 의미를 적을 수 있다.
- Score의 criteria는 0부터 번호가 붙는 순서 있는 설명 목록이다.

## 확률과 confidence를 어떻게 읽나

- **Noul**: 값 자체가 불확실성을 담는다. 0.5 근처는 "모르겠다"는 뜻이다. TypeSafe 문서는 출발점으로 yes ≥ 0.7, no ≤ 0.3, 그 사이를 별도 결과로 다루라고 권한다. confidence 같은 숫자가 필요하면 |2p − 1|을 쓴다.
- **Choice의 confidence**는 선택된 라벨의 확률이 **아니다**. 분포가 얼마나 한쪽에 몰렸는지를 나타낸다: (p_max − 1/n) / (1 − 1/n). 2등과의 차이는 confidence만으로 알 수 없으므로, 행동할 라벨의 `probabilities[label]`에 임계값을 거는 편이 이해하기 쉽다. 이 프로젝트도 그렇게 한다.
- **보정(calibration)**: TypeSafe는 "보정된 결정을 위해 학습한다"고 말하지만, confidence 문서는 확률이 보정됐다고 주장하지도, 보정 데이터를 제시하지도 않는다. 임계값은 도메인과 위험에 따라 다르므로 **자기 데이터로 시험해 정하라**고 한다.
- **권장 패턴**: 높음 → 자동 실행, 중간 → 확인 요청 · 검토 표시, 낮음 → 실행하지 않고 사람 · 다른 시스템으로. 위험이 큰 행동일수록 임계값을 높인다.

## 할 수 없는 것 · 조심할 것

- **텍스트 · 설명 · 판정 이유를 돌려주지 않는다.** 왜 그렇게 판단했는지는 응답에 없다. 근거는 우리 쪽 trace에서 연결해야 한다.
- **"환각할 수 없다"의 범위**: TypeSafe가 보장하는 것은 *답의 형식*(정의한 선택지 안에서만 답함)이지 *답의 정확성*이 아니다. 틀린 선택지를 고를 수 있다. 출시 글의 '환각 0%'도 측정치가 아니라고 스스로 밝혔다.
- **라벨 이름에 민감할 수 있다**: 한 사전 공개 논문은 선택지와 라벨 이름의 짝을 바꾸자 AUC가 0.81에서 0.58로 떨어졌다고 보고했다(형식 위반은 여전히 0). criteria에 의미를 분명히 적고, 라벨 이름에 판단을 기대지 않는다.
- **맞지 않는 일**: 글쓰기 · 요약 · 고객 응대 문장, 열린 추론, 산술 · 날짜 계산, 문서에서 값 추출(단독), 사람에 대한 결정(채용 · 신용 등, EU AI Act의 고위험 영역). 마지막 경우는 반드시 사람이 책임을 진다.

## 성능에 대한 공개 근거

| 출처 | 내용 | 읽는 법 |
| --- | --- | --- |
| TypeSafe 발표 | 70~500ms, LLM 대비 20~200배 빠르고 40~400배 저렴 | 공급사 자체 평가. 독립 측정 아님 |
| 독립 사전 공개 논문(Ibrahim · Zaki, 동료 심사 전) | 15개 과제 중 14개에서 19개 LLM 중 최고 모델보다 낮음(중앙값 차이 macro-F1 11.6점), 비용은 중앙값 44배 낮음 | 단독 정확도는 최고 LLM보다 낮을 수 있다 |
| 같은 논문 | Jev가 확신 낮은 항목만 LLM에 보내면 LLM 단독과 같거나 더 나은 정확도를 1/4~1/2 비용으로 | **확신도 라우팅**이 핵심 사용법 |
| 같은 논문 | 19개 LLM 중 16개의 자기 보고 확신도보다 Jev의 보정이 나음 | 반대 결과를 낸 소규모 GitHub 시험도 있음 |
| 피싱 판별 예 | 넓은 질문 1개: 62.6% → 좁은 질문 5개 + 회귀식: 95.0% (Claude Haiku 4.5: 93.2%) | **질문 설계**가 결과를 크게 바꾼다 |

## 알려지지 않은 것

- 학습 방법 RLCD(Reinforcement Learning for Calibrated Decisions)의 논문, 기반 모델, 파라미터 수는 공개되지 않았다. 대표는 회사가 만든 합성 데이터로만 학습했다고 말했다.
- 외부에서는 공개 가중치 LLM 위에 결정 계층을 얹은 구조라고 추측하지만 확인되지 않았다.
- 가중치 공개 · 자체 호스팅은 없다. early access 기간에는 속도 제한이 예고 없이 바뀔 수 있고, 데이터는 현재 미국에서만 처리된다고 알려졌다. 민감 데이터를 state에 넣기 전에 확인한다.

## 버전 · 가격 · 한도

| 항목 | 값 |
| --- | --- |
| 이 프로젝트의 고정 버전 | `jev-1.14.0` (2026-10-14 공개) · OpenRouter에서는 `typesafe/jev-1.14` |
| 가격 | 입력 백만 토큰당 $0.042, 출력 토큰 무료 |
| 입력 한도 | TypeSafe 직접: 요청당 64k · 질문당 32k 토큰 / OpenRouter: 32k 토큰 |
| 속도 제한 | 조직별, 개발자 콘솔에 표시. 넘으면 429 |

alias(`jev-latest`)는 새 릴리스에서 답이 바뀔 수 있으므로 실험에서는 버전 ID를 고정하고, 응답의 `model` 값을 매니페스트에 남긴다.

## 두 접근 경로

| | TypeSafe 직접 | OpenRouter 경유 |
| --- | --- | --- |
| 엔드포인트 | `https://api.typesafe.ai/v1/systemone` | `https://openrouter.ai/api/v1/systemone` |
| 키 | TypeSafe 콘솔 키 | OpenRouter 키 (TypeSafe 계정 불필요) |
| 청구 | TypeSafe | OpenRouter 계정 |
| 응답 | `model` · `answers` · `usage` · 요청 id(헤더) | 같은 형식 + `id` · `provider` · `usage.cost` |

API가 같으므로 기존 TypeSafe 클라이언트의 base URL만 바꾸면 된다. 이 저장소는 `JEV_PROVIDER` 환경변수로 전환한다(docs/setup.md).

## 이 프로젝트에서 Jev가 맡는 곳

| 지점 | 타입 | 왜 Jev인가 |
| --- | --- | --- |
| ① 의도 판단 | Choice | 입력은 자연어, 출력은 3개 경로 중 하나 |
| ② 파일 판단 · ③ 문장 필터 | Noul × 줄 | 줄마다 '근거인가'를 병렬로 묻고 확률로 거른다 |
| ④ 주장 점검 | Noul | 근거 없는 완료 주장 탐지. 확률로 재작성 · 이관을 정한다 |
| Judge | Choice | 평가에서 같은 좁은 질문을 확률과 함께 판정, 애매하면 보류 |

반대로 현재 버전 계산, 반복 차단, 쓰기 권한처럼 **규칙으로 답이 정해지는 판단은 Jev에 맡기지 않는다**(02-role-allocation.md).

## 흔한 오해

- "Jev는 작은 LLM이다" → 텍스트를 생성하지 않는다. TypeSafe는 "작지도 않고 LLM도 아니다"라고 설명한다.
- "확률이 나오니 그대로 믿으면 된다" → 보정은 자기 데이터로 확인해야 한다. 임계값은 Golden · dev 자료로 정한다.
- "환각이 없으니 검증이 필요 없다" → 형식이 보장될 뿐이다. 평가 대상에서 빼지 않는다.

## 출처

- TypeSafe 문서: https://docs.typesafe.ai/ · https://docs.typesafe.ai/confidence · https://docs.typesafe.ai/models
- LangChain TypeSafe 통합: https://docs.langchain.com/oss/python/integrations/providers/typesafe
- OpenRouter 안내: https://openrouter.ai/docs/guides/community/typesafe-sdk · https://openrouter.ai/docs/guides/community/jev
- 해설(출시 배경 · 독립 평가 · 미공개 항목 정리): https://pooyagolchian.com/blog/what-is-jev-ai-decision-model-2026/
- 출시 보도: https://letsdatascience.com/news/typesafe-ai-launches-jev-decision-model-889a38c0
- 투자 · 경쟁 보도: https://www.implicator.ai/typesafe-ai-raises-870-million-for-jev-as-openai-amazon-and-cloudflare-ship-rivals/
- 공급사 수치에 대한 주의: https://www.cloudmagazin.com/en/2026/09/18/typesafe-jev-a-revolutionary-approach-for-ai-decisions/
