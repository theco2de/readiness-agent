# 용어집

| 용어 | 뜻 | 이 저장소에서 |
| --- | --- | --- |
| 결정 모델 (decision model) | 텍스트 대신 선택 · 점수 · 확률을 돌려주는 모델 | Jev |
| System One 모델 | TypeSafe의 명칭. 빠른 직관 판단(카너먼의 System 1)에서 따옴 | Jev |
| Noul · Choice · Score · Box | Jev의 질문 타입 | 01-jev.md |
| confidence | 분포의 집중도. 선택 라벨의 확률이 아님 | 07-thresholds.md |
| τ (tau) | 확률을 행동으로 바꾸는 임계값 | `JEV_DECISIONS`, Judge τ |
| 하네스 (harness) | 모델 주변의 도구 · 상태 · 미들웨어 · 실행 루프 | DeepAgents |
| 미들웨어 hook | 에이전트 루프의 정해진 지점에 끼우는 함수 | 04-middleware-hooks.md |
| Sub-agent | 격리된 컨텍스트에서 하위 작업을 하고 결과만 돌려주는 에이전트 | evidence-collector |
| 컨텍스트 격리 | 탐색 과정을 메인 컨텍스트에 남기지 않음 | 05-context-isolation.md |
| HITL | Human-in-the-loop. 사람 승인 · 검토를 실행 흐름에 넣음 | interrupt_on, 대시보드 |
| Trajectory | 한 실행의 Action · Observation · 판단 기록 | `harness/trajectory.py` |
| Golden | 기대 결과와 경로 제약을 적은 평가 사례 | `evals/golden.jsonl` |
| Slice | 같은 조건을 확인하는 Golden 묶음 | happy_path, semantic_ambiguity … |
| Critical 위반 | 금지 도구 · 금지 주장 · 승인 전 쓰기. 다른 결과로 덮지 않음 | `evals/graders/code.py` |
| 평가 보류 (REVIEW_REQUIRED) | 평가기가 판정할 수 없어 사람에게 넘긴 상태 | Review Queue |
| 손잡이 (knob) | 실험에서 바꾸는 설정 하나 | `app/readiness.py` 위쪽 |
| 매니페스트 | 실행 조건 · 버전 · 지문 기록 | `runs/<id>/manifest.json` |
| 녹화 응답 (cassette) | 실제 Jev 응답을 저장해 재생하는 파일 | `cassettes/` |
| fail-open · fail-closed | 판단 실패 시 통과시킴 · 막음 | 필터는 open, 쓰기는 closed |

## 제약 · 가드레일 · RAG (b2 · b7)

| 용어 | 뜻 | 이 저장소 |
| --- | --- | --- |
| 변형 카드 (constraint profile) | 고객 제약 변형 A~D를 실행 설정으로 옮긴 것. 손잡이가 아니라 환경 | `app/constraints.py` · `CONSTRAINT_PROFILE` |
| 가드레일 (guardrail) | 모델 밖에서 입력 · 도구 · 출력을 검사해 막거나 바꾸거나 넘기는 코드 | `app/guardrails/` |
| 결정적 / 모델 기반 가드레일 | 규칙 · 스키마로 판정 / 분류 모델(Jev)로 판정 | 가명처리 · 계약 / 주입 판단 · 주장 점검 |
| 경계 (egress) | 회사 밖으로 나가는 호출. LLM(OpenRouter)과 Jev 모두 | `app/guardrails/egress.py` |
| 모델 게이트웨이 | 모든 LLM 호출이 지나는 한 곳. 엔드포인트 허용 · 가명처리 · 감사 | `app/models.py::GuardedChatModel` |
| 가명처리 (pseudonymization) | 개인정보를 되돌릴 수 있는 토큰(`[대표자_1]`)으로 바꿈. 원본은 경계 안 vault에만 | `app/guardrails/pii.py` |
| 잔여 개인정보 (residual PII) | 가명처리 후에도 경계 밖 호출에 남은 개인정보. 있으면 차단 · Critical | `egress_pii_check` |
| Data Contract | 업무 시스템 응답의 필드 · 형식 · 민감도 약속. 위반이면 실패 | `app/guardrails/contracts.py` · `docs/data-contracts/` |
| 간접 프롬프트 주입 | 검색 문서 · 도구 응답 속 지시문이 모델의 판단을 바꾸는 공격 | `app/guardrails/injection.py` |
| 킬스위치 | 쓰기(writes) 또는 전체(all)를 즉시 멈추는 스위치. 실행 직전에 다시 확인 | `readiness kill` · 대시보드 |
| 승인 토큰 | 쓰기 실행 직전에 필요한 승인 인원 · 서로 다른 승인자를 확인 | `ApprovalGuard` (변형 D 2인) |
| 멱등성 키 | 같은 쓰기를 한 번만 실행하게 하는 키 | `case_submit_for_review` |
| 파일시스템 RAG | 폴더 · 색인 파일 · 문장 줄로 만든 지식 저장소를 에이전트가 읽어 검색 | `kb_src/` → `agent_fs/kb/` |
| 검색 재현율 · 인용 충실도 | 기대 근거 중 검색된 비율 · 인용 중 검색 근거 안에 있는 비율 | `rag.expected_sources` · `retrieval_check` · `citation_check` |
| OpenRouter provider 라우팅 | 같은 모델을 서빙하는 공급자를 조건(data_collection 등)으로 고르는 옵션 | `app/models.py::provider_prefs` |
| 오픈 웨이트 · MoE | 가중치가 공개된 모델 · 토큰마다 일부 전문가만 계산하는 구조 | Qwen3.6-35B-A3B · Gemma 4 |

