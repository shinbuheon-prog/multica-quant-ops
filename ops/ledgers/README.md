# ops/ledgers — 다시 만들 수 없는 파일의 사본

2026-09-18 신설. 이 폴더는 **백업이지 원본이 아니다.** 파이프라인은 여기를 읽지 않는다.

> **다만 이 폴더에는 두 종류가 섞여 있다.** 위 문장은 기기 대장의 *사본*에 대한 것이다.
> 가르는 기준은 하나다 — **`MANIFEST.csv`에 행이 있으면 사본(기기가 원본), 없으면 원본.**
>
> **원본 목록**: `MANIFEST.csv` · `README.md` · `asset_meanings.seed.json` · `assets.jsonl` · `tag_vocab.json` · `routines.백오피스제안.json` · `routines.축보강제안.json` · `routines.pipeline-run증거제안_20260929.json` · `routines.기록없는이유제안_20260929.json` · `deep_analysis_index_proposed_20260929.csv` · `decision_inbox_proposed_20261008.csv` · `decision_inbox_proposed_20261009.csv` · `decision_inbox_proposed_20261013.csv` · `decision_inbox_proposed_20261014.csv` · `routines.ark-refresh허용7_결정반영_20261013.json` · `decision_journal_ai_20261009.csv` · `decision_premortem_20261009.csv` · `routines.deep-analysis허용제안_20261008.json` · `kill_rules.AAPL-K1제안_20261008.json` · `kill_rules.B3제안_20261009.json` · `health_rubric.v2.1제안_20261008.json` · `health_rubric.v2.1.candidate.json` · `constraints_staleness.json` · `unscored_reasons.json` · `panel_merged_ISRG제안_20260926.csv` · `protected_files.json` · `orchestration.json` · `manual_time_log.csv` · `doc_lost.proposal_s9s.json` · `panel_merged.proposed_ntsk_xom.csv` · `panel_merged.proposed_ntsk_xom.md` · `news_sources.csv` · `condition_defaults.제안_20261010.json` · `vp_mirror.json` · `routines.기록없음제안_20261012.json` · `kill_rules.B3제안2_20261012.json` · `routines.ark-refresh허용제안_20261012.json` · `routines.external-jobs안A제안_20261012.json` · `routines.external-jobs안B제안_20261012.json` · `external_runs.예약교체제안_20261012.json` · `condition_defaults.제안_20261012.json` · `kill_rules.B3제안2_결정반영_20261012.json` · `routines.external-jobs제안_20261012.json` · `pipeline_lost_steps.proposed_20261013.json` · `av_budget.json` · `issuer_hq_region.csv` · `valuation_lines.json` · `valuation_lines.섹터제안_20261014.json` · `night_queue.json` · `core_watch_proposed_20261015.csv` · `defect_ledger.제안_20261015.json` · `decision_inbox_proposed_20261101.csv` · `yahoo_symbol_overrides.json` · `decision_inbox_proposed_20261105.csv` · `decision_inbox_proposed_20261106.csv` · `decision_inbox_proposed_20261110.csv` · `decision_inbox_proposed_20261112.csv` · `decision_inbox_proposed_20261113.csv` · `decision_inbox_proposed_20261120.csv` · `decision_inbox_proposed_20261127.csv` · `theme_era_slides.json` · `theme_era_stocks.csv`
>
> 나머지는 전부 사본이다. (목록을 한 줄에 두는 이유 — 시험이 이 줄만 읽어 실물과 맞댄다.
> 문장 안에 흩어 두면 뽑는 쪽이 옆 문단까지 긁어 온다. 실제로 그랬다.)
>
> **★ 2026-09-21 밤 — `judgment_scores.csv`가 사본에서 원본으로 넘어왔다.**
> 기기에서 백업이 돌며 MANIFEST를 다시 찍었고, 이 파일의 행이 빠졌다. 3ed551f가
> 「기기에서 돌리면 그 행들은 `irreplaceable()`이 빼면서 사라진다」고 예고한 그대로다 —
> main이 채점 드라이버 8벌을 복구해 이 파일이 `생산자유실`에서 **`재생성가능`**으로
> 바뀌었기 때문이다.
>
> 분류는 「만드는 스크립트가 있는가」를 묻는데, 백업이 물어야 하는 것은 **「잃으면
> 되찾을 수 있는가」**다. 그 스크립트가 다시 만들 수 있는 것은 **틀**이지 **사람이 매긴
> 점수**가 아니다. 이 레포에서 가장 되살릴 수 없는 파일이고(사라졌을 때 층 검사가
> 452에서 170으로 떨어졌다), 그 사고가 이 원장 체계를 만든 계기였다.
>
> **고쳤다 (같은 날 밤).** `tools/ledger_backup.py`의 `ALWAYS`에 CLAUDE.md 「절대 규칙」의
> 사람 소유 6개를 전부 올렸다 — `layer_graph.json`·`run_baseline.json`이 「재생성가능이라도
> 반드시 담는다」로 들어가 있던 바로 그 자리다. 분류가 무엇으로 바뀌든 담긴다.
> 두 대장이 갈라지면 `tests/test_ledger_backup_guard.py`가 깨진다.
>
> **기기에서 한 번 돌려야 되살아난다** — `git pull` 뒤 `ops\backup-ledgers.ps1`.
> MANIFEST는 기기가 찍는 것이라 여기서 행을 손으로 넣지 않는다. 그게 바로 이 폴더가
> 막으려는 「사본을 레포에서 고치는」 일이다.

> **★ 2026-10-13 — `av_budget.json`이 원본으로 들어왔다(어닝 브리프 · Alpha Vantage 실적 수집 예산).** `tools/collect_earnings.py`가 읽는 엔드포인트별 주간 상한(EARNINGS_CALENDAR 주 1회 · EARNINGS 종목당 분기 1회 · 전체 주 15회)과 수집기가 덧붙이는 「사용_기록」(호출 · 건너뜀(예산) · 실패)이 들어 있다. **하루 25회는 여기 적지 않는다** — 사본인 `budgets.json`의 `alpha-vantage-daily` 항목을 「일일_한도.참조」로 가리키고 수집기가 거기서 읽는다(같은 숫자를 두 곳에 두지 않는다). 하루 사용량도 시세 수집과 같은 카운터 `ops/prices/alphavantage_usage.json`에 더한다. `budgets.json`의 「코드_위치」에 이 수집기를 올리는 것은 기기 원본(06)에서 사람이 한다 — 사본을 레포에서 고치지 않는다. **같은 날 S3 — 「거시_월간」 블록이 붙었다**(`tools/collect_macro.py` · `.github/workflows/collect-macro.yml`): TREASURY_YIELD · FEDERAL_FUNDS_RATE · CPI · UNEMPLOYMENT 엔드포인트별 월 1회, 전체 월 4회와 그 블록만의 「사용_기록」. 실적의 「주_상한」 · 「사용_기록」과 섞지 않는 이유는 토요일(거시) · 일요일(실적)이 같은 ISO 주라 실적 몫을 깎기 때문이다. 하루 한도 · 하루 사용량은 위와 같은 참조 · 같은 카운터를 쓴다. 산출물 `ops/macro/regime_<YYYY-MM>.json`은 이 폴더 밖이다.
>
> **★ 2026-10-12 밤 — `score_history.csv`가 사본으로 들어왔다(NG 입력 회수 · 기기 06 → 레포).** 9w층이 회차 간 점수 변화가 있을 때만 덧붙이는 누적 이력이고, 「비고」 칸은 사람이 적는다(지금은 2026-09-07 수기 3행). **정본은 기기 `06_데이터·대장/score_history.csv`**이고 MANIFEST에 행이 있다 — `backup-ledgers.ps1`(`ledger_backup.py --pull`)이 06 → 레포로 담는다(`ALWAYS`에 올렸다: 만드는 층이 살아 있어 「재생성가능」이지만 비고 행은 다시 안 생긴다). 9ab층(was-i-right)이 이 자리를 찾는다. 레포에서 직접 고치지 않는다. `sync_repo_copies.py`의 쌍 목록(PAIR_NAMES)에는 넣지 않았다.
>
> **★ 2026-10-12 밤 — 관심종목 심층분석 입력 16개가 사본으로 들어왔다.** 정본 `06_데이터·대장/detail_inputs/researched/*.json` → 레포 `ops/detail_inputs/researched/`. MANIFEST의 `file` 칸이 06 기준 상대 경로(`detail_inputs/researched/<코드>.json`)인 16행이 그것이다(`ledger_backup.py`의 `TREES`). 안내는 `ops/detail_inputs/README.md`.
>
> **★ 2026-09-29 — 대장 여섯이 원본으로 들어왔다(A9 push_results 커밋 · P0).** `candidate_rules.json`(투자대기 정책) · `quality_rubric.json`(사업질 눈금) · `verdict_rules.json`(판정 구간) · `quality_approved.csv`(사업질 승인값, append-only) · `protected_files.json`(사람 소유 목록 — 보호 훅이 읽는다)과 `orchestration.json`(오케스트레이션 정책 — 상한·킬 스위치·`no_trading`. 훅이 세션의 생성을 막아 처음에는 `orchestration_proposed_20260929.json`으로 옆에 두었고, 2026-09-29 사람이 PC에서 `git mv`로 이 이름으로 옮겼다(dc23897). 사람 소유 — 보호 목록에 있다)은 MANIFEST에 행이 없으니 이 README의 기준으로 원본이다. 앞의 넷은 06_데이터·대장에도 있어 push_results.ps1이 복사해 온다 — 2026-09-29부터 레포 쪽이 더 새로 고쳐졌으면 덮지 않고 멈춘다.
>
> **★ 2026-09-29 — 기기 백업이 대장 15개를 MANIFEST에 올렸다 → 이 15개는 이제 사본이다(원본은 기기 `06_데이터·대장`).** `candidate_rules.json` · `doc_lost.json` · `health_rubric.json` · `ir_sources.csv` · `judgment_scores.csv` · `kill_rules.json` · `pipeline_lost_steps.json` · `quality_approved.csv` · `quality_rubric.json` · `run_shrink_reasons.json` · `signal_rules.json` · `universe_members.csv` · `verdict_rules.json` · `watchlist_priceonly.csv` · `ytd_open_items.json`. 그 전에는 MANIFEST에 행이 없어 이 문서가 원본으로 적었지만, 기기 폴더에 같은 이름의 파일이 있어 백업이 행을 만들었다. 내용은 레포와 같았고(바뀐 파일 없음), 분류만 바뀐다 — 「MANIFEST에 행이 있으면 사본, 없으면 원본」이라는 위 기준 그대로다. 그래서 이 15개도 레포 쪽에서 직접 고치지 않는다(`push_results.ps1`이 06에서 복사해 오고, 레포가 더 새로 고쳐졌으면 멈춘다).
>
> **★ 2026-09-29 — 이 폴더에 없는 사람 소유 파일이 있다(의도한 것이다).** `feedback_log.csv`(종목별 의견 누적 · append-only · 사람 소유)는 `s9b_feedback.py` · `s9aj_judgment_scorecard.py` · `run-pipeline.yml`이 쓰는데도 **레포에 없고 기기 `06_데이터·대장`에만 있다.** 레포에 사본을 둘지는 사용자가 정할 일이다(정하기 전에는 세션이 만들지 않는다 — 사람 소유 목록에 있다). `positions_export.csv` · `kb_house_view.csv` · `gas_run_log.csv`는 보유 포지션·KB·실행 로그라서 **일부러 레포에 넣지 않았다**(3303ef6).
>
> **★ 2026-09-27 — 대장 셋이 원본으로 들어왔다(Cowork A7·A8 커밋 5be8d6f · d9ee060 등).** `kill_rules.json`(킬기준 규칙) · `signal_rules.json`(관심신호 정책) · `ir_sources.csv`(도쿄·서울 IR 페이지 주소)는 MANIFEST에 행이 없으니 이 README의 기준으로 원본이다. 셋 다 머리글이 「사람 소유」라고 적는다.
>
> **★ 2026-09-26 밤 — 대장 다섯이 원본으로 들어왔다(Cowork A0·A6 커밋 80b413c · d5b34e0 · c2a5d01).** `universe_members.csv`(0층 명단 한 곳) · `unscored_reasons.json`(미채점 사유) · `watchlist_priceonly.csv`(관심종목 대장 사본 — 사람 소유) · `panel_merged_ISRG제안_20260926.csv`(제안 파일) · `health_rubric.json`(건전성 v2 정책값)은 MANIFEST에 행이 없으니 이 README의 기준으로 원본이다. 기기 06_데이터·대장이 원본인 것도 있어(`tools/push_results.ps1`이 먼저 복사해 온다) MANIFEST에 행을 줄지는 기기 쪽에서 정한다.
>
> **★ 2026-09-26 — 대장 넷과 `.rej` 하나가 원본으로 들어왔다(Cowork 커밋 5906c04).** `doc_lost.json` · `pipeline_lost_steps.json` · `run_shrink_reasons.json` · `ytd_open_items.json`은 MANIFEST에 행이 없으니 이 README의 기준으로 원본이다(파이프라인 층이 작업 공간에서 읽는다). `온톨로지.md.rej`(패치가 거부된 조각 702줄)는 같은 날 지웠다 — 7개 hunk의 「적용 후 모습」이 `온톨로지.md` 본문에 전부 그대로 있어(추가 361줄 모두 있음 · 삭제 165줄 모두 없음) 그 파일에만 남은 내용이 없었다. git 이력에는 남는다.
>
> **★ 2026-09-23 — `constraints_staleness.json`이 원본으로 들어왔다.**
> `tools/check_constraints_ledger.py --write`가 만드는 생성물이고 기기에는 없다(MANIFEST에
> 행이 없으니 이 README의 기준으로 원본이다). 하필 이 폴더에 두는 이유는 **9ae층이 읽어야
> 하기 때문**이다 — `bootstrap_workspace.py`가 `ops/ledgers/*`를 `/home/claude/`로 평평하게
> 넣으므로, 여기 있으면 루틴 하나(`constraints-refresh`)가 `queue_open` 방식으로 그 건수를
> 읽어 아침 알림에 「할 일 있음」으로 낸다. 새 배관을 만들지 않으려고 자리를 맞춘 것이다.
> `assets.jsonl`과 같은 종류다 — 사람이 적는 것이 아니라 검사가 찍는 것이고, 손으로 고치면
> 다음 `--write`가 되돌린다.
> **2026-10-09부터 주간 파이프라인이 커밋할 때마다 다시 만든다**(`run-pipeline.yml` ·
> `--refresh-on`). 장기 시세가 그 파이프라인에서 자라게 되자 손으로 다시 만들던 목록이 바로 낡아
> 이미 해소된 줄이 남았고, 시험이 main에서 빨개졌다. 줄이 그대로면 날짜도 그대로 둔다.

> 2026-09-21까지 이 자리에 `terms.json`·`decision_roles.json`·`sla.json`이 원본으로
> 적혀 있었는데 **셋 다 MANIFEST에 행이 있다.** 이 README 자신의 기준으로 사본이고,
> 백업이 덮는 파일들이다. 손으로 적은 목록이 낡은 것이라, 이제
> `tests/test_ledgers_readme.py`가 이 목록을 실물과 대조한다.

### 사본은 레포 쪽에서 고치지 않는다

고치면 **다음 백업이 되돌린다.** 2026-09-13 `bad4b04`에서 `온톨로지.md` 421줄(절 7개)이
그렇게 사라진 채 커밋됐고, 커밋 메시지에도 실행 화면에도 그 사실이 없었다
(`docs/복구_온톨로지_사라진절_20260913.md`).

2026-09-21부터 `tools/ledger_backup.py`가 그 경우를 **거부한다.** 직전 MANIFEST의
`sha256`과 지금 레포 사본·기기 원본을 맞대어, 레포 쪽에서 고친 흔적이 있으면 덮지 않고
이름을 대고 멈춘다. `--force`로만 덮이고, 그때도 무엇을 버렸는지 찍는다.

사본에 적을 내용이 생기면 **기기 원본에 적는다.** 레포가 원본인 글은 `docs/`에 둔다 —
태그 설계 근거를 `docs/TAG_ARCHITECTURE.md`로 옮긴 것이 그 예다.

## 왜 있나

같은 날 클라우드 컨테이너가 두 번 초기화됐다. 코드는 배포본과 감사 번들에서 되찾았고
원천 데이터는 GitHub Actions로 다시 받아 왔지만, **사람이 원문을 읽고 판단해 적어 넣은
파일은 되찾을 방법이 없었다.** 어떤 수집기도 그걸 다시 만들어 주지 않는다.

그래서 「되살릴 수 없는 것」만 골라 레포에 고정한다. 레포는 GitHub에도 있고 기기에도
있으니, 컨테이너가 또 초기화돼도 이 파일들은 살아남는다.

## 무엇을 담는가 — 손으로 고른 목록이 아니다

`tools/ledger_backup.py`가 `layer_graph.json`(94개 층의 읽기·쓰기)과
「그 층이 지금 레포에 실제로 있는가」를 겹쳐 셋으로 가른다.

| 분류 | 뜻 | 백업 |
|---|---|---|
| 고아입력 | 어느 층도 만들지 않는다. 사람이 넣었거나 밖에서 받아 왔다 | ○ |
| 생산자유실 | 만들던 층이 지금 없다. 지우면 끝이다 | ○ |
| 그래프밖 | 대장 폴더에 있는데 그래프가 이름조차 모른다 (스킬이 직접 적는 파일 등) | ○ |
| 재생성가능 | 만드는 층이 살아 있다. 다시 돌리면 나온다 | ✕ |

손으로 적은 목록은 낡는다. 층을 하나 복원하면 그 파일은 **저절로** 백업 대상에서
빠지고, 층이 하나 사라지면 저절로 올라온다. 목록을 고치는 게 아니라 그래프가 답을 바꾼다.

코드로 이미 레포에 있는 파일(`run_pipeline.sh`·`Code.gs` 등)은 「레포보유」로 적기만 하고
복사하지 않는다 — 같은 내용이 두 경로에 있으면 반드시 어긋난다.

## 쓰는 법

```powershell
# 점검만 — 레포에 아직 없는 대체불가 파일을 센다
python tools\ledger_backup.py --check --from "$HOME\Desktop\AI투자시스템"

# 갱신 — 복사하고 MANIFEST.csv를 다시 쓴다
powershell -File ops\backup-ledgers.ps1
```

`MANIFEST.csv`에는 파일마다 분류·읽는 층 수·만들던 층·레포 내 경로·크기·sha256·원본 수정시각(`src_mtime`, Asia/Seoul)·수집일이
적힌다. **원본을 찾지 못한 행도 지우지 않고 남긴다** — 무엇을 잃었는지가 기록이다.

### 중단 메시지를 받았을 때

`backup-ledgers.ps1`이 「멈춥니다 — 레포 사본 N개가 마지막 백업 뒤 레포에서 고쳐졌습니다」를 내고
종료코드 2로 끝났다면, 레포 사본의 sha256이 MANIFEST 기록과 다르다는 뜻이다(레포에서 직접 고친 흔적).
아무것도 복사하지 않았고 MANIFEST도 그대로다. 사람이 할 일은 세 줄이다.

1. 화면에 찍힌 `git diff --no-index "<원본>" "<사본>"`으로 **레포에만 있는 줄**을 확인한다.
2. 그 줄을 **기기 원본에 먼저 옮겨 적는다** — 레포 사본은 건드리지 않는다.
3. `backup-ledgers.ps1`을 **다시 실행**한다 — 원본과 사본이 같아지면 조용히 통과하고 지문을 다시 맞춘다.

원본 쪽에도 새 변경이 있어(둘 다 바뀜) 옮긴 뒤에도 다시 멈추면, 비교 명령으로 레포 줄이 원본에
다 들어갔는지 확인한 다음에만 `-Force`로 돌린다. `-Force`는 레포 쪽 수정을 버린다.
판정은 `tools/ledger_guard.py` 한 곳, 시험은 `tests/test_ledger_guard.py`(네 경우).

## 지금 상태 (2026-09-18)

대체불가 89개 중 **28개 확보 · 5개는 레포가 코드로 보유 · 56개는 원본이 이미 없다.**
없는 56개는 대부분 사라진 층이 만들던 중간 산출물(밸류에이션 20종목 detail, 채점 8벌,
대시보드 섹션 조각 8개)이라 그 층을 다시 지어야 돌아온다.
