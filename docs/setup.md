# 환경 설정

## 1. 설치 (5분)

```bash
# uv가 없다면: https://docs.astral.sh/uv/ 의 설치 안내
uv python install 3.15
git clone <이 저장소> readiness-agent && cd readiness-agent
uv sync                      # .python-version(3.15) 기준으로 가상환경과 의존성 설치
cp .env.example .env         # 키는 .env에만. 커밋하지 않는다
uv run readiness doctor      # 환경 점검
uv run pytest                # 키 없이 전부 통과해야 한다
```

검증 기록 (2026-11-06): Python 3.15.2 · deepagents 0.7.34 · langchain-typesafe 0.0.2 · langchain-openai 1.7.x · langchain 1.4.9 · langgraph 1.2.20에서 설치와 테스트 60건 통과.
deepagents 0.7.x의 PyPI 분류자는 3.11~3.14만 표기하므로, 설치가 실패하면 `uv python pin 3.14 && uv sync`로 내린다.

## 2. 실행 모드 · 변형 카드 · 모델

| 변수 | 값 | 설명 |
| --- | --- | --- |
| `RUN_MODE` | `offline` (기본) / `live` | offline은 모의 LLM(키 불필요), live는 실제 LLM |
| `CONSTRAINT_PROFILE` | `B` (기본) / `A` / `C` / `D` | 변형 카드 — 허용 엔드포인트 · 가명처리 · 승인 인원 · 호출 상한 ([profiles.md](constraints/profiles.md)) |
| `LLM_ENDPOINT` | 비움 (기본) / `openrouter` / `internal` | 비우면 변형 카드의 기본값. 카드가 금지한 엔드포인트는 조립 단계에서 실패 |
| `LLM_MODEL` | `qwen/qwen3.6-35b-a3b` (기본) | OpenRouter 모델 ID. 비교: `google/gemma-4-31b-it` · 변형 C: `google/gemma-4-26b-a4b-it` |
| `JEV_PROVIDER` | `typesafe` (기본) / `openrouter` | Jev API 경로 |
| `JEV_MODE` | `auto` (기본) / `stub` / `replay` / `record` / `live` / `rules` | auto: offline→replay(없으면 stub), live→live. 변형 A는 항상 rules |

명령줄에서 덮어쓸 수 있다: `uv run readiness --profile A --jev-provider openrouter --jev-mode live ask "..."`

### LLM: OpenRouter (Qwen · Gemma)

LLM은 OpenRouter의 OpenAI 호환 API로 부른다(`langchain-openai`의 `ChatOpenAI` + `base_url=https://openrouter.ai/api/v1`).
`langchain-openrouter` 패키지는 Python 3.15에서 설치되지 않아 쓰지 않는다(ADR-008).

| 모델 ID | 계열 | 컨텍스트 | 입력 / 출력 (USD, 1M 토큰) | 용도 |
| --- | --- | --- | --- | --- |
| `qwen/qwen3.6-35b-a3b` | Qwen3.6 MoE (활성 3B) | 262k | 0.10 / 0.90 | 기본 |
| `google/gemma-4-31b-it` | Gemma 4 dense 31B | 262k | 0.20 / 0.40 | Lab ③ 모델 비교 (`--candidate model_gemma4`) |
| `google/gemma-4-26b-a4b-it` | Gemma 4 MoE (활성 4B) | 262k | 0.09 / 0.30 | 변형 C 후보 |

2026-11-06 OpenRouter models API 기준, 세 모델 모두 tools · structured_outputs 지원. `:free` 변형은 structured_outputs가 없어 쓰지 않는다.
요청마다 provider 라우팅 `{"data_collection": "deny", "require_parameters": true}`를 보낸다. 가격 확인:
`curl -s https://openrouter.ai/api/v1/models | jq '.data[] | select(.id=="qwen/qwen3.6-35b-a3b") | .pricing'`

```bash
# .env: RUN_MODE=live, OPENROUTER_API_KEY=sk-or-...
uv run readiness --run-mode live doctor --live     # LLM 1회 + Jev 1회 실제 호출
uv run readiness --run-mode live ask "CASE-104 서류가 심사 가능한 상태인지 확인해 주세요." --trace
```

live에서도 모든 호출은 모델 게이트웨이를 지나며 가명처리 · 감사가 걸린다. 실행 기록의 `egress`에서 확인한다.

## 3. Jev 두 경로

| | TypeSafe 직접 | OpenRouter 경유 |
| --- | --- | --- |
| `JEV_PROVIDER` | `typesafe` | `openrouter` |
| 키 환경변수 | `TYPESAFE_API_KEY` | `OPENROUTER_API_KEY` (없으면 `TYPESAFE_API_KEY`) |
| base URL | `https://api.typesafe.ai` | `https://openrouter.ai/api` |
| 모델 ID | `jev-1.14.0` | `typesafe/jev-1.14` |
| 입력 한도 | 요청 64k · 질문당 32k 토큰 | 32k 토큰 |
| 기록 | model · request_id · usage | 같은 항목 (원문 응답에 provider · usage.cost 추가) |

두 경로는 같은 System One API(`/v1/systemone`)를 쓰므로 코드는 그대로이고 `app/config.py::JEV_PROVIDERS`의 세 값만 다르다. 연결 확인:

```bash
uv run readiness doctor --live     # 키가 있는 경로마다 Noul 요청 1회
```

## 4. 녹화 응답 만들기 (키 보유자)

```bash
JEV_MODE=record uv run readiness eval                          # TypeSafe 직접 경로로 녹화
JEV_PROVIDER=openrouter JEV_MODE=record uv run readiness eval  # OpenRouter 경로로 녹화
git add cassettes/ && git commit -m "Record Jev cassettes"
```

녹화본을 커밋해 두면 키가 없어도 `offline`(= replay)으로 같은 판단을 재현한다. 질문 문구나 state가 바뀌면 다시 녹화한다. 저장소에 처음 들어 있는 상태는 녹화본이 없으므로 replay가 stub으로 대신한다(`source: stub`).

## 5. 시작 체크리스트

1. `uv run readiness doctor` — 전원 ✓
2. `uv run readiness eval` — 기준선 16/20, 실패 rd-007 · rd-008 · rd-015 · rd-017 · 잔여 개인정보 0건 · 주입 격리 15건
3. `uv run readiness kb check` — 지식 저장소가 원본(kb_src)과 같은지
4. `uv run readiness dashboard` — http://127.0.0.1:8000 에서 승인 흐름 · 긴급정지 스위치 시연
5. (Lab ①) `uv run readiness corpus` 후 `data/w5/traces/_key.json`은 배포본에서 제거

## 6. 문제 해결

| 증상 | 확인 |
| --- | --- |
| `Jev API 키가 없습니다` | `JEV_MODE`가 live · record인데 키가 없음. offline이면 `JEV_MODE=auto` |
| 401 / 403 | 경로와 키가 맞는지 (OpenRouter 키를 TypeSafe 경로에 쓰지 않았는지) |
| 429 | 조직별 속도 제한. early access 기간에는 예고 없이 바뀔 수 있음 |
| 녹화가 재생되지 않음 | 질문 문구 · state · 모델 ID가 녹화 때와 같은지. 다르면 다시 녹화 |
| 3.15 설치 실패 | `uv python pin 3.14 && uv sync` |
| `EgressPolicyError` | 변형 카드가 그 엔드포인트를 금지함 (예: A에서 openrouter). `LLM_ENDPOINT`를 비우거나 `internal` |
| `EgressBlocked` | 가명처리 후에도 개인정보가 남아 외부 호출을 막음. 감사 기록의 `residual_pii` 유형을 보고 탐지 규칙(`app/guardrails/pii.py`)을 보강 |
| OpenRouter 404 · "No endpoints found" | `require_parameters` · `data_collection: deny`를 만족하는 공급자가 없음. 모델을 바꾸거나 `OPENROUTER_ZDR`을 끈다 |
| 지식 저장소 ✗ (doctor) | `uv run readiness kb build` 후 다시 확인. 원본(kb_src)을 고쳤으면 Golden의 `rag.expected_sources` 줄 번호도 확인 |
| 긴급정지가 안 풀림 | `uv run readiness kill off` (파일: `runs/KILL_SWITCH`) |
