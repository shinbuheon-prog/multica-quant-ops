"""루틴 리마인드를 Slack Incoming Webhook으로 보낸다.

## 왜 커넥터가 아니라 Webhook인가

예약이 깨운 세션에는 **커넥터가 붙지 않는다** — `create_trigger`가 「이 조직에서
connectors를 쓸 수 없다」고 거부한다(2026-09-21 확인). 그러니 `mcp__Slack__*`에 기대면
리마인드가 **조용히 안 온다.** 알림이 안 오는 것을 사람이 알아챌 방법이 없으니 가장 나쁜
실패 모양이다.

Incoming Webhook은 순수 HTTPS라 커넥터가 필요 없고 GitHub Actions에서 돈다. 그리고 그것이
이 레포가 찾아낸 구조와도 맞는다 — **자동 호출은 길목이 있는 곳에만 있다.** Actions가 길목이다.

## 상태를 여기서 계산하지 않는다

「밀림·임박·기록 없음」은 `fundamentals_pipeline/s9ae_routine_calendar.py`가 이미 계산한다.
이 모듈은 그 결과(`routine_calendar.json`)를 **읽어 보내기만** 한다. 두 벌로 만들면 반드시
어긋나고, 어긋난 쪽이 알림이면 사람은 틀린 것을 믿는다.

## 자세는 discord_notify.py와 같다

stdlib `urllib`만 쓰고, HTTP 코드마다 **사람이 무엇을 고쳐야 하는지** 말하고, `--dry-run`이
기본 확인 수단이다. 비밀값(Webhook URL)은 환경변수로만 받는다 — 코드·커밋에 쓰지 않는다.
"""

import argparse
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

DEFAULT_CALENDAR = Path("fundamentals_pipeline/pipeline/out/routine_calendar.json")
ENV_WEBHOOK = "SLACK_WEBHOOK_URL"

# 알려야 할 상태와 그 상태를 **사람 말로 옮긴 제목**.
# 「정상」은 안 보낸다 — 매일 정상이라고 알리면 사람이 알림을 끈다.
# 「기록 없음」은 **기한이 지난 것만** 보낸다 — 아래 ② 블록. 12건을 매일 다 보내면 소음이지만,
# 기한을 넘긴 것까지 빼면 침묵이 된다 (2026-09-23에 20일·15일·11일 지난 셋이 그랬다).
#
# ★ 상태를 뭉치지 않는다 (2026-09-21)
#   처음엔 밀림·지금·할 일 있음을 「밀렸습니다」 한 덩어리로 냈는데, 「할 일 있음」은
#   **대기열에 열린 건이 있다**는 뜻이지 기한을 넘긴 것이 아니다. 다음 예정이 미래인데
#   밀렸다고 적으면 그건 거짓말이고, 알림이 거짓말을 하면 사람이 알림을 안 믿는다.
#
# ★ 날짜 칸의 이름이 상태마다 다르다 (2026-09-23)
#   「할 일 있음」의 다음_예정은 **미래의 정기 기한**이지 밀린 날이 아니다. 그런데 다른
#   줄과 똑같이 `· 2026-11-15`로만 찍혀서, 11월 날짜가 밀린 것처럼 보였다. 셋째 칸에
#   그 날짜를 뭐라고 부를지 같이 적는다.
STATUS_TITLES: tuple[tuple[str, str, str], ...] = (
    ("밀림", "밀렸습니다", "예정"),
    ("지금", "지금 할 때입니다", "예정"),
    ("할 일 있음", "대기열에 열린 건이 있습니다", "다음 기한"),
    ("임박", "곧 합니다", "예정"),
)

# 「먼저 이것부터」에 몇 건을 자세히 낼지. 3건이면 Discord 2000자의 절반도 안 쓴다.
PRIORITY_LIMIT = 3

# 「먼저」에 올릴 상태 — **아는 것만** 올린다.
#   「기록 없음」은 기한이 지났어도 여기 안 넣는다. 안 한 것인지 하고도 기록이 안 남은
#   것인지 모르는데 「먼저 이것부터」라고 하면 그건 기계가 모르는 것을 시키는 일이다.
#   따로 「기록이 없어 모릅니다」 블록으로 낸다 — 밀린 것과 모르는 것은 다르다.
PRIORITY_STATUSES = frozenset({"밀림", "지금"})


@dataclass(frozen=True)
class SlackConfig:
    webhook_url: str


class SlackDeliveryError(RuntimeError):
    """보내기 실패. 메시지는 **사람이 무엇을 고쳐야 하는지**로 적는다."""


def load_calendar(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SlackDeliveryError(
            f"{path} 가 없습니다. 먼저 9ae층을 돌려야 합니다 — "
            "routines.json을 층 옆에 복사한 뒤 s9ae_routine_calendar.py 를 실행합니다."
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    if "루틴" not in payload:
        raise SlackDeliveryError(f"{path}: 「루틴」이 없습니다 — 9ae 출력이 아닌 것 같습니다.")
    return payload


def _today_ids(calendar: dict[str, Any]) -> list[str]:
    """오늘 요일에 잡힌 루틴 id. 9ae의 「이번주 표」를 그대로 쓴다."""
    table = (calendar.get("이번주") or {}).get("표") or {}
    return list(table.get(calendar.get("요일", ""), []))


def _overdue_mark(row: dict[str, Any], tail: str) -> str:
    """「오늘」 칸에 든 것이 사실은 밀린 것이면 그 사실을 붙인다.

    ★ 2026-09-21 — 밀린 것이 「오늘」로 숨었다
      같은 루틴을 두 번 내지 않으려고 「오늘」에 든 id를 뒤 블록에서 뺐다. 옳은 처리인데,
      그 바람에 14일 밀린 건이 「오늘 할 것」과 똑같이 보였다. 알림이 **덜 급한 것으로
      보이게 만드는 것**은 안 오는 것 다음으로 나쁘다. 빼지 말고 표시한다.

    상태 블록(「밀렸습니다」 등)에는 붙이지 않는다 — 제목이 이미 말하고 있어 군더더기다.
    붙일 자리는 상태를 말하지 않는 「오늘」 칸뿐이다.

    ★ 2026-09-24 — 「할 일 있음」도 같은 자리에서 숨었다
      제약 대장 루틴이 오늘 칸에 들면서 「대기열에 열린 건이 있습니다」 블록에서 빠졌고,
      **왜 오늘 하는지**(열린 건 1)가 본문에서 사라졌다. 9ae가 적은 근거 문구를 그대로 붙인다.
    """
    if tail:
        return ""
    if row.get("상태") == "할 일 있음" and row.get("근거_문구"):
        return f"  ← {row['근거_문구']}"
    since = row.get("다음_예정")
    if row.get("상태") != "밀림" or not since:
        return ""
    return f"  ← 밀림 ({since} 예정)"


def _days_over(row: dict[str, Any], today: str) -> int:
    """예정일이 며칠 지났나. 안 지났으면 0.

    ★ 2026-09-23 — 날짜만 주고 사람에게 빼기를 시키고 있었다
      `· 2026-09-07`만 적혀 있으면 16일 지난 것인지 어제인지 읽는 사람이 계산해야 한다.
      아침에 폰으로 보는 알림에서 그 계산을 시키면 사람은 그냥 안 한다.

    오늘은 `생성일`에서 가져온다 — `date.today()`를 부르면 같은 달력으로 두 번 그려도
    값이 달라져 시험이 못 고정한다. 계산한 날의 기준은 계산한 쪽이 갖고 있어야 한다.
    """
    due = str(row.get("다음_예정") or "")
    if not due or not today:
        return 0
    try:
        gap = (date.fromisoformat(today) - date.fromisoformat(due)).days
    except ValueError:
        return 0
    return max(gap, 0)


def _first_step(row: dict[str, Any]) -> str:
    """무엇으로 시작하나 — 한 줄.

    자료는 원장에 처음부터 있었다(`스킬`·`무엇`). 9ae가 `스킬`을 버리고 알림이 `무엇`을
    안 실어서, 「밀렸다」까지만 말하고 「그래서 뭘 열면 되나」는 말하지 못했다.

    ※ 한계를 적어 둔다 — 원장에 **「첫 동작」 전용 칸이 없다.** `무엇`의 첫 문장은
      「무엇을 하는가」이지 「어떻게 시작하는가」가 아니라서, 시작 방법이 둘째 문장에
      있는 루틴은 그 줄을 놓친다(`pipeline-run`의 「세션에 『파이프라인 돌려줘』 한 마디」가
      그렇다). 여기서 문장을 **골라내는 규칙을 지어내지 않는다** — 그건 기계가 사람의
      뜻을 추측하는 일이다. 고치려면 원장에 칸을 하나 두는 것이 맞다.
    """
    skills = row.get("스킬") or []
    if skills:
        return f"스킬 {skills[0]}"
    what = str(row.get("무엇") or "").strip()
    if not what:
        return ""
    head = re.split(r"(?<=다)\.\s|(?<=[.!?])\s", what, maxsplit=1)[0].strip()
    return head if len(head) <= 70 else head[:69] + "…"


def _line(row: dict[str, Any], today: str, date_label: str = "예정") -> str:
    """목록 한 줄 — 이름 · 걸리는 시간 · 예정일 · 며칠 지났나."""
    minutes = row.get("시간_분") or 0
    line = f"  · {row['이름']}  ({minutes}분)"
    due = row.get("다음_예정")
    if due:
        line += f" · {due} {date_label}"
        over = _days_over(row, today)
        if over:
            line += f" · {over}일 지남"
    return line


def _priority(rows: list[dict[str, Any]], today: str) -> list[dict[str, Any]]:
    """먼저 할 것 — 기한을 넘긴 것 중에서 고른다.

    규칙은 결정적이다(R): **더 오래 밀린 것 먼저, 같으면 빨리 끝나는 것 먼저.**
    지어낸 중요도 가중치를 쓰지 않는다 — 무엇이 더 중한지는 사람이 아는 것이고,
    기계가 확실히 아는 것은 「얼마나 오래 밀렸나」와 「얼마나 걸리나」뿐이다.
    """
    over = [
        r for r in rows
        if r.get("상태") in PRIORITY_STATUSES and _days_over(r, today) > 0
    ]
    over.sort(key=lambda r: (-_days_over(r, today), r.get("시간_분") or 0, str(r.get("id"))))
    return over[:PRIORITY_LIMIT]


def build_routine_digest(calendar: dict[str, Any]) -> str:
    """보낼 본문. 빈 날에도 한 줄은 낸다 — 침묵과 고장을 가를 수 있어야 한다."""
    rows: list[dict[str, Any]] = calendar["루틴"]
    by_id = {r["id"]: r for r in rows}

    today = [by_id[i] for i in _today_ids(calendar) if i in by_id]
    # 「이번주 표」는 daily를 일부러 뺀다(표가 어지러워져서). 사람이 손대는 daily는 따로 넣는다.
    daily = [r for r in rows if r["주기"] == "daily" and "사람" in str(r.get("누가", ""))]

    as_of = str(calendar.get("생성일", ""))
    lines = [f"*루틴 리마인드* · {as_of} ({calendar.get('요일', '')})"]
    said = 0

    # ① 먼저 할 것 셋 — 여기만 자세히 적는다.
    #    아래 목록에서는 뺀다. 같은 줄을 두 번 읽히면 「먼저」가 강조가 아니라 소음이 된다.
    first = _priority(rows, as_of)
    if first:
        said += len(first)
        lines.append("\n*먼저 이것부터*")
        for n, r in enumerate(first, 1):
            where = r.get("자리") or "?"
            minutes = r.get("시간_분") or 0
            # 「N일 지남」과 「예정일」을 둘 다 남긴다. 일수만 있으면 분기 루틴이 언제
            # 걸린 것인지 알 수 없고, 날짜만 있으면 사람이 빼기를 해야 한다.
            due = r.get("다음_예정")
            when = f"{_days_over(r, as_of)}일 지남" + (f" ({due} 예정)" if due else "")
            lines.append(f" {n}. {r['이름']}  · {when} · {where} · {minutes}분")
            step = _first_step(r)
            if step:
                lines.append(f"    → {step}")

    def block(title: str, items: list[dict[str, Any]], date_label: str = "예정") -> None:
        nonlocal said
        if not items:
            return
        said += len(items)
        lines.append(f"\n{title} {len(items)}")
        for r in items:
            if date_label == "":
                minutes = r.get("시간_분") or 0
                lines.append(f"  · {r['이름']}  ({minutes}분){_overdue_mark(r, '')}")
            else:
                lines.append(_line(r, as_of, date_label))

    # 오늘 것이 그다음이다 — 아침에 보는 사람이 제일 먼저 알아야 할 것이기 때문이다.
    seen = {r["id"] for r in today + daily} | {r["id"] for r in first}
    block("오늘", [r for r in today + daily if r["id"] not in {x["id"] for x in first}], "")
    for status, title, date_label in STATUS_TITLES:
        block(title, [r for r in rows if r["상태"] == status and r["id"] not in seen], date_label)

    # ② 기한을 넘긴 「기록 없음」 — 지금까지 통째로 조용했던 자리다.
    #    2026-09-23 실측: 월별 활동보고 20일 · 청구·정산 15일 · 매크로 갱신 11일이
    #    기한을 넘겼는데 알림이 한 줄도 내지 않았다. 「기록 없음 12건을 매일 보내면
    #    소음」이라 뺀 것은 옳았지만, **기한이 지난 것까지 뺀 것은 과했다.**
    #    제목을 「밀렸습니다」로 쓰지 않는다 — 안 한 것인지 기록만 없는 것인지 모른다.
    unknown = [
        r for r in rows
        if r["상태"] == "기록 없음" and r["id"] not in seen and _days_over(r, as_of) > 0
    ]
    unknown.sort(key=lambda r: (-_days_over(r, as_of), str(r.get("id"))))
    block("기록이 없어 모릅니다 (기한 지남)", unknown, "예정이었음")

    if not said:
        lines.append("\n오늘 잡힌 루틴이 없습니다.")

    총계 = calendar.get("집계") or {}
    요약 = " · ".join(f"{k} {v}" for k, v in sorted(총계.items()))
    lines.append(f"\n_전체 {len(rows)}개 — {요약}_")
    return "\n".join(lines)


def send_slack_message(config: SlackConfig, text: str) -> None:
    payload = json.dumps({"text": text}, ensure_ascii=False).encode("utf-8")
    # URL이 깨져 있으면(잘린 Secret · 스킴 누락) Request()가 **날것의 ValueError**를 낸다.
    # 그대로 새어 나가면 이 함수의 계약이 깨진다 — 부르는 쪽은 SlackDeliveryError만
    # 잡으므로, 잘못 넣은 Secret 하나가 멀쩡한 다른 채널까지 같이 죽인다.
    try:
        request = urllib.request.Request(
            config.webhook_url.strip(),
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
    except ValueError as error:
        raise SlackDeliveryError(
            f"{ENV_WEBHOOK} 이 쓸 수 있는 URL이 아닙니다({error}). "
            "https://hooks.slack.com/services/ 로 시작해야 합니다 — "
            "Secret이 통째로 붙여졌는지 보십시오."
        ) from error
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = response.read().decode("utf-8", errors="replace")
            status = response.getcode()
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace").strip()
        if error.code in {401, 403}:
            raise SlackDeliveryError(
                f"Slack이 Webhook URL을 거부했습니다(HTTP {error.code}). "
                f"{ENV_WEBHOOK} 이 맞는지, 앱이 워크스페이스에서 지워지지 않았는지 보십시오. "
                f"응답: {body or '(없음)'}"
            ) from error
        if error.code == 404:
            raise SlackDeliveryError(
                "Slack이 Webhook을 찾지 못했습니다(HTTP 404). URL이 폐기됐을 수 있습니다 — "
                f"Slack 앱 화면에서 다시 만들어 {ENV_WEBHOOK} 을 갈아 주십시오. 응답: {body or '(없음)'}"
            ) from error
        if error.code == 400:
            raise SlackDeliveryError(
                f"Slack이 본문을 거부했습니다(HTTP 400). 응답: {body or '(없음)'}"
            ) from error
        raise SlackDeliveryError(
            f"Slack이 HTTP {error.code} 를 냈습니다. 응답: {body or '(없음)'}"
        ) from error
    except urllib.error.URLError as error:
        raise SlackDeliveryError(
            f"Slack에 닿지 못했습니다: {error.reason}. 네트워크나 프록시를 보십시오."
        ) from error
    except TimeoutError as error:
        raise SlackDeliveryError("Slack 보내기가 20초 안에 안 끝났습니다.") from error

    if status != 200 or body.strip() != "ok":
        raise SlackDeliveryError(f"Slack 보내기가 실패했습니다. HTTP {status} · 응답: {body!r}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="루틴 리마인드를 Slack으로 보냅니다.")
    ap.add_argument("--calendar", type=Path, default=DEFAULT_CALENDAR)
    ap.add_argument("--dry-run", action="store_true", help="보내지 않고 본문만 보여 줍니다")
    ap.add_argument(
        "--quiet-when-empty",
        action="store_true",
        help="알릴 것이 하나도 없으면 보내지 않습니다 (예약에서 쓰기 좋습니다)",
    )
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        calendar = load_calendar(args.calendar)
        text = build_routine_digest(calendar)
    except SlackDeliveryError as error:
        print(f"보내지 않았습니다: {error}")
        return 1

    nothing = "오늘 잡힌 루틴이 없습니다." in text
    if args.quiet_when_empty and nothing:
        print("알릴 것이 없어 보내지 않았습니다.")
        return 0

    if args.dry_run:
        print("── 보낼 본문 (실제로 보내지 않았습니다) ──")
        print(text)
        return 0

    webhook = os.environ.get(ENV_WEBHOOK, "").strip()
    if not webhook:
        # 비밀값이 없다고 터뜨리지 않는다 — 알림이 없는 것과 파이프라인이 깨진 것은 다르다.
        print(f"{ENV_WEBHOOK} 이 없어 보내지 않았습니다. 본문은 아래와 같았습니다:")
        print(text)
        return 0

    try:
        send_slack_message(SlackConfig(webhook_url=webhook), text)
    except SlackDeliveryError as error:
        print(f"보내기 실패: {error}")
        return 1
    print("Slack으로 보냈습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
