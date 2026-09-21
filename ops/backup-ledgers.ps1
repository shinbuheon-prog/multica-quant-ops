# 이 파일은 **UTF-8 BOM**으로 저장한다 — PowerShell 5.1이 BOM 없는 UTF-8을 ANSI로 읽어
#   한글이 깨지기 때문이다. 여기 한글은 주석만이 아니라 **경로**다 (Desktop\AI투자시스템, 06_데이터·대장) —
#   깨지면 되살릴 수 없는 파일을 지키는 이 스크립트가 엉뚱한 폴더를 본다. tests/test_ops_script_encoding.py가 강제한다.

# 되살릴 수 없는 파일을 레포로 옮겨 담는다. 주 1회, 또는 채점·판단을 손으로 고친 날에 돌린다.
# 커밋은 하지 않는다 — 무엇을 담을지는 사람이 보고 정한다.
param(
  [string]$Desk = "$env:USERPROFILE\Desktop\AI투자시스템"
)
$ErrorActionPreference = 'Stop'

# ★ 맨 앞에 「지금 서 있는 커밋」을 찍는다 (2026-09-21 신설)
#   그날 기기에서 ledger_backup.py --check 가 「되살릴 수 없는 파일 77개」를 냈다.
#   틀린 값은 아니었다 — 다만 그 체크아웃이 뒤처져 있어서, 같은 시각 레포에서 재면
#   72개였다(스크립트 152개 vs 168개). 화면 어디에도 **어느 시점을 잰 것인지**가 없어서
#   커밋을 대조하기 전에는 아무도 알 수 없었다. 그래서 숫자보다 먼저 기준점을 찍는다.
#
#   git fetch 는 하지 않는다. 네트워크에 기대면 오프라인에서 죽고, 이 스크립트는
#   $ErrorActionPreference='Stop' 이라 그 자리에서 통째로 멈춘다. 「origin보다 몇 커밋
#   뒤」도 fetch 없이는 그 값 자체가 낡으므로 안 찍는다 — 낡은 숫자를 하나 더 만들 뿐이다.
#
#   이 함수는 param() **아래**에 둔다. param 은 스크립트의 첫 실행문이어야 하고,
#   함수 정의도 실행문이라 위에 두면 PowerShell이 거부한다.
function Write-RepoStamp([string]$repo) {
  $branch = (git -C $repo rev-parse --abbrev-ref HEAD 2>$null)
  if (-not $branch) {
    Write-Host "레포 $repo  ·  git 정보를 읽지 못했습니다" -ForegroundColor DarkGray
    Write-Host ""
    return
  }
  # 형식 문자열에 공백을 넣지 않는다 — PowerShell 5.1이 네이티브 명령에 인자를 넘길 때
  # 공백이 든 토큰의 따옴표 처리가 상황마다 갈린다. 두 번 부르면 그 위험이 아예 없다.
  $head  = (git -C $repo log -1 --format="%h" 2>$null)
  $when  = (git -C $repo log -1 --format="%ad" --date=short 2>$null)
  $dirty = @(git -C $repo status --porcelain 2>$null).Count
  Write-Host "레포 $repo" -ForegroundColor DarkGray
  Write-Host "  $branch  ·  $head $when  ·  커밋 안 된 변경 $dirty개" -ForegroundColor DarkGray
  Write-Host "  아래 숫자는 이 커밋 기준입니다. 최신인지 보려면  git fetch; git status" -ForegroundColor DarkGray
  Write-Host ""
}
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
  Write-RepoStamp $repo

  python tools\ledger_backup.py --pull `
    --from "$Desk" --from "$env:USERPROFILE\Downloads" `
    --ledger-dir "$Desk\06_데이터·대장"
  Write-Host ""
  Write-Host "달라진 것:" -ForegroundColor Cyan
  git status --short ops/ledgers
  Write-Host ""
  Write-Host "담으려면:  git add ops/ledgers && git commit -m ""ledgers: 대장 스냅샷 $(Get-Date -Format yyyy-MM-dd)"" && git push"
} finally { Pop-Location }
