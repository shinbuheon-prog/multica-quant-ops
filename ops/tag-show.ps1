# 이 파일은 **UTF-8 BOM**으로 저장한다 — PowerShell 5.1이 BOM 없는 UTF-8을 ANSI로 읽어
#   한글이 깨지기 때문이다 (2026-09-21 기기에서 확인).

# 자산 라벨을 들여다본다. **아무것도 쓰지 않는다.**
#
# 인자 없이 돌리면 「검토 대기」를 낸다 — 기기에서 가장 자주 묻는 질문이
# 「지금 내가 답해야 할 게 뭐냐」라서 그것을 기본으로 둔다.
#
#   .\ops\tag-show.ps1                                  검토 대기
#   .\ops\tag-show.ps1 -Asset 'repo:ops/ledgers/*'      자산 (glob 됨)
#   .\ops\tag-show.ps1 -Term 자산라벨                    어휘 정의와 헷갈리는 짝
#
# ★ 위 예는 **레포 폴더 안에서** 부를 때다. 레포 밖에서라면 전체 경로로:
#     powershell -ExecutionPolicy Bypass -File C:\경로\multica-quant-ops\ops\tag-show.ps1
#   스크립트 자체는 $PSScriptRoot로 레포를 찾아가므로 현재 폴더는 상관없다.
#   venv도 필요 없다 — 태그 쪽은 stdlib만 쓴다.
param(
  [string]$Asset,
  [string]$Term,
  [int]$Limit = 20
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
  $env:PYTHONPATH = Join-Path $repo "src"

  if ($Term) {
    python -m multica_quant_ops.tagging.cli explain $Term
  }
  elseif ($Asset) {
    python -m multica_quant_ops.tagging.cli show $Asset --limit $Limit
  }
  else {
    python -m multica_quant_ops.tagging.cli pending
  }
}
finally { Pop-Location }
