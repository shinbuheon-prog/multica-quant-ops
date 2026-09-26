# 이 파일은 **UTF-8 BOM**으로 저장한다 — PowerShell 5.1이 BOM 없는 UTF-8을 ANSI로 읽어
#   한글이 깨지기 때문이다. 여기 한글은 주석만이 아니라 **경로와 차단 낱말**이다.
#   tests/test_ops_script_encoding.py가 강제한다.

# 기기(Desktop\AI투자시스템)의 파일 **목록만** ops\ledgers\scans\desk.json 으로 내보낸다.
#
# ★ 왜 생겼나 (2026-09-23)
#   scanners/desk.py · scanners/imported.py 의 안내문이 이 파일을 가리켰는데 레포에 없었다.
#   「안내문이 없는 스크립트를 가리킨다」 — 거짓말하는 안내문이 제일 싸고 제일 해롭다.
#   기기 워크북 83개가 원장에 0개인 이유가 바로 이 빈자리였다.
#
# ★ 담는 것과 안 담는 것
#   담는다  — 상대 경로 · 이름 · 확장자 · 바이트 · 만든 날 · 고친 날 · 부모 폴더
#   안 담는다 — 파일 **내용**. 원장은 가리키기만 한다
#   떨군다  — 이름에 차단 낱말이 든 파일. **이름은 남기지 않고** 사유별 개수만 남긴다
#   이 폴더는 개인 투자 자료라 소속이 「개인」이다(검사 ⑦을 지난다). 차단은 만약을 위한 것이다.
#
# ★ 커밋하지 않는다 — 무엇을 담을지는 사람이 보고 정한다. 다음 순서는 끝에 찍는다.
param(
  [string]$Desk = "$env:USERPROFILE\Desktop\AI투자시스템",
  [string]$Repo = (Split-Path -Parent $PSScriptRoot)
)
$ErrorActionPreference = 'Stop'

# 차단 낱말 — tools/drive_scan_import.py 의 BLOCKED_WORDS 와 **같은 목록**이다.
#   두 벌이라 tests/test_scan_desk_script.py 가 둘을 맞댄다. 한쪽만 고치면 CI가 빨개진다.
$BlockedWords = @('견적서', '이용내역서', '請求書', '請求', '계약서', '契約', 'MTG', '미팅', 'によるメモ', 'CMKR', '컨택 리스트', '온보딩 프로그램')

if (-not (Test-Path -LiteralPath $Desk)) {
  Write-Host "기기 폴더가 없습니다: $Desk" -ForegroundColor Red
  Write-Host "  다른 곳에 있으면  .\ops\scan-desk.ps1 -Desk '경로'" -ForegroundColor DarkGray
  exit 1
}

# 날짜 모양은 문화권을 타지 않게 박는다 — ja-JP·ko-KR 기기에서 시각 구분자가 달라지면 diff가 난다
$Stamp = "yyyy-MM-dd'T'HH:mm:ss'Z'"
$Inv = [Globalization.CultureInfo]::InvariantCulture

$kept = New-Object System.Collections.Generic.List[object]
$keys = New-Object System.Collections.Generic.List[string]
$dropped = [ordered]@{}
$root = (Resolve-Path -LiteralPath $Desk).Path.TrimEnd('\')

Get-ChildItem -LiteralPath $root -Recurse -File -Force | ForEach-Object {
  $f = $_
  # 오피스 잠금 파일(~$…)·숨김 파일(desktop.ini 등)은 자료가 아니다
  if ($f.Name.StartsWith('~$')) { return }
  if (($f.Attributes -band [IO.FileAttributes]::Hidden) -ne 0) { return }

  $rel = $f.FullName.Substring($root.Length).TrimStart('\').Replace('\', '/')
  $why = ''
  foreach ($w in $BlockedWords) { if ($f.Name.Contains($w)) { $why = "이름에 「$w」"; break } }
  if ($why) {
    if ($dropped.Contains($why)) { $dropped[$why] += 1 } else { $dropped[$why] = 1 }
    return  # **이름은 남기지 않는다**
  }
  $parent = ''
  $cut = $rel.LastIndexOf('/')
  if ($cut -gt 0) { $parent = $rel.Substring(0, $cut) }
  $keys.Add($rel)
  $kept.Add([ordered]@{
    id       = $rel
    title    = $f.Name
    kind     = $f.Extension.TrimStart('.').ToLowerInvariant()
    bytes    = [int64]$f.Length
    created  = $f.CreationTimeUtc.ToString($Stamp, $Inv)
    modified = $f.LastWriteTimeUtc.ToString($Stamp, $Inv)
    parent   = $parent
  })
}

# 순서를 고정한다 — 문화권 정렬은 기기마다 달라 같은 폴더가 다른 diff를 낸다. 서수 정렬로 박는다.
$rows = $kept.ToArray()
[Array]::Sort($keys.ToArray(), $rows, [StringComparer]::Ordinal)

$payload = [ordered]@{
  '_설명'   = '기기(Desktop\AI투자시스템)의 파일 메타데이터. 내용은 담지 않는다.'
  '_만든법' = 'ops\scan-desk.ps1'
  '_제외'   = '이름 차단 — tools/drive_scan_import.py BLOCKED_WORDS 와 같은 목록. 떨군 것은 이름을 남기지 않고 사유별 개수만 적는다.'
  '_떨군것' = $dropped
  '_주의'   = '이 파일은 손으로 고치지 않는다. 다시 내보내 통째로 갈아 끼운다.'
  'files'   = @($rows)
}
$json = $payload | ConvertTo-Json -Depth 6
$out = Join-Path $Repo 'ops\ledgers\scans\desk.json'
# JSON은 BOM 없이 쓴다 — 파이썬 json.loads가 BOM을 거부한다(이 .ps1 자체와는 반대다).
[IO.File]::WriteAllText($out, $json, (New-Object System.Text.UTF8Encoding $false))

$n = 0; foreach ($v in $dropped.Values) { $n += $v }
Write-Host "내보냈습니다: $out" -ForegroundColor Green
Write-Host "  파일 $($rows.Length)개 · 떨군 것 $n개 (이름은 안 남겼습니다)"
Write-Host ""
Write-Host "다음 — 원장과의 차를 봅니다 (쓰지 않습니다):" -ForegroundColor DarkGray
Write-Host "  multica-quant-ops-tag outside --source desk" -ForegroundColor DarkGray
Write-Host "  커밋은 사람이 합니다." -ForegroundColor DarkGray
