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
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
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
