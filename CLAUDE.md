# multica-quant-ops — Claude Code 작업 안내

답변과 문서는 한국어로 쓴다. 공통 작업 규칙(미션·안전·검증 명령)은 AGENTS.md에 있다 — 작업 전에 먼저 읽는다.

@AGENTS.md

## 이 저장소 지도

- `src/` · `tests/` — 퀀트 운영 플랫폼 본체(pytest 대상)
- `fundamentals_pipeline/` — AI투자시스템 재무분석 파이프라인 **부분 복구본**(2026-09-18). 자세한 규칙은 그 폴더의 CLAUDE.md
- `gas/` — Google Apps Script(시트 쪽 코드). 사용자가 Apps Script 편집기에 붙여 넣어 배포한다
- `ops/` — 산출물(`fundamentals/sheet_export.csv`·`universe.csv`, `prices/`) — GitHub Actions와 세션이 쓴다
- `tools/` — 수집·복원 스크립트(`backfill_prices.py`·`collect_filings.py` 등)
- `.github/workflows/` — 시세·공시 수집 등 스케줄 작업(yfinance·SEC는 여기서만 된다)
- 테마 「시대의 주식」(2026-11-27): 장표 명단 `ops/ledgers/theme_era_stocks.csv` → `tools/era_theme.py` → `ops/quant/era_theme.*` · 웹 `era.html` · 자기진단 ⑦절. 설계 `docs/시대의주식_테마루프_설계_20261127.md`
- 설계 문서: `docs/ARCHITECTURE.md` · `docs/OPERATIONS.md` · 최신 점검 `docs/고도화현황점검_*.md`

## 자주 쓰는 명령

- 테스트 `pytest -q` · 린트 `ruff check .` · 타입 `mypy src` · 빌드 `python -m compileall src`
- 가장 작은 검사부터 돌린다. 종료코드는 `| tail`로 삼키지 말고 직접 확인한다

## 스킬 — 이미 가진 것을 먼저 본다

**계정 스킬 45종이 자동으로 붙어 있다.** 이 레포의 규칙과 짝인 것부터 쓴다 —
같은 일을 여기서 다시 쓰면 두 벌이 되고, 두 벌은 반드시 어긋난다.

| 계정 스킬 | 이 레포의 같은 규칙 |
|---|---|
| `mockup-iterate` | `/mockup`이 이걸 부른다. 절차 원본은 **스킬 쪽**이다 |
| `verification-before-completion` | 「한 번도 안 돌아간 코드는 검증된 코드가 아니다」 |
| `requesting-code-review` · `receiving-code-review` | `code_review.md` (AGENTS.md가 따르라고 지정) |
| `finishing-a-development-branch` | 아래 git 절 |
| `session-handoff` | 웹 세션이 문맥 압축으로 끊길 때 |
| `skill-creator` · `writing-skills` | 스킬을 쓰거나 고칠 때의 **규격** |

**레포 `skills/`는 자동으로 안 읽힌다.** Claude Code가 보는 자리는 `.claude/skills/`이고,
`skills/`에 있는 것은 **보관·공유용**이다 (2026-09-21 `ListSkills`로 확인).
`stock-deep-analysis`는 계정에도 동기화돼 있어 그쪽으로 돈다.

루틴이 부르는 스킬이 실재하는지는 `python3 tools/check_project_skills.py`가 센다.
「레포 뼈대」와 「계정 설치본」을 갈라 세므로, **뼈대만 있는 것은 아직 쓸 수 없다**는 뜻이다.

## 일하는 순서

1. 탐색 — 관련 파일을 먼저 읽는다. 처음 보는 영역이면 코드베이스에 질문부터 한다(git log·blame 포함)
2. 계획 — 여러 파일을 바꾸거나 판단이 걸린 작업은 **코드를 쓰기 전에 계획을 보여 주고** 확인받는다
3. 구현 — 작게 바꾼다
4. 검증 — 테스트, 화면이면 스크린샷을 찍어 목업과 나란히 비교(`/mockup`). 「한 번도 안 돌아간 코드는 검증된 코드가 아니다」
5. 커밋 직전 — **`git add -A` 먼저, 그다음 `tag scan --write`를 맨 마지막에** 돌린다
   - 스캔은 `git ls-files`로 파일을 센다. **추적 안 된 새 파일은 안 보인다** —
     add 전에 스캔하면 「새로 0」이라고 나오고, 커밋한 다음 돌리는 사람이 지문 차이를 맞는다
   - 원장이 파일 지문을 담으므로, 스캔 뒤에 한 글자라도 고치면 지문이 낡고
     CI 재현성 검사가 빨갛게 된다
   - 2026-09-21에 세 번 걸렸다 — 문서 고친 뒤 · 린트 고친 뒤 · add를 안 하고 스캔한 뒤

## 절대 규칙 (실제 사고에서 나온 것)

- **비밀값**: API 키·토큰은 GitHub Secrets에만 둔다. 코드·프롬프트·시트·커밋에 쓰지 않고, 사용자에게 붙여 달라고 하지 않는다
- **사람 소유 파일은 덮어쓰지 않는다**: `judgment_scores.csv` · `core_watch.csv` · `feedback_log.csv` · `panel_merged.csv` · `watchlist_priceonly.csv` · `deep_analysis_index.csv`(append-only, 사용자 승인 후에만). 제안은 다른 파일명으로 옆에 둔다
- **CSV 줄바꿈**: `*.csv`는 `-text`(CRLF 원문 유지). LF로 정규화하지 않는다(.gitattributes 참고)
- **날짜 리터럴 금지**: TODAY·NOW·AS_OF를 코드에 박지 않는다. 박아 둘 날짜는 무슨 날인지로 이름 짓는다(예: `SCORED_ON`)
- **추측 말고 대조**: 복원·수정한 코드는 남아 있는 산출물(정답지)과 값 단위로 대조해 같을 때만 「됐다」고 한다
- **종목 편입은 `tools/add_ticker.py` 한 명령으로만** (2026-09-26): 사용자가 티커를 말하면 이 명령을 돌린다 — 명단이 네 곳(0층 명단·수집 목록·관심종목 대장·도쿄 시세 목록·미채점 사유·바구니 씨앗)에 흩어져 있어 손으로 넣으면 반드시 한 곳이 빠진다(ISRG·7203이 그렇게 빠졌다). 미국 종목은 CIK·회사명·섹터를 **SEC 회사 검색으로 확인해** 인자로 준다(지어내지 않는다 — 못 찾으면 사용자에게 묻는다). 도쿄는 4자리 코드·영문명(·한글명·바구니). 본사 지역은 `ops/ledgers/issuer_hq_region.csv`에 같이 한 줄이 들어간다 — 미국 종목은 SEC 회사 검색의 소재지를 `--hq`로 준다(안 주면 「미정」으로 들어가고 지어내지 않는다). 이중 상장은 쌍의 대표 코드를 `--issuer`로(예: 8306 → MUFG). `--hq-status 대표확정`은 사용자가 값을 말한 때만 쓰고 `--hq-basis`에 그렇게 적는다. 그 뒤 사용자는 PowerShell에서 `.\tools\push_results.ps1` 한 번. 채점(judgment_scores.csv)은 사람의 일이라 별개.
- **사업질 초안은 `ops/analysis/quality/<T>.json`에만, 원문은 `ops/ir/`만** (2026-09-27 A9): 초안의 모든 근거는 숫자와 출처 문서를 가져야 한다(`tools/quality_drafts.py --build`가 검사 — 숫자 없는 근거는 NG). 초안은 점수가 아니다: 시트 「채점초안」에서 사람이 승인 체크+판정을 고른 것만 `--promote`로 `06/quality_approved.csv`에 들어가고, `judgment_scores.csv` 행 추가는 `--compose`(승인 위임)로만 — 기존 행은 절대 바꾸지 않는다. 세션·디바이스는 SEC/IR에 못 닿으므로 원문이 없으면 초안을 쓰지 않는다(지어내지 않는다).
- **GitHub 상태는 화면이 진실**: 로컬 클론에서 본 값으로 「Actions가 멈췄다」고 단정하지 않는다. 사용자가 GitHub 화면에서 확인해 준 것만 믿는다

## AI 게이트 — 읽기 전 · 내보내기 전에 원장에 묻는다 (2026-09-26)

라벨은 AI가 읽어야 쓸모가 있다. 판정은 `tagging/gate.py`, 명령은
`PYTHONPATH=src python3 -m multica_quant_ops.tagging.cli check <경로|asset_id…> [--for share]`.

- **언제 부르나** — ① 레포 밖 자료(Drive·메일·기기 파일)나 처음 보는 폴더를 **읽기 전에**
  ② 무엇이든 레포 **밖으로 내보내기 전에**(아티팩트 발행·메일·슬랙·팀 공유) `--for share`로.
  이 세션이 고치는 레포 코드를 여는 데는 부르지 않아도 된다
- **종료코드가 판정이다** — 0 허용 → 한다 · 1 주의 → **멈추고 사람에게 묻는다** ·
  2 차단 → 읽지도 내보내지도 않는다(회사 소속 · 기밀 · 이름에 차단 낱말)
- **내보내기는 공개만 허용이다.** 비공개는 「레포 안에만」이라는 뜻이다
- **세션은 `tag confirm`을 부르지 않는다.** 그 명령이 적은이를 「사람」으로 바꾼다 —
  세션이 부르면 기계가 사람 판단을 자칭하게 된다. 세션이 적는 의미는 씨앗 표로만, 적은이 「세션」으로.
  예외는 하나 — 사용자가 **대상과 값을 지정해** 실행하라고 한 때. 그때는 근거 끝에
  「(사용자가 … 지시, 세션이 실행)」을 붙여 누가 판단했고 누가 쳤는지 남긴다 (첫 사례 2026-09-26 공유 정본 페이지 민감도 공개)

## 결정함 — 세션이 제안 행을 쓸 때 (2026-10-09)

사람이 승인·기각·보류를 고르는 표다(`tools/decision_inbox.py` 머리 주석에 흐름이 있다). 세션이 **손으로** `ops/ledgers/decision_inbox_proposed_<날짜>.csv`에 행을 쓸 때는
같은 날 `ops/ledgers/decision_journal_ai_<날짜>.csv`에 그 행의 `ai_confidence`(1~5) · `ai_expected`(한 줄 120자) · `ai_basis`(근거 경로 포함)를 같이 쓰고
`--check-ai`를 통과시킨다. 사람 열 `confidence` · `expected`는 절대 쓰지 않는다 — 적중률은 사람 판단을 재는 것이다. `tools/self_diagnosis.py` ·
`tools/notify_signals.py`처럼 도구가 자동으로 쓰는 제안은 AI 의견을 지어내지 않으니 이 규칙의 대상 밖이다.
kind=편입 · 규칙 행에는 `ops/ledgers/decision_premortem_<날짜>.csv`에 「이 결정이 틀린다면 이유 3가지」(근거 경로가 든 한 줄 120자 이내)와 확인할 날을 붙이고 `--check-premortem`을 통과시킨다.

## git

**어디서 도는 세션인지에 따라 다르다.** 전에는 「push는 사용자가」 한 줄뿐이라
웹 세션이 자기 브랜치에도 못 미는 것으로 읽혔다(2026-09-21 정정).

- **웹/클라우드 세션**: 자기 `claude/…` 브랜치에 **커밋·push 한다** → PR로 main에 합친다.
  **main에 직접 push 금지.**
- **데스크톱 앱(Windows 로컬 클론)**: push는 **사용자가 PowerShell에서** 한다.
  순서는 (잠금이 남아 있으면 `.git/index.lock` 삭제) → add → commit → `git pull --rebase` → push
- 원격 main은 Actions가 매일 시세를 커밋하므로 push 전에 항상 `pull --rebase`

## 실행 환경별 차이

- **데스크톱 앱(Windows)**: 로컬 클론 `C:\Users\shin.buheon\projects\multica-quant-ops`. `fundamentals_pipeline/`의 55개 파일은 `/home/claude` 절대경로를 박고 있어 그대로는 안 돈다
- **웹/클라우드 세션**: GitHub에서 새로 클론한 리눅스 컨테이너다. 이 파일도 **push된 것만** 보인다. yfinance·SEC(data.sec.gov)는 프록시로 막혀 있어 수집은 Actions로 돌린다
- **스크린샷**: Python Playwright가 있으면 그것, 없으면 Chromium 명령줄(`--headless=new --screenshot`)로 찍는다. 둘 다 없으면 멈추고 알린다
