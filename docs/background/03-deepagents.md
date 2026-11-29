# DeepAgents 기초

> 확인 버전: deepagents 0.7.34 · langchain 1.4.9 · langgraph 1.2.20 · Python 3.15.2 (2026-11-06)

## 무엇인가

LangChain이 만든 **에이전트 하네스**다. LangChain의 `create_agent`(미들웨어 기반 에이전트 루프)와 LangGraph(상태 · 체크포인트 · 중단/재개) 위에, 오래 걸리는 작업에 필요한 부품을 미리 조립해 둔다.

| 부품 | 하는 일 | 이 프로젝트 |
| --- | --- | --- |
| 파일 시스템 도구 + backend | `ls` · `read_file` · `grep` · `glob` · `write_file` 등. 저장 위치는 backend가 정함 | 지식 저장소(`agent_fs/`: AGENTS.md + kb/)를 `FilesystemBackend(virtual_mode=True)`로 연결, 쓰기는 권한으로 금지 |
| Sub-agent (`task` 도구) | 격리된 컨텍스트에서 하위 작업 수행, 결과만 반환 | 근거 수집 Sub-agent |
| memory | `AGENTS.md` 같은 파일을 시스템 프롬프트에 넣음 | 업무 계약(상태 의미 · 답변 형식) |
| interrupt_on | 지정한 도구 호출 전에 사람 승인 대기 | `case_submit_for_review` |
| 계획 (`write_todos`) | 할 일 목록 관리. **v0.7부터 기본 포함이 아니라 선택** | 쓰지 않음 (짧고 범위가 정해진 작업) |
| 요약 · prompt caching | 긴 대화 요약, 일부 공급자 모델에서 정적 프롬프트 캐싱 | 요약은 자동(요약 호출도 모델 게이트웨이를 지난다). 캐싱은 OpenRouter 공급자 지원에 따름 |

## 이 프로젝트의 조립 (app/readiness.py)

```python
create_deep_agent(
    model=...,                                   # offline: 모의 모델 / live: LLM_MODEL
    tools=[case_get, docs_list, case_submit_for_review],
    system_prompt=build_system_prompt(knobs),
    memory=["/AGENTS.md"],
    backend=FilesystemBackend(root_dir="fixtures", virtual_mode=True),
    permissions=[FilesystemPermission(operations=["write"], paths=["/**"], mode="deny")],
    subagents=[build_evidence_agent(jev, knobs)],
    middleware=build_middleware(jev, knobs),
    interrupt_on={"case_submit_for_review": True},
    checkpointer=InMemorySaver(),
)
```

## 실제로 확인한 함정 (문서만 보면 놓치기 쉬움)

1. **`permissions`는 dict가 아니라 `FilesystemPermission` 객체**로 넘긴다. dict는 그래프 생성 단계에서 오류가 난다.
2. **Sub-agent는 `tools`를 지정하지 않으면 메인의 도구를 물려받는다.** 컨텍스트 격리를 원하면 `"tools": []`를 명시한다(파일 도구는 미들웨어가 따로 준다).
3. **isolated Sub-agent는 메인의 custom middleware를 상속하지 않는다.** Jev 필터는 Sub-agent 정의의 `middleware`에 직접 넣는다.
4. **`response_format`을 주면 Sub-agent는 구조화 출력 도구(예: `PolicyEvidence`)를 호출해 끝낸다.** 메인은 그 JSON을 `task`의 결과로 받는다.
5. **`read_file` 출력은 `@@ lines a-b of n @@` 머리줄 + 원문** 형식이다(줄마다 번호가 붙지 않는다). 문장 번호는 머리줄의 시작 줄에서 계산한다.
6. **interrupt_on은 Sub-agent 실행에도 적용된다**(trace에 `HumanInTheLoopMiddleware.after_model`이 Sub-agent 쪽에도 보인다).
7. **Python 3.15**: deepagents 0.7.x의 PyPI 분류자는 3.11~3.14만 표기한다. 3.15.2에서 설치 · 그래프 생성 · 테스트 60건 통과를 확인했지만, 의존성 문제가 생기면 `uv python pin 3.14`.

## 언제 DeepAgents가 과한가

- 도구 2~3개, 단계가 고정된 처리라면 LangChain `create_agent`나 워크플로우가 더 단순하다(Workflow/Agent 조합 설계).
- 이 프로젝트에서 DeepAgents를 쓰는 이유는 비정형 정책 탐색을 Sub-agent로 격리하고, 파일 저장소 · 사람 승인 · memory를 표준 부품으로 묶기 위해서다.

## 출처

- https://docs.langchain.com/oss/python/deepagents/overview
- https://docs.langchain.com/oss/python/deepagents/subagents
- https://pypi.org/project/deepagents/
- 설치한 패키지 소스로 확인: `deepagents/backends/utils.py`(read_file 형식), `langchain/agents/middleware/human_in_the_loop.py`
