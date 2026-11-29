# CLAUDE.md — readiness-agent

고객 제약 위에서 DeepAgents + Jev로 만든 **심사 준비 상태 확인 RAG 에이전트**와 평가 하네스.
기준 문서는 `docs/architecture.md` · `docs/constraints/` · `docs/adr/`다. 코드와 다르면 문서를 먼저 확인하고 사용자에게 알린다.

## 아키텍처 규칙 (어기지 않는다)

1. **판단마다 담당은 하나**: 규칙으로 정해지면 코드, 선택지가 정해지면 Jev, 열린 답이면 LLM, 책임이 필요하면 사람.
2. **Jev는 미들웨어 hook 안에서만** 호출한다(`app/middleware/`, `evals/judges/`). 프롬프트 안에서 Jev 결과를 흉내 내지 않는다.
3. **모든 Jev 판단은 `app.jev.decisions.record(Decision(...))`로 남긴다** (question_id · answer · p · τ · 모델 · provider · source).
4. **확률을 행동으로 바꾸는 τ는 코드(`JEV_DECISIONS`, `JudgeConfig`)에** 둔다.
5. **쓰기 도구는 코드 권한(WriteGuard) + 사람 승인(interrupt_on)**. Jev 확률로 쓰기를 허용하지 않는다.
6. **줄 필터는 fail-open**(Jev 오류 시 원문 통과), **쓰기는 fail-closed**.
7. Sub-agent는 `tools=[]`, `response_format=PolicyEvidence`를 유지한다. 메인 도구를 물려주지 않는다.
8. Jev 모델은 **버전 ID로 고정**한다(`app/config.py::JEV_PROVIDERS`). alias를 쓰지 않는다.

## 제약 규칙 (설계 결정 — 바꾸려면 ADR 먼저)

9. **모든 LLM 호출은 `app/models.py::build_llm`(게이트웨이)로** 만든다. `ChatOpenAI`나 모델 문자열을 다른 곳에서 직접 만들지 않는다 (ADR-008).
   LLM은 OpenRouter의 Qwen · Gemma(오픈 웨이트), 변형 A는 내부 OpenAI 호환 엔드포인트다.
10. **경계 밖으로 나가는 호출(LLM · Jev)은 가명처리 · 감사를 거친다** (ADR-010). 새 외부 호출을 추가하면 `app/guardrails/egress.py::audit`를 지나게 한다.
11. **업무 도구 응답은 Data Contract로 검증**한다 (`app/guardrails/contracts.py`, ADR-011). 새 필드는 계약 · `docs/data-contracts/`를 먼저 고친다.
12. **지식 저장소는 `kb_src/`만 고치고 `readiness kb build`**로 만든다. `agent_fs/kb/`를 손으로 고치지 않는다. 문장 순서를 바꾸면 Golden `rag.expected_sources`를 확인한다.
13. **변형 카드(`CONSTRAINT_PROFILE`)는 환경**이다. Lab ③ 실험 중에 바꾸지 않는다. 프로필 정의는 `app/constraints.py` 한 곳.
14. 가드레일을 끄는 후보(`no_*`)는 평가용이다. 기본값(`GUARDRAILS`)에서 가드를 끄는 변경은 하지 않는다.

## 실험 규칙 (Lab ③)

- 한 실험에서 **손잡이 하나**만 바꾼다(`app/readiness.py` 위쪽 또는 `harness/candidates.py`). 같은 계층의 설명 · 스키마 · 반환값을 한꺼번에 바꾸지 않는다.
- Golden · 평가기 · fixture를 실험 중에 바꾸지 않는다. 바꿨다면 기준선과 후보를 모두 다시 실행한다.
- 변경 후 diff의 범위가 가설과 맞는지 설명한다.

## Lab에서 하지 않는 것

- Lab ①의 **판정과 원인 가설**, Lab ②의 **사람 라벨**, Lab ③의 **채택 · 기각 결정**을 대신 쓰지 않는다. 관측 정리 · 코드 구현 · 실행은 돕되, 판단은 사용자가 직접 적게 한다.
- `/step bN` 중에는 해당 단계의 함수만 구현한다. 다른 단계 코드를 고쳐 테스트를 통과시키지 않는다.

## 명령

```bash
uv sync                                   # 설치
uv run pytest                             # 전체 테스트 (offline, 키 불필요)
uv run pytest -m b4                       # 단계별 테스트
uv run readiness doctor [--live]          # 환경 점검
uv run readiness ask "요청" --trace        # 한 건 실행
uv run readiness eval [--candidate 이름]   # Golden 평가 → runs/<id>/
uv run readiness compare <A> <B> [--csv]  # 비교 · 신규 회귀
uv run readiness trace <T07|rd-007>       # 타임라인
uv run readiness judge-validate           # Judge τ 검증
uv run readiness dashboard                # HITL 대시보드 :8000
uv run readiness starter b4 | --restore   # 단계 시작 · 복원
uv run readiness check w5-s1              # Lab 산출물 형식 점검
uv run readiness profiles                 # 변형 카드 A~D 표 (--profile C 로 실행)
uv run readiness kb build | check         # 지식 저장소 빌드 · 원본 일치 확인
uv run readiness kill on|off|status       # 긴급정지 스위치
```

## 파일 지도

- `app/readiness.py` 손잡이 + 조립 · `app/tools.py` 도구 · `app/schemas.py` PolicyEvidence
- `app/constraints.py` 변형 카드 · `app/models.py` 모델 게이트웨이 · `app/guardrails/` 가드레일 · `app/kb.py` 저장소 빌드
- `app/jev/` Jev 포트(client) · stub · 판단 기록 · `app/middleware/` 판단 지점 · `app/mock_llm.py` 모의 모델
- `kb_src/` 지식 저장소 원본 → `agent_fs/` 에이전트 파일시스템(AGENTS.md + kb/) · `fixtures/` 업무 데이터 · 결함 주입
- `harness/` trajectory · loop · candidates · corpus · checks · starter · cost
- `evals/` golden.jsonl · evaluator_dev.jsonl · graders/code.py · judges/
- `dashboard/app.py` 승인 대기열 + Review Queue
- `docs/` architecture · constraints/ · adr/ · data-contracts/ · setup · steps/ · background/ · 산출물 템플릿

## 코드 스타일

- Python 3.15(최소 3.14), 타입 힌트, 함수는 작게. 문서와 사용자 메시지는 한국어.
- 비밀값은 `.env`만. 코드 · 테스트 · 녹화본에 키를 넣지 않는다. 테스트 · fixture의 이름 · 전화번호는 가상 값만 쓴다.
- 새 Jev 판단 지점을 추가할 때는 `.claude/skills/jev-decision/SKILL.md`를 따른다.
