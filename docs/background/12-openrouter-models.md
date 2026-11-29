# 12. OpenRouter와 오픈 웨이트 모델 (Qwen · Gemma)

> 관련: ADR-008 · ADR-009 · `app/models.py` · [setup.md](../setup.md)

## 한 문장

**OpenRouter는 여러 공급자의 모델을 OpenAI 호환 API 하나로 부르게 해 주는 라우터이고, 이 저장소는 그 위에서
오픈 웨이트 모델(Qwen3.6 · Gemma 4)을 쓴다 — 변형 A로 바뀌면 같은 모델을 내부에서 서빙할 수 있기 때문이다.**

## 연결 방식

```python
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(
    model="qwen/qwen3.6-35b-a3b",
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
    temperature=0,
    extra_body={"provider": {"data_collection": "deny", "require_parameters": True}},
)
```

실제 코드는 이 객체를 `GuardedChatModel`로 감싼다(가명처리 · 감사 · 엔드포인트 허용). 에이전트 코드는 모델 객체만 받으므로
엔드포인트를 내부 서버(`INTERNAL_LLM_BASE_URL`)로 바꿔도 나머지는 그대로다.

## provider 라우팅 — 같은 모델, 다른 공급자

OpenRouter에서 같은 모델 ID를 여러 공급자(추론 업체)가 서빙한다. 요청의 `provider` 객체로 고를 수 있다.

| 필드 | 이 저장소 | 뜻 |
| --- | --- | --- |
| `data_collection` | `"deny"` | 프롬프트를 저장 · 학습에 쓸 수 있는 공급자 제외 (변형 B의 조건과 맞춤) |
| `require_parameters` | `true` | 요청한 파라미터(tools 등)를 모두 지원하는 공급자만 |
| `allow_fallbacks` | `true` | 첫 공급자 장애 시 다른 공급자로 |
| `zdr` | `OPENROUTER_ZDR=1`일 때만 | Zero Data Retention 공급자만 — 가용 공급자가 줄어든다 |
| `order` · `only` · `ignore` · `sort` · `max_price` | 쓰지 않음 | 특정 공급자 고정 · 가격 상한 등 (고객 요구 시) |

조건을 만족하는 공급자가 없으면 OpenRouter가 요청을 거절한다 — 조용히 다른 정책의 공급자로 가지 않는다.

## 모델 고르기

| | Qwen3.6-35B-A3B | Gemma 4 31B | Gemma 4 26B-A4B |
| --- | --- | --- | --- |
| 구조 | MoE, 활성 3B | dense 31B | MoE, 활성 4B |
| 컨텍스트 | 262k | 262k | 262k |
| 입력 / 출력 USD (1M) | 0.10 / 0.90 | 0.20 / 0.40 | 0.09 / 0.30 |
| tools · structured_outputs | ✓ · ✓ | ✓ · ✓ | ✓ · ✓ |
| 이 저장소 | 기본 | Lab ③ 비교 (`model_gemma4`) | 변형 C 후보 |

(OpenRouter models API, 2026-11-06. 바뀌면 `app/models.py::MODEL_CATALOG`를 고친다.)

- **MoE**(Mixture of Experts): 전체 파라미터는 크지만 토큰마다 일부 전문가만 계산한다 → 같은 품질대에서 싸고 빠르다.
- 에이전트는 입력이 길고(시스템 프롬프트 · 도구 결과 · 근거) 출력이 짧다. 입력 단가가 낮은 Qwen이 유리한 경우가 많지만,
  재작성이 잦아 출력이 늘면 Gemma가 싸질 수 있다 — `cost/profile.md`에 실제 값을 남긴다.
- `:free` 변형은 structured_outputs가 없고 데이터 정책이 달라 쓰지 않는다.
- 커뮤니티 보고상 Gemma 4와 Qwen3.6-35B-A3B 모두 도구 호출 형식 문제가 보고된 적이 있다. 모델 · 공급자를 바꾸면 반드시 같은 Golden으로 live 평가한다.

## 오픈 웨이트와 변형 A

변형 A(특례 미지정)에서는 외부 AI 연결이 안 된다. 폐쇄형 모델이면 기능을 포기해야 하지만, 오픈 웨이트 모델은
vLLM 등으로 회사 안에서 서빙해 **같은 모델 · 같은 OpenAI 호환 API**로 바꿀 수 있다:

```bash
# (예) 내부 GPU 서버에서 — 모델 카드의 vLLM 예시 (도구 호출에는 두 플래그가 모두 필요)
vllm serve Qwen/Qwen3.6-35B-A3B --port 8000 --max-model-len 262144 \
  --reasoning-parser qwen3 --enable-auto-tool-choice --tool-call-parser qwen3_coder
# .env
CONSTRAINT_PROFILE=A
INTERNAL_LLM_BASE_URL=http://llm.internal:8000/v1
LLM_MODEL=Qwen/Qwen3.6-35B-A3B
```

`--tool-call-parser`를 빼면 모델은 도구 호출 JSON을 글로 내고 서버는 `tool_calls`로 바꾸지 않는다 — 오류 없이 에이전트가 멈춘다.
GPU 수 · 컨텍스트 길이 설정은 모델 카드와 vLLM 레시피를 따른다(offline에서는 모의 모델로 흐름만 확인).
커뮤니티 보고상 Qwen3.6-35B-A3B는 긴 에이전트 실행에서 잘못된 도구 호출 형식이 Qwen3.5보다 잦다 — 내부 서빙으로 바꿀 때도
같은 Golden을 live로 다시 돌린다(ADR-009 무효 조건).

## 더 읽기

- OpenRouter Docs — Provider Routing · Models API (`/api/v1/models`)
- LangChain `ChatOpenAI` — `base_url` · `extra_body` · `http_client`
- 각 모델 카드 (Hugging Face: Qwen/Qwen3.6-35B-A3B, google/gemma-4-31b-it)
