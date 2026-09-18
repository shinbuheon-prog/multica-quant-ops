# 자산 라벨 원장을 다시 계산한다. 파일을 더하거나 지운 날, 또는 주 1회(목) 돌린다.
# 커밋은 하지 않는다 — 무엇을 담을지는 사람이 보고 정한다.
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
  $env:PYTHONPATH = "src"

  $scanArgs = @('scan')
  if (-not $Check) { $scanArgs += '--write' }

  Write-Host "[1/3] 훑기 — 추적 파일과 사라진 MANIFEST 이름" -ForegroundColor Cyan
  python -m multica_quant_ops.tagging.cli @scanArgs
  if ($LASTEXITCODE -ne 0) { throw "훑기 실패 (exit $LASTEXITCODE)" }

  $seedArgs = @()
  if (-not $Check) { $seedArgs += '--write' }
  if ($Force)      { $seedArgs += '--force' }

  Write-Host ""
  Write-Host "[2/3] 씨앗 — 근거 있는 의미를 붙인다" -ForegroundColor Cyan
  python tools\seed_asset_meanings.py @seedArgs
  if ($LASTEXITCODE -ne 0) { throw "씨앗 실패 (exit $LASTEXITCODE)" }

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
