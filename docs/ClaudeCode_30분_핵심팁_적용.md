# Claude Code 30분 핵심 팁 — 정리와 이 저장소 적용 현황 (2026-09-21)

Anthropic의 「Claude Code를 30분 안에 마스터하기」 세션 내용을 정리하고, multica-quant-ops에 무엇을 적용했는지 표시한 문서다.

## 세션 핵심 여섯 줄

1. **코드베이스 Q&A부터 시작한다.** 코드 편집보다 질문이 먼저다. 신규 입사자 온보딩을 2~3주에서 2~3일로 줄인 방법이다. git 히스토리와 이슈까지 읽어 「왜 이렇게 됐나」에 답하고, 주간 작업 요약에도 쓴다.
2. **쓰기 전에 계획을 시킨다.** 「코드 쓰기 전에 계획부터 보여줘」라고 하면 엉뚱한 결과를 막을 수 있다. 흐름은 탐색 → 계획 → 구현 → 검증이다.
3. **검증 수단을 쥐여 준다.** 테스트나 스크린샷이 있으면 Claude가 스스로 반복해서 결과물을 개선한다. 목업 이미지와 스크린샷을 이용한 반복 구현도 여기에 해당한다.
4. **CLAUDE.md로 맥락을 준다.**
   - 프로젝트 루트의 CLAUDE.md는 세션을 시작할 때 자동으로 읽힌다. 하위 폴더의 CLAUDE.md는 그 폴더에서 작업할 때 읽힌다.
   - 자주 쓰는 명령, 아키텍처 결정, 중요한 파일을 **간결하게** 적는다.
   - 공유용과 개인용(로컬)을 나눠 둘 수 있다.
5. **팀 도구를 설정으로 공유한다.**
   - `.claude/settings.json`: 허용·차단할 명령
   - `.claude/commands/`: 슬래시 명령
   - `.mcp.json`: MCP 서버
6. **병렬로 돌린다.** git worktree, 여러 체크아웃, 여러 세션을 쓴다. 헤드리스(`claude -p`)로 CI와 파이프라인에 붙일 수도 있다.

## 이 저장소에 적용한 것

| 세션 팁 | 적용 전 | 적용 후 |
|---|---|---|
| 루트 CLAUDE.md | 없었다. AGENTS.md는 Codex용이라 Claude Code가 자동으로 읽지 않는다 | `CLAUDE.md` 신설. AGENTS.md를 불러오고, 저장소 지도·명령·일하는 순서·실제 사고에서 나온 절대 규칙·git 순서·실행 환경별 차이를 담았다 |
| 하위 폴더 CLAUDE.md | 없었다 | `fundamentals_pipeline/CLAUDE.md`: 정답지 대조, 층의 NG 규칙, 입력을 산출물 폴더에 두지 말 것 |
| 권한 설정 | 없었다(매번 승인) | `.claude/settings.json` — 아래 참고 |
| 슬래시 명령 | 없었다 | `/mockup`(목업 반복 구현), `/verify`(작은 검사부터 돌려 표로 보고), `/weekly-summary`(git log로 주간 요약) |
| 개인용 설정 | — | `.gitignore`에 `CLAUDE.local.md` · `.claude/settings.local.json` 추가 |

`.claude/settings.json`의 권한 규칙:
- **자동 허용:** 테스트·린트·타입검사, 읽기 전용 git 명령
- **승인 필요:** push·reset·checkout
- **차단:** force push, `.env`·secret·credential 파일 읽기

## 일부러 안 한 것

- **`.mcp.json`(Playwright MCP):** 데스크톱 앱(Windows)과 웹 세션(리눅스)은 실행 명령이 달라서, 공유 파일 하나로는 한쪽이 깨진다. 웹 세션에는 Playwright가 이미 있다. 데스크톱 앱에서 브라우저 스크린샷이 필요하면 그 PC에서만 `claude mcp add playwright -- cmd /c npx -y @playwright/mcp@latest`(사용자 범위)로 붙인다.
- **`skills/stock-deep-analysis`를 `.claude/skills/`로 옮기기:** 이 스킬은 계정 스킬로 이미 동기화되고 있다. 저장소 사본까지 자동으로 읽히면 두 벌이 경쟁한다. 지금 위치는 보관용으로 둔다.
- **`/install-github-app`:** GitHub 이슈·PR에서 @claude를 부르는 앱이다. 비공개 저장소에 쓰기 권한을 주는 일이라 필요할 때 직접 판단한다.

## 사용자가 손으로 할 것

1. **커밋·push (PowerShell):** 새 파일 7개와 .gitignore 수정을 커밋하고 push한다. 웹 세션은 push된 CLAUDE.md만 본다.
   ```powershell
   cd C:\Users\shin.buheon\projects\multica-quant-ops
   git add CLAUDE.md fundamentals_pipeline/CLAUDE.md .claude/settings.json .claude/commands docs/ClaudeCode_30분_핵심팁_적용.md .gitignore
   git commit -m "Claude Code 프로젝트 설정: CLAUDE.md·권한·슬래시 명령"
   git pull --rebase
   git push
   ```
2. **터미널 CLI를 쓸 때만:**
   - `/terminal-setup`: Shift+Enter로 줄바꿈
   - `/theme`: 테마
   - macOS 받아쓰기: 해당 없음(Windows 사용)
3. **확인:** 새 세션에서 `/memory`를 치면 불러온 CLAUDE.md 목록이 보인다. `/`를 치면 `/mockup`·`/verify`·`/weekly-summary`가 보여야 한다.

## 손에 익힐 단축키 (세션 내용)

| 키 | 하는 일 |
|---|---|
| Shift+Tab | 편집 자동 수락 모드 ↔ 계획 모드 전환 |
| `!명령` | 셸 명령을 바로 실행하고, 결과를 맥락에 넣는다 |
| `@파일` | 파일을 맥락으로 불러온다 |
| Esc | 지금 작업을 멈추고 다른 지시를 내린다 |
| Esc 두 번 | 이전 메시지로 되돌아간다 |
| Ctrl+R | 맥락 전체 출력 보기 |
| `claude --continue` / `--resume` | 마지막 세션을 잇거나, 세션을 골라 재개한다 |
