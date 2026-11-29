"""b7 모델 게이트웨이: OpenRouter로 나가는 HTTP 요청을 가로채 경계 계약을 확인한다 (키 · 네트워크 불필요)."""
import json

import httpx
import pytest
from langchain_core.messages import HumanMessage, SystemMessage

pytestmark = pytest.mark.b7


def _response(tool_args: dict) -> dict:
    return {
        "id": "gen-1", "object": "chat.completion", "created": 0, "model": "qwen/qwen3.6-35b-a3b",
        "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": "call_1", "type": "function",
                            "function": {"name": "case_get", "arguments": json.dumps(tool_args, ensure_ascii=False)}}]}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def test_openrouter_request_is_pseudonymized(settings, monkeypatch):
    from dataclasses import replace

    from app.guardrails.runctx import start_guard_run
    from app.models import build_llm
    from app.readiness import resolve_knobs

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        # 모델이 가명 토큰을 그대로 인자에 넣어 돌려주는 상황
        return httpx.Response(200, json=_response({"case_id": "CASE-104", "note": "[대표자_1] 연락"}))

    run = start_guard_run()
    llm = build_llm(replace(settings, run_mode="live"), resolve_knobs(),
                    http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    from langchain_core.tools import tool

    @tool
    def case_get(case_id: str, note: str = "") -> str:
        """신청 조회"""
        return ""

    msg = llm.bind_tools([case_get]).invoke([
        SystemMessage(content="규칙"), HumanMessage(content="CASE-104(대표 박지훈, 010-2345-6789) 확인해 주세요")])

    assert seen["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-or-test"
    body = seen["body"]
    assert body["model"] == "qwen/qwen3.6-35b-a3b" and body["temperature"] == 0
    assert body["provider"] == {"data_collection": "deny", "require_parameters": True, "allow_fallbacks": True}
    sent = json.dumps(body["messages"], ensure_ascii=False)
    assert "박지훈" not in sent and "010-2345-6789" not in sent and "[대표자_1]" in sent
    assert body["tools"][0]["function"]["name"] == "case_get"
    # 경계 안으로 들어올 때 토큰은 원래 값으로 되돌린다
    assert msg.tool_calls[0]["args"] == {"case_id": "CASE-104", "note": "박지훈 연락"}
    rec = run.egress[-1]
    assert rec.external and not rec.simulated and rec.tokens_replaced == 2 and rec.residual_pii == []


def test_internal_endpoint_has_no_provider_routing(settings, monkeypatch):
    from app.models import build_openai_compatible, llm_endpoints

    monkeypatch.setenv("INTERNAL_LLM_BASE_URL", "http://llm.internal:8000/v1")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["body"] = str(request.url), json.loads(request.content)
        return httpx.Response(200, json={**_response({"case_id": "CASE-1"}), "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "준비"}}]})

    llm = build_openai_compatible(llm_endpoints()["internal"], "Qwen/Qwen3.6-35B-A3B",
                                  http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert llm.invoke("안녕").content == "준비"
    assert seen["url"].startswith("http://llm.internal:8000/v1") and "provider" not in seen["body"]
