"""백테스트 시도 원장 · Deflated Sharpe 자리 · 「백테스트 ≠ 실적」 표기 (2026-10-12 P-3)."""
from __future__ import annotations

import csv
import importlib.util
import json
import statistics
from datetime import UTC, datetime
from pathlib import Path

import pytest

from multica_quant_ops.backtest import trials as T

REPO = Path(__file__).resolve().parents[1]


def _trial(**kw: object) -> T.Trial:
    base: dict[str, object] = {
        "script": "tools/x.py", "params": {"b": 2, "a": 1},
        "sample_start": "2020-01-31", "sample_end": "2026-09-30", "n_tickers": 5,
        "cost_assumption": "0.25%", "variants": 3, "summary_basis": "50:50 중앙값",
        "ann_return_pct": 12.3456, "max_drawdown_pct": -20.0, "sharpe_per_period": 0.3,
        "n_obs": 72, "periods_per_year": 12,
    }
    base.update(kw)
    return T.Trial(**base)  # type: ignore[arg-type]


def test_파라미터_해시는_키_순서와_무관하다() -> None:
    assert T.params_hash({"a": 1, "b": 2}) == T.params_hash({"b": 2, "a": 1})
    assert T.params_hash({"a": 1}) != T.params_hash({"a": 2})


def test_원장은_덧붙이기만_한다(tmp_path: Path) -> None:
    p = tmp_path / "trials.csv"
    at = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
    T.append_trial(p, _trial(), run_at=at)
    first = p.read_bytes()
    T.append_trial(p, _trial(sharpe_per_period=0.1), run_at=at)
    assert p.read_bytes().startswith(first)          # 앞줄은 한 바이트도 안 바뀐다
    rows = T.read_trials(p)
    assert [r["sharpe_per_period"] for r in rows] == ["0.300000", "0.100000"]
    assert {r["kind"] for r in rows} == {"hypothetical"}
    assert rows[0]["run_at"] == "2026-10-01T09:00:00+00:00"
    assert b"\r\n" in first                           # 레포 CSV 관례(CRLF) 그대로


def test_머리행이_다르면_덧붙이지_않는다(tmp_path: Path) -> None:
    p = tmp_path / "trials.csv"
    p.write_text("run_at,script\r\nx,y\r\n", encoding="utf-8")
    before = p.read_bytes()
    with pytest.raises(ValueError):
        T.append_trial(p, _trial())
    assert p.read_bytes() == before


def test_레포_원장의_머리행이_모듈과_같다() -> None:
    p = REPO / "ops/quant/backtest_trials.csv"
    with p.open(encoding="utf-8", newline="") as fh:
        assert next(csv.reader(fh)) == T.FIELDS
    assert all(r["kind"] == "hypothetical" for r in T.read_trials(p))


def test_기간_샤프는_연환산하지_않는다() -> None:
    r = [0.01, 0.03, -0.02, 0.02]
    assert T.period_sharpe(r) == pytest.approx(statistics.mean(r) / statistics.stdev(r))
    assert T.period_sharpe([0.01]) is None and T.period_sharpe([0.01, 0.01]) is None


def test_시도_통계는_샤프_있는_줄만_센다(tmp_path: Path) -> None:
    p = tmp_path / "t.csv"
    for sr in (0.1, 0.3, None):
        T.append_trial(p, _trial(sharpe_per_period=sr))
    T.append_trial(p, _trial(script="tools/y.py", sharpe_per_period=0.9))
    s = T.trial_stats(T.read_trials(p), "tools/x.py")
    assert s.n_trials == 2 and s.sharpe_variance == pytest.approx(statistics.variance([0.1, 0.3]))
    assert T.trial_stats(T.read_trials(p)).n_trials == 3


def test_여러_설정을_평가한_줄은_설정마다_시도로_센다(tmp_path: Path) -> None:
    p = tmp_path / "t.csv"
    T.append_trial(p, _trial(variants=3, variant_sharpes={"50:50": 0.1, "60:40": 0.2, "70:30": 0.4}))
    T.append_trial(p, _trial(sharpe_per_period=0.3))                 # 설정별 값이 없으면 요약 하나
    T.append_trial(p, _trial(variant_sharpes={"a": 0.5, "b": None}))  # 샤프 없는 설정은 안 센다
    rows = T.read_trials(p)
    assert rows[0]["variant_sharpes_json"] == '{"50:50":0.1,"60:40":0.2,"70:30":0.4}'
    s = T.trial_stats(rows)
    assert s.n_trials == 3 + 1 + 1
    assert s.sharpe_variance == pytest.approx(statistics.variance([0.1, 0.2, 0.4, 0.3, 0.5]))


def test_시도가_많을수록_운으로_기대되는_최대샤프가_커진다() -> None:
    sr10, sr100 = T.expected_max_sharpe(10, 0.04), T.expected_max_sharpe(100, 0.04)
    assert 0 < sr10 < sr100
    assert T.expected_max_sharpe(10, 0.0) == 0.0


def test_DSR은_확률만_돌려주고_판정하지_않는다() -> None:
    few = T.deflated_sharpe(0.3, 2, 0.01, 72)
    many = T.deflated_sharpe(0.3, 1000, 0.01, 72)
    assert 0.0 <= many < few <= 1.0                     # 시도를 많이 할수록 깎인다
    assert isinstance(few, float)                       # 통과/탈락 같은 판정값이 없다
    with pytest.raises(ValueError):
        T.deflated_sharpe(0.3, 1, 0.01, 72)


def test_백테스트_실적_아님_표기가_고정돼_있다() -> None:
    assert T.DISCLAIMER.startswith("※ 백테스트 ≠ 실적")
    assert "가정 수익" in T.DISCLAIMER and "hypothetical" in T.DISCLAIMER
    for f in ("tools/shannon_backtest.py", "fundamentals_pipeline/pipeline/s7_backtest.py"):
        assert "DISCLAIMER" in (REPO / f).read_text(encoding="utf-8"), f


def test_섀넌_실행마다_한_줄_쓰고_표기를_찍는다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    spec = importlib.util.spec_from_file_location("shannon_bt_run", REPO / "tools/shannon_backtest.py")
    sb = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(sb)  # type: ignore[union-attr]
    prices = tmp_path / "prices.csv"
    core = tmp_path / "core.csv"
    core.write_text("ticker,status\nAAA,편입\nBBB,관찰\n", encoding="utf-8")
    lines = ["ticker,timestamp,adj_close,close"]
    for i in range(30):
        y, m = 2023 + i // 12, i % 12 + 1
        lines.append(f"AAA,{y}-{m:02d}-28,{10 + (i % 3)},")
    prices.write_text("\n".join(lines) + "\n", encoding="utf-8")
    sb.PRICES, sb.CORE = prices, core
    led = tmp_path / "trials.csv"
    sb.main(["--trials", str(led)])
    sb.main(["--trials", str(led), "--band", "10"])
    out = capsys.readouterr().out
    assert T.DISCLAIMER in out
    rows = T.read_trials(led)
    assert len(rows) == 2 and rows[0]["params_hash"] != rows[1]["params_hash"]
    assert rows[0]["n_tickers"] == "1" and rows[0]["n_obs"] == "29" and rows[0]["variants"] == "3"
    assert rows[0]["sample_start"] == "2023-01-28" and rows[0]["sharpe_per_period"]
    assert list(json.loads(rows[0]["variant_sharpes_json"])) == ["50:50", "60:40", "70:30"]
    assert T.trial_stats(rows).n_trials == 6                         # 2회 실행 × 비율 3개
