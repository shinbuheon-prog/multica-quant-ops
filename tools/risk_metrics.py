"""종목 단위 리스크 열 — 변동성 · 베타 · 낙폭을 수정주가 이력에서 잰다 (2026-10-09 마스터플랜 §5 R-1).

★ 왜
  종목 표에는 「얼마나 흔들리는 종목인가」를 말해 주는 열이 하나도 없었다. 52주 낙폭은 투자대기(candidates.csv)에만,
  변동성은 3b층 z-score 안에만 있었다. R-2(집중도) · R-3(스트레스)가 이 열을 입력으로 쓴다.
  새 점수가 아니다 — 시세 이력을 정해진 식으로 옮겨 적은 계산값이다.

★ 정의 (원천: ops/prices/prices_long_history.csv 의 adj_close — 비거나 0 이하인 행은 버린다)
  obs      그 종목의 유효 수정주가 개수
  vol60    최근 60개 일간 단순수익률의 표본표준편차(n−1) × √252 × 100  (%, 연환산 — 시장 구분 없이 252)
  vol120   최근 120개 일간 수익률로 같은 식 (가격 121개가 필요)
  dd52w    마지막 가격 ÷ 최근 252개 가격 중 최고 − 1 (%, ≤ 0) — tools/candidates.py technicals()의 dd52와 같은 식
  mdd      전체 기간 최대낙폭: min_t(p_t ÷ max_{s≤t} p_s − 1) (%, ≤ 0)
  beta     cov(r_종목, r_벤치) ÷ var(r_벤치) — 두 이력의 **공통 날짜**만으로 수익률을 만들고 최근 252개(최소 120개)
           벤치마크: ops/benchmarks.txt — 미국 SPY · 일본 1306(TOPIX ETF) · 한국 069500(KODEX 200). 이력에 없으면 비우고 note에 「벤치마크 없음」.
           시장은 수집 목록(ops/tickers*.txt)의 접미사로 정한다(.T 일본 · .KS/.KQ 한국 · .HK 홍콩 · .SS/.SZ 중국 · 없음 미국).
           티커 모양으로 짐작하지 않는다 — 홍콩 4자리(9880)와 일본 4자리, 중국 6자리와 한국 6자리가 겹친다.
  관측 부족(obs < 120)이면 모든 값을 비우고 note에 사유를 적는다. 0으로 채우지 않는다.

★ 하지 않는 것
  · 보유 · 평단 · 평가금액 · 비중은 다루지 않는다(build_web_dash.FORBIDDEN_COLUMNS) — 입력도 출력도 시세뿐이다.
  · 벤치마크 이력은 ops/benchmarks.txt(전용 목록)를 backfill_prices.py가 받아 prices_long_history.csv에 쌓는다.
    벤치마크 자신은 이 CSV · 시트 열에 행을 만들지 않는다. 사람 소유 파일은 읽지도 않는다.

★ 산출
  ops/quant/risk_metrics.csv  ticker, asof, vol60, vol120, beta, dd52w, mdd, obs, note
  --sheet 를 주면 sheet_export_generated.csv 맨 뒤에 SHEET_COLS 열을 붙인다(기존 열 순서 · BOM · 줄바꿈 유지).
  이미 붙어 있으면 그 자리의 값만 갈아 끼운다(다시 돌려도 열이 늘지 않는다).

★ 쓰는 법
  python3 tools/risk_metrics.py --prices ops/prices/prices_long_history.csv --out ops/quant/risk_metrics.csv \\
      --sheet ops/quant/sheet_export_generated.csv
  python3 tools/risk_metrics.py --self-test
"""
import argparse
import csv
import glob
import io
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import benchmarks  # 벤치마크 전용 목록 ops/benchmarks.txt 읽기

ANNUAL = 252
MIN_OBS = 120          # 이보다 적으면 전부 비운다
VOL_SHORT, VOL_LONG = 60, 120
DD_WINDOW = 252        # 52주 ≈ 252 거래일 (candidates.py와 같은 창)
BETA_WINDOW, BETA_MIN = 252, 120
BENCH_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), benchmarks.DEFAULT_PATH)
SUFFIX_MARKET = {"T": "JP", "JP": "JP", "KS": "KR", "KQ": "KR", "HK": "HK", "SS": "CN", "SZ": "CN"}
COLS = ["ticker", "asof", "vol60", "vol120", "beta", "dd52w", "mdd", "obs", "note"]
# 시트 열 이름 ← risk_metrics.csv 열. 52주낙폭%는 candidates.csv 열과 같은 이름 · 같은 식이다.
# 리스크기준일 = 계산에 쓴 마지막 시세 날짜 — 시트의 「가격일」(층이 읽은 날)과 다를 수 있어 따로 보인다.
SHEET_COLS = [("변동성60%", "vol60"), ("변동성120%", "vol120"), ("베타", "beta"),
              ("52주낙폭%", "dd52w"), ("최대낙폭%", "mdd"), ("리스크기준일", "asof"), ("리스크메모", "note")]


def load_benchmarks(path=BENCH_FILE):
    """{시장: 이력 키} — ops/benchmarks.txt(벤치마크 전용 목록). 파일이 없으면 빈 것(= 모든 시장 「벤치마크 없음」)."""
    return benchmarks.by_market(path) if os.path.exists(path) else {}


def num(v):
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def fmt(v, d=2):
    return "" if v is None else f"{v:.{d}f}"


# ── 입력 ────────────────────────────────────────────────────────────────────
def load_prices(path):
    """{ticker: [(date, adj_close), …] 날짜 오름차순}. adj_close가 비었거나 0 이하인 행은 버린다(종가로 채우지 않는다)."""
    P = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            p = num(r.get("adj_close"))
            if p is None or p <= 0:
                continue
            P.setdefault(r["ticker"].strip(), {})[r["timestamp"].strip()[:10]] = p
    return {t: sorted(d.items()) for t, d in P.items()}


def load_markets(paths):
    """수집 목록들에서 {티커 키: 시장}. 한 키가 두 시장에 걸리면 None(모름)."""
    M = {}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                sym = line.split("#")[0].strip()
                if not sym:
                    continue
                key, _, suf = sym.partition(".")
                key = key.strip().upper()
                mk = SUFFIX_MARKET.get(suf.strip().upper(), "?") if suf else "US"
                M[key] = mk if M.get(key, mk) == mk else None
    return M


# ── 계산 ────────────────────────────────────────────────────────────────────
def returns(prices):
    return [prices[i] / prices[i - 1] - 1 for i in range(1, len(prices))]


def ann_vol(prices, n):
    """최근 n개 수익률의 연환산 변동성(%) — 가격이 n+1개 미만이면 None."""
    if len(prices) < n + 1:
        return None
    return statistics.stdev(returns(prices[-(n + 1):])) * math.sqrt(ANNUAL) * 100


def dd_from_high(prices, window=DD_WINDOW):
    return (prices[-1] / max(prices[-window:]) - 1) * 100


def max_drawdown(prices):
    peak, worst = prices[0], 0.0
    for p in prices:
        peak = max(peak, p)
        worst = min(worst, p / peak - 1)
    return worst * 100


def beta(series, bench, window=BETA_WINDOW, min_n=BETA_MIN):
    """→ (beta, 공통 수익률 수). 공통 날짜로만 수익률을 만든다. 표본이 min_n 미만이거나 벤치 분산 0이면 beta None."""
    b = dict(bench)
    common = [(p, b[d]) for d, p in series if d in b]
    rs = returns([x for x, _ in common])[-window:]
    rb = returns([y for _, y in common])[-window:]
    n = len(rs)
    if n < min_n:
        return None, n
    ms, mb = sum(rs) / n, sum(rb) / n
    var = sum((y - mb) ** 2 for y in rb)
    if var == 0:
        return None, n
    return sum((x - ms) * (y - mb) for x, y in zip(rs, rb)) / var, n


def metrics(ticker, series, P, markets, bench_map=None):
    """한 종목의 행. series = [(date, adj_close)] 오름차순. bench_map = {시장: 벤치마크 이력 키}(기본: 벤치마크 목록)."""
    bench_map = load_benchmarks() if bench_map is None else bench_map
    row = dict.fromkeys(COLS, "")
    row["ticker"] = ticker
    if not series:
        row.update(obs="0", note="시세 이력 없음")
        return row
    px = [p for _, p in series]
    row.update(asof=series[-1][0], obs=str(len(px)))
    notes = []
    if len(px) < MIN_OBS:
        row["note"] = f"관측 부족(obs {len(px)} < {MIN_OBS}) — 값 비움"
        return row
    row["vol60"] = fmt(ann_vol(px, VOL_SHORT))
    v120 = ann_vol(px, VOL_LONG)
    row["vol120"] = fmt(v120)
    if v120 is None:
        notes.append(f"vol120 관측 부족(수익률 {len(px) - 1} < {VOL_LONG})")
    row["dd52w"] = fmt(dd_from_high(px))
    if len(px) < DD_WINDOW:
        notes.append(f"52주 미만 이력({len(px)}개)의 고점 기준")
    row["mdd"] = fmt(max_drawdown(px))
    mk = markets.get(ticker.upper())
    bench = bench_map.get(mk or "")
    if mk is None or mk == "?":
        notes.append("시장 미상 — 벤치마크 없음")
    elif bench is None:
        notes.append(f"벤치마크 없음({mk} 벤치마크 미정)")
    elif bench not in P:
        notes.append(f"벤치마크 없음({bench} 이력 없음 — 벤치마크 수집 대기)")
    else:
        b, n = beta(series, P[bench])
        row["beta"] = fmt(b)
        if b is None:
            notes.append(f"베타 관측 부족({bench} 공통 수익률 {n} < {BETA_MIN})")
    row["note"] = " · ".join(notes)
    return row


def bench_warnings(P, bench_map):
    """벤치마크 수정주가가 BETA_MIN+1(121)개 미만이면 GitHub Actions ::warning:: 한 줄씩(멈추지 않는다).
    공통 수익률 BETA_MIN(120)개를 만들려면 가격이 121개는 있어야 한다. 이력이 아예 없어도(0개) 경고한다."""
    out = []
    for mk, key in sorted(bench_map.items()):
        n = len(P.get(key, []))
        if n < BETA_MIN + 1:
            out.append(f"::warning title=벤치마크 이력 부족 ({key})::{mk} 벤치마크 {key}의 수정주가가 {n}개 "
                       f"(< {BETA_MIN + 1}) — {mk} 종목의 베타를 비웁니다. Backfill long price history mode=benchmarks로 채우십시오")
    return out


def build(P, markets, tickers=None, bench_map=None):
    """벤치마크 키는 계산 대상이 아니다 — 베타의 기준일 뿐이라 행을 만들지 않는다(시트 · 웹 종목 표에 새지 않게)."""
    bench_map = load_benchmarks() if bench_map is None else bench_map
    skip = set(bench_map.values())
    return [metrics(t, P.get(t, []), P, markets, bench_map)
            for t in sorted(tickers if tickers is not None else P) if t not in skip]


# ── 출력 ────────────────────────────────────────────────────────────────────
def write_csv(rows, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def attach(raw: bytes, by_ticker: dict) -> bytes:
    """시트 CSV 바이트에 SHEET_COLS를 붙인 바이트. 기존 열 순서 · BOM · 줄바꿈을 그대로 둔다.
    이미 있는 열은 그 자리의 값만 바꾼다. 리스크 행이 없는 티커는 빈칸 + 「리스크 행 없음」."""
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    eol = "\r\n" if "\r\n" in text else "\n"
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows:
        raise ValueError("시트 CSV가 비었다")
    head = rows[0]
    if "티커" not in head:
        raise ValueError("시트 CSV에 「티커」 열이 없다")
    ti = head.index("티커")
    idx = []
    for name, _ in SHEET_COLS:
        if name not in head:
            head.append(name)
        idx.append(head.index(name))
    for r in rows[1:]:
        if not any(c.strip() for c in r):
            continue
        r.extend([""] * (len(head) - len(r)))
        rm = by_ticker.get(r[ti].strip())
        for (name, key), i in zip(SHEET_COLS, idx):
            r[i] = rm[key] if rm else ("리스크 행 없음" if key == "note" else "")
    out = io.StringIO(newline="")
    csv.writer(out, lineterminator=eol).writerows(rows)
    return (b"\xef\xbb\xbf" if bom else b"") + out.getvalue().encode("utf-8")


# ── 자체검사 (손계산 대조는 tests/test_risk_metrics.py) ───────────────────────
def self_test():
    ok = ng = 0

    def chk(name, a, b):
        nonlocal ok, ng
        good = a == b
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
        ok += good; ng += (not good)

    a = 0.01
    px = [100.0]
    for i in range(130):
        px.append(px[-1] * (1 + (a if i % 2 == 0 else -a)))
    chk("±1% 교대 → vol60 = 1%·√(60/59)·√252", round(ann_vol(px, 60), 6), round(a * math.sqrt(60 / 59) * math.sqrt(252) * 100, 6))
    chk("최대낙폭 100→200→50→150 = −75%", round(max_drawdown([100, 200, 50, 150]), 6), -75.0)
    ser = [(f"d{i:04d}", p) for i, p in enumerate(px)]
    bench = [(f"d{i:04d}", 100 * (1 + (0.005 if i % 3 else -0.004)) ** i) for i in range(len(px))]
    double = [(bench[0][0], 50.0)]
    for i in range(1, len(bench)):
        double.append((bench[i][0], double[-1][1] * (1 + 2 * (bench[i][1] / bench[i - 1][1] - 1))))
    chk("수익률이 벤치의 정확히 2배 → 베타 2", round(beta(double, bench)[0], 9), 2.0)
    short = metrics("X", ser[:119], {}, {})
    chk("obs 119 → 값 비움 + 사유", (short["vol60"], short["beta"], "관측 부족" in short["note"]), ("", "", True))
    chk("시장 미상이면 베타 비움", "시장 미상" in metrics("X", ser, {}, {})["note"], True)
    chk("SPY 이력 없음 → 「벤치마크 없음」", "벤치마크 없음" in metrics("X", ser, {}, {"X": "US"})["note"], True)
    sheet = "﻿티커,종목명\r\nAAA,에이\r\nBBB,비\r\n".encode()
    once = attach(sheet, {"AAA": metrics("AAA", ser, {}, {})})
    chk("열 붙이기: BOM · CRLF · 앞 열 순서 유지", (once[:3], once.split(b"\r\n")[0].decode("utf-8-sig").split(",")[:2]), (b"\xef\xbb\xbf", ["티커", "종목명"]))
    chk("두 번 붙여도 같다", attach(once, {"AAA": metrics("AAA", ser, {}, {})}), once)
    print(f"  OK {ok} · NG {ng}")
    return ng == 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--prices", default="ops/prices/prices_long_history.csv")
    ap.add_argument("--tickers-glob", default="ops/tickers*.txt", help="시장 판정에 쓰는 수집 목록들")
    ap.add_argument("--out", default="ops/quant/risk_metrics.csv")
    ap.add_argument("--sheet", default="", help="열을 붙일 sheet_export_generated.csv (없으면 붙이지 않는다)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return 0 if self_test() else 1
    P = load_prices(a.prices)
    markets = load_markets(sorted(glob.glob(a.tickers_glob)))
    sheet_raw = None
    if a.sheet:
        with open(a.sheet, "rb") as f:
            sheet_raw = f.read()
    tickers = set(P)
    if sheet_raw is not None:
        sx = csv.DictReader(io.StringIO(sheet_raw.decode("utf-8-sig"), newline=""))
        tickers |= {(r.get("티커") or "").strip() for r in sx} - {""}
    rows = build(P, markets, tickers)
    # 파일을 먼저 다 쓰고 나서 보고한다 — 출력이 파이프에서 끊겨도(BrokenPipe) 산출물은 온전하다
    write_csv(rows, a.out)
    if sheet_raw is not None:
        new = attach(sheet_raw, {r["ticker"]: r for r in rows})
        with open(a.sheet, "wb") as f:
            f.write(new)
    done = sum(1 for r in rows if r["vol60"])
    with_beta = sum(1 for r in rows if r["beta"])
    print(f"■ 리스크 열 {done}/{len(rows)}종목 · 베타 {with_beta}종목 → {a.out}")
    if sheet_raw is not None:
        print(f"   열 {len(SHEET_COLS)}개를 {a.sheet} 맨 뒤에 붙였다(기존 열 순서 유지)")
    for w in bench_warnings(P, load_benchmarks()):
        print(w)
    missing = sorted({b for b in load_benchmarks().values() if b not in P})
    if missing:
        print(f"   벤치마크 이력 없음: {' · '.join(missing)} — 베타는 비운다(Backfill long price history 수동 실행으로 채운다)")
    for r in rows:
        if not r["vol60"]:
            print(f"   {r['ticker']:7s} — {r['note']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
