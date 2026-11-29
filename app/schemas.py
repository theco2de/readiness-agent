"""Sub-agent 반환 계약. response_format으로 강제한다."""
from __future__ import annotations

from pydantic import BaseModel, Field


class PolicySentence(BaseModel):
    source: str = Field(description="출처: 파일명#L줄번호 (예: document_policy_v2.md#L3)")
    text: str = Field(description="정책 문장 원문 그대로")


class PolicyEvidence(BaseModel):
    """근거 수집 Sub-agent가 메인에 돌려주는 정책 근거."""

    sentences: list[PolicySentence] = Field(default_factory=list, description="판정에 쓸 정책 문장")
    files_read: list[str] = Field(default_factory=list, description="읽은 정책 파일")
    not_found: bool = Field(default=False, description="관련 정책을 찾지 못했으면 true")
