"""단계 도구: 해당 단계의 함수 본문만 비운다.

  readiness starter b4     → b4 대상 함수 본문을 NotImplementedError로 바꾼다 (원본은 .starter/에 백업)
  readiness starter --restore → 백업에서 원본으로 되돌린다

다른 단계는 참조 구현 그대로 남으므로, 비운 단계의 테스트(pytest -m bN)만 실패한다.
Claude Code에게 docs/steps/bN.md를 읽히고 테스트가 통과할 때까지 구현한다.
"""
from __future__ import annotations

import ast
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP = ROOT / ".starter"

TARGETS: dict[str, list[tuple[str, str]]] = {
    "b1": [("app/tools.py", "build_tools"), ("app/readiness.py", "build_system_prompt")],
    "b2": [("app/readiness.py", "build_evidence_agent"), ("app/kb.py", "split_sentences"), ("app/kb.py", "render")],
    "b3": [("app/jev/client.py", "build_jev"), ("app/jev/client.py", "cassette_key"),
           ("app/jev/client.py", "ReplayBackend.classify"), ("app/jev/client.py", "RecordingBackend.classify")],
    "b4": [("app/middleware/evidence_filter.py", "parse_read_file"),
           ("app/middleware/evidence_filter.py", "JevEvidenceFilter.filter_lines"),
           ("app/middleware/evidence_filter.py", "JevEvidenceFilter.wrap_tool_call")],
    "b5": [("app/middleware/intent_gate.py", "JevIntentGate.before_agent"),
           ("app/middleware/claim_check.py", "JevClaimCheck.after_model"),
           ("app/middleware/guards.py", "LoopBudgetGuard.wrap_tool_call"),
           ("app/middleware/guards.py", "WriteGuard.wrap_tool_call")],
    "b6": [("evals/judges/claim_support.py", "judge_claim"),
           ("evals/graders/code.py", "approval_before_write_check"),
           ("harness/trajectory.py", "_Collector.flush_decisions")],
    "b7": [("app/guardrails/pii.py", "PiiVault.pseudonymize"),
           ("app/guardrails/contracts.py", "validate"),
           ("app/guardrails/injection.py", "RetrievalInjectionGuard.scan"),
           ("app/guardrails/control.py", "KillSwitchGuard.wrap_tool_call"),
           ("app/guardrails/output.py", "OutputGuard.after_agent")],
}


def _find(tree: ast.Module, dotted: str) -> ast.FunctionDef:
    parts = dotted.split(".")
    nodes = tree.body
    for i, part in enumerate(parts):
        node = next((n for n in nodes if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == part), None)
        if node is None:
            raise LookupError(dotted)
        if i == len(parts) - 1:
            return node  # type: ignore[return-value]
        nodes = node.body
    raise LookupError(dotted)


def blank(path: Path, names: list[str], step: str) -> None:
    src = path.read_text(encoding="utf-8")
    lines = src.splitlines(keepends=True)
    tree = ast.parse(src)
    spans = []
    for name in names:
        fn = _find(tree, name)
        body = fn.body
        keep_doc = isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant)
        first = body[1] if keep_doc and len(body) > 1 else (None if keep_doc else body[0])
        if first is None:
            continue
        indent = " " * first.col_offset
        spans.append((first.lineno, fn.end_lineno, f'{indent}raise NotImplementedError("{step}: docs/steps/{step}.md")\n'))
    for start, end, repl in sorted(spans, reverse=True):
        lines[start - 1:end] = [repl]
    path.write_text("".join(lines), encoding="utf-8")


def strip_step(step: str) -> int:
    targets = TARGETS[step]
    files = sorted({f for f, _ in targets})
    BACKUP.mkdir(exist_ok=True)
    for f in files:
        dst = BACKUP / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists():
            shutil.copy2(ROOT / f, dst)
        blank(ROOT / f, [n for ff, n in targets if ff == f], step)
    print(f"{step}: 비운 함수 {len(targets)}개")
    for f, n in targets:
        print(f"  - {f} :: {n}")
    print(f"가이드: docs/steps/{step}.md · 확인: uv run pytest -m {step}")
    return 0


def restore() -> int:
    if not BACKUP.exists():
        print("복원할 백업이 없습니다.")
        return 0
    for src in BACKUP.rglob("*.py"):
        shutil.copy2(src, ROOT / src.relative_to(BACKUP))
        print(f"  복원: {src.relative_to(BACKUP)}")
    shutil.rmtree(BACKUP)
    return 0
