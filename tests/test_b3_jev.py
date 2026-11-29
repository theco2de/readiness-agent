import json

import httpx2
import pytest
from langchain_typesafe import Noul

from app.config import JEV_PROVIDERS, Settings, load_settings
from app.jev.client import (CassetteStore, JevResult, RecordingBackend, ReplayBackend, TypeSafeBackend, build_jev,
                            cassette_key)
from app.jev.stub import StubBackend

pytestmark = pytest.mark.b3


def test_two_provider_paths_differ_only_in_url_model_key():
    ts, orr = JEV_PROVIDERS["typesafe"], JEV_PROVIDERS["openrouter"]
    assert ts.base_url == "https://api.typesafe.ai" and ts.model == "jev-1.14.0"
    assert orr.base_url == "https://openrouter.ai/api" and orr.model == "typesafe/jev-1.14"
    assert "OPENROUTER_API_KEY" in orr.key_envs


def test_env_switches_provider(monkeypatch):
    monkeypatch.setenv("JEV_PROVIDER", "openrouter")
    assert load_settings().provider.name == "openrouter"


@pytest.mark.parametrize("provider,url", [("typesafe", "https://api.typesafe.ai/v1/systemone"),
                                          ("openrouter", "https://openrouter.ai/api/v1/systemone")])
def test_live_backend_wire_format(monkeypatch, provider, url):
    """네트워크 없이 MockTransport로 두 경로의 요청 URL · 인증 · 응답 파싱을 확인한다."""
    seen = {}

    def handler(request):
        seen["url"], seen["auth"] = str(request.url), request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        body = {"model": JEV_PROVIDERS[provider].model, "answers": {"q": {"type": "noul", "noul": 0.81}},
                "usage": {"input_tokens": 42, "output_tokens": 0}}
        return httpx2.Response(200, json=body, headers={"x-typesafe-request-id": "req_test"})

    monkeypatch.setenv("TYPESAFE_API_KEY", "sk-test")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test")
    backend = TypeSafeBackend(Settings(jev_provider=provider), client=httpx2.Client(transport=httpx2.MockTransport(handler)))
    r = backend.classify("doctor", "state", {"q": Noul(instructions="참인가?")})
    assert seen["url"] == url
    assert seen["auth"] == ("Bearer or-test" if provider == "openrouter" else "Bearer sk-test")
    assert seen["body"]["model"] == JEV_PROVIDERS[provider].model
    assert r.answers["q"] == {"type": "noul", "p": 0.81} and r.request_id == "req_test" and r.input_tokens == 42


def test_cassette_key_is_stable_and_sensitive():
    q = {"a": Noul(instructions="x")}
    assert cassette_key("m", {"s": 1}, q) == cassette_key("m", {"s": 1}, q)
    assert cassette_key("m", {"s": 1}, q) != cassette_key("m", {"s": 2}, q)
    assert cassette_key("m", {"s": 1}, q) != cassette_key("m2", {"s": 1}, q)


def test_record_then_replay_roundtrip(tmp_path):
    class Fake:
        source = "live"

        def classify(self, point, state, questions):
            return JevResult({"a": {"type": "noul", "p": 0.66}}, "jev-1.14.0", "typesafe", "live", "req_1", 10)

    store = CassetteStore(tmp_path, "typesafe")
    q = {"a": Noul(instructions="x")}
    RecordingBackend(Fake(), store, "jev-1.14.0").classify("sentence_filter", {"s": 1}, q)
    r = ReplayBackend(store, "jev-1.14.0", fallback=None).classify("sentence_filter", {"s": 1}, q)
    assert r.source == "replay" and r.answers["a"]["p"] == 0.66 and r.request_id == "req_1"


def test_replay_falls_back_to_stub_and_marks_source(tmp_path):
    store = CassetteStore(tmp_path, "typesafe")
    r = ReplayBackend(store, "jev-1.14.0", fallback=StubBackend()).classify(
        "sentence_filter", {"lines": {"L1": "필수 서류는 재무제표입니다."}}, {"L1": Noul(instructions="x")})
    assert r.source == "stub"


def test_build_jev_modes(settings):
    assert build_jev(settings).backend.source == "stub"
    replay = build_jev(Settings(jev_mode="replay", cassette_dir=settings.cassette_dir))
    assert replay.backend.source == "replay"
