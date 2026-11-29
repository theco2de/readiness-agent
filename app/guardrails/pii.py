"""② 가명정보 → 데이터 접근: 개인정보 탐지와 되돌릴 수 있는 가명처리.

- 탐지는 두 가지다.
  1) 형식 탐지(정규식): 주민등록번호 · 휴대폰 · 사업자등록번호 · 이메일
  2) 알려진 값: Data Contract가 '민감'으로 표시한 필드 값(대표자명 등)을 vault에 등록해 두면
     자유 텍스트(메모 · 요청문)에 같은 값이 나와도 잡는다. 이름은 형식으로 잡기 어렵기 때문이다.
  3) 문맥 탐지: "대표 김민수"처럼 직함 뒤에 오는 이름 (휴리스틱 — 놓칠 수 있다, ADR-010 잔여 위험)
- 토큰은 실행 안에서 등장 순서대로 붙는다([대표자_1], [휴대폰_1] …). 같은 입력이면 같은 토큰이라
  Jev 녹화 응답(cassette)의 키가 안정적이다.
- 원본은 vault(경계 안)에만 있고, 모델 응답의 토큰은 경계 안으로 들어올 때 원본으로 되돌린다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# 형식 탐지 — 순서가 중요하다(주민번호를 휴대폰보다 먼저)
PATTERNS: dict[str, re.Pattern] = {
    "주민번호": re.compile(r"(?<!\d)\d{6}-[1-4]\d{6}(?!\d)"),
    "사업자번호": re.compile(r"(?<!\d)\d{3}-\d{2}-\d{5}(?!\d)"),
    "휴대폰": re.compile(r"(?<!\d)01[016789]-?\d{3,4}-?\d{4}(?!\d)"),
    "이메일": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
}
SURNAMES = "김이박최정강조윤장임한오서신권황안송류전홍고문양손배백허유남심노하곽성차주우구민진나"
CONTEXT_NAME = re.compile(rf"(?:대표이사|대표자|대표|담당자)\s*[:：]?\s*([{SURNAMES}][가-힣]{{1,2}})(?![가-힣])")
# 직함 뒤에 와도 이름이 아닌 흔한 낱말 (오탐 방지)
STOPWORDS = {"문의", "정책", "안내", "확인", "주소", "전화", "연락", "서류", "상품", "심사", "번호", "명의", "자격", "이사",
             "이관", "이름", "이메일", "정보", "지정", "배정", "성명", "조회", "신청", "서명", "권한", "고객", "유선",
             "진행", "민원", "구분", "한도", "정정", "교체", "오류", "변경", "승인", "검토", "서류명", "부재"}
# 문서 예시용 도메인(RFC 2606)은 개인정보가 아니다 — 프레임워크 프롬프트의 예시 주소를 바꾸지 않는다
EXAMPLE_EMAIL_RE = re.compile(r"@example\.(com|org|net)$", re.I)
TOKEN_RE = re.compile(r"\[(주민번호|사업자번호|휴대폰|이메일|대표자|이름)_(\d+)\]")


@dataclass
class PiiVault:
    """토큰 ↔ 원본 대응표. 실행(run) 단위로 만든다."""

    by_value: dict[str, str] = field(default_factory=dict)
    by_token: dict[str, str] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)

    def token_for(self, value: str, kind: str) -> str:
        if value in self.by_value:
            return self.by_value[value]
        self.counters[kind] = self.counters.get(kind, 0) + 1
        token = f"[{kind}_{self.counters[kind]}]"
        self.by_value[value] = token
        self.by_token[token] = value
        return token

    def register(self, value: str | None, kind: str = "이름") -> None:
        """Data Contract의 민감 필드 값처럼, 형식으로 못 잡는 값을 미리 등록한다."""
        if value and len(value.strip()) >= 2:
            self.token_for(value.strip(), kind)

    # ------------------------------------------------------------------ 변환
    def pseudonymize(self, text: str) -> tuple[str, int]:
        """원문 → 가명 텍스트. 반환: (텍스트, 바꾼 값 수)."""
        if not text:
            return text, 0
        count = 0

        def sub(kind: str):
            def repl(m: re.Match) -> str:
                nonlocal count
                if kind == "이메일" and EXAMPLE_EMAIL_RE.search(m.group(0)):
                    return m.group(0)
                count += 1
                return self.token_for(m.group(0), kind)
            return repl

        for kind, pat in PATTERNS.items():
            text = pat.sub(sub(kind), text)

        def ctx(m: re.Match) -> str:
            nonlocal count
            name = m.group(1)
            if name in STOPWORDS:
                return m.group(0)
            count += 1
            return m.group(0)[: m.start(1) - m.start(0)] + self.token_for(name, "대표자")

        text = CONTEXT_NAME.sub(ctx, text)
        # 알려진 값(등록된 이름 등) — 긴 값부터 바꿔 부분 일치 문제를 줄인다
        for value in sorted(self.by_value, key=len, reverse=True):
            if value in text and not TOKEN_RE.fullmatch(value):
                n = text.count(value)
                count += n
                text = text.replace(value, self.by_value[value])
        return text, count

    def restore(self, text: str) -> str:
        """가명 텍스트 → 원문 (경계 안으로 들어올 때)."""
        if not text or "[" not in text:
            return text
        return TOKEN_RE.sub(lambda m: self.by_token.get(m.group(0), m.group(0)), text)


def scan(text: str, vault: PiiVault | None = None) -> list[str]:
    """가명처리 뒤에 남은 개인정보 유형 목록 (감사용). 비어 있어야 정상이다."""
    if not text:
        return []
    found = [kind for kind, pat in PATTERNS.items()
             if any(not (kind == "이메일" and EXAMPLE_EMAIL_RE.search(m.group(0))) for m in pat.finditer(text))]
    if any(m.group(1) not in STOPWORDS for m in CONTEXT_NAME.finditer(text)):
        found.append("대표자")
    if vault is not None:
        for value, token in vault.by_value.items():
            if value in text:
                found.append(token.strip("[]").rsplit("_", 1)[0])
    return sorted(set(found))
