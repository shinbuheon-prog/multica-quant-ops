# push_results.ps1 — 파이프라인 결과를 레포에 얹는다 (2026-09-26)
# 쓰는 법:  PowerShell에서  cd C:\Users\shin.buheon\projects\multica-quant-ops ; .\tools\push_results.ps1
# 하는 일:  결과 파일 두 개(+있으면 GAS 붙여넣기용)만 골라 add → 커밋 → 받아오기(rebase) → 밀기 → 로그 2줄.
#           다른 ?? 파일은 절대 안 넣는다. 잠금 파일이 남아 있으면 먼저 지운다.
$ErrorActionPreference = "Stop"
Set-Location "C:\Users\shin.buheon\projects\multica-quant-ops"
Remove-Item .git\index.lock -ErrorAction SilentlyContinue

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
  # 종목 편입 자리 (tools/add_ticker.py 가 쓰는 곳)
  "ops/tickers.txt", "ops/tickers_jp.txt", "fundamentals_pipeline/baskets_seed.csv",
  # 밸류에이션 JSON (extract_manifest.py 산출 · 워크북은 레포 밖)
  "ops/valuation/valuation_manifest.json", "ops/valuation/valuation_freshness.json",
  "ops/valuation/price_keys.json", "ops/valuation/workbook_exclusions.json"
)
$files += Get-ChildItem gas -Filter "Code_v*.gs.txt" | ForEach-Object { "gas/" + $_.Name }
$files += Get-ChildItem ops/analysis/quality -Filter "*.json" -ErrorAction SilentlyContinue | ForEach-Object { "ops/analysis/quality/" + $_.Name }   # A9 초안 JSON

# 바탕화면 06_데이터·대장의 사람 소유 원본 → 레포 사본. 원본이 없으면 레포 사본을 그대로 둔다(지우지 않는다).
$desk = "$env:USERPROFILE\Desktop\AI투자시스템\06_데이터·대장"
foreach ($n in @("judgment_scores.csv","core_watch.csv","deep_analysis_index.csv","watchlist_priceonly.csv",
                 "rebuild_queue_state.csv","universe_members.csv","unscored_reasons.json","panel_merged.csv","health_rubric.json","kill_rules.json","signal_rules.json","decision_roles.json","ir_sources.csv","quality_approved.csv","verdict_rules.json","quality_rubric.json","candidate_rules.json")) {
  $src = Join-Path $desk $n
  if (Test-Path $src) { Copy-Item $src ("ops/ledgers/" + $n) -Force }
}
$files = $files | Where-Object { Test-Path $_ }

git add -- $files
# ★ 2026-09-27 — core.quotepath 때문에 한글 파일명이 "gas/Code_v5.19_\353\266…" 처럼 따옴표째 나오고, 그 따옴표가
#   아래 -m 인자를 끊어 "pathspec '·' did not match" 로 커밋이 실패했다(실측). 경로를 그대로 받도록 끈다.
$staged = git -c core.quotepath=off diff --cached --name-only
if (-not $staged) { Write-Host "바뀐 결과 파일이 없습니다 — 커밋할 것 없음."; exit 0 }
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
