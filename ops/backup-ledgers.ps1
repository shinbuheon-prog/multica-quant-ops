# 이 파일은 **UTF-8 BOM**으로 저장한다 — PowerShell 5.1이 BOM 없는 UTF-8을 ANSI로 읽어
#   한글이 깨지기 때문이다. 여기 한글은 주석만이 아니라 **경로**다 (Desktop\AI투자시스템, 06_데이터·대장) —
#   깨지면 되살릴 수 없는 파일을 지키는 이 스크립트가 엉뚱한 폴더를 본다. tests/test_ops_script_encoding.py가 강제한다.

# 되살릴 수 없는 파일을 레포로 옮겨 담는다. 주 1회, 또는 채점·판단을 손으로 고친 날에 돌린다.
# 커밋은 하지 않는다 — 무엇을 담을지는 사람이 보고 정한다.
#
# ★ 2026-10-08 D-2 — push_results의 「레포 사본 갱신」(06 → ops/ledgers 쌍 검사)을 붙였다(백업 앞에서 부른다).
#   push_results가 사람 손이라 매주 안 돌면, 06에서 고친 사람 소유 입력이 레포에 안 올라가
#   목요일 Actions가 낡은 입력으로 돈다. 이제 주간 명령은 이것 하나다 — 끝나면 push만 사람이 한다.
#   판정은 tools\sync_repo_copies.py 한 곳(push_results도 같은 것을 부른다). 06은 읽기만 한다.
#
# ★ 2026-10-12 — 레포에서 직접 고친 사본을 덮지 않고 **멈춘다** (종료코드 2).
#   09-13 온톨로지 · 09-21 루틴 · 09-26 결함 대장 13건이 모두 「나중에 쓴 쪽이 앞 변경을 덮은」 사고였다.
#   판정은 tools\ledger_guard.py 한 곳(MANIFEST의 sha256 · src_mtime = 지난 백업이 담은 원본).
#   멈추면 화면의 「사람이 할 일」 세 줄대로 한 뒤 다시 돌린다. -Force는 레포 쪽 수정을 버린다.
param(
  [string]$Desk = "$env:USERPROFILE\Desktop\AI투자시스템",
  [switch]$Force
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

  # push_results의 「레포 사본 갱신」을 **백업보다 먼저** 부른다 (2026-10-08 리뷰 지적으로 순서를 바꿈).
  #   판정의 기준은 MANIFEST 지문 = 「지난 백업이 담은 바이트」다. 백업을 먼저 돌리면 --pull이 그 지문을
  #   06이 아닌 원본(Downloads 등 가장 최근 같은 이름)으로 다시 써 버려, 레포 쪽 수정을 06 옛판으로 덮을 수 있었다(재현함).
  #   충돌이면 아무것도 복사하지 않고, 아래 백업은 자기 가드로 그대로 돈다 — 스크립트를 죽이지 않고 알리기만 한다.
  python tools\sync_repo_copies.py --desk "$Desk\06_데이터·대장"
  $syncRc = $LASTEXITCODE
  Write-Host ""

  $backupArgs = @('--from', "$Desk", '--from', "$env:USERPROFILE\Downloads",
                  '--ledger-dir', "$Desk\06_데이터·대장")
  if ($Force) { $backupArgs += '--force' }
  python tools\ledger_backup.py --pull @backupArgs
  $backupRc = $LASTEXITCODE
  if ($backupRc -eq 2) {
    # 레포 사본이 마지막 백업 뒤 레포에서 고쳐졌다 — 아무것도 복사하지 않았다. 위 화면의 경로·비교 명령을 본다.
    Write-Host ""
    Write-Host "백업을 멈췄습니다 (종료코드 2) — 레포에만 있는 줄을 기기 원본에 먼저 옮긴 뒤 다시 실행하십시오." -ForegroundColor Yellow
    Write-Host "  레포 쪽 수정을 버려도 되는 것이 확실할 때만:  .\ops\backup-ledgers.ps1 -Force" -ForegroundColor Yellow
    exit 2
  }

  Write-Host ""
  Write-Host "달라진 것:" -ForegroundColor Cyan
  git status --short ops/ledgers
  Write-Host ""
  if ($syncRc -ne 0) {
    Write-Host "레포 사본 갱신이 멈췄습니다 — 위 충돌을 고른 뒤 이 스크립트를 다시 돌리십시오." -ForegroundColor Yellow
  }
  Write-Host "레포에 올리는 것(git push)은 사람이 합니다:" -ForegroundColor Cyan
  Write-Host "  · 대장 스냅샷:   git add ops/ledgers && git commit -m ""ledgers: 대장 스냅샷 $(Get-Date -Format yyyy-MM-dd)"" && git pull --rebase && git push"
  Write-Host "  · 결과·사본까지: .\tools\push_results.ps1   (사본은 방금 맞췄으므로 add·commit·pull --rebase·push만 한다)"
} finally { Pop-Location }
