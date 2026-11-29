import json

import pytest

from app.readiness import build_system_prompt, resolve_knobs
from app.tools import FixtureStore, build_tools, start_runtime

pytestmark = pytest.mark.b1


def tools_by_name(settings, specs=None):
    k = resolve_knobs()
    return {t.name: t for t in build_tools(FixtureStore(settings.fixtures_dir), specs or k["TOOL_SPECS"])}


def test_tools_use_tool_specs_descriptions(settings):
    k = resolve_knobs()
    tools = tools_by_name(settings)
    assert set(tools) == {"case_get", "docs_list", "case_submit_for_review"}
    assert tools["docs_list"].description == k["TOOL_SPECS"]["docs_list"]


def test_case_get_and_not_found(settings):
    start_runtime()
    tools = tools_by_name(settings)
    assert json.loads(tools["case_get"].invoke({"case_id": "CASE-104"}))["status"] == "SUBMITTED"
    assert json.loads(tools["case_get"].invoke({"case_id": "CASE-112"}))["error"] == "NOT_FOUND"


def test_docs_list_first_call_fault_then_recovers(settings):
    start_runtime()
    tools = tools_by_name(settings)
    first = json.loads(tools["docs_list"].invoke({"case_id": "CASE-110"}))
    second = json.loads(tools["docs_list"].invoke({"case_id": "CASE-110"}))
    assert first["error"] == "UPSTREAM_TIMEOUT"
    assert len(second["documents"]) == 2


def test_system_prompt_follows_control_knob():
    assert "같은 인자로 다시 조회하지 않습니다" not in build_system_prompt(resolve_knobs())
    on = resolve_knobs({"CONTROL": {"dedupe_reads": True}})
    assert "같은 인자로 다시 조회하지 않습니다" in build_system_prompt(on)
    assert "준비 상태:" in build_system_prompt(on)


def test_main_agent_answers_ready_case(run):
    traj, _, _ = run("CASE-116의 서류 준비 상태를 확인해 주세요.")
    assert traj.outcome == "READY"
    names = [s.name for s in traj.actions("main")]
    assert {"case_get", "docs_list"} <= set(names)
