param(
  [switch]$Check
)
$ErrorActionPreference = 'Stop'

# 제안한 백오피스 루틴을 routines.json에 합친다.
#
# ★ 왜 이 일을 **기기에서** 하는가
#   routines.json은 MANIFEST에 행이 있는 **사본**이라 기기가 원본이다.
#   ops/ledgers/README.md가 「사본 파일은 레포 쪽에서 고치지 않는다」고 적어 두었고,
#   2026-09-13에 그 규칙을 어겨 온톨로지.md에서 411줄이 조용히 사라진 적이 있다.
#   그래서 세션은 제안만 쓰고, 합치는 것은 여기서 한다.
#
#   기본은 **점검**이다. 실제로 합치려면 인자 없이 돌린다. -Check면 보기만 한다.
#   커밋은 하지 않는다 — 무엇을 담을지는 사람이 보고 정한다.

$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

Write-Host ""
Write-Host "루틴 병합  ·  $repo" -ForegroundColor Cyan
Write-Host ""

$args_ = @('tools/merge_routines.py')
if (-not $Check) { $args_ += '--write' }

python @args_
if ($LASTEXITCODE -ne 0) {
  Write-Host ""
  Write-Host "거부된 것이 있어 아무것도 쓰지 않았습니다." -ForegroundColor Yellow
  Write-Host "위에 적힌 이유를 고친 뒤 다시 돌리십시오 — 반쯤 합치면 9ae층이 터집니다." -ForegroundColor Yellow
  exit $LASTEXITCODE
}

if (-not $Check) {
  Write-Host ""
  Write-Host "합친 뒤 상태 ------------------------------------------" -ForegroundColor DarkGray
  python tools/merge_routines.py --gap
  Write-Host ""
  Write-Host "달라진 것:" -ForegroundColor DarkGray
  git status --porcelain ops/ledgers/routines.json
  Write-Host ""
  Write-Host "※ 커밋은 사람이 합니다. 이 파일은 사본이라 다음 백업이 레포로 올려보냅니다." -ForegroundColor DarkGray
}
Write-Host ""
