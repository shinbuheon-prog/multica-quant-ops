"""실적 수집기(tools/collect_earnings.py) · 예산 대장 · 조건 카드 실적 열 · 어닝 D-7/D-3 알림 시험 (2026-10-13).

AV는 부르지 않는다 — 형식을 맞춘 fixture 문자열을 돌려주는 가짜 getter를 쓴다(세션은 AV에 못 닿고, 실제 호출은 Actions에서만).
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
SUN = date(2026, 10, 18)      # 일요일(ISO 2026-W42)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ce = _load("collect_earnings")
ns = _load("notify_signals")

CAL_CSV = (
    "symbol,name,reportDate,fiscalDateEnding,estimate,currency\n"
    "AAA,Alpha Inc,2026-10-28,2026-09-30,1.23,USD\n"
    "BBB,Beta Corp,2026-10-21,2026-09-30,0.50,USD\n"
    "ZZZ,Not Core,2026-10-22,2026-09-30,9.99,USD\n"        # 코어 아님 → 버린다
    "WAIT,Waiting Co,2026-10-23,2026-09-30,2.00,USD\n"      # 「대기」 → 코어 아님
)
EARN_JSON = {"symbol": "AAA", "annualEarnings": [], "quarterlyEarnings": [
    {"fiscalDateEnding": "2026-06-30", "reportedDate": "2026-07-29", "reportedEPS": "1.10", "estimatedEPS": "1.00",
     "surprise": "0.10", "surprisePercentage": "10"},
    {"fiscalDateEnding": "2026-03-31", "reportedDate": "2026-04-29", "reportedEPS": "0.95", "estimatedEPS": "0.90"},
]}


class FakeAV:
    def __init__(self, refuse: bool = False):
        self.calls: list[dict] = []
        self.refuse = refuse

    def __call__(self, params: dict) -> str:
        self.calls.append(dict(params))
        if self.refuse:
            return json.dumps({"Information": "rate limit"})
        if params["function"] == "EARNINGS_CALENDAR":
            return CAL_CSV
        return json.dumps(dict(EARN_JSON, symbol=params["symbol"]))


def make_root(tmp_path: Path, *, shared_today: int = 0, budget_overrides: dict | None = None) -> Path:
    root = tmp_path
    led = root / "ops/ledgers"
    led.mkdir(parents=True)
    (led / "core_watch.csv").write_text(
        "﻿ticker,status,since,memo\nAAA,편입,2026-09-07,\nBBB,보유,2026-09-07,\nWAIT,대기,2026-09-07,\n"
        "8306,편입,2026-09-07,\n", encoding="utf-8")
    (led / "news_sources.csv").write_text(
        "ticker,source_kind,url,terms_note\nAAA,sec_8k,u,\nBBB,sec_8k,u,\n8306,edinet,u,\n", encoding="utf-8")
    real = json.loads((ROOT / ce.BUDGET_REL).read_text(encoding="utf-8"))
    real["사용_기록"] = []
    real.update(budget_overrides or {})
    (led / "av_budget.json").write_text(json.dumps(real, ensure_ascii=False), encoding="utf-8")
    (led / "budgets.json").write_text((ROOT / ce.BUDGETS_REL).read_text(encoding="utf-8"), encoding="utf-8")
    (root / "ops/prices").mkdir(parents=True)
    (root / "ops/prices/alphavantage_usage.json").write_text(json.dumps({SUN.isoformat(): shared_today}), encoding="utf-8")
    return root


def log(root: Path) -> list[dict]:
    return json.loads((root / ce.BUDGET_REL).read_text(encoding="utf-8"))["사용_기록"]


def shared(root: Path) -> int:
    return json.loads((root / "ops/prices/alphavantage_usage.json").read_text(encoding="utf-8"))[SUN.isoformat()]


# ── 예산 대장 ─────────────────────────────────────────────────────────────────
def test_하루_한도는_budgets_json_한_곳에만_있고_av_budget은_가리킨다():
    b = json.loads((ROOT / ce.BUDGET_REL).read_text(encoding="utf-8"))
    assert b["일일_한도"]["참조"] == "ops/ledgers/budgets.json#alpha-vantage-daily"
    assert "25" not in json.dumps(b["일일_한도"], ensure_ascii=False)          # 숫자를 두 곳에 두지 않는다
    assert ce.daily_limit(ROOT, b) == 25                                       # 참조를 따라가 읽는다
    assert b["공유_사용량_파일"] == "ops/prices/alphavantage_usage.json"         # 시세 수집과 같은 카운터
    eps = b["엔드포인트"]
    assert set(eps) == {"EARNINGS", "EARNINGS_CALENDAR"}
    assert eps["EARNINGS"]["종목당_분기_상한"] == 1
    # 레포 첫 판은 빈 기록이었으나 2026-10-13 첫 실전 회차가 11행을 커밋했다 — 행 모양 · 어휘만 본다
    for r in b["사용_기록"]:
        assert set(r) == {"날짜", "주", "엔드포인트", "종목", "결과", "사유"}
        assert r["엔드포인트"] in eps and r["결과"] in (ce.CALLED, ce.SKIPPED, ce.FAILED)
        assert "apikey" not in r["사유"]


def test_참조가_깨지면_멈춘다(tmp_path):
    root = make_root(tmp_path, budget_overrides={"일일_한도": {"참조": "ops/ledgers/budgets.json#없는항목"}})
    assert ce.main(["--root", str(root), "--av", "--today", SUN.isoformat()], get=FakeAV()) == 2


# ── 수집 ─────────────────────────────────────────────────────────────────────
def test_캘린더는_코어만_남기고_추정치는_옮기지_않는다(tmp_path):
    root = make_root(tmp_path)
    av = FakeAV()
    assert ce.main(["--root", str(root), "--av", "--today", SUN.isoformat()], get=av) == 0
    cal = ce.read_calendar(root)
    assert {r["ticker"] for r in cal} == {"AAA", "BBB"}
    assert list(cal[0]) == ce.CAL_COLS                                          # estimate · currency 열 없음
    store = json.loads((root / ce.AV_EARN_REL).read_text(encoding="utf-8"))
    assert set(store) == {"AAA", "BBB"}
    assert store["AAA"]["quarterly"][0] == {"fiscal_date_ending": "2026-06-30", "reported_date": "2026-07-29",
                                            "reported_eps": "1.10"}            # 원천 문자열 그대로 · 추정치 없음
    assert "2차" in store["AAA"]["source"]
    assert [c["function"] for c in av.calls] == ["EARNINGS_CALENDAR", "EARNINGS", "EARNINGS"]
    assert all("apikey" not in c for c in av.calls)                            # 키는 getter 안에서만 붙는다
    assert shared(root) == 3                                                    # 공유 카운터에 더했다
    assert [r["결과"] for r in log(root)] == ["호출"] * 3


def test_하루_한도를_넘으면_건너뜀_예산으로_적고_끝낸다(tmp_path):
    root = make_root(tmp_path, shared_today=24)                                # 시세 수집이 24회 쓴 날
    av = FakeAV()
    assert ce.main(["--root", str(root), "--av", "--today", SUN.isoformat()], get=av) == 0
    assert [c["function"] for c in av.calls] == ["EARNINGS_CALENDAR"]           # 1회만 부르고
    rec = log(root)
    assert [r["결과"] for r in rec] == ["호출", "건너뜀(예산)"]                    # 다음 것은 건너뜀 → 끝
    assert "하루 한도 25/25" in rec[1]["사유"]
    assert shared(root) == 25


def test_주_상한을_넘으면_건너뜀(tmp_path):
    root = make_root(tmp_path, budget_overrides={"주_상한": 2})
    av = FakeAV()
    assert ce.main(["--root", str(root), "--av", "--today", SUN.isoformat()], get=av) == 0
    assert len(av.calls) == 2
    assert log(root)[-1]["결과"] == "건너뜀(예산)" and "주 상한 2/2" in log(root)[-1]["사유"]


def test_EARNINGS는_종목당_분기_1회(tmp_path):
    root = make_root(tmp_path)
    ce.main(["--root", str(root), "--av", "--today", SUN.isoformat()], get=FakeAV())
    store_p = root / ce.AV_EARN_REL
    store_p.write_text("{}", encoding="utf-8")                                 # 저장본을 잃어도
    av = FakeAV()
    nxt = date(2026, 10, 25)                                                   # 다음 주 · 같은 분기
    ce.main(["--root", str(root), "--av", "--today", nxt.isoformat()], get=av)
    assert [c["function"] for c in av.calls] == ["EARNINGS_CALENDAR"]           # EARNINGS는 분기 상한에 막힌다
    assert "분기 상한 1/1 (2026Q4)" in log(root)[-1]["사유"]


def test_캘린더는_주_1회(tmp_path):
    root = make_root(tmp_path)
    ce.main(["--root", str(root), "--av", "--today", SUN.isoformat()], get=FakeAV())
    av = FakeAV()
    ce.main(["--root", str(root), "--av", "--today", SUN.isoformat()], get=av)  # 같은 주에 다시
    assert av.calls == []
    assert log(root)[-1]["결과"] == "건너뜀(예산)" and "EARNINGS_CALENDAR 주 상한" in log(root)[-1]["사유"]


def test_발표일이_지나면_EARNINGS를_다시_받을_차례가_된다(tmp_path):
    store = {"AAA": {"quarterly": [{"fiscal_date_ending": "2026-06-30", "reported_date": "2026-07-29"}]}}
    cal = [{"ticker": "AAA", "report_date": "2026-10-28"}]
    assert not ce.needs_earnings("AAA", cal, store, date(2026, 10, 27))
    assert ce.needs_earnings("AAA", cal, store, date(2026, 10, 28))
    assert ce.needs_earnings("BBB", cal, store, date(2026, 10, 1))             # 저장본 없음


def test_AV_거절_응답은_실패로_적고_더_부르지_않는다(tmp_path, capsys):
    root = make_root(tmp_path)
    av = FakeAV(refuse=True)
    assert ce.main(["--root", str(root), "--av", "--today", SUN.isoformat()], get=av) == 1
    assert len(av.calls) == 1
    assert log(root)[0]["결과"] == "실패"
    assert not ce.read_calendar(root)                                           # 받은 것이 없으면 캘린더를 쓰지 않는다


def test_오류_문구에서_키를_지운다():
    assert "SECRET123" not in ce.redact("GET https://x/query?function=E&apikey=SECRET123 failed", ["SECRET123"])
    assert "apikey=***" in ce.redact("url?apikey=abc&x=1", [])


def test_dry_run은_아무것도_쓰지_않고_부르지_않는다(tmp_path):
    root = make_root(tmp_path)
    before = (root / ce.BUDGET_REL).read_text(encoding="utf-8")
    av = FakeAV()
    assert ce.main(["--root", str(root), "--av", "--dry-run", "--today", SUN.isoformat()], get=av) == 0
    assert av.calls == []
    assert (root / ce.BUDGET_REL).read_text(encoding="utf-8") == before
    assert not (root / ce.CAL_REL).exists()


def test_키가_없으면_부르지_않고_종료코드_2(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    assert ce.main(["--root", str(root), "--av", "--today", SUN.isoformat()]) == 2


def test_코어_명단은_core_watch에서_읽는다(tmp_path):
    root = make_root(tmp_path)
    assert ce.core_tickers(root) == ["AAA", "BBB", "8306"]
    assert ce.market_of("8306", ce.markets(root)) == "JP"
    src = (ROOT / "tools/collect_earnings.py").read_text(encoding="utf-8")
    for t in ("PLTR", "AAPL", "MSFT", "MUFG"):                                  # 명단을 코드에 박지 않는다
        assert f'"{t}"' not in src


def test_일본_한국_결산_공시_링크만_헤드라인에서_고른다(tmp_path):
    root = make_root(tmp_path)
    (root / "ops/news").mkdir(parents=True)
    (root / "ops/news/headlines_2026-W42.csv").write_text(
        "ticker,date,source,title,url\n"
        "8306,2026-10-14,edinet,半期報告書－第22期,https://api.edinet-fsa.go.jp/api/v2/documents/S1\n"
        "8306,2026-10-14,edinet,臨時報告書,https://api.edinet-fsa.go.jp/api/v2/documents/S2\n"
        "AAA,2026-10-14,sec_8k,8-K: Results of Operations,https://sec/1\n", encoding="utf-8")
    assert ce.main(["--root", str(root), "--filings", "--today", SUN.isoformat()]) == 0
    rows = ce._read_csv(root / ce.FILINGS_REL)
    assert [(r["ticker"], r["market"], r["url"][-2:]) for r in rows] == [("8306", "JP", "S1")]
    assert list(rows[0]) == ce.FILING_COLS                                      # 수치 열 없음 — 링크만


# ── 조건 카드 열 ──────────────────────────────────────────────────────────────
def test_next_earnings_열이_있다():
    cc = _load("condition_cards")
    assert "next_earnings" in cc.CARD_COLS and "earnings_note" in cc.CARD_COLS
    rows = cc.read_csv(ROOT / cc.CARDS_REL)
    assert {"next_earnings", "earnings_note"} <= set(rows[0])


def test_조건_카드가_다음_발표일과_브리프_한_줄을_싣는다(tmp_path):
    spec = importlib.util.spec_from_file_location("tcc", ROOT / "tests/test_condition_cards.py")
    assert spec and spec.loader
    tcc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tcc)
    root = tcc.make_root(tmp_path)
    (root / "ops/earnings").mkdir(parents=True)
    (root / ce.CAL_REL).write_text("ticker,market,report_date,fiscal_date_ending,source,collected_on\n"
                                   "DIP,US,2026-10-01,2026-06-30,AV,2026-09-01\n"        # 지난 것 — 다음 발표일 아님
                                   "DIP,US,2026-10-28,2026-09-30,AV,2026-10-04\n", encoding="utf-8")
    (root / ce.BRIEF_DIR).mkdir(parents=True)
    (root / ce.BRIEF_DIR / "DIP_2026Q2.md").write_text("**결과 한 줄**: 옛 분기\n", encoding="utf-8")
    (root / ce.BRIEF_DIR / "DIP_2026Q3.md").write_text("# x\n\n**결과 한 줄**: 발표 반영 — 가이던스 변화 1건(검증 대상)\n",
                                                       encoding="utf-8")
    res = tcc.cc.run(root)
    dip = [r for r in res["cards"] if r["티커"] == "DIP"]
    assert {r["next_earnings"] for r in dip} == {"2026-10-28"}
    assert {r["earnings_note"] for r in dip} == {"2026Q3 발표 반영 — 가이던스 변화 1건(검증 대상)"}
    assert {r["next_earnings"] for r in res["cards"] if r["티커"] == "UP"} == {""}


def test_실적_열은_금지_열이_아니고_웹_검사를_통과한다():
    cc = _load("condition_cards")
    bw = _load("build_web_dash")
    bad = {c.lower() for c in bw.FORBIDDEN_COLUMNS}
    assert not {c.lower() for c in cc.EARNINGS_COLS} & bad
    html = bw.entry_table([{"asof": "2026-10-09", "티커": "AAA", "종목명": "a", "분류": "SEC", "묶음": "진입 조건",
                            "조건ID": "A1", "조건": "x", "상태": "충족", "근거값": "", "기준": "", "기준출처": "",
                            "근거asof": "", "next_earnings": "2026-10-28", "earnings_note": "2026Q3 메모"}], "SEC")
    assert "다음 실적" in html and "2026-10-28" in html
    assert bw.forbidden_findings({"index.html": html}) == []


def test_브리프_한_줄에_금칙어가_있으면_카드가_멈춘다(tmp_path):
    spec = importlib.util.spec_from_file_location("tcc2", ROOT / "tests/test_condition_cards.py")
    assert spec and spec.loader
    tcc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tcc)
    root = tcc.make_root(tmp_path)
    (root / ce.BRIEF_DIR).mkdir(parents=True)
    (root / ce.BRIEF_DIR / "DIP_2026Q3.md").write_text("**결과 한 줄**: 지금 매수\n", encoding="utf-8")
    with pytest.raises(tcc.cc.ForbiddenWordError):
        tcc.cc.run(root)


# ── 어닝 D-7 · D-3 알림 ───────────────────────────────────────────────────────
class Sender:
    def __init__(self):
        self.messages: list[str] = []

    def __call__(self, message, channels, env, label=""):
        from multica_quant_ops.fundamentals.notify import DeliveryResult
        self.messages.append(message)
        return DeliveryResult(sent=["discord"], failed=[], skipped=[])


def earn_root(tmp_path: Path) -> Path:
    root = make_root(tmp_path)
    (root / "ops/earnings").mkdir(parents=True)
    (root / ce.CAL_REL).write_text("ticker,market,report_date,fiscal_date_ending,source,collected_on\n"
                                   "AAA,US,2026-10-28,2026-09-30,AV EARNINGS_CALENDAR,2026-10-18\n"
                                   "WAIT,US,2026-10-24,2026-09-30,AV EARNINGS_CALENDAR,2026-10-18\n", encoding="utf-8")
    (root / "ops/signals").mkdir(parents=True)
    (root / ns.STATE_REL).write_text(json.dumps({"version": 1, "keys": []}), encoding="utf-8")
    return root


def test_어닝_D7_D3은_한_번씩만_확인_요청으로_보낸다(tmp_path, monkeypatch):
    root = earn_root(tmp_path)
    s = Sender()
    monkeypatch.setattr(ns, "deliver", s)
    assert ns.run(root, date(2026, 10, 20), {}) == 0                           # 8일 전 — 창 밖
    assert s.messages == []
    assert ns.run(root, date(2026, 10, 21), {}) == 0                           # 7일 전 → D-7
    assert ns.run(root, date(2026, 10, 22), {}) == 0                           # 6일 전 — 같은 이벤트 → 억제
    assert ns.run(root, date(2026, 10, 25), {}) == 0                           # 3일 전 → D-3
    assert ns.run(root, date(2026, 10, 27), {}) == 0                           # 억제
    assert len(s.messages) == 2
    assert "AAA: 어닝 D-7" in s.messages[0] and "AAA: 어닝 D-3" in s.messages[1]
    assert all("WAIT" not in m for m in s.messages)                             # 코어(편입 · 보유)만
    for m in s.messages:
        assert "확인 요청" in m
        ns.check_forbidden(m, ns.STATE_PHRASES)
    keys = json.loads((root / ns.STATE_REL).read_text(encoding="utf-8"))["keys"]
    assert {"earn|2026-10-28|AAA|D-7", "earn|2026-10-28|AAA|D-3"} <= set(keys)


def test_어닝_알림의_결정함_행은_확인요청이고_검증기를_통과한다(tmp_path, monkeypatch):
    root = earn_root(tmp_path)
    monkeypatch.setattr(ns, "deliver", Sender())
    ns.run(root, date(2026, 10, 21), {})
    f = root / "ops/ledgers/decision_inbox_proposed_20261021.csv"
    rows = ns.inbox._read(f)[1]
    assert [(r["kind"], r["source"], r["evidence_path"]) for r in rows] == [("확인요청", "signal", ns.EARN_REL)]
    assert "확인 요청" in rows[0]["proposal"]
    assert ns.inbox.check_file(f, root) == []


# ── 워크플로 ──────────────────────────────────────────────────────────────────
def test_워크플로는_일요일에_돌고_키를_Secrets에서만_받는다():
    path = ROOT / ".github/workflows/collect-earnings.yml"
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    on = wf.get("on") or wf.get(True)
    assert on["schedule"][0]["cron"].split()[-1] == "0"                         # 시세 수집(평일)과 겹치지 않는다
    text = path.read_text(encoding="utf-8")
    assert "${{ secrets.ALPHAVANTAGE_API_KEY }}" in text
    assert "apikey=" not in text
    assert "ops/prices/alphavantage_usage.json" in text                         # 공유 카운터도 커밋한다
    rescan = (ROOT / ".github/workflows/rescan-ledger.yml").read_text(encoding="utf-8")
    assert "- Collect earnings" in rescan
    notify = (ROOT / ".github/workflows/notify-signals.yml").read_text(encoding="utf-8")
    assert "- Collect earnings" in notify


def test_어닝_알림_라벨은_남은_일수와_어긋나지_않는다(tmp_path):
    """N4 재현: 창 이름(D-3)을 그대로 라벨로 써서 발표 당일에 「D-3 … 남은 0일」, 4일 전에 「D-7 … 남은 4일」이 나왔다.
    열쇠(earn|발표일|티커|창)는 그대로 — 창 이름은 중복 발송 억제용이고, 사람이 읽는 라벨은 실제 남은 날이다."""
    root = earn_root(tmp_path)
    for today, left in ((date(2026, 10, 28), 0), (date(2026, 10, 25), 3), (date(2026, 10, 24), 4), (date(2026, 10, 21), 7)):
        items = [i for i in ns.earn_items(root, today) if i.ticker == "AAA"]
        assert len(items) == 1, (today, items)
        it = items[0]
        want = "발표 당일" if left == 0 else f"D-{left}"
        assert f"어닝 {want} —" in it.text, it.text
        assert f"남은 {left}일" in it.text, it.text
    assert {i.key for i in ns.earn_items(root, date(2026, 10, 28)) if i.ticker == "AAA"} == {"earn|2026-10-28|AAA|D-3"}
    assert {i.key for i in ns.earn_items(root, date(2026, 10, 24)) if i.ticker == "AAA"} == {"earn|2026-10-28|AAA|D-7"}
