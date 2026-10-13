# push_results.ps1 — 파이프라인 결과를 레포에 얹는다 (2026-09-26)
# 쓰는 법:  PowerShell에서  cd C:\Users\shin.buheon\projects\multica-quant-ops ; .\tools\push_results.ps1
# 하는 일:  결과 파일 두 개(+있으면 GAS 붙여넣기용)만 골라 add → 커밋 → 받아오기(rebase) → 밀기 → 로그 2줄.
#           다른 ?? 파일은 절대 안 넣는다. 잠금 파일이 남아 있으면 먼저 지운다.
$ErrorActionPreference = "Stop"
Set-Location "C:\Users\shin.buheon\projects\multica-quant-ops"
Remove-Item .git\index.lock -ErrorAction SilentlyContinue

# ★ 2026-09-29 — IR 원문 캐시(ops\ir_text\)를 로컬 체크아웃에 맞춘다. red-team이 gz를 못 열어 캐시를 Grep·Read로 본다.
#   화요일 IR 수집이 ops\ir\를 교체하면 캐시가 낡는다 — 사람이 따로 기억하지 않도록 여기서 푼다(멱등, 커밋되지 않는 폴더).
#   push가 끝난 **뒤에만** 부르고, 실패해도 push 결과에 영향이 없게 삼킨다(경고만). 정본은 ops\ir 이다.
function Update-IrText {
  try {
    python tools\ir_unpack.py
    if ($LASTEXITCODE -ne 0) { Write-Host "IR 캐시 갱신 실패(무시) — 수동: python tools\ir_unpack.py" -ForegroundColor Yellow }
  } catch {
    Write-Host "IR 캐시 갱신 실패(무시) — 수동: python tools\ir_unpack.py" -ForegroundColor Yellow
  }
}

$files = @(
  # 파이프라인 결과 (시트가 GitHub에서 받는 두 파일)
  "ops/fundamentals/sheet_export.csv",
  "ops/ledgers/watchlist_priceonly_export.csv",
  # 파이프라인 입력 — 사람 소유 파일의 레포 사본 (목요일 Actions가 정본을 만들려면 최신이어야 한다)
  # ★ 이 사본들은 아래에서 바탕화면 06_데이터·대장 원본을 먼저 복사해 온다 — 사람은 06만 고치면 된다.
  "ops/ledgers/judgment_scores.csv", "ops/ledgers/core_watch.csv",
  "ops/ledgers/deep_analysis_index.csv", "ops/ledgers/watchlist_priceonly.csv",
  "ops/ledgers/rebuild_queue_state.csv",   # 재빌드대기 처리 이력(사람 소유) — 없으면 러너가 처리한 건을 다시 띄운다
  "ops/ledgers/universe_members.csv",      # 유니버스 명단(사람 소유, 2026-09-26부터 0층이 이 파일을 읽는다)
  "ops/ledgers/unscored_reasons.json",     # 미채점 사유(편입 직후 종목이 여기 없으면 4층·9층이 멈춘다)
  "ops/ledgers/panel_merged.csv",          # 재무 패널(세션이 SEC 팩트에서 병합) — 없는 종목은 fin_* 공란
  "ops/ledgers/health_rubric.json",        # 건전성 v2 루브릭(정책값 한 곳 · 사람 소유)
  "ops/ledgers/kill_rules.json", "ops/ledgers/signal_rules.json",   # 킬기준 규칙 · 관심신호 정책(사람 소유)
  "ops/ledgers/decision_roles.json",       # 열 역할 대장(H/R/G)
  "ops/ledgers/ir_sources.csv",            # IR 페이지 주소(도쿄·서울, 사람 소유)
  "ops/ledgers/verdict_rules.json",        # 판정 규칙(점수 구간 · 사람 소유 · 비어 있는 판정만 채운다)
  "ops/ledgers/candidate_rules.json",      # 투자대기 정책(품질 게이트·진입 상태 · 사람 소유)
  "ops/ledgers/quality_rubric.json",       # 사업질 6축 눈금·등급 구간(시트 「채점초안」 색·메모의 기준 · 사람 소유)
  "ops/ledgers/quality_approved.csv",      # A9 사업질 승인값(시트 승인 → quality_drafts.py --promote · append-only · 사람 소유)
  "ops/quant/quality_drafts.csv",          # A9 사업질 초안 표(세션이 --build · 시트 「채점초안」이 읽는다)
  "ops/quant/candidates.csv",              # 투자대기 대기열(tools/candidates.py · 시트 「투자대기」 탭이 읽는다)
  "ops/quant/hist_multiples.csv",          # 자기 이력 대비 TTM P/S·P/E 백분위(tools/hist_multiples.py · 투자대기 「저평가(이력)」 원천)
  "ops/quant/analyst_consensus.csv",           # 애널리스트 컨센서스 목표주가 스냅샷(세션이 WebSearch로 수집 · candidates.py --consensus · GAS v5.20.4)
  "ops/quant/backtest_trials.csv",         # 백테스트 시도 원장(append-only · 기기에서 돌린 shannon_backtest 줄 · union 병합 — .gitattributes)
  # 종목 편입 자리 (tools/add_ticker.py 가 쓰는 곳)
  "ops/tickers.txt", "ops/tickers_jp.txt", "fundamentals_pipeline/baskets_seed.csv",
  # 가격전용 수집 목록 — add_ticker.PRICE_ONLY가 쓰는 파일 전부(2026-10-13: kr·hk·cn·us_po가 빠져 012330.KS가 main 수집 목록에서 빠졌다)
  "ops/tickers_kr.txt", "ops/tickers_hk.txt", "ops/tickers_cn.txt", "ops/tickers_us_po.txt",
  # 본사 지역 대장 — add_ticker.py가 종목마다 한 줄씩 쓰는 레포 전용 대장(06 원본 없음). 목록에 없으면 편입해도 푸시되지 않아 main에서 --check가 NG가 된다(2026-10-13)
  "ops/ledgers/issuer_hq_region.csv",
  # 밸류에이션 JSON (extract_manifest.py 산출 · 워크북은 레포 밖)
  "ops/valuation/valuation_manifest.json", "ops/valuation/valuation_freshness.json",
  "ops/valuation/price_keys.json", "ops/valuation/workbook_exclusions.json"
)
$files += Get-ChildItem gas -Filter "Code_v*.gs.txt" | ForEach-Object { "gas/" + $_.Name }
$files += Get-ChildItem ops/analysis/quality -Filter "*.json" -ErrorAction SilentlyContinue | ForEach-Object { "ops/analysis/quality/" + $_.Name }   # A9 초안 JSON

# 바탕화면 06_데이터·대장의 사람 소유 원본 → 레포 사본. 원본이 없으면 레포 사본을 그대로 둔다(지우지 않는다).
$desk = "$env:USERPROFILE\Desktop\AI투자시스템\06_데이터·대장"
# ★ 2026-09-29 P0 작업 4 — 쌍 검사. 09-28에 레포에서 고친 candidate_rules.json이 06 구버전으로 조용히 되돌아갔다
#   (무조건 Copy-Item -Force). 그래서 먼저 **전부 대 본 뒤** 복사하고, 레포 쪽 수정이 하나라도 있으면 멈춘다.
# ★ 2026-10-08 D-2 — 판정·목록을 tools\sync_repo_copies.py 한 곳으로 옮겼다. ops\backup-ledgers.ps1 도 끝에서
#   같은 도구를 부른다(같은 방향 복사 목록이 둘이던 것을 하나로 · 설계 6-3). MANIFEST 지문이 있으면 그것으로,
#   없으면 지금까지처럼 수정시각으로 가린다 — 판정 규칙은 그 파일 머리말.
python tools\sync_repo_copies.py --desk "$desk"
if ($LASTEXITCODE -ne 0) { exit 1 }
$files = $files | Where-Object { Test-Path $_ }

git add -- $files
# ★ 2026-09-27 — core.quotepath 때문에 한글 파일명이 "gas/Code_v5.19_\353\266…" 처럼 따옴표째 나오고, 그 따옴표가
#   아래 -m 인자를 끊어 "pathspec '·' did not match" 로 커밋이 실패했다(실측). 경로를 그대로 받도록 끈다.
$staged = git -c core.quotepath=off diff --cached --name-only
if (-not $staged) { Write-Host "바뀐 결과 파일이 없습니다 — 커밋할 것 없음."; Write-Host "  (받아오지 않았습니다 — 최신 IR 원문 캐시가 필요하면 git pull --rebase 후 python tools\ir_unpack.py)"; Update-IrText; exit 0 }
Write-Host "커밋할 파일:"; $staged | ForEach-Object { Write-Host "  $_" }

$stamp = Get-Date -Format "yyyy-MM-dd HH:mm"
$names = ($staged | ForEach-Object { Split-Path $_ -Leaf }) -join " · "
git commit -m "push_results $stamp — $names" | Out-Null

for ($i = 1; $i -le 3; $i++) {
  git pull --rebase --autostash
  if ($LASTEXITCODE -ne 0) { Write-Host "rebase 실패 — 사람이 봐야 합니다."; exit 1 }
  git push
  if ($LASTEXITCODE -eq 0) { break }
  Write-Host "push 거절 — 원격이 그사이 움직였습니다. 재시도 $i/3"; Start-Sleep 5
}
git log --oneline -2
Update-IrText
