# 이 파일은 **UTF-8 BOM**으로 저장한다 (2026-09-21).
#   Windows PowerShell 5.1은 BOM이 없으면 UTF-8을 ANSI(한국어 환경은 CP949)로 읽는다.
#   그러면 한글 주석·출력이 깨지고, 깨진 바이트가 파서까지 망가뜨린다 —
#   실제로 2026-09-21 기기에서 그렇게 났다. 한글을 넣는 .ps1은 BOM이 필수다.

# 자산 라벨 원장을 다시 계산한다. 파일을 더하거나 지운 날, 또는 주 1회(목) 돌린다.
# 커밋은 하지 않는다 — 무엇을 담을지는 사람이 보고 정한다.
#
# ★ 어디서 부르든 돈다 — 다만 **스크립트 경로는 맞아야 한다**
#   이 스크립트는 $PSScriptRoot로 레포를 찾아 그리로 옮겨 가므로 현재 폴더는 상관없다.
#   하지만 -File에 주는 경로가 상대 경로면 현재 폴더 기준으로 찾는다. 레포 밖에서 부르려면:
#
#     powershell -ExecutionPolicy Bypass -File C:\경로\multica-quant-ops\ops\tag-refresh.ps1
#
#   레포 안에서라면 그냥  .\ops\tag-refresh.ps1
#
# ★ venv 없이도 돈다 — 태그 쪽은 stdlib만 쓴다 (2026-09-18 확인: 서드파티 import 0건).
#   requirements-dev.txt의 pytest·ruff·mypy는 시험 도구라 이 스크립트에 필요 없다.
#
# ★ 기본값이 감싸는 CLI와 반대다 — 헷갈릴 자리라 적어 둔다
#   이 래퍼는 「루틴」이라 기본이 **반영**이고, CLI는 「도구」라 기본이 **점검**이다.
#   ops\backup-ledgers.ps1이 --pull을 기본으로 두는 것과 같은 자세다.
#   쓰지 않고 무엇이 달라지는지만 보려면 -Check.
#
# ★ -Force 는 사람이 적은 의미를 덮는다
#   씨앗 표를 고쳐 기존 의미를 갈아 끼울 때만 쓴다. 되살릴 수 없는 값이라 기본은 안 덮는다.
param(
  [switch]$Check,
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

  # bootstrap-session.ps1과 같은 방식 — 절대 경로라 cwd에 안 기댄다.
  $env:PYTHONPATH = Join-Path $repo "src"

  $scanArgs = @('scan')
  if (-not $Check) { $scanArgs += '--write' }

  Write-Host "[1/3] 훑기 — 추적 파일과 사라진 MANIFEST 이름" -ForegroundColor Cyan
  python -m multica_quant_ops.tagging.cli @scanArgs
  if ($LASTEXITCODE -ne 0) { throw "훑기 실패 - exit code $LASTEXITCODE" }

  $seedArgs = @()
  if (-not $Check) { $seedArgs += '--write' }
  if ($Force)      { $seedArgs += '--force' }

  Write-Host ""
  Write-Host "[2/3] 씨앗 — 근거 있는 의미를 붙인다" -ForegroundColor Cyan
  python tools\seed_asset_meanings.py @seedArgs
  if ($LASTEXITCODE -ne 0) { throw "씨앗 실패 - exit code $LASTEXITCODE" }

  Write-Host ""
  Write-Host "[3/3] 검사 — 어휘·짝·정의·경계·누락·기준선" -ForegroundColor Cyan
  python -m multica_quant_ops.tagging.cli verify
  $verifyNg = ($LASTEXITCODE -ne 0)

  Write-Host ""
  if ($Check) {
    Write-Host "점검만 했습니다. 아무것도 쓰지 않았습니다." -ForegroundColor Yellow
    Write-Host "반영하려면 -Check 없이 다시 돌리십시오."
  }
  else {
    Write-Host "달라진 것:" -ForegroundColor Cyan
    git status --short ops/ledgers ops/tag_floor.json
    Write-Host ""
    $today = Get-Date -Format yyyy-MM-dd
    Write-Host "담으려면:  git add ops/ledgers ops/tag_floor.json; git commit -m ""tag: 원장 갱신 $today""; git push"
  }

  if ($verifyNg) {
    Write-Host ""
    Write-Host "검사가 NG를 냈습니다 — 위 [3/3] 출력의 사유를 보십시오." -ForegroundColor Red
    Write-Host "기준선은 ops\tag_floor.json 입니다. 좋아졌다면 사람이 그 숫자를 내립니다."
  }
}
finally { Pop-Location }
