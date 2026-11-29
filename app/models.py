"""모델 게이트웨이: 에이전트의 모든 LLM 호출이 지나는 한 곳 (사례 ① 망분리 → 모델 위치).

설계 결정 "모델 호출을 한 곳으로 모으고, 지정 전엔 내부 모델 · 지정 후엔 외부 모델로 교체"를 코드로 옮겼다.
- 엔드포인트: OpenRouter(외부, OpenAI 호환) 또는 내부 OpenAI 호환 서버(vLLM 등). 변형 카드가 허용한 곳만 연결한다.
- 모델: Qwen · Gemma 오픈 웨이트. 같은 모델을 내부에서도 서빙할 수 있어 변형 A로 바뀌어도 모델 계열을 유지한다.
- 가드: 메인 · Sub-agent · 요약(SummarizationMiddleware)까지 모든 호출이 GuardedChatModel을 지나므로
  미들웨어 순서와 관계없이 가명처리 · 감사 · 차단이 빠지지 않는다 (ADR-008).

가격 · 기능은 OpenRouter models API에서 2026-11-06에 확인했다. 바뀌면 이 표와 harness/cost.py를 같이 고친다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.guardrails.egress import (EgressPolicyError, audit, pseudonymize_messages, restore_message)
from app.guardrails.runctx import guard_run


@dataclass(frozen=True)
class LlmEndpoint:
    name: str
    base_url: str
    key_env: str
    external: bool  # 회사 경계 밖인가
    provider_routing: bool  # OpenRouter provider 라우팅 옵션을 보낼 수 있는가


def llm_endpoints() -> dict[str, LlmEndpoint]:
    return {
        "openrouter": LlmEndpoint("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", True, True),
        "internal": LlmEndpoint("internal", os.environ.get("INTERNAL_LLM_BASE_URL", "http://localhost:8000/v1"),
                                "INTERNAL_LLM_API_KEY", False, False),
    }


@dataclass(frozen=True)
class ModelCard:
    id: str
    family: str
    context: int
    usd_in_per_m: float  # 입력 1M 토큰당 USD
    usd_out_per_m: float  # 출력 1M 토큰당 USD
    role: str


MODEL_CATALOG: dict[str, ModelCard] = {
    "qwen/qwen3.6-35b-a3b": ModelCard("qwen/qwen3.6-35b-a3b", "Qwen3.6 (MoE, 활성 3B)", 262_144, 0.10, 0.90,
                                      "기본 모델 — 도구 호출 · 구조화 출력 지원"),
    "google/gemma-4-31b-it": ModelCard("google/gemma-4-31b-it", "Gemma 4 (dense 31B)", 262_144, 0.20, 0.40,
                                       "Lab ③ 모델 비교 후보"),
    "google/gemma-4-26b-a4b-it": ModelCard("google/gemma-4-26b-a4b-it", "Gemma 4 (MoE, 활성 4B)", 262_144, 0.09, 0.30,
                                           "변형 C(예산 절반) 후보"),
}

# 변형 B: 학습에 쓰지 않는 공급자만 · 요청한 파라미터(tools 등)를 모두 지원하는 공급자만
DEFAULT_PROVIDER_PREFS: dict[str, Any] = {"data_collection": "deny", "require_parameters": True, "allow_fallbacks": True}


def provider_prefs() -> dict[str, Any]:
    prefs = dict(DEFAULT_PROVIDER_PREFS)
    if os.environ.get("OPENROUTER_ZDR") == "1":
        prefs["zdr"] = True  # Zero Data Retention 공급자만 (가용 공급자가 줄어든다 — ADR-008 대안 참조)
    return prefs


class GuardedChatModel(BaseChatModel):
    """내부 모델(inner)을 감싸 경계 가드를 거치게 한다. offline에서는 inner가 모의 모델이다."""

    inner: Any
    bound: Any = None
    endpoint: str = "openrouter"
    model_name: str = ""
    external: bool = True
    simulated: bool = False
    pseudonymize: bool = True
    block_on_residual: bool = True

    @property
    def _llm_type(self) -> str:
        return "guarded-gateway"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"endpoint": self.endpoint, "model_name": self.model_name, "simulated": self.simulated}

    def bind_tools(self, tools, **kwargs):
        return self.model_copy(update={"bound": self.inner.bind_tools(tools, **kwargs)})

    def _egress(self, messages: list[BaseMessage]) -> list[BaseMessage]:
        run = guard_run()
        out, n = pseudonymize_messages(messages, run.vault) if self.pseudonymize else (messages, 0)
        audit("llm", self.endpoint, self.model_name, external=self.external, simulated=self.simulated, payload=out,
              tokens_replaced=n, block_on_residual=self.block_on_residual and self.external)
        return out

    def _ingress(self, resp: Any) -> AIMessage:
        msg = resp if isinstance(resp, AIMessage) else AIMessage(content=str(getattr(resp, "content", resp)))
        return restore_message(msg, guard_run().vault) if self.pseudonymize else msg

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        target = self.bound or self.inner
        resp = target.invoke(self._egress(messages), stop=stop, **kwargs)
        return ChatResult(generations=[ChatGeneration(message=self._ingress(resp))])

    async def _agenerate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        target = self.bound or self.inner
        resp = await target.ainvoke(self._egress(messages), stop=stop, **kwargs)
        return ChatResult(generations=[ChatGeneration(message=self._ingress(resp))])


def build_openai_compatible(endpoint: LlmEndpoint, model: str, http_client: Any = None) -> BaseChatModel:
    """OpenRouter · 내부 서버 모두 OpenAI 호환 API라 ChatOpenAI 하나로 연결한다.

    langchain-openrouter 패키지도 있지만 Python 3.15에서 의존성(pydantic-core 고정 버전)을 설치할 수 없어
    ChatOpenAI + base_url을 쓴다 (ADR-008 대안 표).
    """
    from langchain_openai import ChatOpenAI

    key = os.environ.get(endpoint.key_env)
    if not key and endpoint.external:
        raise RuntimeError(f"{endpoint.key_env}가 없습니다. .env에 설정하세요 (docs/setup.md).")
    kwargs: dict[str, Any] = {
        "model": model, "base_url": endpoint.base_url, "api_key": key or "internal", "temperature": 0,
        "max_retries": 2, "timeout": 60,
    }
    if endpoint.provider_routing:
        kwargs["extra_body"] = {"provider": provider_prefs()}
        kwargs["default_headers"] = {"X-Title": "readiness-agent"}
    if http_client is not None:
        kwargs["http_client"] = http_client
    return ChatOpenAI(**kwargs)


def build_llm(settings, knobs: dict[str, Any], clock: str = "2026-10-15", http_client: Any = None) -> GuardedChatModel:
    """변형 카드가 허용한 엔드포인트인지 확인하고, 경계 가드로 감싼 모델을 만든다."""
    from app.mock_llm import ScriptedReadinessModel

    profile = settings.profile
    endpoints = llm_endpoints()
    name = settings.effective_llm_endpoint
    if name not in endpoints:
        raise ValueError(f"LLM_ENDPOINT는 {tuple(endpoints)} 중 하나여야 합니다: {name}")
    if name not in profile.allowed_llm_endpoints:
        raise EgressPolicyError(
            f"변형 {profile.id}({profile.card})에서는 '{name}' 엔드포인트에 연결할 수 없습니다. "
            f"허용: {', '.join(profile.allowed_llm_endpoints)}")
    ep = endpoints[name]
    model_id = knobs["MODEL"].get("live") or settings.llm_model
    if settings.run_mode == "offline":
        inner: Any = ScriptedReadinessModel(clock=clock)
        simulated = True
    else:
        inner = build_openai_compatible(ep, model_id, http_client=http_client)
        simulated = False
    guard = knobs["GUARDRAILS"]
    return GuardedChatModel(
        inner=inner, endpoint=ep.name, model_name=model_id, external=ep.external, simulated=simulated,
        pseudonymize=bool(guard["pseudonymize"]) and ep.external and profile.pseudonymize,
        block_on_residual=bool(guard["pseudonymize"]) and profile.block_on_residual,
    )
