#!/usr/bin/env python3
"""코어 종목 실적 일정 · 실적 원천 수집기 (2026-10-13 신설 — 어닝 전후 1쪽 브리프의 입력).

★ 무엇을 모으나 (전부 무료 원천 — 유료 원천은 쓰지 않는다)
  · 미국 코어 — Alpha Vantage EARNINGS_CALENDAR(한 번 호출로 시장 전체 3개월치 → 코어만 남긴다)
                · EARNINGS(종목별 분기 EPS · 발표일). API 키는 환경변수 ALPHAVANTAGE_API_KEY(GitHub Secrets)에서만 읽는다.
  · 일본 · 한국 코어 — EDINET · DART 결산 공시 **링크만**. 네트워크를 새로 부르지 않고 헤드라인 수집기
                (tools/collect_headlines.py — 같은 Secrets · 같은 예절)가 쓴 ops/news/headlines_*.csv에서
                결산 공시 제목만 골라 옮긴다. 수치는 그 공시 원문(ops/ir/)에서만 읽는다 — 여기서 수치를 만들지 않는다.

★ 출력 (이름이 고정 — 원장 의미가 매주 빈칸이 되지 않게)
  ops/earnings/calendar.csv       ticker · market · report_date · fiscal_date_ending · source · collected_on
                                  (지난 발표일도 KEEP_DAYS 동안 남긴다 — 발표가 지나면 EARNINGS를 다시 받을지 정하는 근거)
  ops/earnings/av_earnings.json   {ticker: {collected_on, source, currency_note, quarterly: [{fiscal_date_ending,
                                  reported_date, reported_eps}]}} — **2차 원천**. 브리프는 원문과 대조 전에는 「AV(2차)」로 표기한다.
                                  컨센서스 추정치(estimatedEPS · surprise)는 옮기지 않는다.
  ops/earnings/filings.csv        ticker · market · date · source · title · url (EDINET · DART 결산 공시 링크)
  ops/ledgers/av_budget.json      「사용_기록」에 호출 · 건너뜀(예산) · 실패를 한 줄씩 덧붙인다(RETAIN_DAYS만 남긴다)

★ 예산 (ops/ledgers/av_budget.json — 하루 한도 숫자는 budgets.json 한 곳에만 있고 여기서는 그 항목을 가리킨다)
  · 하루: budgets.json의 alpha-vantage-daily 「값」 − 공유 사용량 파일(ops/prices/alphavantage_usage.json)의 오늘(UTC) 값.
          시세 수집(refresh-daily-prices)과 **같은 카운터**를 쓴다 — 호출할 때마다 그 파일에도 1을 더한다.
  · 주(ISO 주): 전체 「주_상한」과 엔드포인트별 「주_상한」 — 사용_기록의 호출 · 실패를 센다(실패도 한 번 쓴 것이다).
  · 분기: EARNINGS는 종목당 달력 분기 1회(「종목당_분기_상한」).
  · 상한에 걸리면 그 호출을 「건너뜀(예산)」으로 적고 **수집을 끝낸다**(종료코드 0 — 다음 회차가 이어 받는다).

★ 코어 명단은 코드에 박지 않는다 — ops/ledgers/core_watch.csv(사람 소유, 읽기만)에서 status가 「편입」·「보유」인 것.
  시장은 ops/ledgers/news_sources.csv의 원천 종류로 가른다(edinet → JP · dart → KR · 나머지 → US).

★ 쓰는 법
  python3 tools/collect_earnings.py --av --filings          # Actions(collect-earnings.yml)가 일요일에 돈다
  python3 tools/collect_earnings.py --av --dry-run          # 무엇을 부를지 · 예산만 보고 아무것도 쓰지 않는다
  python3 tools/collect_earnings.py --filings               # 키 없이 — 헤드라인 파일에서 결산 공시 링크만

종료코드: 0 정상(예산으로 건너뜀 포함) · 1 원천 실패(받은 것은 쓴다) · 2 입력 · 설정 오류
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

CORE_REL = "ops/ledgers/core_watch.csv"
SOURCES_REL = "ops/ledgers/news_sources.csv"
BUDGET_REL = "ops/ledgers/av_budget.json"
BUDGETS_REL = "ops/ledgers/budgets.json"
CAL_REL = "ops/earnings/calendar.csv"
AV_EARN_REL = "ops/earnings/av_earnings.json"
FILINGS_REL = "ops/earnings/filings.csv"
NEWS_DIR = "ops/news"
BRIEF_DIR = "ops/analysis/earnings"

CORE_STATUS = ("편입", "보유")   # fundamentals_pipeline/s9ac_core_screen.py · tools/build_web_dash.py · concentration.py와 같은 정의
CAL_COLS = ["ticker", "market", "report_date", "fiscal_date_ending", "source", "collected_on"]
FILING_COLS = ["ticker", "market", "date", "source", "title", "url"]
KEEP_DAYS = 120               # 지난 발표일 · 공시 링크를 남기는 기간
RETAIN_DAYS = 400             # 사용_기록을 남기는 기간(분기 상한을 세려면 한 분기 이상 필요)
AV_URL = "https://www.alphavantage.co/query"
AV_INTERVAL = 1.2             # budgets.json alpha-vantage-daily 「초당 1회」보다 느리게
CALLED, SKIPPED, FAILED = "호출", "건너뜀(예산)", "실패"
NOTE_MAX = 120

# 결산 공시로 치는 제목 — 양식 이름(고정 어휘)만 본다
FILING_TITLE_RE = re.compile(
    r"有価証券報告書|半期報告書|四半期報告書|決算短信|決算"
    r"|사업보고서|반기보고서|분기보고서|잠정\)?실적|영업\(잠정\)실적|연결재무제표기준영업")

Getter = Callable[[dict], str]


class BudgetError(RuntimeError):
    """예산 대장 · 한도 대장을 읽을 수 없다."""


# ── 명단 ─────────────────────────────────────────────────────────────────────
def _read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def core_tickers(root: Path) -> list[str]:
    """core_watch.csv(사람 소유 — 읽기만)에서 status가 「편입」·「보유」인 티커, 파일 순서 그대로."""
    out: list[str] = []
    for r in _read_csv(root / CORE_REL):
        t = r.get("ticker", "")
        if t and t not in out and r.get("status", "") in CORE_STATUS:
            out.append(t)
    return out


def markets(root: Path) -> dict[str, str]:
    """티커 → US · JP · KR. news_sources.csv의 원천 종류로 가른다(없는 티커는 코드 모양으로)."""
    kind_market = {"edinet": "JP", "dart": "KR"}
    out: dict[str, str] = {}
    for r in _read_csv(root / SOURCES_REL):
        t, k = r.get("ticker", ""), r.get("source_kind", "")
        if t and k in kind_market:
            out[t] = kind_market[k]
        elif t and t not in out:
            out[t] = "US"
    return out


def market_of(ticker: str, mk: dict[str, str]) -> str:
    if ticker in mk:
        return mk[ticker]
    return "JP" if re.fullmatch(r"\d{4}", ticker) else "KR" if re.fullmatch(r"\d{6}", ticker) else "US"


# ── 예산 ─────────────────────────────────────────────────────────────────────
def iso_week(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def quarter_of(d: date) -> str:
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def load_budget(root: Path) -> dict:
    p = root / BUDGET_REL
    try:
        b = json.loads(p.read_text(encoding="utf-8"))
        b["엔드포인트"], b["주_상한"]
    except (OSError, ValueError, KeyError) as e:
        raise BudgetError(f"{BUDGET_REL}를 읽지 못했다: {type(e).__name__}: {e}") from e
    b.setdefault("사용_기록", [])
    return b


def daily_limit(root: Path, budget: dict) -> int:
    """하루 한도 — av_budget.json의 「일일_한도.참조」(파일#id)가 가리키는 budgets.json 항목의 「값」. 숫자를 두 곳에 두지 않는다."""
    ref = (budget.get("일일_한도") or {}).get("참조", "")
    rel, _, item_id = ref.partition("#")
    try:
        doc = json.loads((root / rel).read_text(encoding="utf-8"))
        val = next(it["값"] for it in doc["항목"] if it.get("id") == item_id)
        return int(val)
    except (OSError, ValueError, KeyError, StopIteration, TypeError) as e:
        raise BudgetError(f"하루 한도를 {ref or '(참조 없음)'}에서 읽지 못했다: {type(e).__name__}: {e}") from e


def shared_used(root: Path, budget: dict, utc_day: date) -> int:
    p = root / budget.get("공유_사용량_파일", "ops/prices/alphavantage_usage.json")
    if not p.is_file():
        return 0
    return int(json.loads(p.read_text(encoding="utf-8")).get(utc_day.isoformat(), 0))


def add_shared(root: Path, budget: dict, utc_day: date) -> None:
    """시세 수집과 같은 파일 · 같은 모양(날짜 → 호출 수)에 1을 더한다(usage.FileBackedUsageTracker와 같은 형식)."""
    p = root / budget.get("공유_사용량_파일", "ops/prices/alphavantage_usage.json")
    data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    data[utc_day.isoformat()] = int(data.get(utc_day.isoformat(), 0)) + 1
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _spent(rec: dict) -> bool:
    return rec.get("결과") in (CALLED, FAILED)


def budget_block(root: Path, budget: dict, endpoint: str, symbol: str, today: date, utc_day: date) -> str:
    """이 호출을 막는 이유(빈 문자열이면 허용). 하루 → 주 전체 → 엔드포인트 주 → 종목 분기 순으로 본다."""
    used = shared_used(root, budget, utc_day)
    limit = daily_limit(root, budget)
    if used >= limit:
        return f"하루 한도 {used}/{limit} (공유 카운터 {utc_day.isoformat()} UTC)"
    week = iso_week(today)
    log = budget["사용_기록"]
    wk = [r for r in log if r.get("주") == week and _spent(r)]
    if len(wk) >= int(budget["주_상한"]):
        return f"주 상한 {len(wk)}/{budget['주_상한']} ({week})"
    ep = budget["엔드포인트"].get(endpoint)
    if ep is None:
        return f"{endpoint}는 예산 대장에 없는 엔드포인트"
    n_ep = sum(1 for r in wk if r.get("엔드포인트") == endpoint)
    if n_ep >= int(ep["주_상한"]):
        return f"{endpoint} 주 상한 {n_ep}/{ep['주_상한']} ({week})"
    per_q = ep.get("종목당_분기_상한")
    if per_q is not None and symbol:
        q = quarter_of(today)
        n_q = sum(1 for r in log if r.get("엔드포인트") == endpoint and r.get("종목") == symbol
                  and r.get("결과") == CALLED and quarter_of(date.fromisoformat(r["날짜"])) == q)
        if n_q >= int(per_q):
            return f"{endpoint} {symbol} 분기 상한 {n_q}/{per_q} ({q})"
    return ""


def record(budget: dict, today: date, endpoint: str, symbol: str, result: str, why: str = "") -> None:
    budget["사용_기록"].append({"날짜": today.isoformat(), "주": iso_week(today), "엔드포인트": endpoint,
                             "종목": symbol, "결과": result, "사유": why})


def save_budget(root: Path, budget: dict, today: date) -> None:
    cutoff = (today - timedelta(days=RETAIN_DAYS)).isoformat()
    budget["사용_기록"] = [r for r in budget["사용_기록"] if r.get("날짜", "") >= cutoff]
    (root / BUDGET_REL).write_text(json.dumps(budget, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ── Alpha Vantage ─────────────────────────────────────────────────────────────
def redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return re.sub(r"(apikey=)[^&\s]+", r"\1***", text)


def http_getter(api_key: str) -> Getter:
    def get(params: dict) -> str:
        q = urllib.parse.urlencode({**params, "apikey": api_key})
        req = urllib.request.Request(f"{AV_URL}?{q}", headers={"User-Agent": "multica-quant-ops earnings collector"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read().decode("utf-8-sig")
    return get


def av_refusal(text: str) -> str:
    """AV는 한도 · 키 오류를 HTTP 200 JSON(Note · Information · Error Message)으로 준다. 그 문구를 돌려준다(아니면 빈 문자열)."""
    s = text.lstrip()
    if not s.startswith("{"):
        return ""
    try:
        doc = json.loads(s)
    except ValueError:
        return ""
    for k in ("Note", "Information", "Error Message"):
        if isinstance(doc, dict) and doc.get(k):
            return f"{k}: {str(doc[k])[:200]}"
    return ""


def parse_calendar(text: str, wanted: set[str]) -> list[dict]:
    """EARNINGS_CALENDAR CSV(symbol · name · reportDate · fiscalDateEnding · estimate · currency …) → 코어 행만.
    추정치(estimate)는 옮기지 않는다."""
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        sym = (r.get("symbol") or "").strip()
        rd, fe = (r.get("reportDate") or "").strip(), (r.get("fiscalDateEnding") or "").strip()
        if sym in wanted and re.fullmatch(r"\d{4}-\d{2}-\d{2}", rd):
            out.append({"ticker": sym, "report_date": rd, "fiscal_date_ending": fe})
    return out


def parse_earnings(doc: dict) -> list[dict]:
    """EARNINGS JSON의 quarterlyEarnings → 결산일 · 발표일 · 보고 EPS만. 숫자는 원천 문자열 그대로(반올림 · 환산 안 함)."""
    out = []
    for q in doc.get("quarterlyEarnings") or []:
        fe = (q.get("fiscalDateEnding") or "").strip()
        if not fe:
            continue
        eps = (q.get("reportedEPS") or "").strip()
        out.append({"fiscal_date_ending": fe, "reported_date": (q.get("reportedDate") or "").strip(),
                    "reported_eps": "" if eps in ("None", "") else eps})
    return sorted(out, key=lambda x: x["fiscal_date_ending"], reverse=True)


def read_calendar(root: Path) -> list[dict]:
    return _read_csv(root / CAL_REL)


def write_csv(path: Path, cols: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def merge_calendar(old: list[dict], new: list[dict], today: date) -> list[dict]:
    """새로 받은 행이 같은 (티커 · 결산일)을 이긴다. 지난 발표일은 KEEP_DAYS 동안 남긴다."""
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    by = {(r["ticker"], r.get("fiscal_date_ending") or r["report_date"]): r for r in old if r.get("report_date", "") >= cutoff}
    for r in new:
        by[(r["ticker"], r.get("fiscal_date_ending") or r["report_date"])] = r
    return sorted(by.values(), key=lambda r: (r["report_date"], r["ticker"]))


def needs_earnings(t: str, cal_old: list[dict], store: dict, today: date) -> bool:
    """EARNINGS를 받을 차례인가 — 저장본이 없거나, 캘린더의 지난 발표일이 저장본의 마지막 발표일보다 새로울 때."""
    have = store.get(t)
    if not have or not have.get("quarterly"):
        return True
    last = max((q.get("reported_date") or "" for q in have["quarterly"]), default="")
    passed = [r["report_date"] for r in cal_old if r["ticker"] == t and r["report_date"] <= today.isoformat()]
    return any(d > last for d in passed)


def collect_av(root: Path, today: date, get: Getter, *, secrets: list[str], utc_day: date | None = None,
               dry_run: bool = False, sleep: Callable[[float], None] = time.sleep) -> int:
    utc_day = utc_day or today
    budget = load_budget(root)
    mk = markets(root)
    core = core_tickers(root)
    cal_tickers = set(core)                     # 캘린더에는 일정만 있다 — ADR로 미국에 상장된 코어(MUFG 등)도 같이 본다
    us = [t for t in core if market_of(t, mk) == "US"]
    cal_old = read_calendar(root)
    store_p = root / AV_EARN_REL
    store = json.loads(store_p.read_text(encoding="utf-8")) if store_p.is_file() else {}
    plan: list[tuple[str, str]] = [("EARNINGS_CALENDAR", "")] + [("EARNINGS", t) for t in us if needs_earnings(t, cal_old, store, today)]
    print(f"■ AV 계획 {len(plan)}회 — 코어 {len(core)} · 미국 {len(us)} · 하루 한도 {daily_limit(root, budget)}"
          f" · 오늘(UTC {utc_day}) 공유 사용 {shared_used(root, budget, utc_day)}")
    if dry_run:
        for ep, sym in plan:
            why = budget_block(root, budget, ep, sym, today, utc_day)
            print(f"  [dry-run] {ep} {sym or '(전체)'} — {'막힘: ' + why if why else '허용'}")
        return 0

    rc, wrote_cal, first = 0, False, True
    new_cal: list[dict] = []
    for ep, sym in plan:
        why = budget_block(root, budget, ep, sym, today, utc_day)
        if why:
            record(budget, today, ep, sym, SKIPPED, why)
            print(f"  {SKIPPED}: {ep} {sym or '(전체)'} — {why}. 이번 회차 수집을 끝낸다.")
            break
        if not first:
            sleep(AV_INTERVAL)
        first = False
        params = {"function": ep, **({"symbol": sym} if sym else {"horizon": "3month"})}
        add_shared(root, budget, utc_day)
        try:
            text = get(params)
            refused = av_refusal(text)
            if refused:
                raise RuntimeError(f"AV 거절 응답 — {refused}")
            if ep == "EARNINGS_CALENDAR":
                new_cal = [dict(r, market=market_of(r["ticker"], mk), source="AV EARNINGS_CALENDAR",
                                collected_on=today.isoformat()) for r in parse_calendar(text, cal_tickers)]
                wrote_cal = True
                print(f"  {CALLED}: {ep} — 코어 일정 {len(new_cal)}행")
            else:
                qs = parse_earnings(json.loads(text))
                if not qs:
                    raise RuntimeError("quarterlyEarnings가 비었다")
                store[sym] = {"collected_on": today.isoformat(), "source": "Alpha Vantage EARNINGS (2차 원천)",
                              "currency_note": "원천 미표기 — 원문(10-Q · 8-K) 통화로 대조", "quarterly": qs[:8]}
                print(f"  {CALLED}: {ep} {sym} — 분기 {len(qs[:8])}개(최근 결산 {qs[0]['fiscal_date_ending']})")
            record(budget, today, ep, sym, CALLED)
        except (urllib.error.URLError, OSError, ValueError, RuntimeError) as e:
            msg = redact(f"{type(e).__name__}: {e}", secrets)
            record(budget, today, ep, sym, FAILED, msg[:200])
            print(f"::error::{ep} {sym or '(전체)'} 실패 — {msg}", file=sys.stderr)
            rc = 1
            if "AV 거절 응답" in msg:
                break                            # 한도 · 키 문제 — 더 부르면 공유 카운터만 깎인다

    if wrote_cal:
        write_csv(root / CAL_REL, CAL_COLS, merge_calendar(cal_old, new_cal, today))
    store_p.parent.mkdir(parents=True, exist_ok=True)
    store_p.write_text(json.dumps(dict(sorted(store.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    save_budget(root, budget, today)
    return rc


# ── EDINET · DART 결산 공시 링크 ───────────────────────────────────────────────
def collect_filings(root: Path, today: date) -> int:
    """ops/news/headlines_*.csv(헤드라인 수집기 산출)에서 일본 · 한국 코어의 결산 공시 제목만 골라 filings.csv에 합친다."""
    mk = markets(root)
    want = {t: market_of(t, mk) for t in core_tickers(root) if market_of(t, mk) in ("JP", "KR")}
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    by = {(r["ticker"], r["url"]): r for r in _read_csv(root / FILINGS_REL) if r.get("date", "") >= cutoff}
    n0 = len(by)
    for p in sorted((root / NEWS_DIR).glob("headlines_*.csv")):
        for r in _read_csv(p):
            t, src = r.get("ticker", ""), r.get("source", "")
            if t in want and src in ("edinet", "dart") and FILING_TITLE_RE.search(r.get("title", "")) \
                    and r.get("date", "") >= cutoff and r.get("url"):
                by[(t, r["url"])] = {"ticker": t, "market": want[t], "date": r["date"], "source": src,
                                     "title": r["title"], "url": r["url"]}
    rows = sorted(by.values(), key=lambda r: (r["date"], r["ticker"]), reverse=True)
    write_csv(root / FILINGS_REL, FILING_COLS, rows)
    print(f"■ 결산 공시 링크 — 일본 · 한국 코어 {len(want)} · {len(rows)}행(새로 {len(rows) - n0 if len(rows) >= n0 else 0})")
    return 0


# ── 조건 카드 · 알림이 읽는 것 ─────────────────────────────────────────────────
def next_earnings(root: Path, asof: date) -> dict[str, str]:
    """티커 → 기준일 이후(당일 포함) 가장 가까운 발표 예정일."""
    out: dict[str, str] = {}
    for r in read_calendar(root):
        t, d = r.get("ticker", ""), r.get("report_date", "")
        if t and d >= asof.isoformat() and (t not in out or d < out[t]):
            out[t] = d
    return out


_NOTE_RE = re.compile(r"^\*\*결과 한 줄\*\*\s*[:：]\s*(.+?)\s*$", re.MULTILINE)
_BRIEF_NAME = re.compile(r"^(?P<t>[A-Za-z0-9.\-]+)_(?P<q>\d{4}Q[1-4])\.md$")


def earnings_notes(root: Path) -> dict[str, str]:
    """티커 → 가장 최근 분기 브리프(ops/analysis/earnings/<티커>_<YYYYQn>.md)의 「**결과 한 줄**:」 — 「YYYYQn 한 줄」."""
    best: dict[str, tuple[str, str]] = {}
    d = root / BRIEF_DIR
    for p in sorted(d.glob("*.md")) if d.is_dir() else []:
        m = _BRIEF_NAME.match(p.name)
        if not m:
            continue
        hit = _NOTE_RE.search(p.read_text(encoding="utf-8"))
        if not hit:
            continue
        t, q = m.group("t"), m.group("q")
        if t not in best or q > best[t][0]:
            note = f"{q} {hit.group(1)}"
            best[t] = (q, note if len(note) <= NOTE_MAX else note[: NOTE_MAX - 1] + "…")
    return {t: v[1] for t, v in best.items()}


def main(argv: list[str] | None = None, get: Getter | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--today", type=date.fromisoformat, help="기준일(생략하면 UTC 오늘 — 공유 카운터와 같은 날짜)")
    ap.add_argument("--av", action="store_true", help="Alpha Vantage EARNINGS_CALENDAR · EARNINGS")
    ap.add_argument("--filings", action="store_true", help="EDINET · DART 결산 공시 링크(헤드라인 파일에서)")
    ap.add_argument("--dry-run", action="store_true", help="AV 계획 · 예산만 출력, 아무것도 쓰거나 부르지 않음")
    a = ap.parse_args(argv)
    if not (a.av or a.filings):
        ap.error("--av 또는 --filings 중 하나 이상")
    root = a.root.resolve()
    today = a.today or datetime.now(UTC).date()
    rc = 0
    try:
        if a.av:
            key = os.environ.get("ALPHAVANTAGE_API_KEY", "")
            if not key and not a.dry_run and get is None:
                print("::error::ALPHAVANTAGE_API_KEY가 없다 — GitHub Secrets에만 둔다. AV 수집을 하지 않았다.", file=sys.stderr)
                return 2
            rc = max(rc, collect_av(root, today, get or http_getter(key), secrets=[key], dry_run=a.dry_run))
        if a.filings and not a.dry_run:
            rc = max(rc, collect_filings(root, today))
    except BudgetError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 2
    return rc


if __name__ == "__main__":
    sys.exit(main())
