# Sub-agent와 컨텍스트 격리

## 왜 나누나

정책 문서를 메인 에이전트가 직접 읽으면, 탐색 과정(색인 · 관련 없는 파일 · 버린 문장)이 모두 메인 컨텍스트에 쌓인다. 판정에 필요한 것은 문장 몇 개뿐이다.

| | 메인 에이전트 컨텍스트 | 근거 수집 Sub-agent 컨텍스트 |
| --- | --- | --- |
| 들어오는 것 | 시스템 프롬프트 + 업무 계약, 요청, case_get · docs_list 결과, **PolicyEvidence(근거 문장 16개 — 정책 · 절차 · 공지)** | task 설명, Jev를 통과한 색인 행 · 문서 문장(주입 가드가 격리한 줄 제외) |
| 들어오지 않는 것 | Sub-agent의 중간 도구 호출 | 걸러진 파일 · 문장 |

Sub-agent는 자기 컨텍스트에서 탐색하고 **최종 결과만** 일반 도구 결과처럼 메인에 돌려준다.

## 반환 계약을 강제하는 이유

`response_format=PolicyEvidence`로 반환 형태를 고정한다.
- 문장 원문과 출처(`파일#L번호`)를 함께 받으므로 메인 답변이 근거를 인용할 수 있다.
- Golden의 `required_evidence.applicable_document_policy`를 코드로 확인할 수 있다.
- 자유 문장으로 받으면 메인이 그 요약을 다시 해석해야 하고, 요약 단계에서 근거가 바뀔 수 있다.

## 비용과 한계

- Sub-agent도 LLM이므로 호출이 늘어난다. 한 번의 단순 조회라면 도구 하나가 낫다.
- 메인은 Sub-agent의 과정을 보지 못한다. **평가 · 디버깅에서는 반드시 Sub-agent 이벤트도 수집**한다(`stream(..., subgraphs=True)` — `harness/trajectory.py`).
- 격리는 자동이 아니다: Sub-agent에 `tools=[]`를 주지 않으면 메인 도구를 물려받는다(03-deepagents.md).

## 생각해 볼 질문

- 정책 탐색을 Sub-agent가 아니라 도구 하나(`find_policy_evidence`)로 만들면 무엇을 얻고 잃는가? (힌트: 탐색 경로가 고정되는 워크플로우 vs 탐색을 LLM이 정하는 에이전트)
- 문장 필터를 Sub-agent 밖(메인의 wrap_tool_call)에 두면 어떤 정보가 메인에 남는가?

## 출처

- https://docs.langchain.com/oss/python/deepagents/subagents
