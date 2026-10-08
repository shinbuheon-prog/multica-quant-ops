# 운영 가이드

## 목적

이 문서는 현재 V1 표면을 어떻게 운영하는지 설명합니다.

- CLI
- in-process JSON API
- HTTP API server
- daily scheduler

이 프로젝트는 paper-trading 전용이며 live execution path는 지원하지 않습니다.

## 로컬 실행

환경을 활성화하고 먼저 테스트를 실행합니다.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest -q
```

## CLI 운영

Run the default daily workflow:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.cli
```

Run a workflow from a request file:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.cli --input examples\sample_request.json
```

Write a JSON report:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.cli --input examples\sample_request.json --json
```

Write an operator-focused incident summary:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.cli --stale-data --incident-summary
```

## In-process API 운영

Use the in-process API when another Python component needs direct access without HTTP.

```python
from multica_quant_ops.api.service import WorkflowAPI
from multica_quant_ops.cli import build_default_workflow

api = WorkflowAPI(build_default_workflow())
status_code, payload = api.run_daily_workflow(...)
```

## HTTP API 운영

Start the HTTP server:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.api.http
```

Healthcheck:

```powershell
curl http://127.0.0.1:8000/health
```

Daily workflow request:

```powershell
curl -X POST http://127.0.0.1:8000/workflows/daily `
  -H "Content-Type: application/json" `
  --data-binary "@examples/sample_request.json"
```

## Scheduler 운영

Run the scheduler once and write a timestamped report:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.scheduler --input examples\sample_request.json --once
```

Start the daily loop:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.scheduler --input examples\sample_request.json --time 09:30 --timezone America/New_York
```

Write JSON scheduler reports instead of text:

```powershell
$env:PYTHONPATH="src"
python -m multica_quant_ops.scheduler --input examples\sample_request.json --once --json
```

스케줄 실행 후 dashboard export와 텔레그램 알림까지 자동으로 이어가려면:

```powershell
$env:PYTHONPATH="src"
$env:TELEGRAM_BOT_TOKEN="your-bot-token"
$env:TELEGRAM_CHAT_ID="your-chat-id"
python -m multica_quant_ops.scheduler `
  --input examples\sample_request.json `
  --time 09:30 `
  --timezone America/New_York `
  --ops-dir ops `
  --dashboard-output ops\dashboard\dashboard-export.json `
  --telegram-notify `
  --telegram-alert-only
```

이 모드는 실행 후 다음을 자동 수행합니다.

- 일일 리포트 저장
- dashboard export 갱신
- alert 조건 충족 시 텔레그램 전송

## 대시보드 export 운영

Google Sheets 대시보드 갱신용 JSON을 생성하려면:

```powershell
powershell -ExecutionPolicy Bypass -File .\ops\export-dashboard.ps1
```

이 명령은 기본적으로 `ops/dashboard/dashboard-export.json`을 생성합니다.

이 파일은 다음 정보를 포함합니다.

- 종목별 최신 상태
- 최근 batch 실행 이력
- 최근 incident summary 목록
- Alpha Vantage 무료 호출량 상태

Apps Script 연동 절차는 `docs/GAS_DASHBOARD.md`를 참고합니다.

## 웹 대시보드

개인 전용 웹 화면(개요 · 우선순위 큐 · 종목 표 · 운영 캘린더)을 운영하는 법입니다. 위의 「대시보드 export」(시트 갱신용 JSON)와는 다른 것입니다.
설계는 `docs/AI투자시스템_3층구조_설계도_20260929.md` §3(웹 층)과 §3-6(구현 기록)에 있습니다.

### 구성

```
레포 산출물(Actions가 커밋)  →  tools/build_web_dash.py  →  .github/workflows/deploy-web.yml  →  Cloudflare Pages(+ Access)
```

- **렌더러** `tools/build_web_dash.py` — 아래 「읽는 파일」만 읽어 `web/dist/`에 굽습니다. `web/dist/`는 커밋하지 않습니다(`.gitignore`).
- **배포** `deploy-web.yml` — `--check` → 빌드 → `wrangler pages deploy web/dist`(운영 브랜치 `main`).
- **열람 통제** Cloudflare Access(본인 1명 허용). 웹은 「보는 곳」이라 아무것도 쓰지 않습니다 — 입력 폼이 없습니다.

### 읽는 파일 (데이터 경계)

렌더러가 여는 저장소 파일은 아래가 전부입니다(실제 빌드를 추적해 확인했습니다. 그 밖에 `git_sha`를 적으려고 `.git`의 HEAD 정보를 읽습니다).

| 구분 | 파일 | 무엇을 읽나 |
|---|---|---|
| **입력 8개** (`INPUTS`) | `ops/quant/` 의 `universe_generated.csv` · `sheet_export_generated.csv` · `candidates.csv` · `kill_status.csv` · `health_generated.csv` · `run_summary.json`, `ops/signals/local_change_events.csv`, `ops/ledgers/loop_health.json` | 화면의 표 · 타일 · 낡음 판정. 필수 열 · 기준일 · 티커를 검사한다 |
| **선택 입력 3개** (`OPTIONAL_INPUTS`, W1-4) | `ops/ledgers/` 의 `core_watch.csv` · `watchlist_priceonly.csv` · `deep_analysis_index.csv` (**사람 소유 파일의 레포 사본**) | 개요 「종목 퍼널」 띠의 숫자와 목록(티커 · 종목명). 읽기만 한다 — 이 파일들은 렌더러가 고치지 않는다 |
| **관문 집계용** (`GATE_FILES`와 `tools/roadmap_gate.py`) | `ops/ledgers/routines.json` | 루틴 id와 「기록_없는_이유」가 적혀 있는지 |
| | `ops/ledgers/assets.jsonl` | 자산 수 · 의미 빈칸 수 · 「지금 없음」 자산 중 의미 빈칸 수 |
| | `ops/ledgers/manual_time_log.csv` | 가장 최근 주(`week_end` 최대)의 분 합계(기계적 · 판단) |
| | `ops/analysis/self_diagnosis_*.md` | **파일 이름의 날짜만** 센다(보고 건수 · 연속 주 수). 본문은 열지 않는다 |

- `loop_health.json`은 입력 8개에도 있고 관문의 「밀림 · 임박」 집계에도 쓰입니다. 관문 파일이 없으면 그 관문은 「미측정」이며 통과로 치지 않습니다.
- **화면에 나오는 것은 관문 표의 집계 결과뿐입니다** — 개수 · 분 · 주 수 · 날짜, 그리고 「증거 없음 · 사유 미기재」 행의 **사유가 없는 루틴 id 목록**. 자산의 경로 · 의미 문구, 손작업 기록의 작업 이름 · 메모, 진단 보고 본문은 화면과 `data/*.json`에 나오지 않습니다(`roadmap_gate`의 `measure` · `judge` 코드와 실제 빌드 산출물로 대조).
- **포지션 파일은 읽지 않습니다.** 위 표에 없는 파일은 열지 않으며, 산출물에 포지션 열 · 이메일 · 토큰 모양 문자열이 있으면 빌드가 실패합니다. 회사 자료 · 이메일 · 토큰도 읽지도, 올리지도 않습니다.
- **선택 입력은 없어도 빌드가 실패하지 않습니다.** 사람 소유 파일의 레포 사본이라 기기 원본보다 낡거나 없을 수 있어서입니다. 없음 · 빈 파일 · 필수 열 부족이면 퍼널의 그 단계가 「—」(0이 아닙니다)로 보이고, `build.json`의 `warnings`와 개요 신선도 띠에 남습니다. 필수 열은 부분집합 규칙(나머지 열은 `known`, 그 밖은 새 열 경고), 기준일은 각 파일에서 읽습니다 — `core_watch`는 「마지막 편입일」(낡음 배지 없음), `watchlist_priceonly`는 「가격일」, `deep_analysis_index`는 「마지막 분석일」. 세 파일 모두 화면에 「레포 사본 기준」을 적습니다.
- **퍼널의 「보유」는 항상 「—」입니다.** 웹은 포지션을 읽지 않습니다(설계 §5 결정 ②). 등록은 유니버스 ∪ 가격전용(가격전용은 유니버스 밖 종목), 분류는 「분류 a / 등록 N · 미분류 b」(= 코어 + 가격전용)입니다. **코어는 `core_watch.csv`에서 status가 「편입」·「보유」인 고유 티커만**입니다(`s9ac_core_screen.py`의 `CORE_STATUS`와 같은 정의 — 행 수가 아닙니다). 대기·관찰은 분류에 세지 않으며, 「코어 n」 옆에 상태 분포와 빠진 종목 목록이 보입니다. status 열이 없으면 코어 단계가 「—」 + 경고, 정의 밖 값은 코어에 세지 않고 경고합니다. 가격전용 · 심층분석 승인은 종목 표에 없어서 그 단계 안의 목록(`<details>`)으로 펼칩니다.
- 배포 지문의 **입력 해시**(`input_sha`)는 입력 8개, 선택 입력 3개, 관문 파일 3개(`routines.json` · `assets.jsonl` · `manual_time_log.csv`)의 내용으로 계산합니다. **`self_diagnosis_*.md`는 들어가지 않습니다** — 아래 「표식과 하루 1회 예약」.

### 트리거 — 모두 `main`일 때만 배포합니다

| 언제 | 조건 |
|---|---|
| `Run pipeline` 완료 | `conclusion == success` 이고 `main`에서 돈 회차만 |
| push | `main`의 `tools/build_web_dash.py` · `web/**` 변경 |
| 하루 1회 예약 | 23:17 UTC(한국 08:17). 아래 「표식과 하루 1회 예약」 |
| 수동 | Actions → **Deploy web** → Run workflow (아래 「수동 실행」) |

- `workflow_run`은 「파이프라인이 성공으로 끝났다」는 **신호**이고, 올라가는 내용은 job이 시작할 때의 `main` HEAD입니다(설계도 §3-6 「알려진 한계」).
- 다른 브랜치에서 돌린 수동 실행·push는 job이 뜨지 않습니다(건너뜀).
- 배포 job은 겹쳐 돌지 않습니다(`concurrency` 그룹 `deploy-web`). 진행 중인 배포는 끊지 않고 다음 것을 줄 세웁니다.

### 배포 전·후 공개 확인

배포 **앞과 뒤** 두 번, 인증 없이 운영 주소(`WEB_DASH_URL`)를 `curl -sI`로 칩니다. 응답 머리와 주소는 로그에 찍지 않고 상태 코드만 봅니다.

| 응답 | 판정 | 뜻 |
|---|---|---|
| 302 · 401 · 403 | 통과 | Access가 막고 있다 |
| **200** | **실패** | Access가 꺼져 있다. **앞의 확인이면 배포하지 않는다** |
| 그 밖(404 · 5xx) · 연결 실패 | 실패 | 확인하지 못한 것은 통과가 아니다. 연결 실패만 3회 재시도 |

- 앞의 확인은 「지금 꺼져 있는 Access」를 막습니다. 확인과 배포 사이에 꺼지는 순간은 뒤의 확인이 잡습니다.
- 확인하는 것은 운영 주소 하나입니다. 미리보기 주소(`*.pages.dev`)는 보지 않습니다 — 배포는 운영 브랜치로만 합니다.

### 표식과 하루 1회 예약

- **표식** — 「마지막으로 성공한 배포」의 지문(입력 해시 · 렌더러·템플릿 해시 · UTC 날짜)을 Actions 캐시에 남깁니다.
  운영 주소가 Access 뒤라 `build.json`을 인증 없이 읽을 수 없어서 캐시를 씁니다. 배포와 두 확인이 **모두 통과한 뒤에만** 저장하므로, 확인에 실패한 입력은 다음 회차에 다시 시도됩니다.
- 지금 지문이 표식과 같으면 빌드 · 배포 · 확인을 건너뜁니다. 입력이 바뀌면 날짜와 상관없이 배포합니다.
  「입력」은 위 「읽는 파일」의 입력 8개와 관문 파일 3개의 내용입니다. **`self_diagnosis_*.md`는 해시에 들어가지 않아서** 새 보고 파일이 생겨도 지문이 바뀌지 않습니다 — 관문 표의 「자기진단 보고」 행은 다음 날짜 갱신(하루 1회 예약)이나 다른 입력이 바뀔 때 반영됩니다. 바로 반영하려면 수동 실행에서 force를 씁니다.
- **하루 1회 예약과 날짜** — 화면의 「낡음」 · 「n일 전」은 빌드한 날 기준입니다. 입력이 안 바뀌거나 파이프라인이 멈추면 같은 화면이 그대로 남아 그 표시가 얼어붙으므로, 지문에 UTC 날짜를 넣고 하루 1회 예약을 둡니다. 변화 없는 날에도 하루 1회 다시 배포하고, 같은 날 겹친 트리거는 건너뜁니다.
- 예약은 Actions 분량을 씁니다. **분량을 확인한 뒤 유지 여부를 결정합니다.** 지우려면 `deploy-web.yml`의 `on.schedule` 블록을 삭제합니다.
- 표식은 7일 동안 아무도 읽지 않으면 캐시에서 지워집니다 — 그러면 같은 입력이라도 한 번 더 배포합니다(안전한 쪽).

### 수동 실행 (force)

1. GitHub → **Actions** → **Deploy web** → **Run workflow**
2. Branch는 `main`. **force** 체크 = 표식이 있어도 다시 배포합니다(첫 배포 확인 · Access를 끈 상태의 실패 시험 · 표식을 무시한 재배포).
3. force여도 **배포 전 공개 확인은 그대로** 돕니다 — Access가 꺼져 있으면 배포하지 않고 실패합니다.

### 실패했을 때 볼 곳

Actions → **Deploy web** → 실패한 run → 빨간 단계의 이름으로 찾습니다.

| 단계 | 원인 | 볼 곳 |
|---|---|---|
| 배포 설정이 채워져 있는지 본다 | 비어 있는 설정 이름이 로그에 나온다. `WEB_DASH_URL`이 `https://`로 시작하지 않을 때도 여기서 멈춘다 | Settings → Secrets and variables → Actions. **Secret** `CLOUDFLARE_API_TOKEN` · `CLOUDFLARE_ACCOUNT_ID`, **Variable** `CF_PAGES_PROJECT` · `WEB_DASH_URL` |
| 입력 검사 (`--check`) | 아래 「입력 검사 실패」 | 로그의 `실패:` 줄 |
| 배포 전 공개 확인 | `200` = Access가 꺼짐. 그 밖의 응답 = 주소 오류 또는 Cloudflare 일시 장애 | Cloudflare Zero Trust → Access 애플리케이션 → 정책 `owner-only`가 켜져 있는지. `WEB_DASH_URL` 값이 운영 주소인지 |
| 배포 (wrangler) | 토큰 권한 · 계정 ID · 프로젝트 이름이 맞지 않음 | 토큰 권한은 **계정 · Cloudflare Pages · 편집** 한 개(이 계정 한정)여야 합니다. `CLOUDFLARE_ACCOUNT_ID`가 그 계정의 것인지, `CF_PAGES_PROJECT`가 Pages 프로젝트 이름과 같은지 |
| 배포 후 비공개 확인 | 배포는 됐는데 Access가 꺼짐 | 위 「배포 전 공개 확인」과 같음. 배포는 이미 올라갔으므로 **먼저 Access부터 켭니다** |

**입력 검사 실패** — `--check`가 다음에서 멈춥니다. 로컬에서는 `python3 tools/build_web_dash.py --check`로 같은 검사를 돌립니다(쓰지 않음).

| 로그 문구 | 뜻 | 조치 |
|---|---|---|
| `입력 파일이 없다` · `빈 파일(0바이트)` · `데이터 행이 없다` | 파이프라인이 그 산출물을 못 냈다 | `Run pipeline`이 성공했는지, 그 파일이 레포에 있는지 |
| `필수 열이 없다 [...]` | 렌더러가 쓰는 열을 파이프라인이 지웠다 | 파이프라인 쪽을 복구합니다. 열을 **의도적으로** 바꿨다면 `tools/build_web_dash.py`의 `INPUTS[..]["cols"]`를 함께 고칩니다(설계도 §2-3). 새 열이 늘어난 것은 실패가 아니라 경고입니다 |
| `기준일(...)을 읽지 못했다` | 입력에 기준일이 없다 | 그 파일의 날짜 열(`measured_on` · `가격일` · `checked_on` 등) |
| `종목 표와 유니버스의 고유 티커가 다르다` | 로그에 「표에만 …」 「유니버스에만 …」이 나온다 | 종목 편입은 `tools/add_ticker.py` 한 명령으로만 합니다(CLAUDE.md). 손으로 넣어 한 곳이 빠진 경우가 대부분입니다 |
| `산출물에 올리면 안 되는 것이 있다` | 포지션 열 · 이메일 · 토큰 모양 문자열이 입력에 섞임 | 그 입력을 만든 쪽을 고칩니다. 웹 쪽에서 걸러 넘기지 않습니다 |

- 입력이 **낡은 것**은 실패가 아닙니다 — 기준일이 10일 이상 오래되면 화면에 「낡음」 배지가 붙고 빌드는 성공합니다. 원인은 시세 수집(`Refresh daily prices`)이나 `Run pipeline`이 멈춘 것입니다. 사람이 Actions 탭에서 보고 잡습니다.
- **비밀값은 이 문서에도 로그에도 쓰지 않습니다.** 위에는 이름만 있고 값은 GitHub Secrets · Variables에만 있습니다(CLAUDE.md 「비밀값」).

### CI (`verify-tags.yml`)에서 도는 시험

- `tests/test_deploy_web_workflow.py` — 배포 워크플로 구조(트리거 · main 한정 · 배포 앞뒤 확인 · 표식). Actions에서 실제로 도는 것을 대신하지 않습니다.
- `tests/test_build_web_dash.py` — 렌더러 계약.
  **이 시험은 실제 레포 입력을 읽습니다.** 그래서 파이프라인이 필수 열을 지우거나 종목 표와 유니버스의 티커가 어긋나면 **CI가 빨개집니다 — 의도한 동작입니다.** 그 입력으로는 웹이 배포되지 않는다는 뜻이고, 시험이 아니라 입력이 고쳐져야 합니다.
  입력이 낡은 것만으로는 빨개지지 않습니다(「낡음」 배지).
- **언제 빨개지나** — 렌더러 · 템플릿 · 위 시험 · 「읽는 파일」의 입력 8개와 관문 입력, 그리고 시험이 간접으로 읽는 `tools/roadmap_gate.py` · `ops/analysis/self_diagnosis_*.md` · `.gitignore` · `pyproject.toml` · `tests/conftest.py`가 바뀐 push · PR · 수동 실행에서 뜹니다. `verify-tags.yml`의 `paths`가 이 파일들을 덮는지는 `tests/test_deploy_web_workflow.py`가 렌더러 코드(`INPUTS` · `GATE_FILES`)에서 목록을 읽어 대조하므로, 입력이 늘었는데 `paths`를 안 고치면 그 시험이 빨개집니다. **`Run pipeline`이 기본 `GITHUB_TOKEN`으로 하는 커밋은 다른 워크플로를 깨우지 않으므로**(GitHub의 동작), 파이프라인이 바꾼 입력은 사람의 다음 push · PR이나 `verify-tags`의 수동 실행에서 처음 걸립니다. 그 사이의 배포는 `deploy-web.yml`의 `--check`가 막습니다.
- 표 정렬 시험 둘은 Node가 필요합니다. `ubuntu-latest`에는 들어 있고, 없으면 그 둘만 건너뜁니다.

## 원장 재스캔 봇 (`rescan-ledger.yml`, D-3)

`ops/ledgers/assets.jsonl`은 레포 파일의 지문을 담아서 파일이 바뀔 때마다 낡습니다. main이 움직이면 이 워크플로가 `tagging.cli scan --write`를 돌려 **원장 한 파일만** 바뀌었을 때만 봇이 커밋합니다(로드맵 P4 A안, 2026-09-29 승인). 본체는 `tools/rescan_ledger_bot.sh`, 시험은 `tests/test_rescan_ledger_workflow.py`.

- **언제 뜨나** — main push(원장 한 파일만 바뀐 push는 제외) · main에 커밋하는 봇 워크플로 8개의 완료(`workflow_run`, 성공·실패 무관) · 수동 실행. 봇 커밋은 `GITHUB_TOKEN`이라 push로 다른 워크플로를 깨우지 않으므로 봇은 `workflow_run`으로 따로 듣습니다.
- **커밋하는 경우** — 스캔 뒤 바뀐 파일이 원장 하나뿐이고, `tagging.cli verify`가 NG 0이고, 두 번 돌려 같은 바이트일 때. 메시지는 `ledger: assets.jsonl 지문 재스캔 [ledger-rescan] [skip ci]`.
- **실패로 두는 경우(커밋 안 함)** — ① 새 파일이 들어와 의미 빈칸이 생김(⑥기준선 `max_unmeaning 0`) — 봇은 의미를 짓지 않습니다. 사람·세션이 `/ledger` 순서로 씨앗 표에 적어 push하면 다음 실행이 통과합니다 ② 원장 밖 파일이 바뀜 ③ 두 번 스캔이 다름 ④ push 거절 → `pull --rebase` 후 한 번 재시도도 실패 · rebase 충돌.
- **루프 가드** — `GITHUB_TOKEN` push는 새 이벤트를 안 만듦 · `paths-ignore`에 원장 · job `if`가 `[ledger-rescan]` 표식을 건너뜀 · `[skip ci]` · 자기 이름은 `workflow_run` 목록에 없음.
- **여전히 사람 몫** — PR 브랜치의 원장(Verify tags는 PR에서도 돕니다 — PR은 지금처럼 `/ledger`로 맞춥니다) · 새 파일의 의미. 봇 커밋 자체에는 Verify tags가 뜨지 않습니다(`GITHUB_TOKEN` · `[skip ci]`) — 봇이 같은 verify와 재현성 검사를 커밋 전에 돌립니다.

## 텔레그램 알림 운영

대시보드 export를 텔레그램으로 요약 전송하려면:

```powershell
$env:TELEGRAM_BOT_TOKEN="your-bot-token"
$env:TELEGRAM_CHAT_ID="your-chat-id"
powershell -ExecutionPolicy Bypass -File .\ops\notify-telegram.ps1
```

먼저 메시지 형식을 확인만 하려면:

```powershell
powershell -ExecutionPolicy Bypass -File .\ops\notify-telegram.ps1 -DryRun
```

현재 텔레그램 연동은 다음을 보냅니다.

- 전체 상태 요약
- 종목별 상태 상위 몇 개
- 최근 incident headline
- Alpha Vantage 사용량

이 채널은 에이전트들의 자유 대화 로그를 보내는 것이 아니라,
`audit 결과와 운영 요약`을 전달하는 채널입니다.

## 당일 티커 준비

Prepare a same-day paper-trading request and research brief from a ticker:

```powershell
$env:ALPHAVANTAGE_API_KEY="your-key"
powershell -ExecutionPolicy Bypass -File .\ops\prepare-same-day-request.ps1 -Ticker AAPL
```

이 흐름은 paper-trading 준비 전용입니다.

- it builds a same-day workflow request from market data
- it produces a research brief with current price and workflow readiness
- it does not create a live-trading instruction
- it tracks daily Alpha Vantage usage and blocks runs beyond the configured free-mode limit

복수 티커를 한 번에 준비하려면:

```powershell
$env:ALPHAVANTAGE_API_KEY="your-key"
powershell -ExecutionPolicy Bypass -File .\ops\prepare-multi-ticker.ps1 -Tickers AAPL,MSFT,TSLA
```

생성 결과:

- 티커별 request JSON
- 티커별 brief JSON
- 티커별 한국어 operator 리포트
- 전체 비교용 `batch-summary.json`
- 운영자가 빠르게 읽을 수 있는 `batch-summary-ko.txt`

## 예상 차단 상태

`data_quality`
- The market snapshot is stale or invalid.

`backtest`
- Promotion criteria were not met.

`paper_execution`
- Execution safety checks blocked the proposal.
- A common reason is running outside the regular US market session.

## Incident summary

The JSON API payload now includes an `incident_summary` object. The CLI can also emit
an incident-focused text summary when the full daily report is too verbose for triage.

## 시간 가정

- Request timestamps are interpreted from the payload as provided.
- Sample-mode CLI timestamps are built for `America/New_York`.
- Paper execution is blocked outside weekday regular hours from `09:30` to `16:00` in `America/New_York`.

## 실행 전 점검

- Confirm the request payload uses the intended symbol and timestamps.
- Confirm market-session timing if paper execution is expected.
- Confirm the report output directory is writable.
- Review blocked-stage and audit-log output before promoting any operational change.

## 인시던트 대응 메모

If a workflow blocks:

1. Check the `blocked_stage`.
2. Review `paper_execution_reason` or data-quality reasons.
3. Re-run with a corrected request payload.
4. Do not bypass the safety policy in source control just to force execution.
