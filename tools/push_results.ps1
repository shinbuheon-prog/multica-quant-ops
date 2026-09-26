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
  "ops/ledgers/judgment_scores.csv", "ops/ledgers/core_watch.csv",
  "ops/ledgers/deep_analysis_index.csv", "ops/ledgers/watchlist_priceonly.csv",
  "ops/ledgers/rebuild_queue_state.csv",   # 재빌드대기 처리 이력(사람 소유) — 없으면 러너가 처리한 건을 다시 띄운다
  # 밸류에이션 JSON (extract_manifest.py 산출 · 워크북은 레포 밖)
  "ops/valuation/valuation_manifest.json", "ops/valuation/valuation_freshness.json",
  "ops/valuation/price_keys.json", "ops/valuation/workbook_exclusions.json"
)
$files += Get-ChildItem gas -Filter "Code_v*.gs.txt" | ForEach-Object { "gas/" + $_.Name }
$files = $files | Where-Object { Test-Path $_ }

git add -- $files
$staged = git diff --cached --name-only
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
