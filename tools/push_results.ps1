# push_results.ps1 — 파이프라인 결과를 레포에 얹는다 (2026-09-26)
# 쓰는 법:  PowerShell에서  cd C:\Users\shin.buheon\projects\multica-quant-ops ; .\tools\push_results.ps1
# 하는 일:  결과 파일 두 개(+있으면 GAS 붙여넣기용)만 골라 add → 커밋 → 받아오기(rebase) → 밀기 → 로그 2줄.
#           다른 ?? 파일은 절대 안 넣는다. 잠금 파일이 남아 있으면 먼저 지운다.
$ErrorActionPreference = "Stop"
Set-Location "C:\Users\shin.buheon\projects\multica-quant-ops"
Remove-Item .git\index.lock -ErrorAction SilentlyContinue

$files = @(
  "ops/fundamentals/sheet_export.csv",
  "ops/ledgers/watchlist_priceonly_export.csv"
)
$files += Get-ChildItem gas -Filter "Code_v*.gs.txt" | ForEach-Object { "gas/" + $_.Name }

git add -- $files
$staged = git diff --cached --name-only
if (-not $staged) { Write-Host "바뀐 결과 파일이 없습니다 — 커밋할 것 없음."; exit 0 }
Write-Host "커밋할 파일:"; $staged | ForEach-Object { Write-Host "  $_" }

$rows = (Get-Content "ops/fundamentals/sheet_export.csv" | Measure-Object -Line).Lines - 1
$stamp = Get-Date -Format "yyyy-MM-dd HH:mm"
git commit -m "pipeline 결과 $stamp · sheet_export ${rows}행" | Out-Null

for ($i = 1; $i -le 3; $i++) {
  git pull --rebase --autostash
  if ($LASTEXITCODE -ne 0) { Write-Host "rebase 실패 — 사람이 봐야 합니다."; exit 1 }
  git push
  if ($LASTEXITCODE -eq 0) { break }
  Write-Host "push 거절 — 원격이 그사이 움직였습니다. 재시도 $i/3"; Start-Sleep 5
}
git log --oneline -2
