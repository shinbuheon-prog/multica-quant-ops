"""신호 알림(tools/notify_signals.py) 시험 — B-1 · B-2.

변화분만 · 재발송 억제 · 금칙어 · 발송 실패 시 상태 미저장 · Secrets 없으면 결정함 행만 · 기준선 · 워크플로 구조.
발송기(fundamentals.notify.deliver)는 가짜로 바꾼다 — 실제 Discord/Telegram에는 나가지 않는다.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 10, 9)
NEXT = date(2026, 10, 10)


def _load():
    spec = importlib.util.spec_from_file_location("notify_signals", ROOT / "tools" / "notify_signals.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["notify_signals"] = mod
    spec.loader.exec_module(mod)
    return mod


ns = _load()
from multica_quant_ops.fundamentals.notify import DeliveryResult

EVENTS_HEAD = "run_date,ticker,event\n"
KILL_HEAD = "ticker,id,kind,status,metric,detail,source_text\n"


def write_inputs(root: Path, events: list[str], kills: list[str]) -> None:
    (root / "ops/signals").mkdir(parents=True, exist_ok=True)
    (root / "ops/quant").mkdir(parents=True, exist_ok=True)
    (root / ns.EVENTS_REL).write_text(EVENTS_HEAD + "".join(e + "\n" for e in events), encoding="utf-8")
    (root / ns.KILL_REL).write_text(KILL_HEAD + "".join(k + "\n" for k in kills), encoding="utf-8")


E1 = "2026-10-08,ALAB,50일선 상향돌파 · 급변 +24.2% (2026-10-01→2026-10-08)"
E2 = "2026-10-08,AVAV,50일선 하향돌파 (2026-10-01→2026-10-08)"
E3 = "2026-10-09,COIN,200일선 상향돌파 (2026-10-02→2026-10-09)"
K_NEAR = 'AAPL,K1,quant,근접,gross_margin_q,2026-06 47.5% vs < 47.0%,"원문 문장"'
K_OK = 'AAPL,K1,quant,미발동,gross_margin_q,2026-06 50.1% vs < 47.0%,"원문 문장"'
K_QUAL = 'AAPL,K9,qual,정성,,,"원문"'


class Sender:
    """deliver 대역 — 보낸 문구를 모으고, 결과를 정해 준 대로 돌려준다."""

    def __init__(self, sent=("discord",), failed=(), skipped=()):
        self.res = (list(sent), list(failed), list(skipped))
        self.messages: list[str] = []

    def __call__(self, message, channels, env, label=""):
        self.messages.append(message)
        return DeliveryResult(sent=self.res[0][:], failed=self.res[1][:], skipped=self.res[2][:])


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
def sender(monkeypatch) -> Sender:
    s = Sender()
    monkeypatch.setattr(ns, "deliver", s)
    return s


def state_keys(root: Path) -> set[str]:
    return set(json.loads((root / ns.STATE_REL).read_text(encoding="utf-8"))["keys"])


def inbox_file(root: Path, day: date = TODAY) -> Path:
    return root / "ops/ledgers" / f"decision_inbox_proposed_{day.strftime('%Y%m%d')}.csv"


def run(root, today=TODAY, **kw):
    return ns.run(root, today, {}, **kw)


# ── 기준선 · 변화분만 ─────────────────────────────────────────────────────────
def test_상태가_없으면_기준선만_저장하고_보내지_않는다(root, sender):
    write_inputs(root, [E1, E2], [K_NEAR])
    assert run(root) == 0
    assert sender.messages == []
    assert len(state_keys(root)) == 3
    assert not inbox_file(root).exists()


def test_지난_회차와_같으면_보내지_않는다(root, sender):
    write_inputs(root, [E1], [K_NEAR])
    run(root)
    assert run(root, NEXT) == 0
    assert sender.messages == []


def test_새로_생긴_것만_보낸다(root, sender):
    write_inputs(root, [E1], [K_OK])
    run(root)                                           # 기준선
    write_inputs(root, [E1, E3], [K_NEAR])              # E3 · 킬 근접이 새로 생김
    assert run(root, NEXT) == 0
    (msg,) = sender.messages
    assert "COIN" in msg and "AAPL" in msg
    assert "ALAB" not in msg                            # 이미 본 이벤트
    assert "200일선 상향돌파" in msg and "K1 근접" in msg


def test_킬은_발동과_근접만_본다(root, sender):
    write_inputs(root, [], [K_OK])
    run(root)
    write_inputs(root, [], [K_OK, K_QUAL, 'MSFT,K2,quant,발동,ni_yoy_q,x vs y,"원문"'])
    run(root, NEXT)
    (msg,) = sender.messages
    assert "MSFT" in msg and "K2 발동" in msg
    assert "K9" not in msg and "정성" not in msg


def test_킬_확인_대기와_데이터_부족은_알리지_않는다(root, sender):
    """2026-10-12 B-3 2차: confirm_by 전 「확인 대기」 · 방향 조건 「데이터 부족」은 발동으로 세지 않는다."""
    write_inputs(root, [], [K_OK])
    run(root)
    write_inputs(root, [], [K_OK, 'GOOGL,K1,quant,확인 대기,fcf_yoy_q,2026-06 -210.5% 문턱 충족 · confirm_by 2026-10-23(KST) 전까지 확인 대기,"원문"',
                            'BWXT,K3,quant,데이터 부족,net_debt_to_ebitda,x,"원문"'])
    run(root, NEXT)
    assert sender.messages == []
    assert not any(k.startswith(("kill|GOOGL", "kill|BWXT")) for k in state_keys(root))


# ── 재발송 억제 ───────────────────────────────────────────────────────────────
def test_보낸_이벤트는_다음_회차에_다시_보내지_않는다(root, sender):
    write_inputs(root, [], [])
    run(root)
    write_inputs(root, [E1], [])
    run(root, NEXT)
    run(root, NEXT)
    run(root, NEXT)
    assert len(sender.messages) == 1


def test_킬이_풀렸다가_다시_걸리면_다시_알린다(root, sender):
    write_inputs(root, [], [K_NEAR])
    run(root)                                           # 기준선(근접 상태가 이미 알려진 것)
    write_inputs(root, [], [K_OK])
    run(root, NEXT)                                     # 풀림 — 열쇠 정리, 발송 없음
    assert sender.messages == []
    assert not any(k.startswith("kill|") for k in state_keys(root))
    write_inputs(root, [], [K_NEAR])
    run(root, date(2026, 10, 11))
    assert len(sender.messages) == 1


def test_오래된_변화_열쇠는_정리하되_파일에_남은_것은_지키지_않아도_된다(root, sender):
    write_inputs(root, ["2025-01-01,OLD,50일선 상향돌파 (a→b)"], [])
    run(root)
    write_inputs(root, [E1], [])
    run(root, NEXT)
    keys = state_keys(root)
    assert not any("OLD" in k for k in keys)
    assert any("ALAB" in k for k in keys)


# ── 발송 실패 · Secrets 없음 ──────────────────────────────────────────────────
def test_발송이_실패하면_상태도_결정함도_쓰지_않고_다음_회차에_재시도한다(root, monkeypatch):
    write_inputs(root, [], [])
    run(root)
    before = (root / ns.STATE_REL).read_text(encoding="utf-8")
    write_inputs(root, [E1], [])
    bad = Sender(sent=(), failed=("discord",))
    monkeypatch.setattr(ns, "deliver", bad)
    assert run(root, NEXT) == 1
    assert (root / ns.STATE_REL).read_text(encoding="utf-8") == before
    assert not inbox_file(root, NEXT).exists()
    good = Sender()
    monkeypatch.setattr(ns, "deliver", good)
    assert run(root, NEXT) == 0
    assert len(good.messages) == 1 and "ALAB" in good.messages[0]
    assert any("ALAB" in k for k in state_keys(root))


def test_한_채널만_성공해도_실패로_본다(root, monkeypatch):
    write_inputs(root, [], [])
    run(root)
    write_inputs(root, [E1], [])
    monkeypatch.setattr(ns, "deliver", Sender(sent=("discord",), failed=("telegram",)))
    assert run(root, NEXT) == 1
    assert not any("ALAB" in k for k in state_keys(root))


def test_Secrets가_없으면_발송을_건너뛰고_결정함_행만_적는다(root, monkeypatch):
    write_inputs(root, [], [])
    run(root)
    write_inputs(root, [E1], [K_NEAR])
    monkeypatch.setattr(ns, "deliver", Sender(sent=(), skipped=("discord", "telegram")))
    assert run(root, NEXT) == 0
    assert inbox_file(root, NEXT).is_file()
    assert any("ALAB" in k for k in state_keys(root))


def test_진짜_deliver는_Secrets가_없으면_건너뛴다(root, capsys):
    write_inputs(root, [], [])
    run(root)
    write_inputs(root, [E1], [])
    assert ns.run(root, NEXT, {}) == 0                  # env 비어 있음 → 실제 deliver가 건너뜀
    out = capsys.readouterr().out
    assert "DISCORD_WEBHOOK_URL not set" in out and "건너뛰었다" in out
    assert inbox_file(root, NEXT).is_file()


# ── 금칙어 ────────────────────────────────────────────────────────────────────
def test_문구에_금칙어가_없다(root, sender):
    write_inputs(root, [], [])
    run(root)
    write_inputs(root, [E1, E2, E3], [K_NEAR, 'MSFT,K2,quant,발동,m,d,"원문"'])
    run(root, NEXT)
    text = sender.messages[0] + inbox_file(root, NEXT).read_text(encoding="utf-8")
    for w in ns.FORBIDDEN:
        assert w not in text.lower(), w
    assert "확인" in sender.messages[0] and "지시가 아닙니다" in sender.messages[0]


def test_금칙어가_걸리면_보내지_않고_상태도_안_쓴다(root, monkeypatch, capsys):
    write_inputs(root, [], [])
    run(root)
    before = (root / ns.STATE_REL).read_text(encoding="utf-8")
    # 킬 detail(자유 문장)에 금칙어가 섞여 들어온 경우
    write_inputs(root, [], ['AAPL,K1,quant,근접,m,"목표가 도달","원문"'])
    s = Sender()
    monkeypatch.setattr(ns, "deliver", s)
    assert run(root, NEXT) == 2
    assert s.messages == []
    assert (root / ns.STATE_REL).read_text(encoding="utf-8") == before
    assert "금칙어" in capsys.readouterr().err


@pytest.mark.parametrize("word", ns.FORBIDDEN)
def test_금칙어_검사기는_모든_낱말을_잡는다(word):
    with pytest.raises(ns.ForbiddenWordError):
        ns.check_forbidden(f"앞 {word} 뒤")


def test_이벤트_문장은_정해진_어휘로만_옮긴다():
    assert ns.describe_event("50일선 상향돌파 · 급변 +24.2% (2026-09-17→2026-09-25)") == "50일선 상향돌파 · 급변 +24.2%"
    assert ns.describe_event("200일선 하향돌파") == "200일선 하향돌파"
    assert ns.describe_event("지금 사세요") == "변화 감지(원문 확인)"


# ── 결정함 연결 (B-2) ─────────────────────────────────────────────────────────
def test_결정함_행은_규격을_통과한다(root, sender):
    (root / "ops/signals").mkdir(parents=True)
    write_inputs(root, [], [])
    run(root)
    write_inputs(root, [E1, E2], [K_NEAR])
    run(root, NEXT)
    path = inbox_file(root, NEXT)
    di = ns.inbox
    _, rows = di._read(path)
    assert {r["source"] for r in rows} == {"signal"} and {r["kind"] for r in rows} == {"확인요청"}
    assert {r["evidence_path"] for r in rows} == {ns.EVENTS_REL, ns.KILL_REL}
    assert len(rows) == 3                                # 킬 1 + 변화 티커 2
    assert di.check_file(path, root) == []


def test_같은_날_결정함_파일은_덮지_않고_없는_행만_붙인다(root, sender):
    write_inputs(root, [], [])
    run(root)
    write_inputs(root, [E1], [])
    run(root, NEXT)
    first = inbox_file(root, NEXT).read_bytes()
    write_inputs(root, [E1, E3], [])
    run(root, NEXT)
    second = inbox_file(root, NEXT).read_bytes()
    assert second.startswith(first)
    assert second.count(b",signal,") == 2


def test_dry_run은_아무것도_쓰지_않는다(root, sender, capsys):
    write_inputs(root, [], [])
    run(root)
    before = (root / ns.STATE_REL).read_text(encoding="utf-8")
    write_inputs(root, [E1], [])
    assert run(root, NEXT, dry_run=True) == 0
    assert sender.messages == []
    assert (root / ns.STATE_REL).read_text(encoding="utf-8") == before
    assert not inbox_file(root, NEXT).exists()
    assert "ALAB" in capsys.readouterr().out


def test_상태_파일이_깨졌으면_덮지_않고_멈춘다(root, sender):
    write_inputs(root, [E1], [])
    (root / ns.STATE_REL).write_text("{깨짐", encoding="utf-8")
    with pytest.raises(SystemExit):
        run(root)
    assert (root / ns.STATE_REL).read_text(encoding="utf-8") == "{깨짐"


def test_입력이_없어도_실패하지_않는다(root, sender):
    assert run(root) == 0


def test_긴_문구는_한도_안으로_자른다(root, sender):
    write_inputs(root, [], [])
    run(root)
    write_inputs(root, [f"2026-10-09,T{i:03d},50일선 상향돌파 · 급변 +10.0% (a→b)" for i in range(80)], [])
    run(root, NEXT)
    assert len(sender.messages[0]) < 2000
    assert "외 " in sender.messages[0] and "결정함" in sender.messages[0]
    assert len(ns.inbox._read(inbox_file(root, NEXT))[1]) == 80


# ── 워크플로 구조 ─────────────────────────────────────────────────────────────
WF = ROOT / ".github/workflows/notify-signals.yml"


@pytest.fixture(scope="module")
def wf() -> dict:
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def test_워크플로는_Run_pipeline_뒤_workflow_run과_수동만(wf):
    on = wf.get("on", wf.get(True))
    # 매일 회차는 2026-10-10 · 실적 일정(어닝 D-7 · D-3)은 2026-10-13
    # 거시 카드(2026-10-13 S3)도 같은 날 연결
    assert on["workflow_run"]["workflows"] == ["Run pipeline", "Condition cards daily", "Collect earnings", "Collect macro"]
    assert on["workflow_run"]["types"] == ["completed"]
    assert on["workflow_run"]["branches"] == ["main"]
    assert "workflow_dispatch" in on
    assert "push" not in on and "schedule" not in on
    assert wf["permissions"] == {"contents": "write"}


def test_워크플로는_기존_Secrets_이름만_쓴다():
    text = WF.read_text(encoding="utf-8")
    import re
    assert sorted(set(re.findall(r"secrets\.([A-Z_]+)", text))) == [
        "DISCORD_WEBHOOK_URL", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]


def test_봇_커밋은_skip_ci와_표식을_단다():
    bot = (ROOT / "tools/notify_signals_bot.sh").read_text(encoding="utf-8")
    assert "[skip ci]" in bot and "[notify-signals]" in bot
    assert "git add -A" not in bot


def test_rescan_ledger가_이_봇을_듣는다():
    r = yaml.safe_load((ROOT / ".github/workflows/rescan-ledger.yml").read_text(encoding="utf-8"))
    assert "Notify signals" in r.get("on", r.get(True))["workflow_run"]["workflows"]


# ── 조건 카드 변화(today_signals.csv · 2026-10-10) ────────────────────────────
COND_HEAD = "asof,직전asof,티커,종목명,분류,묶음,변화,조건ID,조건,직전상태,상태,요약,근거값\n"
C1 = "2026-10-09,2026-10-02,GOOGL,Alphabet,SEC,진입 조건,새로 충족,A2,밸류(컨센서스) 현재가 위치,미충족,충족,진입 조건 충족 3/5 · 확인 불가 1,x"
C2 = "2026-10-09,2026-10-02,PLTR,Palantir,SEC,이익실현 구간,이익실현 구간 도달,B1,이익실현 구간,구간 밖,구간 안,진입 조건 충족 0/5,y"


def write_cond(root: Path, rows: list[str]) -> None:
    (root / ns.COND_REL).write_text(COND_HEAD + "".join(r + "\n" for r in rows), encoding="utf-8")


def test_조건_변화는_보내되_결정함_행은_만들지_않는다(root, sender):
    write_inputs(root, [], [])
    write_cond(root, [])
    run(root)                                           # 기준선
    write_cond(root, [C1, C2])
    assert run(root, NEXT) == 0
    (msg,) = sender.messages
    assert "■ 조건 상태 변화" in msg
    assert "GOOGL Alphabet (2026-10-09): 새로 충족 — A2" in msg and "이익실현 구간 도달 — B1" in msg
    assert not inbox_file(root, NEXT).exists()           # 승인 대기 단계를 만들지 않는다
    assert {"cond|2026-10-09|GOOGL|A2|새로 충족", "cond|2026-10-09|PLTR|B1|이익실현 구간 도달"} <= state_keys(root)


def test_조건_변화는_파일이_바뀌어도_다시_보내지_않는다(root, sender):
    write_inputs(root, [], [])
    write_cond(root, [])
    run(root)
    write_cond(root, [C1])
    run(root, NEXT)
    write_cond(root, [])                                # 다음 회차 today_signals는 새로 쓰인다(0행)
    run(root, date(2026, 10, 11))
    write_cond(root, [C1])                              # 같은 asof 같은 변화가 다시 보여도
    run(root, date(2026, 10, 12))
    assert len(sender.messages) == 1                    # RETAIN_DAYS 동안 열쇠를 남겨 재발송하지 않는다


def test_상태_구절_밖의_진입은_여전히_막는다():
    ns.check_forbidden("진입 조건 충족 2/5 · 이익실현 구간 도달", ns.STATE_PHRASES)
    with pytest.raises(ns.ForbiddenWordError):
        ns.check_forbidden("지금 진입", ns.STATE_PHRASES)
    with pytest.raises(ns.ForbiddenWordError):
        ns.check_forbidden("진입 조건 충족")             # allowed 없이는 기존처럼 걸린다


def test_발송_실패한_조건_변화는_로그에서_다시_고른다(root, monkeypatch):
    write_inputs(root, [], [])
    write_cond(root, [])
    ns.run(root, TODAY, {})                             # 기준선
    write_cond(root, [C1])
    (root / ns.COND_LOG_REL).write_text(COND_HEAD + C1 + "\n", encoding="utf-8")
    monkeypatch.setattr(ns, "deliver", Sender(sent=(), failed=("discord",)))
    assert ns.run(root, NEXT, {}) == 1                  # 실패 — 상태 미저장
    write_cond(root, [])                                # 다음 회차가 today_signals를 0행으로 새로 씀
    ok = Sender()
    monkeypatch.setattr(ns, "deliver", ok)
    assert ns.run(root, date(2026, 10, 11), {}) == 0
    (msg,) = ok.messages
    assert "GOOGL" in msg and "새로 충족 — A2" in msg   # 로그에 남아 있던 변화를 다시 보낸다
