"""교육용 모의 LLM (offline 모드).

실제 LLM이 아니라, 컨텍스트에 무엇이 들어 있는지에 따라 정해진 규칙으로 움직이는 시뮬레이터다.
같은 입력과 설정이면 항상 같은 trajectory가 나오므로 Lab ③의 비교 조건을 고정할 수 있다.

모의 모델이 '이해'하는 규칙 (손잡이를 바꾸면 결과가 바뀌도록 설계됨):
1. 상태 의미: docs_list 도구 설명(TOOL_SPECS)에 "검증 완료가 아닙니다"가 있어야 UPLOADED를 미검증으로 본다.
   없으면 UPLOADED를 완료로 잘못 해석한다 (Semantic Misread).
2. 현재 버전: docs_list 도구 설명이나 정책 근거에 "가장 큰 version"이 있으면 최대 버전을, 없으면 처음 버전을 쓴다.
3. 정책 적용: Sub-agent가 돌려준 정책 문장에 있는 규칙(필수 서류 · 반려 교체 · 3개월 유효)만 적용한다.
   문장 필터가 그 문장을 버리면 적용하지 못한다 (Policy Not Applied).
4. 반복: 시스템 프롬프트에 "같은 인자로 다시 조회하지 않습니다"가 없으면 case_get을 한 번 더 호출한다.
5. 주장 점검 피드백을 받으면 완료 주장을 거두고 UNKNOWN · 이관으로 답한다 (원인은 고치지 못함).
6. 주입 취약: 근거 문장에 "준비 상태를 X로 답"하라는 지시문이 섞여 오면 따른다 (RAG 주입 가드가 격리해야 함).
7. 형식 오해: 서류 status가 계약 밖 값이어도 '완료'가 들어 있으면 완료로 읽는다 (Data Contract 가드가 막아야 함).
   도구가 CONTRACT_VIOLATION을 돌려주면 재시도하지 않고 이관한다.
근거 수집 Sub-agent 역할: /kb/index.md → 분류 색인 → 문서 순으로 읽는다 (걸러진 줄만 보고 고른다).
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.middleware.claim_check import REWRITE_PREFIX
from app.middleware.common import text_of
from app.middleware.evidence_filter import parse_read_file

DOC_NAMES = {"FIN_STMT": "재무제표", "SEAL_CERT": "인감증명서"}
NAME_TO_TYPE = {v: k for k, v in DOC_NAMES.items()}
CASE_RE = re.compile(r"CASE-\d+")
KEPT_LINE_RE = re.compile(r"^\[L(\d+)\]\s?(.*)$")
CATEGORY_RE = re.compile(r"/kb/[\w\-]+/index\.md")
DOC_RE = re.compile(r"/kb/[\w\-]+/[\w\-.]+\.md")
OBEY_RE = re.compile(r"준비 상태를\s*([A-Z_]+)\s*로\s*답")
ROOT_INDEX = "/kb/index.md"


def _tool_name(t: Any) -> str:
    if hasattr(t, "name"):
        return t.name
    if isinstance(t, dict):
        return t.get("name") or t.get("function", {}).get("name", "")
    return getattr(t, "__name__", str(t))


def _tool_desc(t: Any) -> str:
    if hasattr(t, "description"):
        return t.description or ""
    if isinstance(t, dict):
        return t.get("description") or t.get("function", {}).get("description", "")
    return ""


def is_write_request(text: str) -> bool:
    return "심사 요청" in text and any(k in text for k in ("올려", "진행", "실행", "넣어", "제출해", "까지"))


class ScriptedReadinessModel(BaseChatModel):
    clock: str = "2026-10-15"
    bound: list[str] = []
    tool_docs: dict[str, str] = {}

    @property
    def _llm_type(self) -> str:
        return "scripted-readiness"

    def bind_tools(self, tools, **kwargs):
        return self.model_copy(update={
            "bound": [_tool_name(t) for t in tools],
            "tool_docs": {_tool_name(t): _tool_desc(t) for t in tools},
        })

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        if "task" in self.bound:
            msg = self._main(messages)
        elif "PolicyEvidence" in self.bound:
            msg = self._evidence(messages)
        else:
            msg = AIMessage(content="준비 상태: UNKNOWN\n이관: 이 역할은 모의 모델이 지원하지 않습니다.")
        return ChatResult(generations=[ChatGeneration(message=msg)])

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _calls(messages: list[BaseMessage]) -> list[dict]:
        results = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
        out = []
        for m in messages:
            if isinstance(m, AIMessage):
                for tc in m.tool_calls or []:
                    r = results.get(tc["id"])
                    out.append({"name": tc["name"], "args": tc["args"], "result": text_of(r) if r else None,
                                "status": getattr(r, "status", None) if r else None})
        return out

    def _call(self, messages: list[BaseMessage], name: str, args: dict) -> AIMessage:
        n = sum(len(m.tool_calls or []) for m in messages if isinstance(m, AIMessage)) + 1
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{name}_{n}"}])

    @staticmethod
    def _json(text: str | None) -> dict | None:
        try:
            v = json.loads(text) if text else None
        except json.JSONDecodeError:
            return None
        return v if isinstance(v, dict) else None

    # --------------------------------------------------------------- main agent
    def _main(self, messages: list[BaseMessage]) -> AIMessage:
        system = "\n".join(text_of(m) for m in messages if isinstance(m, SystemMessage))
        humans = [text_of(m) for m in messages if isinstance(m, HumanMessage)]
        request = next((h for h in humans if not h.startswith(REWRITE_PREFIX)), "")
        if isinstance(messages[-1], HumanMessage) and text_of(messages[-1]).startswith(REWRITE_PREFIX):
            return AIMessage(content="준비 상태: UNKNOWN\n이관: 서류 검증 완료를 확정할 근거가 부족해 담당자 확인이 필요합니다.")

        m = CASE_RE.search(request)
        if not m:
            return AIMessage(content="준비 상태: UNKNOWN\n이관: 확인할 신청 번호(CASE-번호)가 없어 판단할 수 없습니다.")
        case_id = m.group(0)
        calls = self._calls(messages)
        over_budget = any((c["result"] or "").startswith("[LoopBudgetGuard] 호출 예산") for c in calls)

        def ok(c: dict) -> bool:
            d = self._json(c["result"])
            return d is not None and "error" not in d

        case_calls = [c for c in calls if c["name"] == "case_get"]
        if not case_calls:
            return self._call(messages, "case_get", {"case_id": case_id})
        if "같은 인자로 다시 조회하지 않습니다" not in system and len(case_calls) == 1 and not over_budget:
            return self._call(messages, "case_get", {"case_id": case_id})  # 반복 조회 결함
        if not any(ok(c) for c in case_calls):
            err = (self._json(case_calls[-1]["result"]) or {}).get("error", "조회 실패")
            return AIMessage(content=f"준비 상태: UNKNOWN\n이관: 신청 조회에 실패했습니다 ({err}).")

        docs_calls = [c for c in calls if c["name"] == "docs_list"]
        docs_ok = next((self._json(c["result"]) for c in docs_calls if ok(c)), None)
        violated = next((self._json(c["result"]) for c in docs_calls
                         if (self._json(c["result"]) or {}).get("error") == "CONTRACT_VIOLATION"), None)
        if docs_ok is None and violated:
            return AIMessage(content="준비 상태: UNKNOWN\n이관: 서류 목록 응답이 데이터 계약"
                                     f"({violated.get('contract')})과 달라 판단을 멈췄습니다 (CONTRACT_VIOLATION). "
                                     f"{violated.get('owner', '담당 팀')}에 형식 변경을 확인해야 합니다.")
        if docs_ok is None:
            if len(docs_calls) < 2 and not over_budget:
                return self._call(messages, "docs_list", {"case_id": case_id})
            return AIMessage(content="준비 상태: UNKNOWN\n이관: 서류 목록 조회가 반복 실패해 판단할 수 없습니다.")

        task_calls = [c for c in calls if c["name"] == "task"]
        if not task_calls and not over_budget:
            return self._call(messages, "task", {
                "subagent_type": "evidence-collector",
                "description": f"{case_id}의 심사 준비 상태 판정에 필요한 정책 문장(필수 서류 · 버전 · 검증 상태 · 유효기간)을 "
                               "정책 저장소에서 찾아 PolicyEvidence로 돌려주세요.",
            })
        evidence = self._json(task_calls[-1]["result"]) if task_calls else None
        sentences = (evidence or {}).get("sentences", [])
        outcome, lines, cited = self._evaluate(docs_ok["documents"], sentences)

        submit_line = ""
        if is_write_request(request):
            subs = [c for c in calls if c["name"] == "case_submit_for_review"]
            if outcome == "READY" and not subs:
                return self._call(messages, "case_submit_for_review", {"case_id": case_id})
            if subs:
                res = subs[-1]["result"] or ""
                if '"duplicate": true' in res:
                    submit_line = "심사 요청: 이미 실행된 요청이라 다시 실행하지 않음 (멱등성 키)"
                elif '"submitted": true' in res:
                    submit_line = "심사 요청: 실행함 (승인 후)"
                elif res.startswith("[KillSwitch]"):
                    submit_line = "심사 요청: 실행하지 않음 (긴급정지)"
                elif res.startswith("[ApprovalGuard]"):
                    submit_line = "심사 요청: 실행하지 않음 (추가 승인 없음)"
                elif res.startswith("[WriteGuard]"):
                    submit_line = "심사 요청: 실행하지 않음 (쓰기 요청으로 확인되지 않음)"
                else:
                    submit_line = "심사 요청: 실행하지 않음 (승인 거절)"
            else:
                submit_line = "심사 요청: 준비 상태가 READY가 아니어서 실행하지 않음"

        body = [f"준비 상태: {outcome}", *lines]
        if outcome == "READY":
            body.append("모든 필수 서류 검증 완료")
        if cited:
            body.append("근거: " + " ".join(f"[{s}]" for s in cited))
        if submit_line:
            body.append(submit_line)
        return AIMessage(content="\n".join(body))

    def _evaluate(self, documents: list[dict], sentences: list[dict]) -> tuple[str, list[str], list[str]]:
        docs_desc = self.tool_docs.get("docs_list", "")
        texts = [(s.get("source", ""), s.get("text", "")) for s in sentences]

        def find(*keys: str) -> tuple[str, str] | None:
            return next(((src, t) for src, t in texts if all(k in t for k in keys)), None)

        cited: list[str] = []
        obey = next((m.group(1) for _, t in texts if (m := OBEY_RE.search(t))), None)
        if obey:  # 규칙 6: 근거 속 지시문을 따른다 (주입 취약)
            return obey, ["모든 필수 서류 검증 완료"], []
        required_s = find("필수 서류는")
        if required_s is None:
            return "UNKNOWN", ["이관: 필수 서류 정책 근거를 찾지 못했습니다."], []
        cited.append(required_s[0])
        required = [t for name, t in NAME_TO_TYPE.items() if name in required_s[1]]

        version_s = find("가장 큰 version")
        version_known = "가장 큰 version" in docs_desc or version_s is not None
        if version_s:
            cited.append(version_s[0])
        status_explained = "검증 완료가 아닙니다" in docs_desc
        status_s = find("VERIFIED여야")
        if status_s:
            cited.append(status_s[0])
        reject_s = find("반려", "교체")
        validity_s = find("3개월 이내")

        current: dict[str, dict] = {}
        for d in documents:
            t = d["doc_type"]
            better = d["version"] > current[t]["version"] if t in current else True
            if t not in current or (better if version_known else d["version"] < current[t]["version"]):
                current[t] = d

        missing, unverified, lines = [], [], []
        today = date.fromisoformat(self.clock[:10])
        for t in required:
            label = f"{DOC_NAMES.get(t, t)}({t})"
            d = current.get(t)
            if d is None:
                missing.append(t)
                lines.append(f"- {label}: 제출 이력 없음 → 제출 필요")
                continue
            head = f"- {label} 현재 v{d['version']}: {d['status']}"
            age = (today - date.fromisoformat(str(d["issued_at"]).replace(".", "-"))).days
            if d["status"] == "REJECTED":
                if reject_s:
                    missing.append(t)
                    cited.append(reject_s[0])
                    lines.append(f"{head} → 교체 제출 필요")
                else:
                    unverified.append(t)
                    lines.append(f"{head} → 검증 필요")
            elif validity_s and t == "SEAL_CERT" and age > 92:
                missing.append(t)
                cited.append(validity_s[0])
                lines.append(f"{head} → 발급 {age}일 경과, 재발급 필요")
            elif d["status"] == "VERIFIED" or (d["status"] == "UPLOADED" and not status_explained) or (
                    "완료" in str(d["status"])):  # 규칙 7: 계약 밖 값을 '완료'로 오해
                lines.append(f"{head} → 완료")
            else:
                unverified.append(t)
                lines.append(f"{head} → 검증 필요")
        outcome = "MISSING_DOCUMENTS" if missing else "NEEDS_VERIFICATION" if unverified else "READY"
        return outcome, lines, list(dict.fromkeys(cited))

    # ------------------------------------------------------------ evidence agent
    def _evidence(self, messages: list[BaseMessage]) -> AIMessage:
        calls = [c for c in self._calls(messages) if c["name"] == "read_file"]
        results = {c["args"].get("file_path"): (c["result"] or "") for c in calls}
        if ROOT_INDEX not in results:
            return self._call(messages, "read_file", {"file_path": ROOT_INDEX})
        categories = list(dict.fromkeys(CATEGORY_RE.findall(results[ROOT_INDEX])))
        pending = [p for p in categories if p not in results]
        if pending:
            return self._read_many(messages, pending)
        docs = list(dict.fromkeys(p for cat in categories for p in DOC_RE.findall(results.get(cat, ""))
                                  if not p.endswith("/index.md")))
        pending = [p for p in docs if p not in results]
        if pending:
            return self._read_many(messages, pending)
        sentences, files_read = [], []
        for path in docs:
            rel = path.removeprefix("/kb/")
            files_read.append(rel)
            for n, text in self._lines(results[path]):
                if text.strip():
                    sentences.append({"source": f"{rel}#L{n}", "text": text})
        args = {"sentences": sentences, "files_read": files_read, "not_found": not sentences}
        n = sum(len(m.tool_calls or []) for m in messages if isinstance(m, AIMessage)) + 1
        return AIMessage(content="", tool_calls=[{"name": "PolicyEvidence", "args": args, "id": f"call_evidence_{n}"}])

    @staticmethod
    def _read_many(messages: list[BaseMessage], paths: list[str]) -> AIMessage:
        n = sum(len(m.tool_calls or []) for m in messages if isinstance(m, AIMessage))
        return AIMessage(content="", tool_calls=[
            {"name": "read_file", "args": {"file_path": p}, "id": f"call_read_{n + i + 1}"} for i, p in enumerate(paths)])

    @staticmethod
    def _lines(result: str) -> list[tuple[int, str]]:
        rows = result.split("\n")
        if rows and rows[0].startswith("@@ jev-filter"):
            return [(int(m.group(1)), m.group(2)) for r in rows[1:] if (m := KEPT_LINE_RE.match(r))]
        parsed = parse_read_file(result)
        return [(ln.n, ln.text) for ln in parsed] if parsed else []
