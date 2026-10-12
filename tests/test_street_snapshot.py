"""컨센서스 분기 스냅샷(tools/street_snapshot.py) 시험 — 망 없이.

실패 종목은 로그만(행을 쓰지 않음) · 원천 없는 시장은 묻지 않음 · 0 · 역전 값은 받지 않음 · 이관본이 원 기록과 값이 같음 ·
가장 새 기준일이 이김 · 워크플로가 분기 1회 + 수동 실행.
"""

from __future__ import annotations

import csv
import importlib.util
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ss = _load("street_snapshot")
ON = date(2026, 10, 20)


def write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def make_root(tmp_path: Path) -> Path:
    write_csv(tmp_path / ss.CANDIDATES_REL, [
        {"구분": "US", "티커": "AAA"}, {"구분": "US", "티커": "PAY"}, {"구분": "NASDAQ", "티커": "ZERO"},
        {"구분": "TYO", "티커": "7203"}, {"구분": "KRX", "티커": "009540"},
    ], ["구분", "티커"])
    return tmp_path


def fake_fetcher(table: dict[str, tuple[int, object]]):
    calls: list[str] = []

    def f(url: str, key: str):
        calls.append(url)
        for frag, (st, payload) in table.items():
            if frag in url:
                return st, payload, "" if st == 200 else ss.STATUS_MEANING.get(st, "")
        return 404, None, "없음"
    f.calls = calls
    return f


def test_collect_logs_failures_and_never_invents(tmp_path):
    root = make_root(tmp_path)
    fetch = fake_fetcher({
        "consensus?symbol=AAA": (200, [{"symbol": "AAA", "targetConsensus": 120.5, "targetLow": 90, "targetHigh": 150}]),
        "summary?symbol=AAA": (200, [{"symbol": "AAA", "lastQuarterCount": 7}]),
        "consensus?symbol=PAY": (402, None),
        "consensus?symbol=ZERO": (200, [{"symbol": "ZERO", "targetConsensus": 0, "targetLow": 0, "targetHigh": 0}]),
        "summary?symbol=ZERO": (402, None),
    })
    rows, fails = ss.collect(root, "k", ON, fetcher=fetch, pause=0)
    assert [r["ticker"] for r in rows] == ["AAA"]
    r = rows[0]
    assert (r["target_mean"], r["target_low"], r["target_high"], r["n_opinions"], r["currency"], r["asof"]) == \
        ("120.5", "90", "150", "7", "USD", "2026-10-20")
    why = dict(fails)
    assert "402" in why["PAY"] and "무료 티어 밖" in why["PAY"]
    assert "0 이하" in why["ZERO"]
    assert "원천 없음" in why["7203"] and "원천 없음" in why["009540"]
    assert not any("7203" in u or "009540" in u for u in fetch.calls)       # 원천 없는 시장은 묻지도 않는다
    assert all("apikey" not in w for _, w in fails)                         # 키가 로그에 새지 않는다


def test_summary_402_keeps_value_with_blank_count(tmp_path):
    root = make_root(tmp_path)
    fetch = fake_fetcher({"consensus?symbol=AAA": (200, [{"targetConsensus": 50, "targetLow": 40, "targetHigh": 60}]),
                          "summary?symbol=AAA": (402, None)})
    rows, fails = ss.collect(root, "k", ON, fetcher=fetch, pause=0)
    assert rows[0]["n_opinions"] == "" and "의견 수 없음" in dict(fails)["AAA"]


def test_main_without_key_exits_1_and_writes_nothing(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    monkeypatch.delenv("FMP_API_KEY", raising=False)
    assert ss.main(["--root", str(root), "--collect"]) == 1
    assert not (root / ss.SNAPSHOT_DIR).exists()


def test_main_zero_rows_writes_no_file(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    monkeypatch.setenv("FMP_API_KEY", "k")
    monkeypatch.setattr(ss, "fetch", lambda url, key: (402, None, "x"))
    monkeypatch.setattr(ss, "FMP_PAUSE_S", 0)
    monkeypatch.setattr(ss.time, "sleep", lambda s: None)
    assert ss.main(["--root", str(root), "--collect"]) == 0
    d = root / ss.SNAPSHOT_DIR
    assert not d.exists() or not list(d.glob("*.csv"))


def test_load_snapshot_newest_asof_then_later_file(tmp_path):
    d = tmp_path / ss.SNAPSHOT_DIR
    base = {"target_low": "", "target_high": "", "n_opinions": "", "currency": "USD", "source": "x", "collected_on": ""}
    write_csv(d / "consensus_20261001.csv", [dict(base, ticker="A", target_mean="1", asof="2026-10-01"),
                                             dict(base, ticker="B", target_mean="1", asof="2026-10-01")], ss.COLS)
    write_csv(d / "consensus_20261012_이관.csv", [dict(base, ticker="A", target_mean="2", asof="2026-09-01"),
                                                 dict(base, ticker="B", target_mean="2", asof="2026-10-01"),
                                                 dict(base, ticker="C", target_mean="2", asof="")], ss.COLS)
    got = ss.load_snapshot(tmp_path)
    assert got["A"]["target_mean"] == "1"            # 기준일이 더 새 행
    assert got["B"]["target_mean"] == "2"            # 같은 기준일이면 이름이 뒤인 파일
    assert "C" not in got                             # 기준일 없는 행은 버린다


# ── 이관본 — 산출물(레포의 실제 파일)을 원 기록과 값 단위로 대조 ─────────────────
def _repo_seed() -> list[dict]:
    files = sorted((ROOT / ss.SNAPSHOT_DIR).glob("consensus_*_이관.csv"))
    assert files, "이관본이 없다"
    return ss.read_csv(files[-1])


def test_repo_seed_matches_legacy_values():
    seed = {r["ticker"]: r for r in _repo_seed()}
    legacy = ss.read_csv(ROOT / ss.LEGACY_CONSENSUS_REL)
    for r in legacy:
        s = seed[r["ticker"]]
        assert float(s["target_mean"]) == float(r["consensus_mean"]), r["ticker"]
        assert s["asof"] == r["collected_on"], r["ticker"]                       # 기준일은 원래 수집일 그대로
        for a, b in (("target_low", "consensus_low"), ("target_high", "consensus_high")):
            assert (float(s[a]) if s[a] else None) == (float(r[b]) if r[b] else None), (r["ticker"], a)
    watch = {w["ticker"]: w for w in ss.read_csv(ROOT / ss.WATCH_REL)}
    legacy_t = {r["ticker"] for r in legacy}
    for t, s in seed.items():
        if t in legacy_t:
            continue
        w = watch[t]
        assert float(s["target_mean"]) == float(w["target_price"]) and s["asof"] == w["target_price_date"], t
        assert ss.CONSENSUS_NOTE_RE.search(w["target_price_note"]), t
        assert s["currency"] == w["currency"].strip().upper(), t


def test_repo_seed_shape_and_flags():
    seed = _repo_seed()
    assert all(r["source"].startswith("이관: ") and ss.iso(r["asof"]) for r in seed)
    by = {r["ticker"]: r for r in seed}
    assert "022100" not in by                       # 단일 기관 메모는 컨센서스가 아니다
    assert by["MUFG"]["currency"] == ""             # 원 기록이 통화를 의심 — 비워 확인 불가로
    assert by["6762"]["n_opinions"] == ""           # 메모가 「16~17인」 범위 — 지어내지 않는다
    assert by["010140"]["n_opinions"] == "22"


def test_seed_skips_non_consensus_note(tmp_path):
    root = make_root(tmp_path)
    write_csv(root / ss.WATCH_REL, [
        {"ticker": "7203", "currency": "JPY", "target_price": "3700", "target_price_date": "2026-09-26",
         "target_price_note": "stockanalysis.com 애널리스트 19인 평균 목표주가"},
        {"ticker": "009540", "currency": "KRW", "target_price": "500000", "target_price_date": "2026-09-26",
         "target_price_note": "단일 기관 목표"},
    ], ["ticker", "currency", "target_price", "target_price_date", "target_price_note"])
    rows, skipped = ss.legacy_rows(root, ON)
    assert [(r["ticker"], r["n_opinions"], r["currency"]) for r in rows] == [("7203", "19", "JPY")]
    assert dict(skipped)["009540"].startswith("대장 target_price 메모가")


# ── 워크플로 ──────────────────────────────────────────────────────────────────
def test_workflow_quarterly_and_manual():
    wf = yaml.safe_load((ROOT / ".github/workflows/street-snapshot.yml").read_text(encoding="utf-8"))
    on = wf.get("on", wf.get(True))
    assert "workflow_dispatch" in on
    cron = on["schedule"][0]["cron"].split()
    assert cron[3] == "1,4,7,10" and cron[2].isdigit()                       # 분기 1회
    steps = wf["jobs"]["snapshot"]["steps"]
    run = next(s for s in steps if s.get("name") == "수집")
    assert run["env"]["FMP_API_KEY"] == "${{ secrets.FMP_API_KEY }}" and "--collect" in run["run"]
    names = [s.get("name") for s in steps]
    assert names.index("자체검사") < names.index("수집")
    assert "git add ops/analysis/street/snapshot" in next(s for s in steps if s.get("name") == "레포에 커밋")["run"]


def test_self_test_passes():
    assert ss.self_test() == 0
