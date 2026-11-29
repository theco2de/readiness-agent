"""Jev 포트(JevClient)와 백엔드.

설계: 미들웨어는 JevClient.classify()만 호출한다. 실제 호출 · 녹화 · 재생 · stub은
백엔드로 갈아 끼운다(포트-어댑터). 그래서 키가 없어도 같은 코드로 실행할 수 있고,
TypeSafe 직접 호출과 OpenRouter 경유는 base_url · model · key만 다르다.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from langchain_typesafe import Choice, Noul, Score

from app.config import Settings

Question = Noul | Choice | Score


@dataclass
class JevResult:
    """정규화한 응답. answers[qid] = {"type": "noul", "p": ...} 또는
    {"type": "choice", "choice": ..., "probabilities": {...}, "confidence": ...}."""

    answers: dict[str, dict]
    model: str
    provider: str
    source: str
    request_id: str | None = None
    input_tokens: int | None = None


class JevBackend(Protocol):
    source: str

    def classify(self, point: str, state: Any, questions: dict[str, Question]) -> JevResult: ...


def normalize_answers(raw: dict[str, Any]) -> dict[str, dict]:
    """langchain_typesafe 응답(pydantic) 또는 녹화 JSON을 같은 dict 형태로 바꾼다."""
    out: dict[str, dict] = {}
    for qid, ans in raw.items():
        a = ans.model_dump() if hasattr(ans, "model_dump") else dict(ans)
        t = a.get("type")
        if t == "noul":
            out[qid] = {"type": "noul", "p": float(a.get("noul", a.get("p", 0.0)))}
        elif t == "choice":
            out[qid] = {
                "type": "choice",
                "choice": a["choice"],
                "probabilities": {k: float(v) for k, v in a["probabilities"].items()},
                "confidence": float(a.get("confidence", 0.0)),
            }
        elif t == "score":
            out[qid] = {
                "type": "score",
                "score": float(a["score"]),
                "probabilities": {int(k): float(v) for k, v in a["probabilities"].items()},
                "confidence": float(a.get("confidence", 0.0)),
            }
    return out


def cassette_key(model: str, state: Any, questions: dict[str, Question]) -> str:
    payload = {
        "model": model,
        "state": state,
        "questions": {k: q.model_dump(mode="json") for k, q in sorted(questions.items())},
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


class TypeSafeBackend:
    """실제 Jev 호출. TypeSafe 직접 · OpenRouter 경유 모두 같은 클래스를 쓴다."""

    source = "live"

    def __init__(self, settings: Settings, client: Any = None):
        from langchain_typesafe import TypeSafeClassifier

        p = settings.provider
        key = settings.jev_api_key()
        if not key:
            raise RuntimeError(
                f"Jev API 키가 없습니다. {' 또는 '.join(p.key_envs)}를 설정하세요 (docs/setup.md)."
            )
        kwargs: dict[str, Any] = {"model": p.model, "base_url": p.base_url, "api_key": key}
        if client is not None:
            kwargs["client"] = client
        self.classifier = TypeSafeClassifier(**kwargs)
        self.provider = p.name
        self.model = p.model

    def classify(self, point: str, state: Any, questions: dict[str, Question]) -> JevResult:
        resp = self.classifier.invoke({"state": state, "questions": questions})
        return JevResult(
            answers=normalize_answers(resp.answers),
            model=resp.model,
            provider=self.provider,
            source=self.source,
            request_id=resp.request_id,
            input_tokens=resp.usage.input_tokens,
        )


class CassetteStore:
    """녹화 응답 저장소: cassettes/<provider>/<key>.json"""

    def __init__(self, root: Path, provider: str):
        self.dir = root / provider
        self.dir.mkdir(parents=True, exist_ok=True)

    def get(self, key: str) -> dict | None:
        f = self.dir / f"{key}.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None

    def put(self, key: str, point: str, result: JevResult) -> None:
        data = {
            "point": point,
            "model": result.model,
            "provider": result.provider,
            "source": result.source,
            "request_id": result.request_id,
            "input_tokens": result.input_tokens,
            "answers": result.answers,
        }
        (self.dir / f"{key}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class RecordingBackend:
    """실제 호출 결과를 녹화하면서 그대로 돌려준다 (JEV_MODE=record)."""

    source = "record"

    def __init__(self, inner: TypeSafeBackend, store: CassetteStore, model: str):
        self.inner, self.store, self.model = inner, store, model

    def classify(self, point: str, state: Any, questions: dict[str, Question]) -> JevResult:
        result = self.inner.classify(point, state, questions)
        self.store.put(cassette_key(self.model, state, questions), point, result)
        result.source = self.source
        return result


class ReplayBackend:
    """녹화 응답을 재생한다. 없으면 fallback(보통 stub)으로 넘기고 source에 표시한다."""

    source = "replay"

    def __init__(self, store: CassetteStore, model: str, fallback: JevBackend | None = None):
        self.store, self.model, self.fallback = store, model, fallback

    def classify(self, point: str, state: Any, questions: dict[str, Question]) -> JevResult:
        hit = self.store.get(cassette_key(self.model, state, questions))
        if hit is not None:
            return JevResult(
                answers=normalize_answers(hit["answers"]),
                model=hit["model"],
                provider=hit["provider"],
                source="replay",
                request_id=hit.get("request_id"),
                input_tokens=hit.get("input_tokens"),
            )
        if self.fallback is None:
            raise LookupError(f"녹화 응답이 없습니다 ({point}). JEV_MODE=record로 먼저 녹화하세요.")
        return self.fallback.classify(point, state, questions)


class JevClient:
    """미들웨어가 쓰는 유일한 입구. Jev도 회사 밖 AI이므로 LLM과 같은 경계 가드를 지난다 (ADR-010).

    - external: 경계 밖 호출인가 (rules 대체는 False — 변형 A)
    - pseudonymize: state를 보내기 전에 가명처리 (변형 B~D). 녹화 응답의 키도 가명 state로 만든다.
    """

    def __init__(self, backend: JevBackend, provider: str, model: str, external: bool = True,
                 pseudonymize: bool = True, block_on_residual: bool = True):
        self.backend, self.provider, self.model = backend, provider, model
        self.external, self.pseudonymize, self.block_on_residual = external, pseudonymize, block_on_residual

    def classify(self, point: str, state: Any, questions: dict[str, Question]) -> JevResult:
        from app.guardrails.egress import audit, pseudonymize_obj
        from app.guardrails.runctx import guard_run
        from app.jev.decisions import JevRequest, record_request

        if not questions:
            return JevResult({}, self.model, self.provider, self.backend.source)
        if self.external:
            n = 0
            if self.pseudonymize:
                state, n = pseudonymize_obj(state, guard_run().vault)
            audit("jev", self.provider, self.model, external=True, simulated=self.backend.source != "live"
                  and self.backend.source != "record", payload={"state": state, "questions": sorted(questions)},
                  tokens_replaced=n, block_on_residual=self.block_on_residual, point=point)
        result = self.backend.classify(point, state, questions)
        record_request(JevRequest(point, len(questions), result.input_tokens, result.source, result.model,
                                  result.provider))
        return result


def build_jev(settings: Settings, client: Any = None, pseudonymize: bool = True) -> JevClient:
    from app.jev.stub import StubBackend

    p = settings.provider
    profile = settings.profile
    mode = settings.effective_jev_mode
    store = CassetteStore(settings.cassette_dir, p.name)
    if mode == "rules":  # 변형 A: 외부 판단 모델 대신 규칙 코드 (경계 밖으로 나가지 않음)
        backend = StubBackend(model=f"rules/{p.model}", provider="rules", source="rules")
        return JevClient(backend, provider="rules", model=f"rules/{p.model}", external=False)
    if mode == "stub":
        backend: JevBackend = StubBackend(model=f"stub/{p.model}", provider=p.name)
    elif mode == "replay":
        backend = ReplayBackend(store, p.model, fallback=StubBackend(model=f"stub/{p.model}", provider=p.name))
    elif mode == "record":
        backend = RecordingBackend(TypeSafeBackend(settings, client), store, p.model)
    else:  # live
        backend = TypeSafeBackend(settings, client)
    return JevClient(backend, provider=p.name, model=p.model, external=True,
                     pseudonymize=pseudonymize and profile.pseudonymize,
                     block_on_residual=pseudonymize and profile.block_on_residual)
