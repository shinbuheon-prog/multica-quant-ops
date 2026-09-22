# Multica Quant Ops

미국 주식 퀀트 트레이딩 워크플로우를 paper-trading 기준으로 운영하기 위한 에이전트 팀원 플랫폼입니다.

이 프로젝트는 `multica-ai/multica`의 agent teammate 개념을 참고했지만, 현재는 더 좁고 안전한 운영 범위에 집중합니다.

- 코딩 에이전트를 역할이 분명한 팀원으로 둡니다.
- research, signal, backtest, data-quality, operations 태스크를 분리합니다.
- 트레이딩 실행은 강한 safety control 뒤에 둡니다.

## 퀀트 파이프라인 상태 (참고용 미러)

Cowork 세션의 퀀트 파이프라인이 매 실행마다 만드는 재현성·팩터유의성·백테스트 요약을
2026-09-08 기준으로 옮겨 둔 것입니다. **이 레포의 어떤 코드도 이 값을 다시 계산하지 않습니다** —
세션이 실행될 때만 갱신되는 스냅샷이며, 최신값이 아닐 수 있습니다. 전체 필드는
[`ops/quant/quant_summary.json`](ops/quant/quant_summary.json)에 있습니다.

| 항목 | 값 |
|---|---|
| 유니버스 | 69종목 |
| 재현성 | 동일 (10개 파일 대조, 달라진 파일 0건) |
| IC 유의성 | 표본 34구간 중 단순유의 3 · NW보정 2 · Bonferroni보정 0 |
| 백테스트 상위 3전략 (누적수익률) | 랭크EW mom_126d +211.4% · 랭크EW mom_21d +179.3% · 랭크EW mom_63d +155.5% |

## V1 범위

- 리서치와 시그널 생성
- 백테스트와 일일 리포트
- 데이터 품질 점검
- paper trading 전용
- live trading 기능은 사람 승인 전까지 도입하지 않음

## 현재 제공 표면

- 수동 실행용 CLI
- Python 내부 연동용 JSON API
- 로컬 서비스형 연동용 HTTP 서버
- 반복 실행용 스케줄러
- incident summary를 포함한 리포팅

## 목표

- 에이전트를 역할이 분명한 운영 주체로 다룹니다.
- 모든 태스크가 감사 가능하도록 만듭니다.
- 결정적 테스트와 반복 가능한 실행을 우선합니다.
- research와 execution을 분리합니다.
- unsafe action은 기본적으로 불가능하게 둡니다.

## 로컬 실행 준비

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest -q
```

## 빠른 시작

샘플 일일 워크플로우 실행:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.cli
```

HTTP 서버 실행:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.api.http
```

스케줄러 1회 실행:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.scheduler --input examples\sample_request.json --once
```

운영용 스크립트 팩 사용:

```powershell
powershell -ExecutionPolicy Bypass -File .\ops\run-daily.ps1
```

대시보드 export 생성:

```powershell
powershell -ExecutionPolicy Bypass -File .\ops\export-dashboard.ps1
```

티커 기준 same-day paper request 준비:

```powershell
$env:ALPHAVANTAGE_API_KEY="your-key"
powershell -ExecutionPolicy Bypass -File .\ops\prepare-same-day-request.ps1 -Ticker AAPL
```

복수 티커 batch 준비:

```powershell
$env:ALPHAVANTAGE_API_KEY="your-key"
powershell -ExecutionPolicy Bypass -File .\ops\prepare-multi-ticker.ps1 -Tickers AAPL,MSFT,TSLA
```

이 실행은 티커별 JSON/한국어 리포트와 함께 `batch-summary-ko.txt` 운영 요약도 생성합니다.

### 자산 라벨

먼저 레포 폴더로 이동합니다. **자동으로 골라 주지 않습니다** — 사본이 여럿일 수 있어서,
어디에 무엇이 있는지 보여 주고 사람이 고릅니다:

```powershell
Get-ChildItem $HOME -Recurse -Depth 4 -Directory -Filter multica-quant-ops -ErrorAction SilentlyContinue |
  Where-Object { Test-Path (Join-Path $_.FullName ".git") } |
  ForEach-Object {
    [pscustomobject]@{
      경로   = $_.FullName
      브랜치 = (git -C $_.FullName rev-parse --abbrev-ref HEAD)
      변경   = (git -C $_.FullName status --porcelain | Measure-Object -Line).Lines
    }
  } | Format-Table -AutoSize
```

나온 목록에서 골라 직접 들어갑니다 (경로에 공백·한글이 있으면 따옴표 필수):

```powershell
cd "C:\Users\...\projects\multica-quant-ops"
```

그 폴더 안에서 **먼저 최신으로 맞춥니다**. 2026-09-21에 뒤처진 체크아웃으로 재는 바람에
「되살릴 수 없는 파일 77개」가 나왔는데 실제로는 72개였습니다 — 값은 체크아웃에 따라
달라집니다:

```powershell
git pull
```

```powershell
powershell -ExecutionPolicy Bypass -File .\ops\tag-refresh.ps1          # 갱신 + 검사
powershell -ExecutionPolicy Bypass -File .\ops\tag-refresh.ps1 -Check   # 쓰지 않고 점검만
powershell -ExecutionPolicy Bypass -File .\ops\tag-show.ps1             # 지금 답해야 할 것
powershell -ExecutionPolicy Bypass -File .\ops\backup-ledgers.ps1       # 대장 백업 (씁니다)
```

세 스크립트 모두 맨 앞에 **지금 서 있는 커밋**을 찍습니다. 숫자가 이상하면 거기부터
보십시오. `backup-ledgers.ps1`은 **씁니다** — 점검만 하려면:

```powershell
python tools\ledger_backup.py --check --from "$HOME\Desktop\AI투자시스템"
```

레포 밖에서 부르려면 전체 경로를 줍니다 — 스크립트가 알아서 레포로 옮겨 갑니다:

```powershell
powershell -ExecutionPolicy Bypass -File C:\경로\multica-quant-ops\ops\tag-refresh.ps1
```

## 문서

- [Ops Pack](ops/README.md)
- [Changelog](CHANGELOG.md)
- [Release v0.1.0](docs/RELEASE_v0.1.0.md)
- [Alpha Vantage Free Mode](docs/ALPHAVANTAGE_FREE_MODE.md)
- [Start Here Tutorial](docs/TUTORIAL_START_HERE.md)
- [Restart Flow Guide](docs/RESTART_FLOW.md)
- [Operations Checklist](docs/OPERATIONS_CHECKLIST.md)
- [Daily Scenario Example](docs/DAILY_SCENARIO_EXAMPLE.md)
- [FAQ](docs/FAQ.md)
- [Codex Team + Dashboard Design](docs/CODEX_TEAM_DASHBOARD_DESIGN.md)
- [GAS Dashboard Guide](docs/GAS_DASHBOARD.md)
- [Telegram Integration Guide](docs/TELEGRAM_INTEGRATION.md)
- [Discord Integration Guide](docs/DISCORD_INTEGRATION.md)
- [자산 라벨 — 제품 요구사항](docs/TAG_PRD.md)
- [자산 라벨 — 구조](docs/TAG_ARCHITECTURE.md)
- [자산 라벨 — 단계](docs/TAG_ROADMAP.md)
- [Solution Overview](docs/SOLUTION_OVERVIEW.md)
- [Use Cases](docs/USE_CASES.md)
- [Workflow Guide](docs/WORKFLOWS.md)
- [Product Requirements](docs/PRD.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Safety Policy](docs/SAFETY_POLICY.md)
- [Operations Guide](docs/OPERATIONS.md)
- [Roadmap](docs/ROADMAP.md)
