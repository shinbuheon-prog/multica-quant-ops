"""규칙 시뮬레이터(src/multica_quant_ops/backtest/rules_sim.py)와 PREREG-001 실행기의 계약 (2026-10-15).

① 합성 봉으로 스톱 · 갭 · 목표 · 본전 · 트레일링 · 시간 스톱 · 강제 청산을 **손계산 값**과 대조한다
② 지표 · 신호는 인과적이다 — 잘라서 다시 계산해도 같은 값
③ 쿨다운 · E2 「새로 시작된 날」 · 통계 · 포트폴리오 곡선
④ 실행기: 보류 구간 봉을 읽지 않는다 · 같은 입력이면 같은 바이트 · 원장 중복 방지 · 판정 ①~④
"""
import csv
import importlib.util
import itertools
import random
import sys
from pathlib import Path

import pytest

from multica_quant_ops.backtest import rules_sim as rs
from multica_quant_ops.backtest import trials as tl

REPO = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, m)
    spec.loader.exec_module(m)
    return m


runner = _load("run_prereg001")


def mk(rows, ticker="T"):
    """rows = [(open, high, low, close)…] → Bars (날짜는 d00000부터)."""
    n = len(rows)
    return rs.Bars(ticker, [f"d{i:05d}" for i in range(n)], [r[0] for r in rows], [r[1] for r in rows],
                   [r[2] for r in rows], [r[3] for r in rows])


def ind_const(n, atr=1.0, ma50=None):
    return rs.Indicators([atr] * n, [ma50] * n, [None] * n, [None] * n, [None] * n)


def flat(n, c=100.0):
    return [(c, c, c, c)] * n


# 체결 봉 e=1(종가 100), 신호 t=0, ATR=1, k=2 → 스톱 98, R=2, 목표 106
def _run(after, exit_id="X0", k=2, time_stop=False, ma50=None, atr=1.0):
    bars = mk(flat(2) + after)
    return rs.simulate_trade(bars, ind_const(len(bars), atr, ma50), 0, k, exit_id, time_stop)


def test_gap_below_stop_exits_at_open():
    o = _run([(97, 98, 96, 97.5)])
    assert (o.reason, o.price_out) == ("gap", 97) and o.gross_r == pytest.approx(-1.5)


def test_intraday_stop_exits_at_stop_price():
    o = _run([(100, 101, 97.5, 99)])
    assert (o.reason, o.price_out) == ("stop", 98) and o.gross_r == pytest.approx(-1.0)


def test_target_exit_and_net_r_by_hand():
    o = _run([(101, 106.5, 100.5, 105)])
    assert (o.reason, o.price_out) == ("target", 106) and o.gross_r == pytest.approx(3.0)
    assert o.net_r == pytest.approx((106 * (1 - rs.COST) - 100 * (1 + rs.COST)) / 2)


def test_same_day_stop_and_target_takes_stop_first():
    o = _run([(100, 107, 97, 100)])
    assert o.reason == "stop" and o.gross_r == pytest.approx(-1.0)


def test_breakeven_after_plus_one_r_close():
    o = _run([(100, 102.5, 100, 102), (101, 101.5, 99.9, 100.5)])   # 종가 102 = +1R → 스톱 100 → 다음 날 저가 99.9
    assert (o.reason, o.price_out) == ("stop", 100) and o.gross_r == pytest.approx(0.0)


def test_chandelier_trailing_x1a():
    # 1일차 종가 110 → 최고 종가 110, 스톱 = max(100(본전), 110 − 3×1) = 107. 2일차 저가 106.5 → 107 청산
    o = _run([(100, 111, 100, 110), (108, 108.5, 106.5, 107.5)], exit_id="X1a")
    assert (o.reason, o.price_out) == ("stop", 107) and o.gross_r == pytest.approx(3.5)


def test_chandelier_x1b_is_wider_than_x1a():
    path = [(100, 111, 100, 110), (108, 108.5, 106.5, 107.5), (107, 107, 105, 106)]
    a = _run(path, exit_id="X1a")
    b = _run(path, exit_id="X1b")                   # 4×ATR → 스톱 106 → 2일차에 안 걸리고 3일차 저가 105에서 106 청산
    assert a.price_out == 107 and b.price_out == 106 and b.x > a.x


def test_x2_uses_the_farther_of_chandelier_and_ma50():
    # 샹들리에 107, 50일선 105 → min = 105가 스톱. 2일차 저가 106 → 안 걸린다 · 3일차 저가 104.5 → 105 청산
    path = [(100, 111, 100, 110), (108, 108.5, 106, 107.5), (107, 107, 104.5, 105.5)]
    o = _run(path, exit_id="X2", ma50=105.0)
    assert (o.reason, o.price_out) == ("stop", 105)


def test_stop_never_moves_down():
    # 종가가 110 → 100으로 떨어져도 스톱(107)은 내려가지 않는다
    o = _run([(100, 111, 100, 110), (108, 108, 106.8, 107.2), (107, 107, 90, 100)], exit_id="X1a")
    assert o.reason == "stop" and o.price_out == 107


def test_forced_exit_at_last_close():
    o = _run([(100, 101, 99, 100.5), (100.5, 101, 99.5, 100.2)])
    assert o.forced and o.reason == "forced" and o.price_out == 100.2


def test_time_stop_fires_on_day_41_only_without_half_r_close():
    quiet = [(100.4, 100.6, 99.9, 100.5)] * 45                 # +0.5R = 101 에 못 닿는다
    o = _run(quiet, exit_id="X1b", time_stop=True)
    assert o.reason == "time" and o.x - o.e == rs.TIME_STOP_DAYS + 1
    touched = list(quiet)
    touched[10] = (100.5, 101.2, 100.4, 101.0)                # 종가 101 = +0.5R 한 번
    o2 = _run(touched, exit_id="X1b", time_stop=True)
    assert o2.reason != "time"
    o3 = _run(quiet, exit_id="X1b", time_stop=False)
    assert o3.reason == "forced"


def test_no_atr_or_no_next_bar_gives_none():
    bars = mk(flat(2))
    assert rs.simulate_trade(bars, ind_const(2, None), 0, 2, "X0") is None
    assert rs.simulate_trade(bars, ind_const(2, 1.0), 1, 2, "X0") is None


# ── 지표 · 신호 ─────────────────────────────────────────────────────────────
def _walk(n, seed=7, p0=100.0):
    rng = random.Random(seed)
    rows, c = [], p0
    for _ in range(n):
        o = c * (1 + rng.uniform(-0.01, 0.01))
        cl = o * (1 + rng.uniform(-0.02, 0.025))
        rows.append((o, max(o, cl) * 1.004, min(o, cl) * 0.996, cl))
        c = cl
    return rows


def test_indicators_and_signals_are_causal():
    full = mk(_walk(700))
    cut = full.cut(full.date[499])
    fi, ci = rs.indicators(full), rs.indicators(cut)
    for name in ("atr", "ma50", "ma200", "dd52", "ma200_pct"):
        assert getattr(fi, name)[:500] == getattr(ci, name), name
    for N in (55, 100):
        assert fi.hi[N][:500] == ci.hi[N]
    for e in rs.ENTRIES:
        assert [rs.signal(e, fi, full, t) for t in range(rs.WARMUP, 499)] == \
               [rs.signal(e, ci, cut, t) for t in range(rs.WARMUP, 499)], e


def test_closed_trades_inside_a_prefix_are_identical():
    full = mk(_walk(900, seed=11))
    cut = full.cut(full.date[699])
    fi, ci = rs.indicators(full), rs.indicators(cut)
    a = rs.run_ticker("E1a", 2, "X1a", full, fi)
    b = rs.run_ticker("E1a", 2, "X1a", cut, ci)
    inside = [o for o in a if o.x < len(cut) - 1]
    done = [o for o in b if not o.forced]
    assert inside and [(o.e, o.x, o.price_out) for o in inside] == [(o.e, o.x, o.price_out) for o in done]


def test_atr_matches_hand_value_and_wilder():
    rows = [(10, 11, 9, 10)] * 20                                # TR = 2 (고−저) → ATR 2
    assert rs.indicators(mk(rows)).atr[14] == pytest.approx(2.0)
    assert rs.indicators(mk(rows)).atr[19] == pytest.approx(2.0)


def test_e2_fires_only_on_the_new_start_day():
    n = 320
    dd = [None] * n
    m2 = [None] * n
    for i in range(n):
        dd[i], m2[i] = -10.0, 0.0
    for i in (300, 301, 302, 310):
        dd[i], m2[i] = -30.0, -2.0
    ind = rs.Indicators([1.0] * n, [None] * n, [None] * n, dd, m2)
    bars = mk(flat(n))
    fired = [t for t in range(1, n) if rs.signal("E2", ind, bars, t)]
    assert fired == [300, 310]
    m2[310] = -9.0                                               # 200일선 조건 불충족이면 시작도 아니다
    assert [t for t in range(1, n) if rs.signal("E2", ind, bars, t)] == [300]


def test_e1_requires_trend_alignment_and_breakout():
    n = 260
    ma50, ma200 = [110.0] * n, [100.0] * n
    hi = {55: [105.0] * n, 100: [105.0] * n}
    bars = mk(flat(n, 106.0))
    ind = rs.Indicators([1.0] * n, ma50, ma200, [None] * n, [None] * n, hi)
    assert not rs.signal("E1a", ind, bars, 255)                  # 종가 106 < 50일선 110 → 배열 아님
    ma50[255] = 104.0
    assert rs.signal("E1a", ind, bars, 255)
    hi[55][255] = 107.0                                          # 직전 55일 최고가 더 높다 → 돌파 아님
    assert not rs.signal("E1a", ind, bars, 255) and rs.signal("E1b", ind, bars, 255)


def test_cooldown_blocks_reentry_for_five_bars(monkeypatch):
    bars = mk(_walk(600, seed=3))
    ind = rs.indicators(bars)
    monkeypatch.setattr(rs, "signal", lambda *a, **k: True)
    out = rs.run_ticker("E1a", 2, "X0", bars, ind)
    assert len(out) > 5
    for a, b in itertools.pairwise(out):
        assert b.e - 1 >= a.x + rs.COOLDOWN
    assert out[0].e - 1 >= rs.WARMUP


# ── 통계 · 곡선 ─────────────────────────────────────────────────────────────
def _tr(net_gross_r, x_date, entry="2022-02-01", forced=False, tk="T", hold=5):
    o = rs.Outcome(0, hold, 100.0, 100.0 + 2 * net_gross_r, 2.0, forced, "stop")
    return rs.Trade(tk, entry, x_date, o)


def test_trade_stats_by_hand():
    ts = [_tr(2.0, "2022-03-01"), _tr(-1.0, "2022-03-02"), _tr(-1.0, "2022-03-03"), _tr(-1.5, "2022-03-04", forced=True),
          _tr(1.0, "2022-03-05")]
    s = rs.trade_stats(ts)
    nets = [t.out.net_r for t in ts]
    assert s.n == 5 and s.n_forced == 1 and s.max_consec_loss == 3 and s.n_gap_loss == 1
    assert s.win_rate == pytest.approx(0.4)
    assert s.expectancy_r == pytest.approx(sum(nets) / 5)
    assert s.payoff == pytest.approx((sum(n for n in nets if n > 0) / 2) / (-sum(n for n in nets if n <= 0) / 3))
    assert rs.trade_stats([]).n == 0 and rs.trade_stats([]).expectancy_r is None


def test_portfolio_curve_single_trade_by_hand():
    rows = [(100, 100, 100, 100), (100, 101, 100, 100), (100, 111, 100, 105), (105, 111, 104, 110)]
    bars = {"T": mk(rows)}
    out = rs.Outcome(1, 3, 100.0, 110.0, 5.0, False, "stop")      # R=5 → 가중 min(0.005/0.05, 0.05)=5%
    tr = rs.Trade("T", "d00001", "d00003", out)
    cv = rs.portfolio_curve([tr], bars, "s")
    sh = 0.05 / 100
    cash = 1 - 0.05 * (1 + rs.COST)
    final = cash + sh * 110 * (1 - rs.COST)
    assert cv.n_taken == 1 and cv.equity[-1] == pytest.approx(final)
    assert cv.equity[1] == pytest.approx(cash + sh * 105)         # d00002: 평가는 종가


def test_portfolio_caps_open_positions_with_seeded_order():
    rows = [(100, 100, 100, 100)] * 6
    bars = {f"T{i:02d}": mk(rows, f"T{i:02d}") for i in range(25)}
    ts = [rs.Trade(tk, "d00001", "d00005", rs.Outcome(1, 5, 100.0, 100.0, 5.0, True, "forced")) for tk in bars]
    a = rs.portfolio_curve(ts, bars, "seed")
    b = rs.portfolio_curve(ts, bars, "seed")
    assert a.n_taken == rs.MAX_OPEN and a.n_skipped == 5 and a.equity == b.equity


# ── 실행기 ──────────────────────────────────────────────────────────────────
def _prices(tmp_path, n_before=300, after=5):
    p = tmp_path / "p.csv"
    lines = ["ticker,timestamp,open,high,low,close,adj_close,volume"]
    import datetime as dt
    d0 = dt.date(2023, 12, 29) - dt.timedelta(days=n_before - 1)
    for i in range(n_before + after):
        d = d0 + dt.timedelta(days=i)
        lines.append(f"AAA,{d.isoformat()},100,101,99,100,100,1")
        lines.append(f"SPY,{d.isoformat()},100,101,99,100,100,1")      # 벤치마크 전용 티커
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def test_loader_drops_holdout_bars_and_benchmarks(tmp_path):
    bench = tmp_path / "b.txt"
    bench.write_text("SPY | US | 시험\n", encoding="utf-8")
    bars = runner.load_bars(_prices(tmp_path), bench)
    assert set(bars) == {"AAA"} and bars["AAA"].date[-1] == runner.IS_END
    assert all(d <= runner.IS_END for d in bars["AAA"].date)


def test_runner_has_no_path_to_open_the_holdout():
    src = (REPO / "tools" / "run_prereg001.py").read_text(encoding="utf-8")
    assert "if d > IS_END" in src and "assert all(b.date[-1] <= IS_END" in src


def test_grid_is_24_settings_and_neighbors_are_one_step():
    g = runner.grid()
    assert len(g) == 24 and len(set(g)) == 24
    assert set(runner.neighbors("E1a", 2, "X1a")) == {("E1a", 3, "X1a"), ("E1b", 2, "X1a"), ("E1a", 2, "X1b")}
    assert runner.neighbors("E2", 2, "X0") == [("E2", 3, "X0")]


def _row(e, k, x, exp, n=40, pct=95.0):
    return {"entry": e, "k": k, "exit": x, "expectancy_r": exp, "n": n, "ctrl_pctile": pct,
            "sharpe_per_period": 0.1, "n_months": 20}


def test_judge_flags_follow_the_prereg():
    rows = [_row("E1a", 2, "X0", 0.30), _row("E1a", 3, "X0", 0.20), _row("E1b", 2, "X0", 0.05),
            _row("E1a", 2, "X1a", 0.3, n=10), _row("E1a", 3, "X1a", 0.3, pct=50.0)]
    runner.judge(rows, 0.01)
    a, b, _c, d, e = rows
    assert a["c1_n30"] == a["c2_positive"] == a["c3_ctrl90"] == 1
    assert a["c4_neighbors"] == 0           # E1b 이웃이 0.05 < 0.5×0.30
    assert b["c4_neighbors"] == 1 and b["pass_is"] == 1      # 이웃은 a(0.30 ≥ 0.5×0.20)뿐
    assert d["c1_n30"] == 0 and d["c2_positive"] == 0 and d["pass_is"] == 0     # 표본 부족이면 기대값 판정 안 함
    assert e["c3_ctrl90"] == 0 and e["pass_is"] == 0
    assert all(r["dsr"] is not None for r in rows)


def test_ledger_row_is_appended_once_per_setting(tmp_path):
    rows = [{"setting_id": "E1a|k2|X0", "expectancy_r": 0.2, "ann_return_pct": 5.0, "max_dd_pct": -10.0,
             "sharpe_per_period": 0.1, "n_months": 20}]
    ledger = tmp_path / "t.csv"
    t, dup = runner.ledger_trial(rows, 110, "main", ledger)
    assert not dup
    tl.append_trial(ledger, t)
    _t2, dup2 = runner.ledger_trial(rows, 110, "main", ledger)
    assert dup2
    got = tl.read_trials(ledger)
    assert len(got) == 1 and got[0]["kind"] == "hypothetical" and '"prereg":"PREREG-001"' in got[0]["params_json"]
    assert got[0]["variants"] == "1"


def test_main_stage_is_deterministic_and_ledger_is_untouched(tmp_path):
    prices = REPO / "ops" / "prices" / "prices_long_history.csv"
    if not prices.exists():
        pytest.skip("시세 없음")
    ledger_before = (REPO / "ops/quant/backtest_trials.csv").read_bytes()
    outs = []
    for i in range(2):
        out = tmp_path / f"o{i}.csv"
        assert runner.main(["--out", str(out), "--ledger", str(tmp_path / "led.csv")]) == 0
        outs.append(out.read_bytes())
    assert outs[0] == outs[1]
    with open(tmp_path / "o0.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 24 and list(rows[0]) == runner.RESULT_COLS
    assert not (tmp_path / "led.csv").exists()                    # --append-ledger 없이는 원장을 쓰지 않는다
    assert (REPO / "ops/quant/backtest_trials.csv").read_bytes() == ledger_before
