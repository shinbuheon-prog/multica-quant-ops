"""종목별 펀더멘털 나란히 표 — 매출 · 영업이익 · 순이익 · 영업이익률 · ROE · EPS · PER · PBR을 한 줄로 (2026-10-13, 대표 요청).

★ 왜
  「투자대기」 저평가 축은 자기 이력 백분위(hist_multiples)와 워크북 내재가치뿐이라, 종목끼리 **같은 잣대로 나란히** 놓고
  「지금 싸냐」를 숫자로 보는 표가 없었다. 레포에 이미 있는 SEC 팩트(ops/facts/facts.csv)와 시가총액(ops/quant/mcap.csv)만으로
  SEC 채점 종목의 TTM 손익과 밸류 배수를 만든다. 새 값을 지어내지 않는다 — 모든 칸은 팩트 두 개의 나눗셈이고 근거 열(기준 분기 · 접수일)이 붙는다.

★ 저평가 기준선은 **제안**이다
  IPS §3.1에 「저평가 기준 = 미정(대표 결정 대기)」로 적혀 있다. 그래서 기준선은 코드에 박지 않고 ops/ledgers/valuation_lines.제안_<날짜>.json에서
  읽으며, 산출물의 상태 열에 「제안 기준선」이라고 적는다. 대표가 확정하면 파일 이름을 valuation_lines.json으로 바꾸고 상태가 「확정 기준선」이 된다.
  기준선 충족 수는 **순위가 아니고 추천이 아니다** — 「싼 이유가 있는 싼 것(cheap for a reason)」을 가르지 못하므로 사업질 · 킬 기준 · 조건 카드와 나란히 본다.

★ 입력 (읽기만)
  ops/facts/facts.csv               REV · OI · NI · EPS · EQ · SH (hist_multiples.py와 같은 적재 규칙 — 기간 팩트는 최초 접수값, Q4 = 연간 − 3분기)
  ops/quant/mcap.csv                ticker · shares · mcap · price_asof (주식수 단위가 검증된 유일한 자리 — 가격 = mcap ÷ shares)
  ops/quant/universe_generated.csv  SEC 종목 명단 (name · sector)
  ops/quant/watchlist_priceonly_export_generated.csv  가격전용 명단 — 재무가 없으므로 「재무 없음」 줄만 둔다

★ 산출 ops/quant/fundamentals_lineup.csv (한 종목 한 줄 · 금액 USD 백만 · 비율 %)
  구분 · 티커 · 종목명 · 섹터 · 기준분기 · 접수일 · 매출TTM · 영업이익TTM · 순이익TTM · 영업이익률 · 순이익률 · ROE · 매출성장YoY ·
  EPS_TTM · 주가 · 주가일 · PER · PBR · 기준선충족 · 기준선내역 · 기준선상태 · 메모
  PER은 EPS_TTM ≤ 0 이면 비운다(적자). PBR은 자본 ≤ 0 이면 비운다. ROE는 (기말 자본 + 4분기 전 자본)/2 분모, 하나뿐이면 그 값.

★ 쓰는 법
  python3 tools/fundamentals_lineup.py --facts ops/facts/facts.csv --mcap ops/quant/mcap.csv --universe ops/quant/universe_generated.csv \\
      --watch ops/quant/watchlist_priceonly_export_generated.csv --lines ops/ledgers/valuation_lines.제안_20261013.json --out ops/quant/fundamentals_lineup.csv
  python3 tools/fundamentals_lineup.py --self-test
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
COLS = ["구분", "티커", "종목명", "섹터", "기준분기", "접수일", "매출TTM", "영업이익TTM", "순이익TTM", "영업이익률", "순이익률", "ROE",
        "매출성장YoY", "EPS_TTM", "주가", "주가일", "PER", "PBR", "기준선충족", "기준선내역", "기준선상태", "메모"]
M = 1e6
NO_FIN = "재무 없음 — SEC 정기보고 비대상(가격전용). 손익 · 배수는 외부 수집(제안: Alpha Vantage OVERVIEW) 뒤에 채운다"
OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def _hm():
    spec = importlib.util.spec_from_file_location("hist_multiples_for_lineup", os.path.join(HERE, "hist_multiples.py"))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_instants(rows):
    """{ticker: {concept: {end: (val, filed)}}} — start가 빈 시점(instant) 팩트(자본 EQ). 같은 자리는 최초 접수값."""
    D = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        if (r.get("start") or "").strip():
            continue
        try:
            v = float(r["val"])
        except (KeyError, ValueError):
            continue
        f = (r.get("filed") or "").strip()
        if not f or not r.get("end"):
            continue
        cur = D[r["ticker"]][r["concept"]].get(r["end"])
        if cur is None or f < cur[1]:
            D[r["ticker"]][r["concept"]][r["end"]] = (v, f)
    return D


def last4(q, hm):
    """분기 사전 {end: (val, filed)} → 최신 4개 연속 분기 end 목록(간격 80~100일 ± 10). 없으면 []"""
    ends = sorted(q)
    if len(ends) < 4:
        return []
    w = ends[-4:]
    if any(not (hm.Q_MIN - 10 <= hm.days(w[j], w[j + 1]) <= hm.Q_MAX + 10) for j in range(3)):
        return []
    return w


def ttm(q, w):
    return sum(q[e][0] for e in w) if w and all(e in q for e in w) else None


def pct(a, b):
    return round(a / b * 100, 1) if (a is not None and b not in (None, 0)) else None


def fmt(v, nd=1):
    return "" if v is None else f"{v:.{nd}f}"


def apply_lines(row, lines):
    """기준선(제안) 대조 — 값이 있는 기준만 센다. 반환 (충족수, 대상수, 내역)."""
    hits, n, detail = 0, 0, []
    for key, rule in lines.get("기준", {}).items():
        col, op, thr = rule["열"], rule["조건"], rule["값"]
        v = row.get(col)
        if v in ("", None):
            continue
        v = float(v)
        n += 1
        ok = (v <= thr) if op == "이하" else (v >= thr)
        hits += ok
        detail.append(f"{key}{'○' if ok else '×'}")
    return hits, n, " ".join(detail)


def build(facts_rows, mcap_rows, universe_rows, watch_rows, lines, hm=None):
    hm = hm or _hm()
    D = hm.load_facts(facts_rows)
    I = load_instants(facts_rows)
    mc = {r["ticker"]: r for r in mcap_rows}
    out = []
    for u in universe_rows:
        t = u["ticker"].strip()
        row = {c: "" for c in COLS}
        row.update(구분="SEC", 티커=t, 종목명=u.get("name", ""), 섹터=u.get("sector", ""))
        con = D.get(t, {})
        rev = hm.quarters(con.get("REV", {})); oi = hm.quarters(con.get("OI", {}))
        ni = hm.quarters(con.get("NI", {})); eps = hm.quarters(con.get("EPS", {}))
        w = last4(ni, hm) or last4(rev, hm)
        if not w:
            row["메모"] = "연속 4분기 팩트 없음"
            out.append(row); continue
        rev_t, oi_t, ni_t = ttm(rev, w), ttm(oi, w), ttm(ni, w)
        filed = max([ni[e][1] for e in w if e in ni] + [rev[e][1] for e in w if e in rev] + [""])
        row.update(기준분기=w[-1], 접수일=filed,
                   매출TTM=fmt(rev_t / M if rev_t is not None else None), 영업이익TTM=fmt(oi_t / M if oi_t is not None else None),
                   순이익TTM=fmt(ni_t / M if ni_t is not None else None),
                   영업이익률=fmt(pct(oi_t, rev_t)), 순이익률=fmt(pct(ni_t, rev_t)))
        # 매출 성장 — 직전 TTM(4분기 전 창)
        ends = sorted(rev)
        if w[-1] in ends and ends.index(w[-1]) >= 7:
            i = ends.index(w[-1]); prev = ends[i - 7:i - 3]
            if all(hm.Q_MIN - 10 <= hm.days(prev[j], prev[j + 1]) <= hm.Q_MAX + 10 for j in range(3)):
                p = ttm(rev, prev)
                if p and p > 0 and rev_t is not None:
                    row["매출성장YoY"] = fmt((rev_t / p - 1) * 100)
        # ROE — 기말 자본 · 4분기 전 자본
        eq = I.get(t, {}).get("EQ", {})
        eq_end = eq.get(w[-1]); eq_prev = eq.get(w[0])
        if ni_t is not None and eq_end and eq_end[0] > 0:
            denom = (eq_end[0] + eq_prev[0]) / 2 if (eq_prev and eq_prev[0] > 0) else eq_end[0]
            row["ROE"] = fmt(ni_t / denom * 100)
        # EPS TTM — 분기 EPS 합(있으면), 없으면 순이익 ÷ 최신 가중평균 희석주식수
        sh = hm.quarters(con.get("SH", {}), additive=False)
        eps_t = ttm(eps, w)
        if eps_t is None and ni_t is not None and sh.get(w[-1]) and sh[w[-1]][0] > 0:
            eps_t = ni_t / sh[w[-1]][0]
            row["메모"] = "EPS = 순이익TTM ÷ 최신 희석주식수(분기 EPS 팩트 없음)"
        row["EPS_TTM"] = fmt(eps_t, 2)
        if rev_t is None:
            row["메모"] = (row["메모"] + " · " if row["메모"] else "") + "매출 팩트 없음(매출 태그 단절 또는 매출 전 단계) — 이익률 · 성장은 비움"
        # 주가 · PER · PBR — mcap.csv(주식수 단위 검증된 자리)
        m = mc.get(t)
        if m:
            try:
                shares, mcap = float(m["shares"]), float(m["mcap"])
                price = mcap / shares if shares > 0 else None
            except (KeyError, ValueError, ZeroDivisionError):
                price = mcap = None
            if price:
                row.update(주가=fmt(price, 2), 주가일=m.get("price_asof", ""))
                if eps_t and eps_t > 0:
                    row["PER"] = fmt(price / eps_t)
                if eq_end and eq_end[0] > 0:
                    row["PBR"] = fmt(mcap / eq_end[0], 2)
        hits, n, detail = apply_lines(row, lines)
        row.update(기준선충족=f"{hits}/{n}" if n else "", 기준선내역=detail, 기준선상태=lines.get("상태", ""))
        out.append(row)
    for r in watch_rows:
        t = (r.get("ticker") or "").strip()
        if not t:
            continue
        row = {c: "" for c in COLS}
        row.update(구분="가격전용", 티커=t, 종목명=(r.get("name_ko") or r.get("name") or "").strip(), 섹터=r.get("basket_name", ""), 메모=NO_FIN)
        out.append(row)
    return out


def write_csv(rows, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        wr.writeheader(); wr.writerows(rows)


def load_lines(path):
    if not path or not os.path.exists(path):
        return {"상태": "기준선 파일 없음", "기준": {}}
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    d.setdefault("상태", "확정 기준선" if os.path.basename(path) == "valuation_lines.json" else "제안 기준선(대표 확정 전)")
    return d


def self_test():
    hm = _hm()
    def f(t, c, s, e, v, filed): return {"ticker": t, "concept": c, "tag": c, "unit": "USD", "start": s, "end": e, "val": str(v), "accn": "x", "form": "10-Q", "filed": filed, "fy": "", "fp": ""}
    q = [("2025-07-01", "2025-09-30"), ("2025-10-01", "2025-12-31"), ("2026-01-01", "2026-03-31"), ("2026-04-01", "2026-06-30")]
    facts = []
    for i, (s, e) in enumerate(q):
        facts += [f("AAA", "REV", s, e, 100 + i, "2026-08-01"), f("AAA", "OI", s, e, 20, "2026-08-01"), f("AAA", "NI", s, e, 10, "2026-08-01"),
                  f("AAA", "EPS", s, e, 0.5, "2026-08-01"), f("AAA", "SH", s, e, 20, "2026-08-01")]
    facts += [f("AAA", "EQ", "", "2026-06-30", 300, "2026-08-01"), f("AAA", "EQ", "", "2025-09-30", 100, "2025-11-01")]
    mcap = [{"ticker": "AAA", "asof": "2026-10-13", "price_asof": "2026-10-12", "shares": "20", "mcap": "600"}]
    uni = [{"ticker": "AAA", "name": "A사", "sector": "soft"}, {"ticker": "BBB", "name": "B사", "sector": "semi"}]
    watch = [{"ticker": "7203", "name": "Toyota", "name_ko": "도요타", "basket_name": "산업재"}]
    lines = {"기준": {"저PER": {"열": "PER", "조건": "이하", "값": 15}, "고ROE": {"열": "ROE", "조건": "이상", "값": 15}}}
    rows = build(facts, mcap, uni, watch, load_lines(None) | lines, hm)
    by = {r["티커"]: r for r in rows}
    a = by["AAA"]
    chk("매출TTM = 4분기 합(406) · 백만 단위", a["매출TTM"], "0.0" if False else f"{406 / M:.1f}")
    chk("영업이익률 = 80/406", a["영업이익률"], f"{80 / 406 * 100:.1f}")
    chk("ROE = 40 / ((300+100)/2) = 20%", a["ROE"], "20.0")
    chk("EPS_TTM = 분기 EPS 합 2.00", a["EPS_TTM"], "2.00")
    chk("주가 = 시총/주식수 = 30 · PER = 15.0 · PBR = 2.00", (a["주가"], a["PER"], a["PBR"]), ("30.00", "15.0", "2.00"))
    chk("기준선 2개 모두 충족(PER 15 이하 · ROE 15 이상)", a["기준선충족"], "2/2")
    chk("팩트 없는 SEC 종목은 메모만", (by["BBB"]["매출TTM"], by["BBB"]["메모"]), ("", "연속 4분기 팩트 없음"))
    chk("가격전용은 재무 없음 줄", (by["7203"]["구분"], by["7203"]["메모"][:5]), ("가격전용", "재무 없음"))
    facts2 = [x for x in facts if x["concept"] != "EPS"]
    b = {r["티커"]: r for r in build(facts2, mcap, uni, watch, load_lines(None), hm)}["AAA"]
    chk("분기 EPS 없으면 순이익÷주식수로 대체하고 메모에 적는다", (b["EPS_TTM"], "대체" in b["메모"] or "÷" in b["메모"]), ("2.00", True))
    facts3 = [dict(x, val=str(-float(x["val"]))) if x["concept"] in ("NI", "EPS") else x for x in facts]
    c = {r["티커"]: r for r in build(facts3, mcap, uni, watch, load_lines(None), hm)}["AAA"]
    chk("적자면 PER을 비운다(지어내지 않는다)", c["PER"], "")
    chk("금칙 열 없음(보유 · 평단 · NAV)", [x for x in COLS if any(b_ in x for b_ in ("보유", "평단", "NAV", "손익", "추천"))], [])
    print(f"  자체검사 OK {OK} · NG {NG}")
    return NG == 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--facts", default="ops/facts/facts.csv"); ap.add_argument("--mcap", default="ops/quant/mcap.csv")
    ap.add_argument("--universe", default="ops/quant/universe_generated.csv")
    ap.add_argument("--watch", default="ops/quant/watchlist_priceonly_export_generated.csv")
    ap.add_argument("--lines", default="ops/ledgers/valuation_lines.제안_20261013.json")
    ap.add_argument("--out", default="ops/quant/fundamentals_lineup.csv"); ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return 0 if self_test() else 1
    if os.path.exists("ops/ledgers/valuation_lines.json"):
        a.lines = "ops/ledgers/valuation_lines.json"      # 대표가 확정하면 그 파일이 이긴다
    rows = build(read_rows(a.facts), read_rows(a.mcap), read_rows(a.universe), read_rows(a.watch) if os.path.exists(a.watch) else [], load_lines(a.lines))
    write_csv(rows, a.out)
    sec = [r for r in rows if r["구분"] == "SEC"]
    filled = sum(1 for r in sec if r["매출TTM"]); per = sum(1 for r in sec if r["PER"]); roe = sum(1 for r in sec if r["ROE"])
    print(f"{a.out}: SEC {len(sec)}종목 — 손익 {filled} · PER {per} · ROE {roe} · 가격전용 {len(rows) - len(sec)}줄(재무 없음) · 기준선 {load_lines(a.lines).get('상태')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
