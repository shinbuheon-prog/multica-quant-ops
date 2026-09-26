"""여러 채널로 보내는 자리 — 표기 변환·길이 가드·채널 고르기를 센다.

## 왜 생겼나 (2026-09-22)

회사 Slack 워크스페이스에 **앱 설치 권한이 없어** Webhook URL을 못 받았다.
Discord 개인 서버는 승인 없이 바로 되고, 이 레포에는 `discord_notify.py`가 이미 있었다.

## 무엇을 보나

**본문 만드는 것은 안 본다** — 그건 `test_slack_notify.py`가 이미 센다.
여기서 지키는 것은 「같은 본문을 채널이 요구하는 모양으로만 바꿔 보낸다」 하나다.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from multica_quant_ops import routine_notify as rn


def _calendar() -> dict[str, Any]:
    return {
        "생성일": "2026-09-22",
        "요일": "화",
        "이번주": {"표": {"화": ["a"]}},
        "집계": {"밀림": 1},
        "루틴": [
            {"id": "a", "이름": "오늘 것", "주기": "weekly", "상태": "정상",
             "시간_분": 15, "누가": "사람"},
            {"id": "b", "이름": "밀린 것", "주기": "weekly", "상태": "밀림",
             "시간_분": 30, "누가": "사람", "다음_예정": "2026-09-10"},
        ],
    }


# ── 표기 변환 ───────────────────────────────────────────────────────────


def test_굵게가_Discord_표기로_바뀐다() -> None:
    assert rn.to_discord_markdown("*루틴 리마인드* · 2026-09-22") == (
        "**루틴 리마인드** · 2026-09-22"
    )


def test_기울임은_안_건드린다() -> None:
    """`_x_`는 Slack과 Discord가 같다. 건드리면 멀쩡한 것을 깨뜨린다."""
    assert rn.to_discord_markdown("_전체 20개 — 밀림 4_") == "_전체 20개 — 밀림 4_"


def test_이미_굵은_것을_두_번_굵게_하지_않는다() -> None:
    assert rn.to_discord_markdown("**이미 굵다**") == "**이미 굵다**"


def test_글머리의_가운뎃점은_별표와_안_부딪힌다() -> None:
    line = "  · 심층분석 1종목 (stock-deep-analysis 스킬)  (120분)"
    assert rn.to_discord_markdown(line) == line


def test_진짜_본문이_통째로_변환돼도_줄수가_같다() -> None:
    text = rn.build_routine_digest(_calendar())
    assert len(rn.to_discord_markdown(text).split("\n")) == len(text.split("\n"))


# ── 길이 가드 ───────────────────────────────────────────────────────────


def test_한도_안이면_한_글자도_안_바꾼다() -> None:
    text = rn.build_routine_digest(_calendar())
    assert len(text) < rn.DISCORD_LIMIT
    assert rn.clip(text) == text


def test_넘치면_한도_안으로_줄인다() -> None:
    text = "\n".join(f"  · 줄 {i}" for i in range(500))
    out = rn.clip(text)
    assert len(out) <= rn.DISCORD_LIMIT


def test_잘랐으면_잘랐다고_본문에_적는다() -> None:
    """조용히 잘리면 사람은 마지막 줄이 원래 없는 줄 안다."""
    out = rn.clip("\n".join(f"  · 줄 {i}" for i in range(500)))
    assert "줄 잘렸습니다" in out
    assert "Actions 로그" in out


def test_자른_줄수를_세어_말한다() -> None:
    text = "\n".join(["가" * 100] * 30)          # 30줄 · 약 3000자
    out = rn.clip(text, limit=500)
    남은 = [ln for ln in out.split("\n") if "잘렸습니다" not in ln]
    적힌수 = int(out.rsplit("…", 1)[1].split("줄")[0])
    assert 적힌수 == 30 - len(남은)


# ── 채널 고르기 ─────────────────────────────────────────────────────────


def test_설정된_채널에만_보낸다(monkeypatch: pytest.MonkeyPatch) -> None:
    보낸것: list[str] = []
    monkeypatch.setattr(rn, "send_discord_message", lambda c, m: 보낸것.append("discord"))
    sent, failed = rn.deliver("본문", {"DISCORD_WEBHOOK_URL": "https://x"})
    assert sent == ["Discord"] and failed == []
    assert 보낸것 == ["discord"]


def test_둘_다_켜_두면_둘_다_간다(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rn, "send_discord_message", lambda c, m: None)
    monkeypatch.setattr(
        "multica_quant_ops.slack_notify.send_slack_message", lambda c, t: None
    )
    sent, failed = rn.deliver(
        "본문", {"DISCORD_WEBHOOK_URL": "https://x", "SLACK_WEBHOOK_URL": "https://y"}
    )
    assert sent == ["Discord", "Slack"] and failed == []


def test_아무것도_없으면_보낸_것도_실패도_없다() -> None:
    """비밀값이 없는 것은 **고장이 아니다.** 여기서 실패로 세면 CI가 빨개진다."""
    assert rn.deliver("본문", {}) == ([], [])


def test_한_채널이_죽어도_다음_채널은_계속_보낸다(monkeypatch: pytest.MonkeyPatch) -> None:
    def 터진다(config: Any, message: str) -> None:
        raise rn.DiscordDeliveryError("웹후크가 폐기됐습니다")

    monkeypatch.setattr(rn, "send_discord_message", 터진다)
    monkeypatch.setattr(
        "multica_quant_ops.slack_notify.send_slack_message", lambda c, t: None
    )
    sent, failed = rn.deliver(
        "본문", {"DISCORD_WEBHOOK_URL": "https://x", "SLACK_WEBHOOK_URL": "https://y"}
    )
    assert sent == ["Slack"]
    assert len(failed) == 1 and "웹후크가 폐기됐습니다" in failed[0]


def test_URL이_깨져도_다음_채널은_계속_보낸다(monkeypatch: pytest.MonkeyPatch) -> None:
    """★ 2026-09-22 — 시험이 있었는데도 뚫렸다 (PR #13, Codex 봇이 잡음)

    「한 채널이 죽어도 다음 채널은 간다」를 세는 시험이 이미 있었지만,
    **터지는 방식을 하나만** 세고 있었다(DiscordDeliveryError). 잘린 Secret처럼
    URL이 깨지면 `urllib.request.Request()`가 **날것의 ValueError**를 내고,
    그건 아무도 안 잡아 deliver()를 통째로 뚫고 나갔다 — 멀쩡한 Slack까지 죽었다.

    Secret을 잘못 붙여 넣는 것은 **가장 흔한 사고**다. 실물로 재현해서 센다
    (가짜 예외를 던지는 대신 진짜 깨진 URL을 넣는다 — 그래야 같은 구멍이 다시 안 뚫린다).
    """
    보낸것: list[str] = []
    monkeypatch.setattr(
        "multica_quant_ops.slack_notify.send_slack_message",
        lambda c, t: 보낸것.append("slack"),
    )
    sent, failed = rn.deliver(
        "본문",
        {
            "DISCORD_WEBHOOK_URL": "discord.com/api/webhooks/스킴이-없다",
            "SLACK_WEBHOOK_URL": "https://hooks.slack.com/services/X",
        },
    )
    assert 보낸것 == ["slack"], "Discord가 깨졌다고 Slack까지 죽으면 안 된다"
    assert sent == ["Slack"]
    assert len(failed) == 1
    assert "DISCORD_WEBHOOK_URL" in failed[0], "무엇을 고쳐야 하는지 이름으로 말해야 한다"


def test_Slack_URL이_깨진_것도_사람_말로_말한다() -> None:
    sent, failed = rn.deliver("본문", {"SLACK_WEBHOOK_URL": "hooks.slack.com/스킴이-없다"})
    assert sent == []
    assert len(failed) == 1 and "SLACK_WEBHOOK_URL" in failed[0]


def test_Discord로_갈_때만_변환한다(monkeypatch: pytest.MonkeyPatch) -> None:
    """Slack에 `**굵게**`를 보내면 별표가 그대로 보인다. 채널마다 다르게 가야 한다."""
    받은것: dict[str, str] = {}
    monkeypatch.setattr(
        rn, "send_discord_message", lambda c, m: 받은것.__setitem__("discord", m)
    )
    monkeypatch.setattr(
        "multica_quant_ops.slack_notify.send_slack_message",
        lambda c, t: 받은것.__setitem__("slack", t),
    )
    rn.deliver("*제목*", {"DISCORD_WEBHOOK_URL": "https://x", "SLACK_WEBHOOK_URL": "https://y"})
    assert 받은것["discord"] == "**제목**"
    assert 받은것["slack"] == "*제목*"


# ── 명령줄 ──────────────────────────────────────────────────────────────


def _write(tmp_path: Path) -> Path:
    path = tmp_path / "cal.json"
    path.write_text(json.dumps(_calendar(), ensure_ascii=False), encoding="utf-8")
    return path


def test_드라이런은_두_모양을_다_보여_준다(tmp_path: Path, capsys: Any) -> None:
    assert rn.main(["--calendar", str(_write(tmp_path)), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "*루틴 리마인드*" in out
    assert "**루틴 리마인드**" in out, "Discord로 갈 모양을 미리 못 보면 설치하고 나서야 안다"


def test_채널이_없어도_종료코드_0이고_본문을_찍는다(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    assert rn.main(["--calendar", str(_write(tmp_path))]) == 0
    assert "루틴 리마인드" in capsys.readouterr().out


def test_보내기가_실패하면_종료코드_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def 터진다(config: Any, message: str) -> None:
        raise rn.DiscordDeliveryError("거절당했습니다")

    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://x")
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    monkeypatch.setattr(rn, "send_discord_message", 터진다)
    assert rn.main(["--calendar", str(_write(tmp_path))]) == 1


def test_달력이_없으면_무엇을_해야_하는지_말한다(tmp_path: Path, capsys: Any) -> None:
    assert rn.main(["--calendar", str(tmp_path / "없다.json")]) == 1
    assert "9ae" in capsys.readouterr().out


# ── --append: 태깅 한 줄을 아침 알림 끝에 (2026-09-23) ─────────────────────────


def _empty(tmp_path: Path) -> Path:
    path = tmp_path / "empty.json"
    path.write_text(json.dumps({"생성일": "2026-09-22", "요일": "화", "이번주": {"표": {}},
                                "집계": {}, "루틴": []}, ensure_ascii=False), encoding="utf-8")
    return path


def test_덧붙인_글은_루틴_본문_끝에_간다(tmp_path: Path, capsys: Any) -> None:
    extra = tmp_path / "digest.txt"
    extra.write_text("*태깅* — 자산 1 · 의미 1 · 빈칸 0 · 검사 NG 0", encoding="utf-8")
    assert rn.main(["--calendar", str(_write(tmp_path)), "--append", str(extra), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert out.index("루틴 리마인드") < out.index("*태깅*"), "태깅 줄은 루틴 뒤에 붙는다"
    assert "**태깅**" in out, "Discord 모양으로도 바뀐다"


def test_덧붙일_글이_없어도_루틴은_간다(tmp_path: Path, capsys: Any) -> None:
    """곁가지가 본줄기를 막으면 안 된다."""
    assert rn.main(["--calendar", str(_write(tmp_path)), "--append",
                    str(tmp_path / "없다.txt"), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "루틴만 보냅니다" in out and "루틴 리마인드" in out


def test_루틴이_없는_날_주의가_없으면_조용하다(tmp_path: Path, capsys: Any) -> None:
    extra = tmp_path / "digest.txt"
    extra.write_text("*태깅* — 자산 1 · 의미 1 · 빈칸 0 · 검사 NG 0", encoding="utf-8")
    assert rn.main(["--calendar", str(_empty(tmp_path)), "--append", str(extra),
                    "--quiet-when-empty", "--dry-run"]) == 0
    assert "알릴 것이 없어 보내지 않았습니다" in capsys.readouterr().out


def test_루틴이_없는_날에도_주의가_있으면_보낸다(tmp_path: Path, capsys: Any) -> None:
    """나빠진 것을 조용히 삼키면 모니터링이 아니다."""
    extra = tmp_path / "digest.txt"
    extra.write_text(f"*태깅* — 자산 1 · 의미 0 · 빈칸 1 · 검사 NG 1\n  · {rn.WARN} 검사 NG 1건",
                     encoding="utf-8")
    assert rn.main(["--calendar", str(_empty(tmp_path)), "--append", str(extra),
                    "--quiet-when-empty", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "알릴 것이 없어" not in out and rn.WARN in out


def test_주의_표식은_태깅_쪽과_같은_낱말이다() -> None:
    """두 모듈이 서로를 불러오지 않으려고 같은 값을 두 번 적었다 — 갈라지면 여기서 깨진다."""
    from multica_quant_ops.tagging import stats

    assert rn.WARN == stats.WARN
