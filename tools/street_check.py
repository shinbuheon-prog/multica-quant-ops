# -*- coding: utf-8 -*-
"""시장 대조(월가 스냅샷) 표 검사 · 요약 — 종목 무관 (2026-09-29).

★ 왜
  심층분석 보고서는 「컨센서스 없음」으로 끝나기 쉽다. 웹 세션은 SEC·Yahoo에 못 닿고 **검색 요약(2차 매체)**만 되므로,
  그 값을 「사실」처럼 적으면 출처 없는 숫자가 된다. 그래서 스냅샷 한 행마다 **출처 URL · 날짜 · 등급 · 확인 매체 수**를 강제하고,
  이 도구가 (1) 모양을 검사하고 (2) 「확인」된 목표가만으로 요약하며 (3) 그 목표가가 **어떤 성장을 전제하는지** 거꾸로 푼다.
  월가 수치는 참고 대조일 뿐이다 — 점수·판정·보고서 시나리오를 자동으로 바꾸지 않는다(사람이 승인).

★ 표 (ops/analysis/street/<티커>_<수집일>.csv)
  열: ticker, collected_on, kind, source_name, item_date, item, value, unit, prior_value, source_url, source_grade, confirmed_by, note
  kind  목표가 · 등급 · 추정치 · 컨센서스 · 기관 · 보도자료 · 시장지표
  등급  A 1차 문서(공시·회사 공표 원문) · B 2차 매체·집계처 · C 재인용·요약 · 미확인(값을 못 봤거나 사용자 제공 그대로)
  확인  A는 확인 매체 1개, B·C는 서로 다른 매체 2개 이상이어야 「확인」, 그 밑은 「단일출처」, 미확인은 그대로 「미확인」

★ 쓰는 법
  python3 tools/street_check.py --check ops/analysis/street/HOOD_20260929.csv
  python3 tools/street_check.py --summarize ops/analysis/street/HOOD_20260929.csv --price 119.40 --base 64.0 --bull 88.8
  python3 tools/street_check.py --self-test
"""
import argparse
import csv
import datetime as dt
import re
import statistics
import sys

COLUMNS = ["ticker", "collected_on", "kind", "source_name", "item_date", "item", "value", "unit",
           "prior_value", "source_url", "source_grade", "confirmed_by", "note"]
KINDS = ("목표가", "등급", "추정치", "컨센서스", "기관", "보도자료", "시장지표")
GRADES = ("A", "B", "C", "미확인")
NUMERIC_KINDS = ("목표가", "컨센서스", "추정치", "시장지표")

# 이익 기반 모형 기본값 — HOOD_20260929_분석.md 부록과 같다 (TTM 영업이익 2,270 × (1 − 21%), 희석주식 912M, r 10%, 출구 PE 20)
NI0, SHARES, RATE, EXIT_PE = 1793.3, 912.0, 0.10, 20.0

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def num(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def iso(v):
    try:
        return dt.date.fromisoformat(str(v).strip())
    except (TypeError, ValueError):
        return None


def load(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        return header, list(reader)


def validate(header, rows, today):
    """모양 검사. 문제 문장 목록을 돌려준다(비어 있으면 통과). 낡음은 여기서 판정하지 않는다 — 주기는 사람이 정한다."""
    problems = []
    if list(header) != COLUMNS:
        problems.append(f"헤더가 다르다: {list(header)}")
        return problems
    for i, r in enumerate(rows, start=2):
        where = f"{i}행({r.get('source_name', '')} · {r.get('item', '')[:24]})"
        kind, grade = r["kind"], r["source_grade"]
        if not r["ticker"].strip():
            problems.append(f"{where}: ticker 비어 있음")
        if kind not in KINDS:
            problems.append(f"{where}: kind {kind!r}는 어휘 밖")
        if grade not in GRADES:
            problems.append(f"{where}: source_grade {grade!r}는 어휘 밖")
        if not r["source_name"].strip() or not r["item"].strip():
            problems.append(f"{where}: source_name·item 비어 있음")
        collected, item_date = iso(r["collected_on"]), iso(r["item_date"])
        if collected is None or item_date is None:
            problems.append(f"{where}: 날짜가 ISO(YYYY-MM-DD)가 아님")
        else:
            if collected > today:
                problems.append(f"{where}: collected_on {collected}이 오늘({today})보다 미래")
            if item_date > collected:
                problems.append(f"{where}: item_date {item_date}가 collected_on {collected}보다 뒤")
        if not re.match(r"^(https?://|repo:)\S+$", r["source_url"].strip()):
            problems.append(f"{where}: source_url이 http(s):// 또는 repo: 로 시작하지 않음")
        n = r["confirmed_by"].strip()
        if not n.isdigit():
            problems.append(f"{where}: confirmed_by가 0 이상의 정수가 아님")
            n_int = None
        else:
            n_int = int(n)
        if n_int is not None:
            if grade == "미확인" and n_int != 0:
                problems.append(f"{where}: 미확인 행은 confirmed_by가 0이어야 함")
            if grade in ("A", "B", "C") and n_int < 1:
                problems.append(f"{where}: 등급 {grade}인데 확인 매체가 0")
        if grade != "미확인" and kind in NUMERIC_KINDS and num(r["value"]) is None:
            problems.append(f"{where}: {kind} 행은 value가 숫자여야 함(확인 못 했으면 등급을 미확인으로)")
        if r["prior_value"].strip() and num(r["prior_value"]) is None:
            problems.append(f"{where}: prior_value가 숫자가 아님")
        if kind == "목표가" and grade != "미확인" and r["unit"].strip() != "USD":
            problems.append(f"{where}: 목표가 unit은 USD여야 함(통화 혼동 방지)")
    return problems


def status(r):
    grade = r["source_grade"]
    n = int(r["confirmed_by"] or 0)
    if grade == "미확인":
        return "미확인"
    need = 1 if grade == "A" else 2
    return "확인" if n >= need else "단일출처"


def value_per_share(ni0, g_hi, r, pe_exit, years=10, g_t=0.03, hi_years=5, shares=SHARES):
    """보고서 부록의 이익 기반 모형(환원 100%, 10년째 출구 P/E)."""
    ni, pv = ni0, 0.0
    for t in range(1, years + 1):
        g = g_hi if t <= hi_years else g_hi + (g_t - g_hi) * (t - hi_years) / (years - hi_years)
        ni *= 1 + g
        pv += ni / (1 + r) ** t
    return (pv + ni * pe_exit / (1 + r) ** years) / shares


def implied_growth(target, ni0=NI0, r=RATE, pe=EXIT_PE, shares=SHARES):
    """목표가를 정당화하는 1~5년 순이익 성장률(이분법). 범위 밖이면 None."""
    lo, hi = 0.0, 1.5
    if not (value_per_share(ni0, lo, r, pe, shares=shares) <= target <= value_per_share(ni0, hi, r, pe, shares=shares)):
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if value_per_share(ni0, mid, r, pe, shares=shares) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def latest_targets(rows, only_confirmed):
    """기관별 최신 목표가(item_date가 가장 늦은 행). 미확인·값 없음은 뺀다."""
    best = {}
    for r in rows:
        if r["kind"] != "목표가" or r["source_grade"] == "미확인" or num(r["value"]) is None:
            continue
        if only_confirmed and status(r) != "확인":
            continue
        key = r["source_name"]
        if key not in best or iso(r["item_date"]) > iso(best[key]["item_date"]):
            best[key] = r
    return best


def summarize(rows, price, base=None, bull=None):
    out = {}
    for label, only_conf in (("확인만", True), ("단일출처 포함", False)):
        picks = latest_targets(rows, only_conf)
        vals = sorted(num(r["value"]) for r in picks.values())
        if not vals:
            out[label] = None
            continue
        med = statistics.median(vals)
        out[label] = {
            "기관": sorted(picks),
            "n": len(vals), "최저": vals[0], "중앙값": med, "평균": statistics.fmean(vals), "최고": vals[-1],
            "중앙값_현재가대비%": (med / price - 1) * 100,
            "중앙값_Base배": (med / base) if base else None,
            "중앙값_Bull배": (med / bull) if bull else None,
            "중앙값_함의성장%": None if implied_growth(med) is None else implied_growth(med) * 100,
        }
    return out


def print_summary(s, price):
    print(f"현재가 ${price:.2f} 기준 · 기관별 최신 목표가 (같은 기관은 item_date가 가장 늦은 행)")
    for label, v in s.items():
        if v is None:
            print(f"  [{label}] 해당 행 없음")
            continue
        g = "범위 밖" if v["중앙값_함의성장%"] is None else f"{v['중앙값_함의성장%']:.1f}%"
        print(f"  [{label}] {v['n']}곳 {', '.join(v['기관'])}")
        print(f"     최저 {v['최저']:.1f} · 중앙값 {v['중앙값']:.1f} · 평균 {v['평균']:.1f} · 최고 {v['최고']:.1f}"
              f" · 중앙값 현재가 대비 {v['중앙값_현재가대비%']:+.1f}% · 함의 5년 순이익 성장 {g}")
        if v["중앙값_Base배"]:
            bull = f" · Bull의 {v['중앙값_Bull배']:.2f}배" if v["중앙값_Bull배"] else ""
            print(f"     보고서 Base의 {v['중앙값_Base배']:.2f}배{bull}")


def print_status(rows):
    counts = {}
    for r in rows:
        counts[(r["kind"], status(r))] = counts.get((r["kind"], status(r)), 0) + 1
    for (kind, st), n in sorted(counts.items()):
        print(f"  {kind:6s} {st:6s} {n}")


def self_test():
    today = dt.date(2026, 9, 29)

    def row(**kw):
        base = dict(ticker="T", collected_on="2026-09-29", kind="목표가", source_name="A사", item_date="2026-09-01", item="목표가 상향",
                    value="100", unit="USD", prior_value="90", source_url="https://example.com/a", source_grade="B", confirmed_by="2", note="")
        base.update(kw)
        return base

    chk("정상 행은 문제 없음", validate(COLUMNS, [row()], today), [])
    chk("헤더 다르면 거부", len(validate(COLUMNS[:-1], [], today)), 1)
    chk("미래 collected_on 거부", len(validate(COLUMNS, [row(collected_on="2026-09-30", item_date="2026-09-01")], today)), 1)
    chk("item_date > collected_on 거부", len(validate(COLUMNS, [row(item_date="2026-09-30")], today)), 1)
    chk("URL 없으면 거부", len(validate(COLUMNS, [row(source_url="")], today)), 1)
    chk("확인 못 한 값은 미확인이면 value 비어도 통과",
        validate(COLUMNS, [row(source_grade="미확인", confirmed_by="0", value="")], today), [])
    chk("미확인인데 확인 매체 있으면 거부", len(validate(COLUMNS, [row(source_grade="미확인", confirmed_by="1")], today)), 1)
    chk("목표가 통화 USD 아니면 거부", len(validate(COLUMNS, [row(unit="JPY")], today)), 1)
    chk("확인 규칙: B 2곳=확인 · 1곳=단일출처 · A 1곳=확인",
        [status(row(confirmed_by="2")), status(row(confirmed_by="1")), status(row(source_grade="A", confirmed_by="1"))],
        ["확인", "단일출처", "확인"])
    chk("모형 재현: Base 14% → 64.0", round(value_per_share(NI0, 0.14, 0.10, 20), 1), 64.0)
    g = implied_growth(119.40)
    chk("역산: 현재가 119.40 → 25.6%", None if g is None else round(g * 100, 1), 25.6)
    chk("역산: 범위 밖 목표가는 None", implied_growth(1e9), None)
    rows = [row(source_name="X", value="100"), row(source_name="X", value="120", item_date="2026-09-10"),
            row(source_name="Y", value="140", confirmed_by="1"), row(source_name="Z", value="200", source_grade="미확인", confirmed_by="0")]
    s = summarize(rows, 110.0)
    chk("요약: 기관별 최신만(X=120) · 단일출처 제외", (s["확인만"]["n"], s["확인만"]["중앙값"]), (1, 120.0))
    chk("요약: 단일출처 포함 중앙값 130 · 미확인 제외", (s["단일출처 포함"]["n"], s["단일출처 포함"]["중앙값"]), (2, 130.0))
    print(f"  OK {OK} · NG {NG}")
    return NG == 0


def main():
    ap = argparse.ArgumentParser(description="시장 대조 스냅샷 표 검사·요약")
    ap.add_argument("--check", metavar="CSV", help="모양 검사(문제가 있으면 종료코드 1)")
    ap.add_argument("--summarize", metavar="CSV", help="기관별 최신 목표가 요약과 함의 성장률")
    ap.add_argument("--price", type=float, help="현재가(USD) — --summarize에 필요")
    ap.add_argument("--base", type=float, help="보고서 Base 주당 가치(배율 비교용)")
    ap.add_argument("--bull", type=float, help="보고서 Bull 주당 가치(배율 비교용)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)
    if not (a.check or a.summarize):
        ap.error("--check, --summarize, --self-test 중 하나가 필요하다")
    if a.check:
        header, rows = load(a.check)
        problems = validate(header, rows, dt.date.today())
        print(f"■ {a.check} — {len(rows)}행")
        print_status(rows)
        for p in problems:
            print("  NG " + p)
        print("OK" if not problems else f"NG {len(problems)}건")
        if problems:
            sys.exit(1)
    if a.summarize:
        if a.price is None:
            ap.error("--summarize에는 --price가 필요하다")
        header, rows = load(a.summarize)
        problems = validate(header, rows, dt.date.today())
        if problems:
            print("검사를 먼저 통과해야 요약한다:")
            for p in problems:
                print("  NG " + p)
            sys.exit(1)
        print_summary(summarize(rows, a.price, a.base, a.bull), a.price)


if __name__ == "__main__":
    main()
