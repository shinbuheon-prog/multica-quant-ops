# ops/detail_inputs — 관심종목 심층분석 입력 (기기 06의 사본)

2026-10-12 신설. `researched/<코드>.json` 16개는 기기 `06_데이터·대장/detail_inputs/researched/`가 **정본**이고 이 폴더는 그 사본이다.
레포에서 직접 고치지 않는다 — 고칠 것은 06에서 고친다. 06 → 레포 복사는 `ops\backup-ledgers.ps1`(`ledger_backup.py`의 `TREES`)이 맡고, MANIFEST에 16행(`detail_inputs/researched/<코드>.json`)이 있다. 09-11판 대시보드 DETAIL에서 되살린 값
(`restored_from`)이고 종목별 조사일은 `ops/ledgers/watchlist_researched_manifest.json`에 적혀 있다.

- 읽는 곳: `fundamentals_pipeline/s9g_ticker_detail.py` — 매니페스트의 `detail_file`(`detail_inputs/researched/<코드>.json`)을
  `/home/claude/<detail_file>`로 연다.
- 작업 공간에 오는 법: `tools/bootstrap_workspace.py`의 `RENAMED_DIRS`가 `ops/detail_inputs/researched` →
  `/home/claude/detail_inputs/researched`로 이름을 바꿔 놓는다(`ops/ledgers`처럼 평평하게 펴면 9g가 못 찾는다).
- 기기 실행은 `detail_inputs/`(06)가 먼저 이기므로 기기 결과는 달라지지 않는다.
- 파일 16개는 매니페스트 16항목과 이름이 일치한다(009540 · 010140 · 012450 · 022100 · 090360 · 2802 · 307950 · 4004 · 5801 · 5802 ·
  6268 · 6324 · 6503 · 6674 · 6762 · ARQQ). 06에서 새 종목이 늘면 backup-ledgers가 같은 이름으로 여기에 담는다(매니페스트 사본 `watchlist_researched_manifest.json`은 별도 — 사람이 맞춘다).
