# 슬랙 연동 가이드 — 루틴 리마인드

## 목적

「오늘 할 루틴」과 「밀린 루틴」을 아침에 개인 슬랙으로 받습니다.
텔레그램·디스코드가 **투자 파이프라인 상태**를 보내는 것과 달리, 이쪽은 **업무 루틴**을 보냅니다.

## 왜 커넥터가 아니라 Webhook인가

예약(Routine)이 깨운 Claude 세션에는 **커넥터가 붙지 않습니다.**
`create_trigger`가 「이 조직에서 connectors를 쓸 수 없다」고 거부합니다(2026-09-21 확인).

그러니 `mcp__Slack__*`에 기대면 리마인드가 **조용히 안 옵니다.** 알림이 안 오는 것은 사람이
알아챌 방법이 없어 가장 나쁜 실패 모양입니다. Incoming Webhook은 순수 HTTPS라 커넥터가
필요 없고, GitHub Actions에서 돕니다.

그리고 이것이 이 레포가 찾아낸 구조와도 맞습니다 —
**자동 호출은 길목이 있는 곳에만 있습니다.** Actions가 그 길목입니다.

## 무엇을 보내나

아래는 **손으로 적은 예시가 아니라 실제 출력**입니다 — 2026-09-22 08:51 UTC에 main에서
`workflow_dispatch`(`dry_run: true`)로 돌린 회차의 로그를 그대로 옮겼습니다
([run #20](https://github.com/shinbuheon-prog/multica-quant-ops/actions/runs/35707125271)).

```
*루틴 리마인드* · 2026-09-22 (화)

오늘 1
  · 데일리 활동 기록 · 日報 초안 (지침 1번)  (15분)

밀렸습니다 4
  · 시세 수집 (GitHub Actions 평일 아침 20종목씩)  (0분) · 2026-09-10
  · 파이프라인 재실행 (세션)  (30분) · 2026-09-10
  · 심층분석 1종목 (stock-deep-analysis 스킬)  (120분) · 2026-09-12
  · 예약 작업 결과 확인 (주간 스냅샷 · 공시 감지)  (5분) · 2026-09-07

대기열에 열린 건이 있습니다 1
  · 밸류에이션 워크북 재빌드 대기열 처리  (90분) · 2026-11-15

_전체 20개 — 기록 없음 12 · 밀림 4 · 정상 3 · 할 일 있음 1_
```

> **이 숫자는 잰 날의 값입니다.** 루틴을 더하거나 출처가 살아나면 바뀝니다 —
> 다시 재려면 `Remind routines`를 `dry_run: true`로 돌려 로그의 꼬리 줄을 보십시오.
> 앞서 이 자리에 적혀 있던 「기록 없음 19」는 **낡은 값**이었습니다.
> `bootstrap_workspace`로 9ae층 입력을 세우는 단계(`84b456c`)가 붙기 전에 잰 것이라,
> 그 단계가 출처 일곱을 되살리면서 19 → 12가 됐습니다. 그 전 예시에는 **밀림 절이
> 아예 없었는데**, 밀린 것을 알리는 것이 이 알림의 존재 이유입니다.

- **「정상」과 「기록 없음」은 안 보냅니다.** 매일 「정상」이라고 알리면 사람이 알림을 끕니다.
  「기록 없음」은 지금 12개라 매일 보내면 그게 소음이 됩니다 — 꼬리 집계에만 셉니다
- **상태를 뭉치지 않습니다.** 「할 일 있음」(대기열에 건이 열렸다)과 「밀림」(기한을 넘겼다)은
  다른 말입니다. 처음엔 뭉쳐 냈다가 고쳤습니다 — 알림이 한 번 거짓말하면 사람은 그다음부터
  알림을 안 믿습니다

## 상태는 슬랙 쪽에서 계산하지 않습니다

밀림·임박·기록 없음은 **9ae층**(`fundamentals_pipeline/s9ae_routine_calendar.py`)이 이미
계산합니다. 워크플로는 그 층을 돌리고 결과(`routine_calendar.json`)를 읽어 보내기만 합니다.
두 벌로 만들면 반드시 어긋나고, 어긋난 쪽이 알림이면 사람은 틀린 것을 믿습니다.

## 준비 — 사람이 하는 일

### 1. Slack Incoming Webhook 만들기

1. <https://api.slack.com/apps> → **Create New App** → From scratch
2. 워크스페이스를 고르고 이름을 정합니다 (예: `루틴 리마인드`)
3. 왼쪽 **Incoming Webhooks** → 켭니다 → **Add New Webhook to Workspace**
4. 받을 곳을 고릅니다. **개인 DM으로 받으려면 자기 이름(DM)** 을 고릅니다
5. 나온 URL(`https://hooks.slack.com/services/…`)을 복사합니다

### 2. GitHub Secret에 넣기

레포 → **Settings → Secrets and variables → Actions → New repository secret**

| 이름 | 값 |
|---|---|
| `SLACK_WEBHOOK_URL` | 위에서 복사한 URL |

> **이 값을 세션 대화에 붙여넣지 마십시오.** 채팅에 적는 순간 그 자체가 유출입니다.
> CLAUDE.md의 절대 규칙 — 「비밀값은 GitHub Secrets에만 둔다」입니다.

## 언제 오나

`.github/workflows/remind-routines.yml`

- **평일 08:00 KST** (`cron: '0 23 * * 0-4'`)
- Actions 화면에서 **Run workflow**로 아무 때나 (「보내지 않고 본문만」 옵션 있음)
- PR에서는 **본문 확인까지만** 하고 보내지 않습니다 — PR 열 때마다 슬랙이 울리면 안 됩니다

## Secret이 없으면

**워크플로는 초록으로 끝납니다.** 경고만 찍고 본문을 로그에 남깁니다.
알림이 없는 것과 파이프라인이 깨진 것은 다르고, 알림이 없다고 CI를 빨갛게 만들면
진짜 고장이 묻힙니다.

## 손으로 확인하기

```bash
# 9ae를 돌려 달력을 만든 뒤
cp ops/ledgers/routines.json fundamentals_pipeline/routines.json
mkdir -p fundamentals_pipeline/pipeline/out
(cd fundamentals_pipeline && python3 s9ae_routine_calendar.py)

# 보내지 않고 본문만
PYTHONPATH=src python3 -m multica_quant_ops.slack_notify \
  --calendar fundamentals_pipeline/pipeline/out/routine_calendar.json --dry-run

# 끝나면 치웁니다 (층 폴더에 남기지 않습니다)
rm -f fundamentals_pipeline/routines.json
rm -rf fundamentals_pipeline/pipeline/out
```

## 보내기 실패할 때

| 증상 | 뜻 | 할 일 |
|---|---|---|
| `거부했습니다(HTTP 401/403)` | URL이 틀렸거나 앱이 지워졌다 | Secret을 다시 넣습니다 |
| `찾지 못했습니다(HTTP 404)` | Webhook이 폐기됐다 | Slack 앱 화면에서 다시 만듭니다 |
| `본문을 거부했습니다(HTTP 400)` | payload가 틀렸다 | 코드 결함입니다 — 이슈로 남깁니다 |
| `닿지 못했습니다` | 네트워크·프록시 | 러너 네트워크를 봅니다 |

## 하지 않는 것

- **슬랙에서 받은 말을 실행하지 않습니다.** 이 연동은 **보내기 전용**입니다.
  받으려면 상시 엔드포인트가 필요하고, 그것은 「컨테이너는 보관하는 자리가 아니다」와 부딪힙니다
  (`docs/TAG_ROADMAP.md` v3의 같은 판단)
- 고객사 이름·금액을 보내지 않습니다. 루틴 **이름과 상태**만 갑니다
