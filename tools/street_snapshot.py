#!/usr/bin/env python3
"""컨센서스 분기 스냅샷 — 세션 웹검색 대신 Actions가 분기마다 한 번 받아 적는다 (2026-10-12 신설).

## 왜

  조건 카드 A2(밸류 · 컨센서스)는 analyst_consensus.csv와 관심종목 대장 target_price 메모를 읽었다. 둘 다 세션이
  웹검색으로 모은 값이라 언제 · 어디서 왔는지가 행마다 달랐다. 이제 A2는 이 스냅샷 하나만 읽는다.
  원천은 무료 · 약관상 허용된 것만 쓴다 — 시장별 조사표는 docs/컨센서스_원천조사_20261012.md.

## 스냅샷 (ops/analysis/street/snapshot/consensus_<YYYYMMDD>[_이관].csv)

  열: ticker · target_mean(목표가 평균) · n_opinions(의견 수) · target_low · target_high · currency · source · asof(기준일)
      · collected_on(받은 날)
  · target_low · target_high · n_opinions는 원천이 주지 않으면 빈칸이다(지어내지 않는다).
  · currency는 원천이 통화를 주지 않으면 상장 시장의 거래 통화(US → USD)를 적고 source에 「통화=상장시장」을 붙인다.
  · 실패한 종목은 행을 쓰지 않는다 — 표준출력(Actions 로그)과 GITHUB_STEP_SUMMARY에만 사유를 남긴다.
  · 읽는 쪽(load_snapshot)은 폴더의 모든 consensus_*.csv를 읽어 종목마다 asof가 가장 새 행 하나를 고른다
    (같은 asof면 파일 이름이 뒤인 것). 그래서 이관본은 새 스냅샷이 오면 저절로 밀려난다.
  · 같은 폴더의 ops/analysis/street/<티커>_<날짜>.csv(시장 대조 표 · street_check.py)와는 다른 표다 — 그래서 하위 폴더.

## 원천 (2026-10-12 기준)

  미국 상장(candidates 구분 US · NASDAQ · NYSE): FMP /stable/price-target-consensus(평균 · 최저 · 최고)
    + /stable/price-target-summary(최근 분기 건수 = 의견 수). 키 FMP_API_KEY(Secrets — collect-metrics와 같은 키).
    무료 키는 일부 종목만 받는다(그 밖은 402 — ops/metrics/README.md 2026-09-18 탐침). 402면 그 종목은 로그만.
    price-target-summary가 무료 티어에 있는지는 미확인 — 402면 의견 수만 빈칸으로 둔다.
  도쿄 · 홍콩 · 상해 · 한국: 무료 · 약관상 허용이 확인된 원천이 없다 → 받지 않고 「원천 없음」으로 로그.
    조건 카드는 그 종목 A2를 「해당 없음(컨센서스 원천 없음)」으로 분모에서 뺀다.

## 이관 (--seed-legacy · 한 번)

  새 스냅샷이 아직 한 번도 돌지 않았으므로, 지금까지의 세션 웹검색 기록을 기준일 그대로 옮긴다.
  ① ops/quant/analyst_consensus.csv 전 행 ② 관심종목 대장 target_price 중 메모가 「컨센서스 평균」인 행(condition_cards의
  CONSENSUS_NOTE_RE와 같은 식). 원천 열에 「이관」과 원래 출처를 적고, 기준일은 원래 수집일 — 90일이 지나면 낡음이 된다.
  값을 고치거나 새로 받지 않는다.

## 쓰는 법

  python3 tools/street_snapshot.py --collect            # Actions(street-snapshot.yml)가 분기 1회 · 수동 실행
  python3 tools/street_snapshot.py --seed-legacy        # 이관본 한 번
  python3 tools/street_snapshot.py --self-test          # 망 없이

종료코드: 0 정상(종목 실패는 로그만) · 1 키 없음 · 입력 없음
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SNAPSHOT_DIR = "ops/analysis/street/snapshot"
SNAPSHOT_GLOB = "consensus_*.csv"
CANDIDATES_REL = "ops/quant/candidates.csv"
LEGACY_CONSENSUS_REL = "ops/quant/analyst_consensus.csv"
WATCH_REL = "ops/ledgers/watchlist_priceonly.csv"
COLS = ["ticker", "target_mean", "n_opinions", "target_low", "target_high", "currency", "source", "asof", "collected_on"]
KST = timezone(timedelta(hours=9))

# candidates.csv 「구분」 → 거래 통화. 여기 없는 구분은 통화를 모른다(조건 카드가 확인 불가로 센다).
MARKET_CURRENCY = {"US": "USD", "NASDAQ": "USD", "NYSE": "USD", "TYO": "JPY", "KRX": "KRW", "KOSDAQ": "KRW",
                   "SHA": "CNY", "SHE": "CNY", "HKG": "HKD"}
US_MARKETS = ("US", "NASDAQ", "NYSE")

FMP_BASE = "https://financialmodelingprep.com"
FMP_CONSENSUS = "/stable/price-target-consensus?symbol={t}"
FMP_SUMMARY = "/stable/price-target-summary?symbol={t}"
FMP_PAUSE_S = 1.0                 # 무료 키 — 서두르지 않는다

STATUS_MEANING = {
    401: "키 거부",
    402: "무료 티어 밖 종목(호출 수 문제 아님)",
    403: "주소 계열 · 권한 문제",
    429: "호출 한도 초과(하루 250회)",
}

# 관심종목 대장 메모가 「컨센서스 평균」을 말하는가 — tools/condition_cards.py CONSENSUS_NOTE_RE와 같은 식(이관에만 쓴다)
CONSENSUS_NOTE_RE = re.compile(r"평균\s*목표(?:주가|가)|(?:컨센서스|애널리스트|증권사|Target Est)[^.]*평균|평균[^.]*(?:컨센서스|애널리스트|증권사)")
# 원 기록이 스스로 통화를 의심하면(MUFG 「통화 불일치 의심」) 통화를 비워 둔다 — 조건 카드가 확인 불가로 센다
CURRENCY_DOUBT_RE = re.compile(r"통화[^.;]*의심")
NOTE_COUNT_RE = re.compile(r"(?<![~\d])(\d+)\s*(?:개\s*증권사|인|명|개사)")   # 「16~17인」처럼 범위면 읽지 않는다(빈칸)


# ── 공통 ──────────────────────────────────────────────────────────────────────
def today_kst() -> date:
    return datetime.now(KST).date()


def num(v) -> float | None:
    try:
        x = float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def iso(v) -> date | None:
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        return None


def read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    return list(csv.DictReader(io.StringIO(text)))


def write_snapshot(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        w.writeheader()
        w.writerows({c: r.get(c, "") for c in COLS} for r in rows)


def fmt(v: float | None) -> str:
    return "" if v is None else f"{v:.4f}".rstrip("0").rstrip(".")


# ── 읽기 (조건 카드가 쓴다) ────────────────────────────────────────────────────
def load_snapshot(root: Path) -> dict[str, dict]:
    """폴더의 모든 스냅샷 → 종목마다 asof가 가장 새 행. 같은 asof면 파일 이름이 뒤인 것. asof가 없는 행은 버린다."""
    best: dict[str, tuple[date, str, dict]] = {}
    for p in sorted((root / SNAPSHOT_DIR).glob(SNAPSHOT_GLOB)):
        for r in read_csv(p):
            t, d = (r.get("ticker") or "").strip(), iso(r.get("asof"))
            if not t or d is None:
                continue
            key = (d, p.name)
            if t not in best or key >= best[t][:2]:
                best[t] = (d, p.name, dict(r, _file=p.name))
    return {t: v[2] for t, v in best.items()}


def trade_currency(market: str, watch_row: dict | None = None) -> str:
    """상장 시장의 거래 통화. 관심종목 대장에 currency가 있으면 그것을 먼저 본다."""
    cur = ((watch_row or {}).get("currency") or "").strip().upper()
    return cur or MARKET_CURRENCY.get((market or "").strip().upper(), "")


# ── FMP ───────────────────────────────────────────────────────────────────────
def fetch(url: str, key: str, timeout: int = 30) -> tuple[int, object, str]:
    """→ (status, payload|None, note). 예외를 밖으로 던지지 않는다 — 한 종목 때문에 멈추지 않는다."""
    full = f"{url}{'&' if '?' in url else '?'}apikey={key}"
    req = urllib.request.Request(full, headers={"User-Agent": "multica-quant-ops/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(body) if body.strip() else None), ""
    except urllib.error.HTTPError as e:
        return e.code, None, STATUS_MEANING.get(e.code, e.reason or "")
    except Exception as e:                                     # noqa: BLE001
        return 0, None, f"{type(e).__name__}: {e}"


def first_row(payload) -> dict | None:
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        return payload[0]
    return payload if isinstance(payload, dict) and payload else None


def fmp_row(ticker: str, cons: dict | None, summ: dict | None, on: date) -> tuple[dict | None, str]:
    """FMP 응답 두 개 → 스냅샷 한 행. 평균이 없거나 0 이하면 행을 만들지 않고 사유를 돌려준다(0은 값이 아니라 결측)."""
    if not cons:
        return None, "price-target-consensus 응답 없음"
    mean = num(cons.get("targetConsensus"))
    if mean is None or mean <= 0:
        return None, f"targetConsensus 없음 · 0 이하({cons.get('targetConsensus')!r})"
    lo, hi = num(cons.get("targetLow")), num(cons.get("targetHigh"))
    lo = lo if lo and lo > 0 else None
    hi = hi if hi and hi > 0 else None
    if lo is not None and hi is not None and not lo <= mean <= hi:
        return None, f"최저 {fmt(lo)} ≤ 평균 {fmt(mean)} ≤ 최고 {fmt(hi)}가 아님 — 받지 않음"
    n = num((summ or {}).get("lastQuarterCount"))
    src = "FMP price-target-consensus" + (" · 의견 수=price-target-summary 최근 분기 건수" if n else "") + " · 통화=상장시장"
    return {"ticker": ticker, "target_mean": fmt(mean), "n_opinions": "" if not n else str(int(n)),
            "target_low": fmt(lo), "target_high": fmt(hi), "currency": "USD", "source": src,
            "asof": on.isoformat(), "collected_on": on.isoformat()}, ""


def collect(root: Path, key: str, on: date, fetcher=fetch, pause: float = FMP_PAUSE_S) -> tuple[list[dict], list[tuple[str, str]]]:
    """candidates.csv 종목 → (스냅샷 행, [(티커, 실패 사유)]). 미국 상장만 FMP에 묻는다."""
    rows, fails = [], []
    for c in read_csv(root / CANDIDATES_REL):
        t, mkt = c.get("티커", "").strip(), c.get("구분", "").strip().upper()
        if not t:
            continue
        if mkt not in US_MARKETS:
            fails.append((t, f"{mkt or '?'} — 무료 · 약관상 허용 원천 없음(docs/컨센서스_원천조사_20261012.md)"))
            continue
        st, payload, note = fetcher(FMP_BASE + FMP_CONSENSUS.format(t=t), key)
        if st != 200:
            fails.append((t, f"price-target-consensus HTTP {st} {note}".strip()))
            continue
        time.sleep(pause)
        st2, payload2, note2 = fetcher(FMP_BASE + FMP_SUMMARY.format(t=t), key)
        time.sleep(pause)
        row, why = fmp_row(t, first_row(payload), first_row(payload2) if st2 == 200 else None, on)
        if row is None:
            fails.append((t, why))
            continue
        if st2 != 200:
            fails.append((t, f"(값은 받음) 의견 수 없음 — price-target-summary HTTP {st2} {note2}".strip()))
        rows.append(row)
    return rows, fails


# ── 이관 ──────────────────────────────────────────────────────────────────────
def note_provider(note: str) -> str:
    head = re.split(r"[\s,(（]", note.strip(), maxsplit=1)[0] if note.strip() else ""
    return head[:24] or "출처 미상"


def legacy_rows(root: Path, on: date) -> tuple[list[dict], list[tuple[str, str]]]:
    """세션 웹검색 기록 → 이관 행. 값과 기준일은 원래 그대로. 같은 종목이 둘에 있으면 analyst_consensus.csv가 이긴다(10-10 순서)."""
    market = {c.get("티커", ""): c.get("구분", "") for c in read_csv(root / CANDIDATES_REL)}
    watch = {w.get("ticker", ""): w for w in read_csv(root / WATCH_REL)}
    rows, skipped, seen = [], [], set()
    for r in read_csv(root / LEGACY_CONSENSUS_REL):
        t = r.get("ticker", "").strip()
        mean, d = num(r.get("consensus_mean")), iso(r.get("collected_on"))
        if not t or mean is None or d is None:
            skipped.append((t, "analyst_consensus.csv 평균 · 수집일 없음"))
            continue
        cur = trade_currency(market.get(t, ""), watch.get(t))
        doubt = bool(CURRENCY_DOUBT_RE.search(r.get("source", "")))
        rows.append({"ticker": t, "target_mean": fmt(mean), "n_opinions": (r.get("n_analysts") or "").strip(),
                     "target_low": fmt(num(r.get("consensus_low"))), "target_high": fmt(num(r.get("consensus_high"))),
                     "currency": "" if doubt else cur,
                     "source": f"이관: analyst_consensus.csv(세션 웹검색 · {note_provider(r.get('source', ''))})"
                     + (" · 원 기록에 통화 의심 메모 — 통화 비움" if doubt else " · 통화=상장시장" if cur else ""),
                     "asof": d.isoformat(), "collected_on": on.isoformat()})
        seen.add(t)
    for t, w in watch.items():
        if t in seen or num(w.get("target_price")) is None:
            continue
        note = w.get("target_price_note", "")
        if not CONSENSUS_NOTE_RE.search(note):
            skipped.append((t, "대장 target_price 메모가 컨센서스 평균이 아님 — 옮기지 않음"))
            continue
        d = iso(w.get("target_price_date"))
        if d is None:
            skipped.append((t, "대장 target_price_date 없음"))
            continue
        m = NOTE_COUNT_RE.search(note)
        cur = trade_currency(market.get(t, ""), w)
        rows.append({"ticker": t, "target_mean": fmt(num(w["target_price"])), "n_opinions": m.group(1) if m else "",
                     "target_low": "", "target_high": "", "currency": cur,
                     "source": f"이관: 관심종목 대장 target_price(세션 웹검색 · 메모 출처 {note_provider(note)})"
                     + (" · 의견 수=메모" if m else ""), "asof": d.isoformat(), "collected_on": on.isoformat()})
    return rows, skipped


# ── 보고 ──────────────────────────────────────────────────────────────────────
def log_report(rows: list[dict], fails: list[tuple[str, str]], title: str) -> str:
    lines = [f"## {title}", "", f"- 행 {len(rows)} · 실패 · 원천 없음 {len(fails)}", ""]
    if fails:
        lines += ["| 티커 | 사유 |", "|---|---|"] + [f"| {t} | {why} |" for t, why in fails]
    text = "\n".join(lines)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    return text


# ── 자체검사 ──────────────────────────────────────────────────────────────────
def self_test() -> int:
    ok = ng = 0

    def chk(name, a, b):
        nonlocal ok, ng
        good = a == b
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
        ok += good
        ng += not good

    print("■ 자체검사")
    d = date(2026, 1, 15)
    r, _ = fmp_row("T", {"targetConsensus": 120.5, "targetLow": 90, "targetHigh": 150}, {"lastQuarterCount": 7}, d)
    chk("FMP 두 응답 → 평균 · 최저 · 최고 · 의견 수", (r["target_mean"], r["target_low"], r["target_high"], r["n_opinions"]),
        ("120.5", "90", "150", "7"))
    r, why = fmp_row("T", {"targetConsensus": 0}, None, d)
    chk("평균 0은 값이 아니다 — 행 없음", (r, "0 이하" in why), (None, True))
    r, _ = fmp_row("T", {"targetConsensus": 50, "targetLow": 0, "targetHigh": 0}, None, d)
    chk("최저 · 최고 0은 빈칸 · 의견 수 없으면 빈칸", (r["target_low"], r["target_high"], r["n_opinions"]), ("", "", ""))
    r, why = fmp_row("T", {"targetConsensus": 50, "targetLow": 60, "targetHigh": 80}, None, d)
    chk("최저 > 평균이면 받지 않는다", r, None)
    chk("거래 통화: 대장 currency가 먼저 · 모르는 시장은 빈칸",
        (trade_currency("TYO"), trade_currency("TYO", {"currency": "usd"}), trade_currency("XXX")), ("JPY", "USD", ""))
    chk("메모 의견 수", NOTE_COUNT_RE.search("Investing.com 22개 증권사 평균").group(1), "22")
    chk("원 기록의 통화 의심 메모를 읽는다", bool(CURRENCY_DOUBT_RE.search("워크북 목표가가 ¥로 표시돼 통화 불일치 의심")), True)
    chk("메모 의견 수가 범위(16~17인)면 빈칸", NOTE_COUNT_RE.search("TradingView 애널리스트 16~17인 평균"), None)
    print(f"  OK {ok} · NG {ng}")
    return 0 if ng == 0 else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=REPO)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--collect", action="store_true", help="FMP에서 받아 consensus_<날짜>.csv를 쓴다")
    g.add_argument("--seed-legacy", action="store_true", help="세션 웹검색 기록을 consensus_<날짜>_이관.csv로 옮긴다")
    g.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    root, on = a.root.resolve(), today_kst()
    if not read_csv(root / CANDIDATES_REL):
        print(f"::error::{CANDIDATES_REL}가 없거나 비었다", file=sys.stderr)
        return 1
    if a.seed_legacy:
        rows, skipped = legacy_rows(root, on)
        out = root / SNAPSHOT_DIR / f"consensus_{on:%Y%m%d}_이관.csv"
        title = "컨센서스 이관본"
    else:
        key = os.environ.get("FMP_API_KEY", "").strip()
        if not key:
            print("::error::FMP_API_KEY 시크릿이 없다 — Settings → Secrets → Actions에 넣는다(값은 어디에도 적지 않는다)",
                  file=sys.stderr)
            return 1
        rows, skipped = collect(root, key, on)
        out = root / SNAPSHOT_DIR / f"consensus_{on:%Y%m%d}.csv"
        title = f"컨센서스 스냅샷 {on.isoformat()}"
    print(log_report(rows, skipped, title))
    if not rows:
        print("::warning::받은 행이 0 — 스냅샷 파일을 쓰지 않는다")
        return 0
    write_snapshot(out, rows)
    print(f"→ {out.relative_to(root).as_posix()} ({len(rows)}행)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
