"""루틴 리마인드를 **설정된 채널마다** 보낸다 (Discord · Slack).

## 왜 이 모듈이 생겼나 (2026-09-22)

`SLACK_WEBHOOK_URL`을 넣으려다 회사 워크스페이스에서 막혔다 —
「클래스 메서드 그룹에 앱을 설치할 권한이 없습니다」. 앱은 만들어지는데 설치가 안 되고,
설치가 안 되면 Webhook URL이 안 나온다. 승인이 언제 날지 모르니 그날 발사를 놓친다.

Discord 개인 서버는 **승인도 앱 설치도 없이** 채널 설정에서 웹후크가 바로 나온다.
그리고 이 레포에는 `discord_notify.py`가 시험과 함께 이미 있었다 —
보내는 쪽을 새로 만들 이유가 없다. 재사용한다.

## 채널을 고르지 않는다 — 설정된 곳에 전부 보낸다

`fundamentals/notify.py`가 이미 그 자세다(없는 채널은 건너뛰고 실패시키지 않는다).
둘 다 켜 두면 둘 다 간다. **하나를 고르게 만들면 「왜 안 오지」의 원인이 하나 더 는다.**

## 본문은 여기서 만들지 않는다

`slack_notify.build_routine_digest()`가 만든 것을 **그대로** 쓴다. 채널마다 본문을
따로 만들면 반드시 어긋나고, 어긋난 쪽이 알림이면 사람은 틀린 것을 믿는다.
채널이 요구하는 **표기와 길이만** 여기서 맞춘다.

★ 남은 빚: 본문 만드는 코드가 아직 `slack_notify.py`에 있다. 이름이 사실과 어긋난다
  (Slack 전용이 아니라 루틴 공용이다). 옮기면 시험 20여 개가 같이 움직여야 해서
  이번에는 두었다 — **지금 적어 두지 않으면 다음 사람이 그 이름을 믿는다.**
"""

import argparse
import os
import re
from collections.abc import Mapping
from pathlib import Path

from multica_quant_ops.discord_notify import (
    DiscordConfig,
    DiscordDeliveryError,
    send_discord_message,
)
from multica_quant_ops.slack_notify import (
    DEFAULT_CALENDAR,
    SlackConfig,
    SlackDeliveryError,
    build_routine_digest,
    load_calendar,
)

# 덧붙인 글에 이 낱말로 시작하는 줄이 있으면 「알릴 것이 있다」로 본다 (tagging.stats.WARN과 같은 값).
# 여기서 tagging을 불러오지 않는다 — 알림 모듈이 태깅 패키지에 묶이면 둘 중 하나만 고칠 수 없다.
WARN = "주의:"

ENV_DISCORD = "DISCORD_WEBHOOK_URL"
ENV_SLACK = "SLACK_WEBHOOK_URL"

# Discord `content`의 한도. 넘으면 400으로 거절당한다.
DISCORD_LIMIT = 2000

# 굵게 표기가 다르다 — Slack은 `*x*`, Discord는 `**x**`.
# 그냥 보내면 제목이 *기울임*으로 나온다. 잘못된 건 아니지만 제목이 제목으로 안 보인다.
# 본문의 글머리는 `·`라 별표와 부딪히지 않는다. 기울임(`_x_`)은 양쪽이 같아 안 건드린다.
_BOLD = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")


def to_discord_markdown(text: str) -> str:
    return _BOLD.sub(r"**\1**", text)


def clip(text: str, limit: int = DISCORD_LIMIT) -> str:
    """한도를 넘으면 **줄 단위로** 자르고, 잘랐다는 사실을 본문에 남긴다.

    조용히 잘리면 사람은 마지막 줄이 원래 없는 줄 안다. 지금 본문은 400자쯤이라
    닿을 일이 드물지만, 밀린 것이 쌓이면 늘어나는 쪽이라 미리 막는다.
    """
    if len(text) <= limit:
        return text
    lines = text.split("\n")
    cut = 0
    while lines:
        cut += 1
        body = "\n".join(lines[:-1])
        mark = f"\n…{cut}줄 잘렸습니다 — 전체는 Actions 로그에 있습니다"
        if len(body) + len(mark) <= limit:
            return body + mark
        lines = lines[:-1]
    return text[:limit]


def deliver(text: str, env: Mapping[str, str] | None = None) -> tuple[list[str], list[str]]:
    """설정된 채널마다 보낸다. (보낸 채널, 사람이 읽을 실패 사유) 를 낸다.

    한 채널이 실패해도 **다음 채널은 계속 보낸다** — Discord가 죽었다고 Slack까지
    막을 이유가 없다.
    """
    source: Mapping[str, str] = os.environ if env is None else env
    sent: list[str] = []
    failed: list[str] = []

    discord = (source.get(ENV_DISCORD) or "").strip()
    if discord:
        try:
            send_discord_message(DiscordConfig(webhook_url=discord), clip(to_discord_markdown(text)))
            sent.append("Discord")
        except DiscordDeliveryError as error:
            failed.append(f"Discord: {error}")
    else:
        print(f"{ENV_DISCORD} 이 없어 Discord는 건너뜁니다.")

    slack = (source.get(ENV_SLACK) or "").strip()
    if slack:
        # 늦게 import 한다 — Slack을 안 쓰는 회차에서 urllib 경로를 건드리지 않는다.
        from multica_quant_ops.slack_notify import send_slack_message

        try:
            send_slack_message(SlackConfig(webhook_url=slack), text)
            sent.append("Slack")
        except SlackDeliveryError as error:
            failed.append(f"Slack: {error}")
    else:
        print(f"{ENV_SLACK} 이 없어 Slack은 건너뜁니다.")

    return sent, failed


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="루틴 리마인드를 설정된 채널로 보냅니다.")
    ap.add_argument("--calendar", type=Path, default=DEFAULT_CALENDAR)
    ap.add_argument("--dry-run", action="store_true", help="보내지 않고 본문만 보여 줍니다")
    ap.add_argument(
        "--quiet-when-empty",
        action="store_true",
        help="알릴 것이 하나도 없으면 보내지 않습니다 (예약에서 쓰기 좋습니다)",
    )
    ap.add_argument(
        "--append",
        type=Path,
        default=None,
        help="본문 끝에 붙일 글 (예: `tagging.cli stats --digest` 출력). "
        f"「{WARN}」 줄이 있으면 루틴이 없는 날에도 보냅니다",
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

    extra = ""
    if args.append is not None:
        # 덧붙일 글이 없어도 루틴 알림은 간다 — 곁가지가 본줄기를 막으면 안 된다.
        if args.append.exists():
            extra = args.append.read_text(encoding="utf-8").strip()
        else:
            print(f"덧붙일 글 {args.append} 이 없어 루틴만 보냅니다.")
    warned = WARN in extra
    if extra:
        text = f"{text}\n\n{extra}"

    if args.quiet_when_empty and "오늘 잡힌 루틴이 없습니다." in text and not warned:
        print("알릴 것이 없어 보내지 않았습니다.")
        return 0

    if args.dry_run:
        print("── 보낼 본문 (실제로 보내지 않았습니다) ──")
        print(text)
        print("\n── Discord로 갈 때의 모양 ──")
        print(clip(to_discord_markdown(text)))
        return 0

    sent, failed = deliver(text)

    if not sent and not failed:
        # 비밀값이 없다고 터뜨리지 않는다 — 알림이 없는 것과 파이프라인이 깨진 것은 다르다.
        print("보낼 채널이 하나도 설정되지 않았습니다. 본문은 아래와 같았습니다:")
        print(text)
        return 0

    for reason in failed:
        print(f"보내기 실패: {reason}")
    if sent:
        print(f"보냈습니다: {' · '.join(sent)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
