"""② 파일 판단 · ③ 문장 필터 (Sub-agent의 wrap_tool_call · Jev Noul × 줄).

근거 수집 Sub-agent가 read_file을 호출하면 결과를 줄 단위로 나눠 Jev에 한 번에 묻고,
p ≥ τ인 줄만 원래 줄 번호와 함께 돌려준다. LLM은 걸러진 줄을 다시 볼 수 없다.
index.md(루트 · 분류 색인)는 ② 파일 판단(τ_file), 나머지 문서는 ③ 문장 필터(τ_sentence)로 다룬다.
색인의 구조 줄(제목 · '읽는 법' · 표 머리)은 Jev에 묻지 않고 항상 남긴다 — 표 행만 남으면 열의 뜻을 잃기 때문이다.
Jev 호출이 실패하면 근거를 잃지 않도록 원문을 그대로 돌려준다(fail-open).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langchain_typesafe import Noul

from app.jev.client import JevClient
from app.jev.decisions import Decision, record
from app.middleware.common import first_request, jev_meta, text_of

HEADER_RE = re.compile(r"^@@ lines (\d+)-(\d+) of (\d+) @@\s*$")
CHARS_PER_REQUEST = 20_000  # 한 요청의 state 크기 상한(OpenRouter 32k 토큰 한도를 넉넉히 피함)


@dataclass
class Line:
    n: int
    text: str


def parse_read_file(content: str) -> list[Line] | None:
    """deepagents read_file 출력(`@@ lines a-b of n @@` 머리줄 + 원문)을 줄 번호와 함께 푼다."""
    rows = content.split("\n")
    if not rows or not HEADER_RE.match(rows[0]):
        return None
    start = int(HEADER_RE.match(rows[0]).group(1))
    return [Line(start + i, t) for i, t in enumerate(rows[1:])]


SEPARATOR_RE = re.compile(r"^\|\s*-{3,}")


def structural(lines: list[Line]) -> set[int]:
    """색인 파일의 구조 줄 번호: 제목(#) · 읽는 법 · 표 머리와 구분선."""
    keep: set[int] = set()
    for i, ln in enumerate(lines):
        t = ln.text.strip()
        nxt = lines[i + 1].text.strip() if i + 1 < len(lines) else ""
        if t.startswith("#") or t.startswith("읽는 법") or SEPARATOR_RE.match(t) or (
                t.startswith("|") and SEPARATOR_RE.match(nxt)):
            keep.add(ln.n)
    return keep


def format_kept(path: str, kept: list[Line], total: int, tau: float, point: str) -> str:
    head = f"@@ jev-filter({point}): kept {len(kept)} of {total} lines · τ={tau:.2f} · {path} @@"
    return "\n".join([head] + [f"[L{ln.n}] {ln.text}" for ln in kept])


def _chunks(lines: list[Line], limit: int) -> list[list[Line]]:
    out, cur, size = [], [], 0
    for ln in lines:
        if cur and size + len(ln.text) > limit:
            out.append(cur)
            cur, size = [], 0
        cur.append(ln)
        size += len(ln.text)
    if cur:
        out.append(cur)
    return out


class JevEvidenceFilter(AgentMiddleware):
    def __init__(self, jev: JevClient, tau_file: float = 0.30, tau_sentence: float = 0.30,
                 file_enabled: bool = True, sentence_enabled: bool = True, index_name: str = "index.md"):
        super().__init__()
        self.jev, self.tau_file, self.tau_sentence = jev, tau_file, tau_sentence
        self.file_enabled, self.sentence_enabled, self.index_name = file_enabled, sentence_enabled, index_name

    def filter_lines(self, task: str, path: str, lines: list[Line]) -> tuple[list[Line], float, str]:
        point = "file_filter" if path.endswith(self.index_name) else "sentence_filter"
        tau = self.tau_file if point == "file_filter" else self.tau_sentence
        fixed = structural(lines) if point == "file_filter" else set()
        candidates = [ln for ln in lines if ln.text.strip() and ln.n not in fixed]
        kept: list[Line] = [ln for ln in lines if ln.n in fixed]
        for chunk in _chunks(candidates, CHARS_PER_REQUEST):
            state = {"task": task, "file": path, "lines": {f"L{ln.n}": ln.text for ln in chunk}}
            questions = {
                f"L{ln.n}": Noul(
                    instructions=f"[L{ln.n}] 줄이 이 작업의 판정 근거이거나, 근거가 담긴 파일을 가리키는가?"
                )
                for ln in chunk
            }
            result = self.jev.classify(point, state, questions)
            for ln in chunk:
                p = result.answers[f"L{ln.n}"]["p"]
                keep = p >= tau
                record(Decision(point, f"{path}#L{ln.n}", "noul", p, p, tau, "keep" if keep else "drop",
                                **jev_meta(result)))
                if keep:
                    kept.append(ln)
        return sorted(kept, key=lambda ln: ln.n), tau, point

    def wrap_tool_call(self, request, handler):
        result = handler(request)
        call = request.tool_call
        if call["name"] != "read_file" or not isinstance(result, ToolMessage):
            return result
        is_index = call["args"].get("file_path", "").endswith(self.index_name)
        if not (self.file_enabled if is_index else self.sentence_enabled):
            return result
        content = text_of(result)
        lines = parse_read_file(content)
        if lines is None:
            return result
        path = call["args"].get("file_path", "")
        task = first_request(request.state["messages"])
        try:
            kept, tau, point = self.filter_lines(task, path, lines)
        except Exception as exc:  # fail-open: 근거 유실보다 과포함이 안전하다
            record(Decision("sentence_filter", path, "noul", None, 0.0, None, "error_passthrough",
                            self.jev.model, self.jev.provider, "error", extra={"error": str(exc)[:200]}))
            return result
        total = len([ln for ln in lines if ln.text.strip()])
        return ToolMessage(
            content=format_kept(path, kept, total, tau, point),
            tool_call_id=result.tool_call_id,
            name=result.name,
            id=result.id,
        )
