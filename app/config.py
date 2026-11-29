"""실행 설정: RUN_MODE · 제약 프로필(변형 카드) · LLM 엔드포인트와 모델 · Jev 경로.

환경변수만 바꾸면 같은 코드가 offline/live, 변형 A~D, 두 Jev 경로(TypeSafe 직접 / OpenRouter 경유)에서 동작한다.
LLM은 OpenRouter(OpenAI 호환 API)로 Qwen · Gemma 오픈 웨이트 모델을 부른다. 변형 A는 같은 모델을 내부에서 서빙한다고 가정한다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class JevProvider:
    name: str
    base_url: str
    model: str
    key_envs: tuple[str, ...]
    max_input_tokens: int  # 요청 한 번에 보낼 수 있는 입력 한도(보수적으로 사용)


# 버전 ID를 고정한다. alias(jev-latest)는 새 릴리스에서 답이 바뀔 수 있다.
JEV_PROVIDERS: dict[str, JevProvider] = {
    "typesafe": JevProvider(
        name="typesafe",
        base_url="https://api.typesafe.ai",
        model="jev-1.14.0",
        key_envs=("TYPESAFE_API_KEY",),
        max_input_tokens=64_000,
    ),
    "openrouter": JevProvider(
        name="openrouter",
        base_url="https://openrouter.ai/api",
        model="typesafe/jev-1.14",
        key_envs=("OPENROUTER_API_KEY", "TYPESAFE_API_KEY"),
        max_input_tokens=32_000,
    ),
}

RUN_MODES = ("offline", "live")
JEV_MODES = ("auto", "stub", "replay", "record", "live", "rules")
DEFAULT_LLM_MODEL = "qwen/qwen3.6-35b-a3b"


@dataclass(frozen=True)
class Settings:
    run_mode: str = "offline"
    jev_provider: str = "typesafe"
    jev_mode: str = "auto"
    constraint_profile: str = "B"
    llm_endpoint: str | None = None  # None이면 변형 카드의 기본 엔드포인트
    llm_model: str = DEFAULT_LLM_MODEL
    fixtures_dir: Path = ROOT / "fixtures"
    agent_fs_dir: Path = ROOT / "agent_fs"  # 에이전트가 보는 파일시스템 루트 (AGENTS.md · kb/)
    kb_src_dir: Path = ROOT / "kb_src"
    cassette_dir: Path = ROOT / "cassettes"
    runs_dir: Path = ROOT / "runs"
    extra: dict = field(default_factory=dict)

    @property
    def provider(self) -> JevProvider:
        return JEV_PROVIDERS[self.jev_provider]

    @property
    def profile(self):
        from app.constraints import get_profile

        return get_profile(self.constraint_profile)

    @property
    def effective_llm_endpoint(self) -> str:
        return self.llm_endpoint or self.profile.default_llm_endpoint

    @property
    def effective_jev_mode(self) -> str:
        """auto: offline이면 녹화 응답 재생(없으면 stub), live면 실제 호출.
        변형 A(외부 AI 불가)는 항상 규칙 대체(rules)다 — 외부 판단 모델을 부르지 않는다."""
        if not self.profile.jev_external:
            return "rules"
        if self.jev_mode != "auto":
            return self.jev_mode
        return "replay" if self.run_mode == "offline" else "live"

    @property
    def kill_switch_file(self) -> Path:
        return self.runs_dir / "KILL_SWITCH"

    def jev_api_key(self) -> str | None:
        for env in self.provider.key_envs:
            if os.environ.get(env):
                return os.environ[env]
        return None


def load_settings(**overrides) -> Settings:
    """환경변수(.env를 먼저 읽음)에서 설정을 만든다. overrides가 우선한다."""
    _load_dotenv(ROOT / ".env")
    values = {
        "run_mode": os.environ.get("RUN_MODE", "offline"),
        "jev_provider": os.environ.get("JEV_PROVIDER", "typesafe"),
        "jev_mode": os.environ.get("JEV_MODE", "auto"),
        "constraint_profile": os.environ.get("CONSTRAINT_PROFILE", "B"),
        "llm_endpoint": os.environ.get("LLM_ENDPOINT") or None,
        "llm_model": os.environ.get("LLM_MODEL", DEFAULT_LLM_MODEL),
    }
    values.update({k: v for k, v in overrides.items() if v is not None})
    s = Settings(**values)
    if s.run_mode not in RUN_MODES:
        raise ValueError(f"RUN_MODE는 {RUN_MODES} 중 하나여야 합니다: {s.run_mode}")
    if s.jev_provider not in JEV_PROVIDERS:
        raise ValueError(f"JEV_PROVIDER는 {tuple(JEV_PROVIDERS)} 중 하나여야 합니다: {s.jev_provider}")
    if s.jev_mode not in JEV_MODES:
        raise ValueError(f"JEV_MODE는 {JEV_MODES} 중 하나여야 합니다: {s.jev_mode}")
    s.profile  # 잘못된 CONSTRAINT_PROFILE이면 여기서 실패
    return s


def _load_dotenv(path: Path) -> None:
    """의존성 없이 .env를 읽는다. 이미 설정된 환경변수는 덮어쓰지 않는다."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
