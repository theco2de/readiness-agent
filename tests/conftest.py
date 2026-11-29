import warnings

import pytest

warnings.filterwarnings("ignore", message=".*beta.*")


@pytest.fixture
def settings(tmp_path):
    """offline + 규칙 기반 Jev(stub). 실행 산출물은 임시 폴더에 쓴다."""
    from app.config import load_settings

    return load_settings(run_mode="offline", jev_mode="stub").__class__(
        run_mode="offline", jev_mode="stub", cassette_dir=tmp_path / "cassettes", runs_dir=tmp_path / "runs")


@pytest.fixture
def run(settings):
    """요청 하나를 실행하고 trajectory를 돌려준다."""
    from app.readiness import build_agent, resolve_knobs
    from harness.trajectory import run_case

    def _run(text, overrides=None):
        agent = build_agent(settings, knobs=resolve_knobs(overrides or {}))
        traj, ctx = run_case(agent, text)
        return traj, ctx, agent

    return _run
