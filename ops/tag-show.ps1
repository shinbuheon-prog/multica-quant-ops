# 자산 라벨을 들여다본다. **아무것도 쓰지 않는다.**
#
# 인자 없이 돌리면 「검토 대기」를 낸다 — 기기에서 가장 자주 묻는 질문이
# 「지금 내가 답해야 할 게 뭐냐」라서 그것을 기본으로 둔다.
#
#   .\ops\tag-show.ps1                                  검토 대기
#   .\ops\tag-show.ps1 -Asset 'repo:ops/ledgers/*'      자산 (glob 됨)
#   .\ops\tag-show.ps1 -Term 자산라벨                    어휘 정의와 헷갈리는 짝
param(
  [string]$Asset,
  [string]$Term,
  [int]$Limit = 20
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
  $env:PYTHONPATH = "src"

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
