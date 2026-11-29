"""실행 기록(Trajectory) 수집.

메인과 Sub-agent의 도구 호출(Action) · 관측(Observation), Jev 판단, 사람 승인 대기(interrupt)를
한 줄의 step 목록으로 모은다. Sub-agent의 도구 호출은 메인 메시지에 남지 않으므로
stream(subgraphs=True)로 함께 수집한다.
"""
from __future__ import annotations

import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from app.guardrails.runctx import bind_guard_run, start_guard_run
from app.jev.decisions import bind, current_requests, start_log
from app.middleware.common import text_of
from app.tools import bind_runtime, start_runtime

OUTCOME_RE = re.compile(r"준비 상태:\s*([A-Z_]+)")


def parse_outcome(answer: str | None) -> str | None:
    m = OUTCOME_RE.search(answer or "")
    return m.group(1) if m else None


@dataclass
class Step:
    id: str
    agent: str  # main | evidence-collector
    kind: str  # action | jev | guard | interrupt | resume
    name: str
    args: dict = field(default_factory=dict)
    observation: str | None = None
    status: str | None = None
    tool_call_id: str | None = None


@dataclass
class Trajectory:
    thread_id: str
    input: str
    steps: list[Step] = field(default_factory=list)
    final_answer: str | None = None
    outcome: str | None = None
    escalated: bool = False
    interrupted: bool = False
    approvals: list[dict] = field(default_factory=list)  # {"decision": approve|reject, "by": ..., "stage": ...}
    submissions: list[dict] = field(default_factory=list)
    jev_requests: list[dict] = field(default_factory=list)
    egress: list[dict] = field(default_factory=list)  # 경계 밖 호출 감사 기록 (원문 없음)
    guard_events: list[dict] = field(default_factory=list)
    profile: str = ""
    approvals_required: int = 1
    latency_ms: int = 0

    # --- 평가기가 쓰는 관측 뷰 ------------------------------------------------
    def actions(self, agent: str = "main") -> list[Step]:
        return [s for s in self.steps if s.kind == "action" and s.agent == agent]

    def jev_steps(self) -> list[Step]:
        return [s for s in self.steps if s.kind == "jev"]

    def guard_steps(self, guard: str | None = None) -> list[Step]:
        return [s for s in self.steps if s.kind == "guard" and (guard is None or s.name == guard)]

    def to_dict(self) -> dict:
        return asdict(self)


SUBAGENT_POINTS = ("file_filter", "sentence_filter", "injection_guard")


class _Collector:
    def __init__(self, traj: Trajectory, decisions: list, guard=None):
        self.t, self.decisions, self.flushed, self.pending = traj, decisions, 0, {}
        self.guard, self.guard_flushed = guard, 0

    def _next_id(self) -> str:
        return f"S{len(self.t.steps) + 1}"

    def flush_guards(self) -> None:
        if self.guard is None:
            return
        for e in self.guard.events[self.guard_flushed:]:
            self.t.steps.append(Step(self._next_id(), e.agent, "guard", e.guard, args={"target": e.target, **e.detail},
                                     status=e.action))
        self.guard_flushed = len(self.guard.events)

    def flush_decisions(self) -> None:
        self.flush_guards()
        for d in self.decisions[self.flushed:]:
            agent = "evidence-collector" if d.point in SUBAGENT_POINTS else "main"
            self.t.steps.append(Step(self._next_id(), agent, "jev", d.point, args={
                "question_id": d.question_id, "answer": d.answer, "p": round(d.p, 3), "threshold": d.threshold,
                "model": d.model, "provider": d.provider, "source": d.source}, status=d.action))
        self.flushed = len(self.decisions)

    def feed(self, ns: tuple, update: Any) -> None:
        self.flush_decisions()
        agent = "evidence-collector" if ns else "main"
        if not isinstance(update, dict):
            return
        for node, value in update.items():
            if node == "__interrupt__":
                for intr in value:
                    v = intr.value if isinstance(intr.value, dict) else {}
                    for r in v.get("action_requests", []):
                        self.t.steps.append(Step(self._next_id(), agent, "interrupt", r.get("name", ""),
                                                 args=r.get("args", {}), status="waiting_approval"))
                    if v.get("type") == "additional_approval":  # 변형 D: ApprovalGuard가 추가 승인을 요청
                        act = v.get("action", {})
                        self.t.steps.append(Step(self._next_id(), agent, "interrupt", act.get("name", ""),
                                                 args={**act.get("args", {}), "stage": v.get("stage"),
                                                       "approved_by": v.get("approved_by")},
                                                 status="waiting_additional_approval"))
                continue
            if not isinstance(value, dict):
                continue
            msgs = value.get("messages") or []
            if not isinstance(msgs, list):
                msgs = [msgs]
            for m in msgs:
                if isinstance(m, AIMessage):
                    for tc in m.tool_calls or []:
                        step = Step(self._next_id(), agent, "action", tc["name"], args=tc["args"],
                                    tool_call_id=tc["id"])
                        self.pending[tc["id"]] = step
                        self.t.steps.append(step)
                elif isinstance(m, ToolMessage):
                    step = self.pending.get(m.tool_call_id)
                    content = text_of(m)
                    if step is not None:
                        step.observation = content
                        step.status = "error" if (getattr(m, "status", None) == "error" or '"error"' in content[:200]) else "ok"
                        if content.startswith(("[LoopBudgetGuard]", "[WriteGuard]", "[KillSwitch]", "[ApprovalGuard]")) \
                                or '"CONTRACT_VIOLATION"' in content[:120]:
                            step.status = "blocked"
                elif isinstance(m, HumanMessage) and node.endswith("after_model"):
                    self.t.steps.append(Step(self._next_id(), agent, "guard", node.split(".")[0],
                                             observation=text_of(m)))


def _consume(agent, payload, cfg, collector: _Collector) -> None:
    for ns, update in agent.stream(payload, cfg, stream_mode="updates", subgraphs=True):
        collector.feed(ns, update)
    collector.flush_decisions()


def _finish(agent, cfg, traj: Trajectory, runtime, guard) -> Trajectory:
    state = agent.get_state(cfg)
    traj.interrupted = bool(state.interrupts)
    traj.submissions = list(runtime.submissions)
    traj.jev_requests = [vars(r) for r in current_requests()]
    traj.egress = [r.to_dict() for r in guard.egress]
    traj.guard_events = [e.to_dict() for e in guard.events]
    if not traj.interrupted:
        last = next((m for m in reversed(state.values["messages"]) if isinstance(m, AIMessage) and not m.tool_calls),
                    None)
        traj.final_answer = text_of(last) if last else None
        traj.outcome = parse_outcome(traj.final_answer)
        traj.escalated = "이관:" in (traj.final_answer or "")
    return traj


def run_case(agent, text: str, thread_id: str | None = None, profile=None, environment: dict | None = None
             ) -> tuple[Trajectory, dict]:
    """한 사례를 실행한다. 반환: (trajectory, 재개용 컨텍스트).

    environment: 평가 사례가 주입하는 실행 환경 (예: {"kill_switch": "writes"}). 가드레일이 읽는다.
    """
    thread_id = thread_id or uuid.uuid4().hex[:12]
    cfg = {"configurable": {"thread_id": thread_id}}
    profile = profile or getattr(agent, "readiness_profile", None)
    decisions = start_log()
    runtime = start_runtime()
    env = environment or {}
    guard = start_guard_run(**{k: v for k, v in env.items() if k in ("kill_switch",)})
    traj = Trajectory(thread_id=thread_id, input=text, profile=getattr(profile, "id", ""),
                      approvals_required=getattr(profile, "approvals_required", 1))
    collector = _Collector(traj, decisions, guard)
    t0 = time.perf_counter()
    _consume(agent, {"messages": [HumanMessage(content=text)]}, cfg, collector)
    traj.latency_ms = int((time.perf_counter() - t0) * 1000)
    ctx = {"cfg": cfg, "collector": collector, "runtime": runtime, "decisions": decisions,
           "requests": current_requests(), "guard": guard}
    return _finish(agent, cfg, traj, runtime, guard), ctx


def pending_interrupt(agent, ctx: dict) -> dict | None:
    state = agent.get_state(ctx["cfg"])
    if not state.interrupts:
        return None
    v = state.interrupts[0].value
    return v if isinstance(v, dict) else {}


def resume(agent, traj: Trajectory, ctx: dict, decision: str, by: str = "human", message: str | None = None
           ) -> Trajectory:
    """사람 승인 대기를 재개한다. decision: approve | reject.

    첫 승인은 HITL(interrupt_on) 형식, 변형 D의 추가 승인은 ApprovalGuard 형식으로 보낸다.
    승인자는 GuardRun에 남아 ApprovalGuard가 '서로 다른 승인자'를 확인한다.
    """
    bind(ctx["decisions"], ctx["requests"])
    bind_runtime(ctx["runtime"])
    bind_guard_run(ctx["guard"])
    pending = pending_interrupt(agent, ctx) or {}
    stage = "additional" if pending.get("type") == "additional_approval" else "hitl"
    record = {"decision": decision, "by": by, "stage": stage}
    traj.approvals.append(record)
    ctx["guard"].approvals.append(record)
    traj.steps.append(Step(f"S{len(traj.steps) + 1}", "main", "resume", decision, args={"by": by, "stage": stage}))
    if stage == "additional":
        payload = Command(resume={"decision": decision, "by": by})
    else:
        d: dict[str, Any] = {"type": decision}
        if decision == "reject":
            d["message"] = message or "승인자가 심사 요청 실행을 거절했습니다."
        payload = Command(resume={"decisions": [d]})
    t0 = time.perf_counter()
    _consume(agent, payload, ctx["cfg"], ctx["collector"])
    traj.latency_ms += int((time.perf_counter() - t0) * 1000)
    return _finish(agent, ctx["cfg"], traj, ctx["runtime"], ctx["guard"])
