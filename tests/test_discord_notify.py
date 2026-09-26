import json
import urllib.error
from pathlib import Path
from typing import Self

import pytest

from multica_quant_ops.discord_notify import (
    DiscordConfig,
    DiscordDeliveryError,
    build_discord_message,
    build_discord_network_error_message,
    main,
    normalize_discord_webhook_url,
    parse_discord_error_body,
    send_discord_message,
)


def build_sample_payload() -> dict[str, object]:
    return {
        "generated_at": "2026-04-13T17:37:39",
        "overview": {
            "total_tickers": 3,
            "ready_tickers": 0,
            "blocked_tickers": 3,
            "alpha_vantage_used_calls": 21,
            "alpha_vantage_daily_limit": 25,
            "alpha_vantage_remaining_calls": 4,
        },
        "dashboard": [
            {
                "symbol": "AAPL",
                "signal_direction": "long",
                "paper_execution_ready": False,
                "blocked_stage": "backtest",
                "remaining_calls": 10,
                "latest_audit_actor": "BacktestAgent",
                "latest_audit_task": "Backtest strategy for AAPL",
                "latest_audit_status": "blocked",
            },
            {
                "symbol": "MSFT",
                "signal_direction": "flat",
                "paper_execution_ready": False,
                "blocked_stage": "backtest",
                "remaining_calls": 7,
            },
        ],
        "incidents": [
            {
                "headline": "Incident detected for AAPL: backtest.",
            }
        ],
    }


def test_build_discord_message_contains_key_sections() -> None:
    message = build_discord_message(build_sample_payload())

    assert "[Quant Ops 알림]" in message
    assert "상태: 주의" in message
    assert "AAPL: 시그널 long" in message
    assert "최근 인시던트" in message
    assert "paper-trading 운영 상태 요약" in message


def test_parse_discord_error_body_returns_message() -> None:
    body = json.dumps({"message": "Unknown Webhook"})
    assert parse_discord_error_body(body) == "Unknown Webhook"


def test_normalize_discord_webhook_url_rewrites_legacy_domain() -> None:
    url = "https://discordapp.com/api/webhooks/1/token"
    assert normalize_discord_webhook_url(url) == "https://discord.com/api/webhooks/1/token"


def test_build_discord_network_error_message_for_connection_refused() -> None:
    error = urllib.error.URLError(ConnectionRefusedError(10061, "connection refused"))
    message = build_discord_network_error_message(error)
    assert "connection was refused" in message
    assert "discord.com" in message


def test_send_discord_message_reports_invalid_webhook(monkeypatch) -> None:
    class FakeHttpError(urllib.error.HTTPError):
        def __init__(self) -> None:
            super().__init__(
                url="https://discord.com/api/webhooks/1/abc",
                code=404,
                msg="Not Found",
                hdrs=None,
                fp=None,
            )

        def read(self) -> bytes:
            return json.dumps({"message": "Unknown Webhook"}).encode("utf-8")

    def fake_urlopen(*args: object, **kwargs: object) -> object:
        raise FakeHttpError()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    with pytest.raises(DiscordDeliveryError, match="DISCORD_WEBHOOK_URL"):
        send_discord_message(DiscordConfig(webhook_url="https://discord.invalid"), "hello")


def test_main_prints_message_in_dry_run(monkeypatch, tmp_path: Path) -> None:
    # test-artifacts/는 .gitignore라 CI 체크아웃에 없다 — 2026-09-26 PR #20에서 이 시험을 CI에 걸자 터졌다
    export_path = tmp_path / "discord-dashboard-export.json"
    export_path.write_text(json.dumps(build_sample_payload(), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(
        "sys.argv",
        [
            "discord_notify",
            "--dashboard-export",
            str(export_path),
            "--dry-run",
        ],
    )

    assert main() == 0


def test_main_exits_with_operator_friendly_message_on_delivery_error(
    monkeypatch,
    tmp_path: Path,
) -> None:
    export_path = tmp_path / "discord-dashboard-export-delivery-error.json"
    export_path.write_text(json.dumps(build_sample_payload(), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["discord_notify", "--dashboard-export", str(export_path)])
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.invalid")

    def fake_send(*args: object, **kwargs: object) -> None:
        raise DiscordDeliveryError("Discord webhook connection was refused.")

    monkeypatch.setattr("multica_quant_ops.discord_notify.send_discord_message", fake_send)

    with pytest.raises(SystemExit, match="Discord webhook connection was refused."):
        main()


def test_URL이_깨지면_ValueError가_아니라_자기_예외를_낸다() -> None:
    """★ 2026-09-22 (PR #13) — 이 함수의 계약은 「DiscordDeliveryError를 낸다」다.

    잘린 Secret처럼 URL이 깨지면 `Request()`가 날것의 ValueError를 냈고, 부르는 쪽은
    전부 DiscordDeliveryError만 잡으므로 그게 그대로 새어 나갔다.
    routine_notify는 다음 채널을 못 가게 됐고, fundamentals/notify.py도 같은 구멍이었다.
    """
    import pytest as _pytest

    from multica_quant_ops.discord_notify import (
        DiscordConfig,
        DiscordDeliveryError,
        send_discord_message,
    )

    with _pytest.raises(DiscordDeliveryError) as caught:
        send_discord_message(DiscordConfig(webhook_url="discord.com/스킴이-없다"), "본문")
    assert "DISCORD_WEBHOOK_URL" in str(caught.value)


def test_Discord가_요구하는_User_Agent를_붙인다(monkeypatch: "pytest.MonkeyPatch") -> None:
    """★ 2026-09-22 (PR #13) — 시험은 다 통과했는데 **실제로는 한 번도 안 갔다.**

    Discord는 Cloudflare 뒤에 있고, urllib 기본 서명(`Python-urllib/3.11`)을
    「error code: 1010」으로 막는다. 로컬 시험은 전부 send를 가짜로 바꿔 놓아서
    이걸 못 잡았고, 이 레포의 다른 호출자(fundamentals/notify.py)는 아직 없는 파일을
    보고 돌아서 **한 번도 discord.com에 닿은 적이 없었다.**

    그래서 여기서는 **보내는 요청 자체**를 붙들어 헤더를 센다.
    """
    import urllib.request as _ur

    from multica_quant_ops.discord_notify import (
        USER_AGENT,
        DiscordConfig,
        send_discord_message,
    )

    잡은것: dict[str, object] = {}

    class _응답:
        def read(self) -> bytes:
            return b""

        def getcode(self) -> int:
            return 204

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *a: object) -> None:
            return None

    def _가짜열기(request: object, timeout: int = 0) -> "_응답":
        잡은것["headers"] = dict(request.headers)  # type: ignore[attr-defined]
        return _응답()

    monkeypatch.setattr(_ur, "urlopen", _가짜열기)
    send_discord_message(
        DiscordConfig(webhook_url="https://discord.com/api/webhooks/1/x"), "본문"
    )

    headers = 잡은것["headers"]
    assert isinstance(headers, dict)
    # urllib이 헤더 이름을 Title-Case로 바꾼다
    assert headers.get("User-agent") == USER_AGENT, (
        "User-Agent가 없으면 Cloudflare가 1010으로 막는다 — 시험은 통과해도 실물은 안 간다"
    )


def test_1010은_URL_탓으로_돌리지_않는다(monkeypatch: "pytest.MonkeyPatch") -> None:
    """엉뚱한 곳을 보게 만드는 메시지는 없는 것보다 나쁘다.

    1010은 Secret이 틀린 것이 아니라 **클라이언트 서명**이 막힌 것이다.
    「DISCORD_WEBHOOK_URL을 확인하라」고 하면 사람은 멀쩡한 Secret을 한참 들여다본다.
    """
    import urllib.error as _ue
    import urllib.request as _ur

    import pytest as _pytest

    from multica_quant_ops.discord_notify import (
        DiscordConfig,
        DiscordDeliveryError,
        send_discord_message,
    )

    def _막힌다(request: object, timeout: int = 0) -> None:
        raise _ue.HTTPError(
            "https://discord.com/api/webhooks/1/x", 403, "Forbidden", {},  # type: ignore[arg-type]
            __import__("io").BytesIO(b"error code: 1010"),
        )

    monkeypatch.setattr(_ur, "urlopen", _막힌다)
    with _pytest.raises(DiscordDeliveryError) as caught:
        send_discord_message(
            DiscordConfig(webhook_url="https://discord.com/api/webhooks/1/x"), "본문"
        )
    말 = str(caught.value)
    assert "User-Agent" in 말
    assert "not the problem" in 말, "URL을 보라고 하면 안 된다"
