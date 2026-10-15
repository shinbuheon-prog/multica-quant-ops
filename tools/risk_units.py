"""종목 단위 「리스크 단위」 — ATR · 스톱 거리 · 1R당 크기 환산 · 추세 상태 (2026-10-15 전략 설계 M1).

★ 왜
  「수익은 길게, 손실은 짧게」 설계(docs/수익길게손실짧게_전략설계_20261015.md)의 크기 식은
      크기% = 1R% ÷ 스톱 거리%
  이다. 분모(스톱 거리)는 종목마다 다른 **시세만으로 정해지는 값**이다. 이 도구는 그 분모와 환산만 계산한다.
  분자(1R = NAV의 몇 %)와 NAV · 평단 · 보유는 시트에만 있다 — 이 파일은 그것을 읽지도 쓰지도 않는다.
  새 점수 · 순위 · 판정이 아니다. 시세 이력을 정해진 식으로 옮겨 적은 계산값이다.

★ 정의 (원천: ops/prices/prices_long_history.csv — 비거나 0 이하인 adj_close 행은 버린다)
  수정 OHLC   high · low는 그 행의 adj_close ÷ close 비율로 곱해 수정주가 기준으로 맞춘다(분할 · 배당 점프 방지).
              close가 비었거나 0 이하이면 그 행을 버린다.
  TR          max(고−저, |고−전일 수정종가|, |저−전일 수정종가|)
  atr14       Wilder 평활: 처음 14개 TR의 평균, 이후 (직전×13 + TR) ÷ 14 — 전체 이력으로 이어 간다
  atr14_pct   atr14 ÷ 마지막 수정종가 × 100
  stop2_pct / stop3_pct   2×atr14_pct / 3×atr14_pct — 스톱 거리 후보(배수 k=2,3은 가설이다. 사전등록 전에는 정책이 아니다)
  w_per_r_k2 / w_per_r_k3  100 ÷ stop_pct — 「1R이 NAV의 1%일 때 종목 크기(NAV 대비 %)」.
              다른 R이면 곱한다: 크기% = R% × w_per_r. (상한 · 바구니 · 지역 묶음은 여기서 적용하지 않는다)
  ma50_pct / ma200_pct    마지막 수정종가가 50 · 200일 단순이동평균보다 몇 % 위(+)/아래(−)인가
  high55_pct  마지막 수정종가가 최근 55개 수정종가 최고에서 몇 % 아래인가(≤ 0)
  trend       상승(종가>50일선>200일선) · 하락(종가<50일선<200일선) · 혼조(그 밖) · 관측 부족(200개 미만)
  관측 부족(< 200개)이면 이동평균 · 추세는 비우고, ATR은 15개 이상이면 낸다. 0으로 채우지 않는다.

★ 하지 않는 것
  · 보유 · 평단 · 평가금액 · NAV · 크기 **수량**은 다루지 않는다(build_web_dash.FORBIDDEN_COLUMNS). 입력도 출력도 시세뿐이다.
  · 사람 소유 파일은 읽지도 않는다. 매매 문구를 쓰지 않는다 — 열은 상태 · 환산값이다.
  · 갭 위험은 담지 않는다: 스톱은 체결 보장가가 아니다(실적 갭이면 1R보다 크게 잃는다 — 설계 §2).

★ 산출
  ops/quant/risk_units.csv  ticker, asof, close, atr14, atr14_pct, stop2_pct, stop3_pct, w_per_r_k2, w_per_r_k3,
                            ma50_pct, ma200_pct, high55_pct, trend, obs, note

★ 쓰는 법
  python3 tools/risk_units.py --prices ops/prices/prices_long_history.csv --out ops/quant/risk_units.csv
"""
import argparse
import csv
import math
import os
import sys

ATR_N = 14
MIN_ATR_OBS = ATR_N + 1        # TR에 전일 종가가 필요하다
MA_SHORT, MA_LONG = 50, 200
HIGH_WINDOW = 55
K_STOPS = (2, 3)               # 스톱 배수 후보 — 가설
COLS = ["ticker", "asof", "close", "atr14", "atr14_pct", "stop2_pct", "stop3_pct", "w_per_r_k2", "w_per_r_k3",
        "ma50_pct", "ma200_pct", "high55_pct", "trend", "obs", "note"]


def num(v):
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def fmt(v, d=2):
    return "" if v is None else f"{v:.{d}f}"


def load_ohlc(path):
    """{ticker: [(date, high, low, adj_close), …] 날짜 오름차순} — 고 · 저는 adj/close 비율로 수정 기준에 맞춘다."""
    P = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            adj, close = num(r.get("adj_close")), num(r.get("close"))
            hi, lo = num(r.get("high")), num(r.get("low"))
            if None in (adj, close, hi, lo) or adj <= 0 or close <= 0:
                continue
            k = adj / close
            P.setdefault(r["ticker"].strip(), {})[r["timestamp"].strip()[:10]] = (hi * k, lo * k, adj)
    return {t: [(d, *v) for d, v in sorted(dd.items())] for t, dd in P.items()}


def true_ranges(rows):
    """rows = [(date, high, low, close)…] → 둘째 행부터의 TR 목록."""
    out = []
    for i in range(1, len(rows)):
        _, h, l, _c = rows[i]
        pc = rows[i - 1][3]
        out.append(max(h - l, abs(h - pc), abs(l - pc)))
    return out


def wilder_atr(trs, n=ATR_N):
    """Wilder 평활 ATR — TR이 n개 미만이면 None."""
    if len(trs) < n:
        return None
    a = sum(trs[:n]) / n
    for tr in trs[n:]:
        a = (a * (n - 1) + tr) / n
    return a


def sma(vals, n):
    return None if len(vals) < n else sum(vals[-n:]) / n


def trend_state(c, m50, m200):
    if m50 is None or m200 is None:
        return "관측 부족"
    if c > m50 > m200:
        return "상승"
    if c < m50 < m200:
        return "하락"
    return "혼조"


def compute(rows):
    """한 종목의 행 → dict(COLS 중 ticker 제외). rows는 날짜 오름차순 (date, high, low, adj_close)."""
    n = len(rows)
    last = rows[-1]
    res = {"asof": last[0], "obs": n, "close": fmt(last[3], 4), "note": ""}
    blanks = ["atr14", "atr14_pct", "stop2_pct", "stop3_pct", "w_per_r_k2", "w_per_r_k3",
              "ma50_pct", "ma200_pct", "high55_pct"]
    for k in blanks:
        res[k] = ""
    res["trend"] = "관측 부족"
    notes = []
    closes = [r[3] for r in rows]
    c = closes[-1]
    atr = wilder_atr(true_ranges(rows)) if n >= MIN_ATR_OBS else None
    if atr is None:
        notes.append(f"ATR 관측 부족({n}<{MIN_ATR_OBS})")
    else:
        pct = atr / c * 100
        res["atr14"] = fmt(atr, 4)
        res["atr14_pct"] = fmt(pct)
        for k in K_STOPS:
            s = k * pct
            res[f"stop{k}_pct"] = fmt(s)
            res[f"w_per_r_k{k}"] = fmt(100 / s) if s > 0 else ""
    m50, m200 = sma(closes, MA_SHORT), sma(closes, MA_LONG)
    if m50 is not None:
        res["ma50_pct"] = fmt((c / m50 - 1) * 100)
    if m200 is not None:
        res["ma200_pct"] = fmt((c / m200 - 1) * 100)
    else:
        notes.append(f"200일선 관측 부족({n}<{MA_LONG})")
    if n >= HIGH_WINDOW:
        res["high55_pct"] = fmt((c / max(closes[-HIGH_WINDOW:]) - 1) * 100)
    res["trend"] = trend_state(c, m50, m200)
    res["note"] = " · ".join(notes)
    return res


def build(prices_path):
    data = load_ohlc(prices_path)
    out = []
    for t in sorted(data):
        row = {"ticker": t, **compute(data[t])}
        out.append(row)
    return out


def write_csv(rows, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--prices", default="ops/prices/prices_long_history.csv")
    ap.add_argument("--out", default="ops/quant/risk_units.csv")
    a = ap.parse_args(argv)
    rows = build(a.prices)
    write_csv(rows, a.out)
    short = sum(1 for r in rows if r["trend"] == "관측 부족")
    print(f"{a.out}: {len(rows)}종목 · 추세 관측 부족 {short}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
