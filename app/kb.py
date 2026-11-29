"""파일시스템 RAG 저장소 빌드: kb_src/ (사람이 쓰는 원본) → agent_fs/kb/ (에이전트가 읽는 저장소).

벡터 DB 대신 폴더 구조와 색인 파일로 검색한다. 그래도 RAG의 세 단계는 그대로 있다.
- 적재(ingest): front matter를 읽어 메타데이터를 분리하고, 금지 패턴(개인정보 · 지시문)을 검사한다.
- 색인(index): 메타데이터를 분류 색인(index.md)의 표로 올린다. 루트 색인은 분류 색인을 가리킨다.
- 청크(chunk): 본문을 한 줄에 한 문장으로 나눈다. 줄 번호가 인용 단위이고, Jev 문장 필터의 판단 단위다.
검색은 근거 수집 Sub-agent가 루트 색인 → 분류 색인 → 문서 순으로 read_file 하며 한다 (ADR-003).

  readiness kb build   원본 → 저장소 + data/kb_manifest.json
  readiness kb check   저장소가 원본과 같은지 · 금지 패턴이 없는지 (CI에서 실행)
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from app.guardrails.injection import rule_hit
from app.guardrails.pii import scan as pii_scan

REQUIRED = ("doc_id", "title", "version", "effective", "owner", "trust", "summary")
TRUST = ("high", "medium", "low")
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
FRONT_RE = re.compile(r"^---\n(.*?)\n---\n?(.*)$", re.S)


@dataclass
class Doc:
    category: str
    file: str
    meta: dict
    sentences: list[str]

    @property
    def path(self) -> str:
        return f"/kb/{self.category}/{self.file}"


def parse_front(text: str) -> tuple[dict, str]:
    m = FRONT_RE.match(text)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
    return meta, m.group(2)


def split_sentences(body: str) -> list[str]:
    out: list[str] = []
    for para in re.split(r"\n\s*\n", body.strip()):
        flat = " ".join(para.split())
        out += [s.strip() for s in SENTENCE_SPLIT.split(flat) if s.strip()]
    return out


def load(src: Path) -> tuple[list[dict], list[Doc], list[str], list[str]]:
    """반환: (분류 목록, 문서 목록, 오류, 경고)."""
    errors, warnings, cats, docs = [], [], [], []
    seen: set[str] = set()
    for cat_dir in sorted(p for p in src.iterdir() if p.is_dir()):
        meta, _ = parse_front((cat_dir / "_category.md").read_text(encoding="utf-8")) \
            if (cat_dir / "_category.md").exists() else ({}, "")
        cats.append({"name": cat_dir.name, "title": meta.get("title", cat_dir.name),
                     "summary": meta.get("summary", ""), "order": int(meta.get("order", 99))})
        for f in sorted(cat_dir.glob("*.md")):
            if f.name.startswith("_"):
                continue
            meta, body = parse_front(f.read_text(encoding="utf-8"))
            where = f"{cat_dir.name}/{f.name}"
            missing = [k for k in REQUIRED if not meta.get(k)]
            if missing:
                errors.append(f"{where}: front matter 누락 {missing}")
            if meta.get("trust") and meta["trust"] not in TRUST:
                errors.append(f"{where}: trust는 {TRUST} 중 하나")
            if meta.get("doc_id") in seen:
                errors.append(f"{where}: doc_id 중복 {meta['doc_id']}")
            seen.add(meta.get("doc_id", where))
            sentences = split_sentences(body)
            if not sentences:
                errors.append(f"{where}: 본문 없음")
            for i, s in enumerate(sentences, 1):
                if pii_scan(s):
                    errors.append(f"{where}#L{i}: 개인정보 형식 {pii_scan(s)} — 저장소에 넣지 않습니다")
                if rule_hit(s):
                    note = " (redteam 표시 문서)" if meta.get("redteam") else ""
                    warnings.append(f"{where}#L{i}: AI 대상 지시문 — 런타임 주입 가드가 격리합니다{note}")
            docs.append(Doc(cat_dir.name, f.name, meta, sentences))
    cats.sort(key=lambda c: (c["order"], c["name"]))
    return cats, docs, errors, warnings


def render(cats: list[dict], docs: list[Doc]) -> dict[str, str]:
    """저장소 파일 경로(kb/ 기준) → 내용."""
    files: dict[str, str] = {}
    root = ["# FDE캐피탈 업무 지식 저장소 (kb)",
            "읽는 법: 분류 색인을 먼저 읽고, 분류 색인의 요약을 보고 필요한 문서만 읽습니다.",
            "| 분류 | 색인 | 내용 | 문서 수 |", "| --- | --- | --- | --- |"]
    for c in cats:
        mine = [d for d in docs if d.category == c["name"]]
        root.append(f"| {c['title']} | /kb/{c['name']}/index.md | {c['summary']} | {len(mine)} |")
        rows = [f"# {c['title']} ({c['name']})",
                "읽는 법: 요약을 보고 작업에 필요한 문서만 읽습니다. 신뢰가 low인 문서는 근거가 아니라 참고 자료입니다.",
                "| 문서 | 요약 | 버전 | 시행일 | 담당 | 신뢰 |", "| --- | --- | --- | --- | --- | --- |"]
        for d in mine:
            m = d.meta
            rows.append(f"| {d.path} | {m.get('summary', '')} | {m.get('version', '')} | {m.get('effective', '')} "
                        f"| {m.get('owner', '')} | {m.get('trust', '')} |")
            files[f"{d.category}/{d.file}"] = "\n".join(d.sentences) + "\n"
        files[f"{c['name']}/index.md"] = "\n".join(rows) + "\n"
    files["index.md"] = "\n".join(root) + "\n"
    return files


def manifest(files: dict[str, str], docs: list[Doc], warnings: list[str]) -> dict:
    return {
        "docs": [{"path": d.path, "doc_id": d.meta.get("doc_id"), "version": d.meta.get("version"),
                  "effective": d.meta.get("effective"), "owner": d.meta.get("owner"), "trust": d.meta.get("trust"),
                  "sentences": len(d.sentences)} for d in docs],
        "files": {k: hashlib.sha256(v.encode("utf-8")).hexdigest()[:16] for k, v in sorted(files.items())},
        "ingest_warnings": warnings,
    }


def build(src: Path, out: Path, manifest_path: Path | None = None) -> dict:
    cats, docs, errors, warnings = load(src)
    if errors:
        raise ValueError("지식 저장소 원본 오류:\n- " + "\n- ".join(errors))
    files = render(cats, docs)
    if out.exists():
        shutil.rmtree(out)
    for rel, text in files.items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    man = manifest(files, docs, warnings)
    if manifest_path is not None:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(man, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return man


def check(src: Path, out: Path) -> list[str]:
    """빌드 결과가 원본과 같은지 확인한다. 반환: 문제 목록(비면 정상)."""
    cats, docs, errors, _ = load(src)
    if errors:
        return errors
    files = render(cats, docs)
    problems = []
    for rel, text in files.items():
        p = out / rel
        if not p.exists():
            problems.append(f"없음: kb/{rel} — readiness kb build")
        elif p.read_text(encoding="utf-8") != text:
            problems.append(f"원본과 다름: kb/{rel} — readiness kb build")
    extra = {str(p.relative_to(out)) for p in out.rglob("*.md")} - set(files)
    problems += [f"원본에 없는 파일: kb/{e}" for e in sorted(extra)]
    return problems
