"""거시 4지표 월 1회 수집기(tools/collect_macro.py) · 예산 블록 · 방향 카드 · 웹 타일 시험 (2026-10-13 S3).

AV는 부르지 않는다 — 형식만 맞춘 가짜 응답을 돌려주는 getter를 쓴다(세션은 AV에 못 닿고, 실제 호출은 Actions에서만).
"""

from __future__ import annotations

import importlib.util
import json
import sys
import urllib.error
from datetime import date
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SAT = date(2026, 11, 7)        # 2026-11 첫 토요일


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cm = _load("collect_macro")
bw = _load("build_web_dash")


def series(*pairs: tuple[str, str]) -> str:
    return json.dumps({"name": "fake", "interval": "monthly", "unit": "percent",
                       "data": [{"date": d, "value": v} for d, v in pairs]})


FAKE = {
    "TREASURY_YIELD": series(("2026-10-01", "4.21"), ("2026-09-01", "4.12"), ("2026-08-01", "4.30")),
    "FEDERAL_FUNDS_RATE": series(("2026-10-01", "4.333"), ("2026-09-01", "4.330")),
    "CPI": series(("2026-09-01", "323.364"), ("2026-08-01", "323.976")),
    "UNEMPLOYMENT": series(("2026-10-01", "."), ("2026-09-01", "4.2"), ("2026-08-01", "4.3")),
}


class FakeAV:
    def __init__(self, refuse: bool = False, fail: str = ""):
        self.calls: list[dict] = []
        self.refuse, self.fail = refuse, fail

    def __call__(self, params: dict) -> str:
        self.calls.append(dict(params))
        if self.refuse:
            return json.dumps({"Information": "rate limit"})
        if params["function"] == self.fail:
            raise urllib.error.URLError("https://www.alphavantage.co/query?function=CPI&apikey=SECRETKEY123 refused")
        return FAKE[params["function"]]


def make_root(tmp_path: Path, *, shared_today: int = 0, log: list[dict] | None = None) -> Path:
    root = tmp_path
    led = root / "ops/ledgers"
    led.mkdir(parents=True)
    real = json.loads((ROOT / "ops/ledgers/av_budget.json").read_text(encoding="utf-8"))
    real["사용_기록"] = []
    real["거시_월간"]["사용_기록"] = log or []
    (led / "av_budget.json").write_text(json.dumps(real, ensure_ascii=False), encoding="utf-8")
    (led / "budgets.json").write_text((ROOT / "ops/ledgers/budgets.json").read_text(encoding="utf-8"), encoding="utf-8")
    (root / "ops/prices").mkdir(parents=True)
    (root / "ops/prices/alphavantage_usage.json").write_text(json.dumps({SAT.isoformat(): shared_today}), encoding="utf-8")
    return root


def mlog(root: Path) -> list[dict]:
    return json.loads((root / "ops/ledgers/av_budget.json").read_text(encoding="utf-8"))["거시_월간"]["사용_기록"]


def shared(root: Path) -> int:
    return json.loads((root / "ops/prices/alphavantage_usage.json").read_text(encoding="utf-8"))[SAT.isoformat()]


def run(root: Path, av: FakeAV, today: date = SAT) -> int:
    return cm.main(["--root", str(root), "--today", today.isoformat()], get=av)


def regime(root: Path, month: str = "2026-11") -> dict:
    return json.loads((root / f"ops/macro/regime_{month}.json").read_text(encoding="utf-8"))


# ── 방향 계산 ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("latest, prev, want", [
    ("4.124", "4.12", "보합"),      # 둘째 자리 반올림 4.12 = 4.12
    ("4.125", "4.12", "상승"),      # 4.13 > 4.12 (ROUND_HALF_UP — 부동소수 오차 없이)
    ("4.115", "4.12", "보합"),      # 4.12 = 4.12
    ("4.114", "4.12", "하락"),      # 4.11 < 4.12
    ("4.3", "4.30", "보합"),
    ("4.4", "4.3", "상승"),
    ("323.364", "323.976", "하락"),
    (".", "4.2", "자료 부족"),       # AV 결측 표기
    ("4.2", "", "자료 부족"),
])
def test_방향은_소수점_둘째_자리_반올림_비교(latest, prev, want):
    assert cm.direction(latest, prev) == want


def test_보합_문턱은_이름_붙은_상수다():
    assert cm.FLAT_DECIMALS == 2
    assert cm.DIRECTIONS == ("상승", "하락", "보합", "자료 부족")


def test_전월이_바로_앞_달이_아니면_자료_부족():
    recs = cm.parse_series(series(("2026-10-01", "4.2"), ("2026-08-01", "4.3")))
    row = cm.indicator_row("unemp", recs, SAT)
    assert row["전월값"] == "" and row["방향"] == "자료 부족"


def test_상식_범위_밖이면_받지_않는다():
    recs = cm.parse_series(series(("2026-10-01", "42.0"), ("2026-09-01", "4.2")))   # 실업률 42% — 옮기기 · 단위 오류
    with pytest.raises(ValueError):
        cm.indicator_row("unemp", recs, SAT)


# ── 수집 ─────────────────────────────────────────────────────────────────────
def test_네_지표를_받아_regime과_카드_3칸을_쓴다(tmp_path):
    root = make_root(tmp_path)
    av = FakeAV()
    assert run(root, av) == 0
    assert [c["function"] for c in av.calls] == ["TREASURY_YIELD", "FEDERAL_FUNDS_RATE", "CPI", "UNEMPLOYMENT"]
    assert av.calls[0] == {"function": "TREASURY_YIELD", "interval": "monthly", "maturity": "10year"}
    assert all("apikey" not in c for c in av.calls)                    # 키는 getter 안에서만 붙는다
    doc = regime(root)
    t = doc["지표"]
    assert (t["t10y"]["최신값"], t["t10y"]["전월값"], t["t10y"]["방향"], t["t10y"]["기준일"]) == \
        ("4.21", "4.12", "상승", "2026-10-01")
    assert t["fedfunds"]["방향"] == "보합"                               # 4.333 vs 4.330 → 4.33 = 4.33
    assert t["cpi"]["방향"] == "하락"
    assert (t["unemp"]["최신값"], t["unemp"]["전월값"], t["unemp"]["방향"]) == ("4.2", "4.3", "하락")   # 결측 달 건너뜀
    for r in t.values():
        assert {"최신값", "전월값", "방향", "기준일", "출처", "단위", "수집일"} <= set(r)
        assert r["출처"].startswith("Alpha Vantage ") and r["수집일"] == SAT.isoformat()
    assert list(doc["카드"]) == ["금리 방향", "인플레 방향", "고용 방향"]
    assert [m["지표"] for m in doc["카드"]["금리 방향"]] == ["10년물", "정책금리"]
    assert cm.card_lines(doc)[0] == "금리 방향: 10년물 상승(2026-10-01) · 정책금리 보합(2026-10-01)"
    assert shared(root) == 4                                            # 시세 · 실적과 같은 카운터에 더했다
    assert [r["결과"] for r in mlog(root)] == ["호출"] * 4
    b = json.loads((root / "ops/ledgers/av_budget.json").read_text(encoding="utf-8"))
    assert b["사용_기록"] == []                                          # 실적 수집 기록에는 섞지 않는다


def test_이번_달_이미_받았으면_부르지_않는다(tmp_path):
    root = make_root(tmp_path)
    assert run(root, FakeAV()) == 0
    before = (root / "ops/macro/regime_2026-11.json").read_bytes()
    av = FakeAV()
    assert run(root, av, date(2026, 11, 14)) == 0                       # 같은 달 둘째 토요일
    assert av.calls == []
    assert shared(root) == 4 and len(mlog(root)) == 4
    assert (root / "ops/macro/regime_2026-11.json").read_bytes() == before
    av2 = FakeAV()
    assert run(root, av2, date(2026, 12, 5)) == 0                       # 다음 달 첫 토요일은 받는다
    assert len(av2.calls) == 4 and (root / "ops/macro/regime_2026-12.json").is_file()


def test_하루_한도를_넘으면_건너뜀_예산_종료코드_0(tmp_path):
    root = make_root(tmp_path, shared_today=25)                          # 시세 · 실적이 다 쓴 날
    av = FakeAV()
    assert run(root, av) == 0
    assert av.calls == []
    rec = mlog(root)
    assert [r["결과"] for r in rec] == ["건너뜀(예산)"] and "하루 한도 25/25" in rec[0]["사유"]
    assert not (root / "ops/macro").exists()                            # 쓰지 않는다 → 다음 토요일이 이어 받는다


def test_하루_한도가_중간에_차면_받은_것만_쓰고_나머지는_자료_부족(tmp_path):
    root = make_root(tmp_path, shared_today=23)
    av = FakeAV()
    assert run(root, av) == 0
    assert len(av.calls) == 2 and shared(root) == 25
    t = regime(root)["지표"]
    assert t["t10y"]["방향"] == "상승" and t["cpi"]["방향"] == "자료 부족" and t["unemp"]["방향"] == "자료 부족"
    assert [r["결과"] for r in mlog(root)] == ["호출", "호출", "건너뜀(예산)"]


def test_월_상한을_넘으면_건너뜀(tmp_path):
    spent = [{"날짜": "2026-11-07", "월": "2026-11", "엔드포인트": ep, "결과": "호출", "사유": ""}
             for ep in ("TREASURY_YIELD", "FEDERAL_FUNDS_RATE", "CPI", "UNEMPLOYMENT")]
    root = make_root(tmp_path, log=spent)                               # 파일은 없는데 이번 달 4회를 이미 썼다
    av = FakeAV()
    assert run(root, av, date(2026, 11, 14)) == 0
    assert av.calls == []
    assert "월 상한 4/4" in mlog(root)[-1]["사유"]


def test_예산_블록은_엔드포인트_4개와_월_상한이고_하루_한도는_한_곳만_가리킨다():
    b = json.loads((ROOT / "ops/ledgers/av_budget.json").read_text(encoding="utf-8"))
    blk = b["거시_월간"]
    assert set(blk["엔드포인트"]) == {"TREASURY_YIELD", "FEDERAL_FUNDS_RATE", "CPI", "UNEMPLOYMENT"}
    assert blk["월_상한"] == 4 and all(e["월_상한"] == 1 for e in blk["엔드포인트"].values())
    assert "25" not in json.dumps({k: v for k, v in blk.items() if k != "사용_기록"}, ensure_ascii=False)
    assert b["일일_한도"]["참조"] == "ops/ledgers/budgets.json#alpha-vantage-daily"
    assert b["주_상한"] == 15 and set(b["엔드포인트"]) == {"EARNINGS", "EARNINGS_CALENDAR"}   # 기존 항목 그대로


# ── 비밀값 · 실패 ─────────────────────────────────────────────────────────────
def test_키가_로그와_대장에_찍히지_않는다(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "SECRETKEY123")
    root = make_root(tmp_path)
    assert run(root, FakeAV(fail="CPI")) == 1                           # 원천 실패 — 받은 것은 쓴다
    out = capsys.readouterr()
    assert "SECRETKEY123" not in out.out + out.err
    assert "apikey=***" in out.err
    led = (root / "ops/ledgers/av_budget.json").read_text(encoding="utf-8")
    assert "SECRETKEY123" not in led
    doc = (root / "ops/macro/regime_2026-11.json").read_text(encoding="utf-8")
    assert "SECRETKEY123" not in doc and "apikey" not in doc
    assert json.loads(doc)["지표"]["cpi"]["방향"] == "자료 부족"


def test_AV_거절이면_더_부르지_않고_파일도_쓰지_않는다(tmp_path):
    root = make_root(tmp_path)
    av = FakeAV(refuse=True)
    assert run(root, av) == 1
    assert len(av.calls) == 1
    assert not (root / "ops/macro").exists()


def test_키가_없으면_부르지_않고_종료코드_2(tmp_path, monkeypatch):
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    root = make_root(tmp_path)
    assert cm.main(["--root", str(root), "--today", SAT.isoformat()]) == 2
    assert shared(root) == 0


def test_dry_run은_부르지도_쓰지도_않는다(tmp_path):
    root = make_root(tmp_path)
    before = (root / "ops/ledgers/av_budget.json").read_bytes()
    av = FakeAV()
    assert cm.main(["--root", str(root), "--today", SAT.isoformat(), "--dry-run"], get=av) == 0
    assert av.calls == [] and shared(root) == 0
    assert (root / "ops/ledgers/av_budget.json").read_bytes() == before
    assert not (root / "ops/macro").exists()


# ── 금지어 · 금지 열 ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("word", ["긴축", "완화", "전망", "매수", "비중", "buy"])
def test_판정어와_지시형_낱말은_막는다(word):
    with pytest.raises(cm.ns.ForbiddenWordError):
        cm.check_forbidden(f"금리 방향: 10년물 상승 · {word}")


def test_지시형_금지어는_notify_signals_목록을_재사용한다(monkeypatch):
    monkeypatch.setattr(cm.ns, "FORBIDDEN", cm.ns.FORBIDDEN + ("새금칙어",))   # 그 목록이 늘면 여기도 바로 걸린다
    with pytest.raises(cm.ns.ForbiddenWordError):
        cm.check_forbidden("금리 방향: 10년물 상승 · 새금칙어")


def test_실제_산출물은_금지어를_통과한다(tmp_path):
    root = make_root(tmp_path)
    assert run(root, FakeAV()) == 0
    cm.check_forbidden((root / "ops/macro/regime_2026-11.json").read_text(encoding="utf-8"))


def _web_root(tmp_path: Path, with_regime: bool) -> Path:
    root = tmp_path / "repo"
    bw.make_fixture(root, date(2026, 11, 9))
    if with_regime:
        mr = make_root(tmp_path / "m")
        assert run(mr, FakeAV()) == 0
        (root / "ops/macro").mkdir(parents=True)
        (root / "ops/macro/regime_2026-11.json").write_bytes((mr / "ops/macro/regime_2026-11.json").read_bytes())
    return root


def test_웹_개요_타일은_방향_3칸과_기준일만_싣고_금지_열_검사를_통과한다(tmp_path):
    root = _web_root(tmp_path, True)
    out = tmp_path / "dist"
    bw.build(root, out, date(2026, 11, 9))                               # 금지 검사에 걸리면 BuildError
    page = (out / "index.html").read_text(encoding="utf-8")
    assert 'data-tile="macro"' in page
    for cell in ("금리 방향", "인플레 방향", "고용 방향"):
        assert f'data-macro="{cell}"' in page
    assert "10년물 2026-10-01" in page and "regime_2026-11.json" in page
    ov = json.loads((out / "data/overview.json").read_text(encoding="utf-8"))
    assert ov["macro"]["card"]["금리 방향"][0] == {"지표": "10년물", "방향": "상승", "기준일": "2026-10-01"}
    keys = bw._json_keys(ov["macro"], set())
    assert not {k.lower() for k in keys} & {c.lower() for c in bw.FORBIDDEN_COLUMNS}
    assert bw.forbidden_findings({"index.html": page, "data/overview.json": json.dumps(ov, ensure_ascii=False)}) == []


def test_웹_regime이_없으면_자료_부족(tmp_path):
    root = _web_root(tmp_path, False)
    out = tmp_path / "dist"
    bw.build(root, out, date(2026, 11, 9))
    page = (out / "index.html").read_text(encoding="utf-8")
    assert 'data-tile="macro"' in page and "자료 부족" in page
    assert json.loads((out / "data/overview.json").read_text(encoding="utf-8"))["macro"] is None


def test_웹_regime에_판정어가_있으면_빌드를_멈춘다(tmp_path):
    root = _web_root(tmp_path, True)
    p = root / "ops/macro/regime_2026-11.json"
    doc = json.loads(p.read_text(encoding="utf-8"))
    doc["카드"]["금리 방향"][0]["방향"] = "긴축"
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(bw.BuildError):
        bw.build(root, tmp_path / "dist", date(2026, 11, 9))


# ── 워크플로 ─────────────────────────────────────────────────────────────────
def test_워크플로는_토요일에_돌고_dry_run과_Secrets만_쓴다():
    path = ROOT / ".github/workflows/collect-macro.yml"
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    on = wf.get("on") or wf.get(True)
    assert wf["name"] == "Collect macro"
    cron = on["schedule"][0]["cron"].split()
    assert cron[-1] == "6" and cron[2:4] == ["*", "*"]                   # 매주 토요일 — 월 1회는 코드가 지킨다
    assert on["workflow_dispatch"]["inputs"]["dry_run"]["type"] == "boolean"
    text = path.read_text(encoding="utf-8")
    assert "${{ secrets.ALPHAVANTAGE_API_KEY }}" in text and "apikey=" not in text
    assert "git add ops/macro ops/ledgers/av_budget.json ops/prices/alphavantage_usage.json" in text
    rescan = yaml.safe_load((ROOT / ".github/workflows/rescan-ledger.yml").read_text(encoding="utf-8"))
    assert "Collect macro" in (rescan.get("on") or rescan.get(True))["workflow_run"]["workflows"]
    notify = yaml.safe_load((ROOT / ".github/workflows/notify-signals.yml").read_text(encoding="utf-8"))
    assert "Collect macro" in (notify.get("on") or notify.get(True))["workflow_run"]["workflows"]


def test_시세_실적_수집과_시각이_겹치지_않는다():
    def cron(name: str) -> list[str]:
        wf = yaml.safe_load((ROOT / f".github/workflows/{name}").read_text(encoding="utf-8"))
        return [s["cron"] for s in (wf.get("on") or wf.get(True))["schedule"]]
    macro_dow = {c.split()[-1] for c in cron("collect-macro.yml")}
    assert macro_dow == {"6"}
    assert all(c.split()[-1] == "0" for c in cron("collect-earnings.yml"))
    assert all(c.split()[-1] in ("1-5", "MON-FRI") for c in cron("refresh-daily-prices.yml"))
