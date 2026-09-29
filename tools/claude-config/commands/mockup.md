---
description: 목업 이미지(또는 지금 화면 스크린샷)를 기준으로 화면을 고치고, 스크린샷 비교를 반복한다
argument-hint: [대상 파일·탭] [바꾸고 싶은 점]
---
대상: $ARGUMENTS

**절차는 `mockup-iterate` 스킬에 있다.** 그 스킬을 불러 따르고, 이 레포에서는 아래 셋을 더 지킨다.

- 스크린샷은 Python Playwright가 있으면 그것, 없으면 Chromium 명령줄(`--headless=new --screenshot`). 둘 다 없으면 **멈추고 알린다**(CLAUDE.md 실행 환경별 차이)
- 스크립트 오류(pageerror)가 있으면 그 회차는 **실패**로 본다
- `portfolio-dashboard.html`은 섹션 빌더가 붙여 만든다 — **빌더를 두 번 돌리면 중복된다.** 갱신은 `dash_refresh.py`가 데이터 구간만 제자리에서 간다(fundamentals_pipeline/CLAUDE.md)

스킬을 못 찾으면 그 사실을 먼저 알리고 멈춘다 — 절차를 여기서 지어내지 않는다.
