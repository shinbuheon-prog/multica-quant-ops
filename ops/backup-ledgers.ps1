# 이 파일은 **UTF-8 BOM**으로 저장한다 — PowerShell 5.1이 BOM 없는 UTF-8을 ANSI로 읽어
#   한글이 깨지기 때문이다. 여기 한글은 주석만이 아니라 **경로**다 (Desktop\AI투자시스템, 06_데이터·대장) —
#   깨지면 되살릴 수 없는 파일을 지키는 이 스크립트가 엉뚱한 폴더를 본다. tests/test_ops_script_encoding.py가 강제한다.

# 되살릴 수 없는 파일을 레포로 옮겨 담는다. 주 1회, 또는 채점·판단을 손으로 고친 날에 돌린다.
# 커밋은 하지 않는다 — 무엇을 담을지는 사람이 보고 정한다.
param(
  [string]$Desk = "$env:USERPROFILE\Desktop\AI투자시스템"
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
  python tools\ledger_backup.py --pull `
    --from "$Desk" --from "$env:USERPROFILE\Downloads" `
    --ledger-dir "$Desk\06_데이터·대장"
  Write-Host ""
  Write-Host "달라진 것:" -ForegroundColor Cyan
  git status --short ops/ledgers
  Write-Host ""
  Write-Host "담으려면:  git add ops/ledgers && git commit -m ""ledgers: 대장 스냅샷 $(Get-Date -Format yyyy-MM-dd)"" && git push"
} finally { Pop-Location }
