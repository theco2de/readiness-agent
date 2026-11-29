---
description: 단계를 시작한다 (빌드 b1~b7 · Lab w5-s1~s3)
argument-hint: <b1|b2|b3|b4|b5|b6|b7|w5-s1|w5-s2|w5-s3>
---

단계 `$ARGUMENTS`를 시작한다. 아래 순서를 지키고 각 단계가 끝나면 멈춰서 사용자에게 확인을 받는다.

1. `docs/steps/$ARGUMENTS.md`를 읽고 **목표 · 구현할 것(또는 수행 순서) · 완료 조건**을 5줄 이내로 요약해 보여 준다. 관련 배경 문서(`docs/background/`)가 적혀 있으면 함께 읽는다.
2. `uv run readiness doctor`를 실행해 환경 문제가 없는지 확인한다. 문제가 있으면 `docs/setup.md`의 해결 방법을 안내하고 멈춘다.
3. 빌드 단계(b1~b7)라면:
   - 사용자에게 "참조 구현에서 이 단계 함수를 비우고 직접 구현할까요?"라고 묻는다. 동의하면 `uv run readiness starter $ARGUMENTS`를 실행한다.
   - `uv run pytest -m $ARGUMENTS`를 실행해 실패 목록을 보여 준다. 이것이 할 일 목록이다.
   - 구현은 해당 단계의 함수만 바꾼다. 다른 단계 코드를 고쳐 테스트를 통과시키지 않는다.
   - 통과하면 diff를 설명하고, 완료 조건의 확인 명령(예: `readiness ask ... --trace`)을 실행해 결과를 함께 읽는다.
4. Lab 단계(w5-s1~s3)라면:
   - 수행 순서의 1번만 안내하고 시작한다. 실행 · 관측 정리 · 코드 구현은 도와도 되지만, **판정 · 원인 가설 · 사람 라벨 · 채택 결정은 사용자가 직접 쓰게** 한다.
   - 마지막에 `uv run readiness check $ARGUMENTS`로 산출물 형식을 점검한다. 형식 통과가 내용 통과는 아니라는 점을 알려 준다.
5. 뒤처졌다면 `uv run readiness starter --restore`로 참조 구현으로 되돌릴 수 있음을 안내한다.
