"""테마 「시대의 주식」 — 장표 명단을 시스템 명단 · 실측과 대조하고, 대시보드 한 장과 루프 재료를 낸다 (2026-11-27 신설).

★ 왜
  외부 세미나 장표가 「AI + 지속적인 이익 + 주주환원」 세 조건으로 67개 기업을 일곱 묶음에 그렸다.
  이 도구는 그 명단(`ops/ledgers/theme_era_stocks.csv`)을 **주장**으로 두고, 이 시스템이 이미 가진 것과 대조한다.
    · 명단 대조 — 이 종목이 유니버스 · 가격전용 관심종목 · 코어 감시표 중 어디에 있나(없으면 「미등록」)
    · 이익 대조 — 장표의 27F 영업이익(판독 근사)과 나란히 표의 실측 TTM 영업이익 · 순이익
    · 환원 대조 — 장표의 세로축(배당성향 · FCF 대비 환원율)과 배당 조회 기록 · XBRL 배당 지급 · 자사주 매입
  새 점수 · 순위 · 매수 기준을 만들지 않는다. 장표 조건 충족 수(n/3)는 **장표가 그렇게 그렸다**는 사실을 센 것이다.

★ 입력 (읽기만 한다 — 사람 소유 파일은 쓰지 않는다)
  ops/ledgers/theme_era_stocks.csv     장표 명단(세션이 사진에서 읽음 · 좌표는 근사)
  ops/ledgers/theme_era_slides.json    묶음의 축 · 장표 목록 · 부록 표
  ops/ledgers/universe_members.csv     유니버스 명단
  ops/ledgers/watchlist_priceonly.csv  가격전용 관심종목(사람 소유)
  ops/ledgers/core_watch.csv           코어 감시표(사람 소유)
  ops/quant/fundamentals_lineup.csv    실측 TTM 손익(SEC 유니버스만 값이 있다)
  ops/ledgers/av_dividend_coverage.csv 배당 조회 기록(조회한 종목만 — 없는 종목은 「미측정」이지 「무배당」이 아니다)
  ops/facts/facts.csv                  XBRL — concept BUYBACK · DIVPAID가 수집돼 있으면 최근 회계연도 값을 읽는다
  ops/ledgers/decision_inbox.csv       사람이 처리한 결정(이 테마 제안에 대한 승인 · 기각 · 보류를 센다)

★ 산출
  ops/quant/era_theme.csv           종목마다 한 줄(장표값 · 시스템 상태 · 실측 · 대조 판정)
  ops/quant/era_theme.json          요약 · 묶음별 집계 · 불일치 · 결정함 제안 문장 · 사람 결정 집계 — 자기진단과 웹 페이지가 읽는다
  ops/quant/era_theme_history.csv   회차마다 한 줄(같은 날은 덮는다) — 「좋아지는지」를 추측하지 않고 표로 본다

★ 루프 (docs/시대의주식_테마루프_설계_20261127.md)
  재고(이 도구) → 제안(자기진단이 era_theme.json의 제안 문장을 결정함에 붙인다) → 사람이 승인 · 기각 · 보류
  → 승인된 편입은 세션이 tools/add_ticker.py로 → 다음 회차에 이 도구가 다시 세어 history에 한 줄.
  이 도구는 명단 · 규칙 · 사람 파일을 고치지 않는다. 고칠 것을 **제안 문장**으로만 낸다.

★ 쓰는 법
  python3 tools/era_theme.py --check                 # 장표 명단 · 묶음 정의 검사(아무것도 쓰지 않는다)
  python3 tools/era_theme.py [--today YYYY-MM-DD]    # 세 산출물을 쓴다
  python3 tools/era_theme.py --page <out.html>       # 대시보드 한 장만 따로 굽는다(미리 보기)
  python3 tools/era_theme.py --self-test
"""
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

LEDGER = "ops/ledgers/theme_era_stocks.csv"
SLIDES = "ops/ledgers/theme_era_slides.json"
OUT_CSV = "ops/quant/era_theme.csv"
OUT_JSON = "ops/quant/era_theme.json"
OUT_HIST = "ops/quant/era_theme_history.csv"

LEDGER_COLS = ["slide", "group", "name_ko", "ticker", "exchange", "ticker_basis", "x_op27f_usd100m",
               "y_return_pct", "bubble_size", "read_note", "written_by", "read_on"]
BASIS_SYSTEM, BASIS_MEMORY = "시스템명단", "세션기억(미확인)"
OUT_COLS = ["장표", "묶음", "종목명", "티커", "거래소", "티커근거", "시스템상태", "장표_27F영업이익_억달러", "장표_환원값_pct",
            "장표_환원지표", "거품크기", "장표조건충족", "실측_기준분기", "실측_영업이익TTM", "실측_순이익TTM", "이익대조",
            "배당조회", "실측_배당지급", "실측_자사주매입", "환원대조", "메모"]
HIST_COLS = ["run_date", "등재", "시스템등록", "코어", "코어대기관찰", "유니버스", "가격전용", "미등록",
             "이익측정", "이익일치", "이익불일치", "환원측정", "환원일치", "환원불일치", "티커미확인"]

CORE_IN = ("편입", "보유")          # tools/concentration.py · build_web_dash.py와 같은 정의
ST_CORE, ST_CORE_WAIT, ST_UNI, ST_WATCH, ST_NONE = "코어", "코어 대기·관찰", "유니버스", "가격전용", "미등록"
STATUS_ORDER = [ST_CORE, ST_CORE_WAIT, ST_UNI, ST_WATCH, ST_NONE]
UNMEASURED = "미측정"
PROPOSAL_HEAD = "「시대의 주식」"    # 결정함 제안 문장의 머리 — 사람 결정을 다시 읽을 때 이 머리로 찾는다
SOURCE = "self-diagnosis"          # 제안은 자기진단이 붙인다 — 시트(GAS)의 출처 어휘를 늘리지 않는다. 테마 행은 문장 머리로 가른다
PROPOSAL_MAX = 300                 # tools/decision_inbox.py PROPOSAL_MAX와 같은 값(시험이 대조한다)
# 상장 시장 → 묶어 보이는 칸. 투자정책서 §3.1의 「본사 지역」이 아니다 — 거래소로 본 참고 분포다.
MARKET_OF = {"NASDAQ": "미국 상장", "NYSE": "미국 상장", "KRX": "한국 상장", "KOSDAQ": "한국 상장", "TYO": "일본 상장",
             "SHA": "중국·홍콩 상장", "SHE": "중국·홍콩 상장", "HKG": "중국·홍콩 상장", "TPE": "대만 상장"}
MARKET_ELSE = "유럽 상장"


class LedgerError(Exception):
    pass


# ── 읽기 ────────────────────────────────────────────────────────────────────
def read_rows(path: Path) -> list[dict]:
    """utf-8-sig로 읽고 안 되면 cp949(사람이 Excel로 저장한 판). `#`로 시작하는 줄은 주석으로 건너뛴다."""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise LedgerError(f"{path.name}: utf-8 · cp949 어느 쪽으로도 못 읽는다")
    lines = [ln for ln in text.splitlines(keepends=True) if not ln.lstrip().startswith("#")]
    return list(csv.DictReader(io.StringIO("".join(lines), newline="")))


def soft_rows(path: Path) -> list[dict] | None:
    if not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        return read_rows(path)
    except (LedgerError, csv.Error):
        return None


def fnum(v) -> float | None:
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def load_slides(root: Path) -> dict:
    p = root / SLIDES
    if not p.is_file():
        raise LedgerError(f"{SLIDES} 없음")
    doc = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(doc.get("groups"), list) or not doc["groups"]:
        raise LedgerError(f"{SLIDES}: groups가 비었다")
    return doc


def system_status(root: Path) -> dict[str, str]:
    """티커 → 시스템 상태. 코어 감시표가 가장 앞선다(편입 · 보유 = 코어, 그 밖 = 대기 · 관찰)."""
    out: dict[str, str] = {}
    for r in soft_rows(root / "ops/ledgers/watchlist_priceonly.csv") or []:
        t = (r.get("ticker") or "").strip()
        if t:
            out[t] = ST_WATCH
    for r in soft_rows(root / "ops/ledgers/universe_members.csv") or []:
        t = (r.get("ticker") or "").strip()
        if t and (r.get("status") or "active").strip() == "active":
            out[t] = ST_UNI
    for r in soft_rows(root / "ops/ledgers/core_watch.csv") or []:
        t = (r.get("ticker") or "").strip()
        if t:
            out[t] = ST_CORE if (r.get("status") or "").strip() in CORE_IN else ST_CORE_WAIT
    return out


def check_ledger(rows: list[dict], slides: dict, status: dict[str, str]) -> list[str]:
    probs: list[str] = []
    if not rows:
        return [f"{LEDGER}: 행이 없다"]
    head = list(rows[0].keys())
    if head != LEDGER_COLS:
        return [f"{LEDGER}: 머리글이 다르다 — {head}"]
    groups = {g["id"]: g for g in slides["groups"]}
    seen: set[tuple[str, str]] = set()
    for n, r in enumerate(rows, 2):
        where = f"{LEDGER}:{n} {r['name_ko']}"
        g = groups.get(r["group"])
        if g is None:
            probs.append(f"{where}: 묶음 {r['group']!r}이 {SLIDES}의 groups에 없다")
            continue
        if r["slide"] != g["slide"]:
            probs.append(f"{where}: 장표 {r['slide']}가 묶음 정의의 {g['slide']}와 다르다")
        key = (r["group"], r["name_ko"])
        if key in seen:
            probs.append(f"{where}: 같은 묶음에 같은 이름이 두 번")
        seen.add(key)
        x, y, z = fnum(r["x_op27f_usd100m"]), fnum(r["y_return_pct"]), fnum(r["bubble_size"])
        if x is None or y is None:
            probs.append(f"{where}: 좌표가 숫자가 아니다")
        else:
            if not g["x"][0] <= x <= g["x"][1] or not g["y"][0] <= y <= g["y"][1]:
                probs.append(f"{where}: 좌표 ({x}, {y})가 묶음의 축 범위 밖")
        if z is None or not 1 <= z <= 5:
            probs.append(f"{where}: bubble_size는 1~5")
        if r["ticker_basis"] not in (BASIS_SYSTEM, BASIS_MEMORY):
            probs.append(f"{where}: ticker_basis 어휘 밖 — {r['ticker_basis']!r}")
        if not r["ticker"].strip():
            probs.append(f"{where}: 티커 빈칸")
        # ticker_basis는 **장표를 읽은 날** 그 티커를 어디서 가져왔는가의 기록이다. 지금의 명단과 대조하지 않는다 —
        # 승인된 편입(add_ticker.py)이나 제외로 명단이 바뀌어도 이 대장은 그대로이고, 다음 회차가 멈추지 않아야 루프가 돈다.
        # 어긋남은 basis_drift()가 「할 일」로 알린다(2026-11-27 리뷰 지적 — 편입하면 검사가 막아 재고가 굳던 결함).
        if r["written_by"] != "세션":
            probs.append(f"{where}: written_by는 「세션」 — 사람이 고친 값은 이 파일이 아니라 결정함으로 받는다")
    return probs


def basis_drift(rows: list[dict], status: dict[str, str]) -> list[str]:
    """「시스템명단」이라 적은 티커가 지금 명단에 없으면 알린다(제외됐거나 코드가 바뀌었다). 멈추지 않는다."""
    gone = [f"{r['name_ko']}({r['ticker'].strip()})" for r in rows
            if r["ticker_basis"] == BASIS_SYSTEM and r["ticker"].strip() not in status]
    return [f"테마 장표를 읽을 때 시스템 명단에 있던 {len(gone)}종목이 지금은 없다 — {' · '.join(gone)}. 제외된 것인지 코드가 바뀐 것인지 본다"] if gone else []


# ── 대조 ────────────────────────────────────────────────────────────────────
def _latest_fy(rows: list[dict], concept: str) -> dict[str, tuple[str, float]]:
    """facts.csv에서 concept의 가장 최근 회계연도(10-K · FY) 값. 티커 → (end, val)."""
    out: dict[str, tuple[str, float]] = {}
    for r in rows:
        if r.get("concept") != concept or r.get("fp") != "FY" or not (r.get("form") or "").startswith("10-K"):
            continue
        v = fnum(r.get("val"))
        if v is None:
            continue
        t, end = r["ticker"], r.get("end") or ""
        if t not in out or end > out[t][0]:
            out[t] = (end, v)
    return out


def load_facts_returns(root: Path) -> tuple[dict, dict]:
    p = root / "ops/facts/facts.csv"
    if not p.is_file():
        return {}, {}
    want = {"BUYBACK", "DIVPAID"}
    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r.get("concept") in want]
    return _latest_fy(rows, "DIVPAID"), _latest_fy(rows, "BUYBACK")


def build_rows(root: Path, ledger: list[dict], slides: dict, status: dict[str, str]) -> list[dict]:
    groups = {g["id"]: g for g in slides["groups"]}
    lineup = {(r.get("티커") or "").strip(): r for r in soft_rows(root / "ops/quant/fundamentals_lineup.csv") or []}
    cov = {(r.get("ticker") or "").strip(): r for r in soft_rows(root / "ops/ledgers/av_dividend_coverage.csv") or []}
    divpaid, buyback = load_facts_returns(root)
    out: list[dict] = []
    for r in ledger:
        t = r["ticker"].strip()
        st = status.get(t, ST_NONE)
        x, y = fnum(r["x_op27f_usd100m"]) or 0.0, fnum(r["y_return_pct"]) or 0.0
        slide_met = 1 + (x > 0) + (y > 0)          # AI = 장표에 실렸다는 사실 하나
        lu = lineup.get(t) if st != ST_NONE else None
        oi, ni = (fnum(lu.get("영업이익TTM")), fnum(lu.get("순이익TTM"))) if lu else (None, None)
        if oi is None or ni is None:
            profit = UNMEASURED
        elif (oi > 0 and ni > 0) == (x > 0):
            profit = "일치 — 실측 흑자" if oi > 0 and ni > 0 else "일치 — 실측 적자"
        else:
            profit = "불일치 — 장표 흑자 · 실측 적자" if x > 0 else "불일치 — 장표 0 이하 · 실측 흑자"
        c = cov.get(t)
        n_ex = fnum(c.get("n_exdates")) if c else None
        div_q = UNMEASURED if n_ex is None else (f"배당락 {int(n_ex)}회 · 최근 {c.get('last_ex') or '—'}" if n_ex else "배당 없음(조회)")
        dp, bb = divpaid.get(t), buyback.get(t)
        # True = 환원 있음 · False = 없음 · None = 재지 못함.
        # 「있음」은 어느 한 원천이라도 양수면 된다. 「없음」은 배당 · 자사주 **두 길이 다** 0으로 확인될 때만 —
        # 한쪽만 0이면 다른 길로 환원했을 수 있으니 판정하지 않는다(2026-11-27 리뷰 지적: BUYBACK=0 하나로 「없음」을 내던 결함).
        has_div = (n_ex is not None and n_ex > 0) or bool(dp and dp[1] > 0)
        has_bb = bool(bb and bb[1] > 0)
        no_div = (dp is not None and dp[1] <= 0 and not n_ex) or (dp is None and n_ex is not None and n_ex == 0)
        no_bb = bb is not None and bb[1] <= 0
        measured_ret = True if (has_div or has_bb) else (False if (no_div and no_bb) else None)
        if measured_ret is None:
            ret = UNMEASURED
        elif measured_ret == (y > 0):
            ret = "일치 — 실측 환원 있음" if measured_ret else "일치 — 실측 환원 없음"
        else:
            ret = "불일치 — 장표 0 · 실측 환원 있음" if measured_ret else "불일치 — 장표 환원 · 실측 없음"
        out.append({
            "장표": r["slide"], "묶음": r["group"], "종목명": r["name_ko"], "티커": t, "거래소": r["exchange"],
            "티커근거": r["ticker_basis"], "시스템상태": st,
            "장표_27F영업이익_억달러": r["x_op27f_usd100m"], "장표_환원값_pct": r["y_return_pct"],
            "장표_환원지표": groups[r["group"]]["y_metric"], "거품크기": r["bubble_size"], "장표조건충족": f"{slide_met}/3",
            "실측_기준분기": (lu or {}).get("기준분기", "") if oi is not None else "",
            "실측_영업이익TTM": "" if oi is None else f"{oi:g}", "실측_순이익TTM": "" if ni is None else f"{ni:g}",
            "이익대조": profit, "배당조회": div_q,
            "실측_배당지급": "" if not dp else f"{dp[1]:g} ({dp[0]})", "실측_자사주매입": "" if not bb else f"{bb[1]:g} ({bb[0]})",
            "환원대조": ret, "메모": r["read_note"]})
    return out


def human_decisions(root: Path) -> dict:
    """결정함 사본에서 이 테마 제안에 대한 사람 결정을 센다. 없으면 「미측정」."""
    rows = soft_rows(root / "ops/ledgers/decision_inbox.csv")
    if rows is None:
        return {"상태": UNMEASURED, "행": []}
    mine = [r for r in rows if (r.get("proposal") or "").startswith(PROPOSAL_HEAD)]
    counts: dict[str, int] = {}
    for r in mine:
        k = (r.get("decision") or "").strip() or "대기"
        counts[k] = counts.get(k, 0) + 1
    return {"상태": "측정", "집계": counts,
            "행": [{k: (r.get(k) or "") for k in ("proposed_on", "proposal", "decision", "decided_on", "note")} for r in mine]}


def summarize(rows: list[dict], today: date, root: Path, drift: list[str] | None = None) -> dict:
    by_status = {s: sum(1 for r in rows if r["시스템상태"] == s) for s in STATUS_ORDER}
    groups: list[dict] = []
    for g in dict.fromkeys(r["묶음"] for r in rows):
        rs = [r for r in rows if r["묶음"] == g]
        groups.append({"묶음": g, "장표": rs[0]["장표"], "등재": len(rs),
                       "시스템등록": sum(1 for r in rs if r["시스템상태"] != ST_NONE),
                       "코어": sum(1 for r in rs if r["시스템상태"] == ST_CORE),
                       "미등록": [f"{r['종목명']}({r['티커']})" for r in rs if r["시스템상태"] == ST_NONE],
                       "장표3조건": sum(1 for r in rs if r["장표조건충족"] == "3/3")})
    markets: dict[str, int] = {}
    for r in rows:
        m = MARKET_OF.get(r["거래소"], MARKET_ELSE)
        markets[m] = markets.get(m, 0) + 1
    mism = [{"종목": f"{r['종목명']}({r['티커']})", "묶음": r["묶음"], "축": axis, "내용": r[col]}
            for r in rows for axis, col in (("이익", "이익대조"), ("환원", "환원대조")) if r[col].startswith("불일치")]
    summary = {
        "등재": len(rows), "시스템등록": len(rows) - by_status[ST_NONE], "상태별": by_status,
        "이익측정": sum(1 for r in rows if r["이익대조"] != UNMEASURED),
        "이익일치": sum(1 for r in rows if r["이익대조"].startswith("일치")),
        "이익불일치": sum(1 for r in rows if r["이익대조"].startswith("불일치")),
        "환원측정": sum(1 for r in rows if r["환원대조"] != UNMEASURED),
        "환원일치": sum(1 for r in rows if r["환원대조"].startswith("일치")),
        "환원불일치": sum(1 for r in rows if r["환원대조"].startswith("불일치")),
        "티커미확인": sum(1 for r in rows if r["티커근거"] == BASIS_MEMORY and r["시스템상태"] == ST_NONE),
        "장표3조건": sum(1 for r in rows if r["장표조건충족"] == "3/3"),
    }
    proposals = []
    for g in groups:
        if g["미등록"]:
            head = f"{PROPOSAL_HEAD} 장표 {g['장표']} 묶음 「{g['묶음']}」 {g['등재']}종목 중 {len(g['미등록'])}종목이 명단에 없다 — "
            tail = ". 편입을 검토할 종목을 note에 적어 승인(세션이 add_ticker.py로 넣는다) · 관심 없으면 기각"
            shown = list(g["미등록"])
            while len(shown) > 1 and len(head + " · ".join(shown) + f" 외 {len(g['미등록']) - len(shown)}" + tail) > PROPOSAL_MAX:
                shown.pop()                 # 결정함 문장 길이 한도 — 넘치면 뒤를 「외 n」으로 줄인다(전체는 era_theme.csv에)
            rest = len(g["미등록"]) - len(shown)
            text = head + " · ".join(shown) + (f" 외 {rest}" if rest else "") + tail
            proposals.append({"ticker": "", "proposal": text, "evidence_path": OUT_CSV})
    for m in mism:
        t = m["종목"].rsplit("(", 1)[1].rstrip(")")
        proposals.append({"ticker": t, "evidence_path": OUT_CSV,
                          "proposal": f"{PROPOSAL_HEAD} {m['종목']} {m['축']} 대조 {m['내용']} — 장표 판독과 실측 중 어느 쪽이 맞는지 확인."
                                      " 승인이면 세션이 원문으로 다시 대조한다"})
    todo = list(drift or [])
    if summary["티커미확인"]:
        todo.append(f"테마 「시대의 주식」 티커 {summary['티커미확인']}개가 세션 기억으로 적혀 있다(미확인) — 편입 전에 거래소 코드를 확인한다")
    unm = summary["시스템등록"] - summary["이익측정"]
    if unm:
        todo.append(f"테마 등록 종목 {summary['시스템등록']}개 중 {unm}개는 실측 손익이 없다(가격전용 · SEC 비대상) — 이익 조건을 이 시스템으로 재지 못한다")
    if summary["환원측정"] < summary["시스템등록"]:
        todo.append(f"테마 등록 종목 {summary['시스템등록']}개 중 환원을 잰 것은 {summary['환원측정']}개 — 배당 조회 기록 · XBRL 배당 지급 · 자사주 매입 수집 범위를 본다")
    if mism:
        todo.append(f"테마 장표와 실측이 어긋난 곳 {len(mism)}건 — {OUT_CSV}의 이익대조 · 환원대조 열")
    return {"schema": 1, "measured_on": today.isoformat(), "theme": "시대의 주식을 꾸준히 모아라", "ledger": LEDGER,
            "요약": summary, "묶음": groups, "상장시장": markets, "불일치": mism, "제안": proposals, "할일": todo,
            "사람결정": human_decisions(root)}


def history_row(doc: dict) -> dict:
    s = doc["요약"]
    b = s["상태별"]
    return {"run_date": doc["measured_on"], "등재": s["등재"], "시스템등록": s["시스템등록"], "코어": b[ST_CORE],
            "코어대기관찰": b[ST_CORE_WAIT], "유니버스": b[ST_UNI], "가격전용": b[ST_WATCH], "미등록": b[ST_NONE],
            "이익측정": s["이익측정"], "이익일치": s["이익일치"], "이익불일치": s["이익불일치"],
            "환원측정": s["환원측정"], "환원일치": s["환원일치"], "환원불일치": s["환원불일치"], "티커미확인": s["티커미확인"]}


def write_csv(path: Path, cols: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\r\n")
    w.writeheader()
    w.writerows(rows)
    path.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")


def merge_history(path: Path, row: dict) -> list[dict]:
    """같은 run_date는 덮고, 날짜순으로 둔다."""
    old = [r for r in (soft_rows(path) or []) if r.get("run_date") != row["run_date"]]
    rows = sorted(old + [{k: str(v) for k, v in row.items()}], key=lambda r: r["run_date"])
    write_csv(path, HIST_COLS, rows)
    return rows


def run(root: Path, today: date, write: bool = True) -> tuple[list[dict], dict]:
    slides = load_slides(root)
    ledger = read_rows(root / LEDGER)
    status = system_status(root)
    probs = check_ledger(ledger, slides, status)
    if probs:
        raise LedgerError("\n".join(probs))
    rows = build_rows(root, ledger, slides, status)
    doc = summarize(rows, today, root, basis_drift(ledger, status))
    if write:
        write_csv(root / OUT_CSV, OUT_COLS, rows)
        (root / OUT_JSON).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        merge_history(root / OUT_HIST, history_row(doc))
    return rows, doc


# ── 대시보드 한 장 (장표와 같은 틀 — 왼쪽 띠 제목 상자 · 묶음 제목 밑줄 · 거품 차트 · 자료 줄) ─────────────────
def esc(v) -> str:
    return html.escape(str(v), quote=True)


def _tick(v: float) -> str:
    s = f"{abs(v):,.0f}"
    return f"({s})" if v < 0 else s      # 장표처럼 음수는 괄호


def _tw(s: str) -> float:
    return sum(12.4 if ord(ch) > 0x2E80 else 7.0 for ch in s)


STATUS_CLASS = {ST_CORE: "b-core", ST_CORE_WAIT: "b-wait", ST_UNI: "b-uni", ST_WATCH: "b-watch", ST_NONE: "b-none"}


def bubble_svg(g: dict, rows: list[dict]) -> str:
    wide = bool(g.get("wide"))
    W, H = (1040, 430) if wide else (520, 400)
    L, R, T, B = 46, 18, 16, 44
    x0, x1, xs = g["x"]
    y0, y1, ys = g["y"]
    pw, ph = W - L - R, H - T - B

    def px(v: float) -> float:
        return L + (v - x0) / (x1 - x0) * pw

    def py(v: float) -> float:
        return T + (y1 - v) / (y1 - y0) * ph

    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(g["title"])} 거품 차트" class="bub">']
    v = y0
    while v <= y1 + 1e-9:
        out.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{py(v):.1f}" y2="{py(v):.1f}"/>'
                   f'<text class="tk" x="{L - 6}" y="{py(v) + 4:.1f}" text-anchor="end">{_tick(v)}</text>')
        v += ys
    v = x0
    while v <= x1 + 1e-9:
        out.append(f'<text class="tk" x="{px(v):.1f}" y="{H - B + 16}" text-anchor="middle">{_tick(v)}</text>')
        v += xs
    out.append(f'<line class="axis" x1="{px(max(x0, 0)):.1f}" x2="{px(max(x0, 0)):.1f}" y1="{T}" y2="{H - B}"/>'
               f'<line class="axis" x1="{L}" x2="{W - R}" y1="{py(max(y0, 0)):.1f}" y2="{py(max(y0, 0)):.1f}"/>'
               f'<text class="tk" x="{W - R}" y="{H - 6}" text-anchor="end">(27F 영업이익, 억 달러)</text>')
    pts = []
    for r in rows:
        z = fnum(r["거품크기"]) or 1
        pts.append((px(fnum(r["장표_27F영업이익_억달러"]) or 0), py(fnum(r["장표_환원값_pct"]) or 0), 3 + z * (5.2 if wide else 4.4), r))
    for cx, cy, rad, r in sorted(pts, key=lambda p: -p[2]):      # 큰 거품을 먼저 그려 작은 것이 위에 온다
        tip = (f'{r["종목명"]} ({r["티커"]}) · {r["시스템상태"]} · 27F 영업이익 약 {r["장표_27F영업이익_억달러"]}억 달러 · '
               f'{r["장표_환원지표"]} 약 {r["장표_환원값_pct"]}')
        out.append(f'<circle class="{STATUS_CLASS[r["시스템상태"]]}" cx="{cx:.1f}" cy="{cy:.1f}" r="{rad:.1f}" '
                   f'data-era-ticker="{esc(r["티커"])}"><title>{esc(tip)}</title></circle>')
    placed: list[tuple[float, float, float, float]] = []

    def free(box) -> bool:
        a, b, c, d = box
        if a < L - 2 or c > W - 2 or b < 2 or d > H - B + 2:
            return False
        if any(not (c < p[0] or a > p[2] or d < p[1] or b > p[3]) for p in placed):
            return False
        # 다른 종목의 거품 위에 글자를 얹지 않는다(자기 거품은 뺀다)
        return not any(q is not me and a - q[2] < q[0] < c + q[2] and b - q[2] < q[1] < d + q[2] for q in pts)

    for me in sorted(pts, key=lambda p: (p[1], p[0])):
        cx, cy, rad, r = me
        w = _tw(r["종목명"])
        cands = [(cx + rad + 4, cy + 4, "start"), (cx - rad - 4, cy + 4, "end"), (cx, cy - rad - 5, "middle"),
                 (cx, cy + rad + 13, "middle"), (cx + rad + 4, cy - 10, "start"), (cx + rad + 4, cy + 18, "start"),
                 (cx - rad - 4, cy - 10, "end"), (cx - rad - 4, cy + 18, "end"), (cx + rad + 18, cy - 24, "start"),
                 (cx - rad - 18, cy - 24, "end"), (cx + rad + 18, cy + 32, "start"), (cx - rad - 18, cy + 32, "end")]
        if abs(cy - py(0)) < 7:            # 0선 위의 거품은 이름표가 축에 그어지지 않게 위 · 아래부터 본다
            cands = [(cx, cy - rad - 5, "middle"), (cx, cy + rad + 13, "middle"), (cx + rad + 4, cy - 8, "start"),
                     (cx - rad - 4, cy - 8, "end"), (cx + rad + 4, cy + 16, "start"), (cx - rad - 4, cy + 16, "end")] + cands[8:]
        best = None
        for tx, ty, anchor in cands:
            a = tx if anchor == "start" else (tx - w if anchor == "end" else tx - w / 2)
            box = (a, ty - 11, a + w, ty + 3)
            if free(box):
                best = (tx, ty, anchor, box)
                break
        if best is None:
            tx, ty, anchor = cands[0]
            best = (tx, ty, anchor, (tx, ty - 11, tx + w, ty + 3))
        tx, ty, anchor, box = best
        placed.append(box)
        if abs(ty - cy) > rad + 14:       # 멀리 뗀 이름표는 장표처럼 선으로 잇는다
            out.append(f'<line class="lead" x1="{cx:.1f}" y1="{cy:.1f}" x2="{(box[0] + box[2]) / 2:.1f}" y2="{ty - 4:.1f}"/>')
        out.append(f'<text class="lb" x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}">{esc(r["종목명"])}</text>')
    out.append("</svg>")
    return "".join(out)


def _slide_head(no: str, title: str, theme: str) -> str:
    return (f'<header class="slide-head"><div class="slide-cap">[{esc(theme)}]</div>'
            f'<h2>{esc(no)}) {esc(title)}</h2></header>')


def _chart(g: dict, rows: list[dict], src: str) -> str:
    return (f'<figure class="chart{" wide" if g.get("wide") else ""}" data-era-group="{esc(g["id"])}">'
            f'<figcaption>{esc(g["title"])}</figcaption><div class="unit">({esc(g["y_metric"].replace("(%)", ", %"))})</div>'
            f'{bubble_svg(g, rows)}<p class="src">자료: {esc(src)} — 장표 사진에서 읽은 근사값 · 거품 크기는 장표의 시가총액을 5단계로 옮긴 것'
            f'{" · " + esc(g["y_note"]) if g.get("y_note") else ""}</p></figure>')


def _table(head: list[str], body: list[list[str]], cls: str = "") -> str:
    th = "".join(f"<th>{esc(h)}</th>" for h in head)
    trs = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in body)
    return f'<div class="scroll"><table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div>'


def _chip(st: str) -> str:
    return f'<span class="chip {STATUS_CLASS[st]}">{esc(st)}</span>'


def _cmp(v: str) -> str:
    cls = "c-miss" if v == UNMEASURED else ("c-bad" if v.startswith("불일치") else "c-ok")
    return f'<span class="{cls}">{esc(v)}</span>'


PAGE_CSS = """
:root{--ground:#F2F3F6;--panel:#FFFFFF;--panel2:#F7F8FA;--ink:#161A22;--ink2:#3C4250;--muted:#5E6575;--line:#D8DCE5;
--lineStrong:#B4BCCB;--teal:#0F5F58;--tealSoft:#DCEBE9;--bubble:#1B2A2B;--gap:#8C2F39;--gapSoft:#F6E8E9;--good:#1D6349;
--sans:system-ui,-apple-system,"Malgun Gothic","Apple SD Gothic Neo",sans-serif;color-scheme:light dark}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--ground:#111319;--panel:#191C24;--panel2:#20242E;--ink:#E9EBF1;
--ink2:#C2C7D3;--muted:#959DAF;--line:#2A2F3A;--lineStrong:#3C4350;--teal:#5FC2B6;--tealSoft:#14292A;--bubble:#C9D3D4;--gap:#E2909A;
--gapSoft:#2A191C;--good:#61BD99}}
:root[data-theme="dark"]{--ground:#111319;--panel:#191C24;--panel2:#20242E;--ink:#E9EBF1;--ink2:#C2C7D3;--muted:#959DAF;--line:#2A2F3A;
--lineStrong:#3C4350;--teal:#5FC2B6;--tealSoft:#14292A;--bubble:#C9D3D4;--gap:#E2909A;--gapSoft:#2A191C;--good:#61BD99}
*{box-sizing:border-box}body{margin:0;background:var(--ground);color:var(--ink);font:14px/1.55 var(--sans)}
main{max-width:1120px;margin:0 auto;padding:16px}a{color:var(--teal)}
.top{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--muted)}
.slide{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:18px 20px;margin:16px 0}
.slide-head{border:1px solid var(--lineStrong);border-left:10px solid var(--teal);padding:8px 16px 10px;margin-bottom:16px}
.slide-cap{font-size:12px;color:var(--muted)}.slide-head h2{margin:2px 0 0;font-size:20px;line-height:1.3}
.pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:20px}
.chart{margin:0;min-width:0}.chart figcaption{font-weight:700;font-size:15px;border-bottom:1px solid var(--lineStrong);padding-bottom:4px}
.unit{font-size:11px;color:var(--muted);margin:4px 0 0}.bub{width:100%;height:auto;display:block}
.bub .grid{stroke:var(--line);stroke-width:1}.bub .axis{stroke:var(--ink2);stroke-width:1}.bub .tk{font-size:10.5px;fill:var(--muted)}
.bub .lb{font-size:11.5px;fill:var(--ink)}.bub .lead{stroke:var(--muted);stroke-width:.7}
.bub circle{stroke:var(--panel);stroke-width:1}.bub .b-core{fill:var(--teal)}.bub .b-wait{fill:var(--teal);fill-opacity:.55}
.bub .b-uni,.bub .b-watch{fill:var(--bubble)}.bub .b-watch{fill-opacity:.6}
.bub .b-none{fill:var(--panel2);stroke:var(--bubble);stroke-width:1.4}
.src{font-size:11px;color:var(--muted);margin:4px 0 0}.asof{font-size:12px;color:var(--muted);margin:4px 0 10px}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--ink2);margin:10px 0 0}
.chip{display:inline-block;padding:1px 8px;border-radius:10px;font-size:11.5px;white-space:nowrap;border:1px solid var(--lineStrong)}
.chip.b-core{background:var(--teal);color:var(--panel);border-color:var(--teal)}.chip.b-wait{background:var(--tealSoft);color:var(--ink)}
.chip.b-uni{background:var(--bubble);color:var(--panel);border-color:var(--bubble)}.chip.b-watch{background:var(--panel2);color:var(--ink)}
.chip.b-none{background:none;color:var(--muted);border-style:dashed}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.tile{background:var(--panel2);border:1px solid var(--line);border-radius:6px;padding:10px 12px}
.tile .n{font-size:24px;font-weight:700;font-variant-numeric:tabular-nums}.tile .l{font-size:12px;color:var(--muted)}
.tile .s{font-size:11.5px;color:var(--ink2)}
.keys{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin:12px 0 0}
.key{border-left:4px solid var(--teal);background:var(--panel2);padding:8px 12px}.key b{display:block}.key span{font-size:12px;color:var(--ink2)}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:12px}
th,td{border-bottom:1px solid var(--line);padding:5px 8px;text-align:left;vertical-align:top}
th{background:var(--panel2);white-space:nowrap;font-weight:600}td.num,table.numtbl td{font-variant-numeric:tabular-nums}
table.numtbl td:nth-child(n+3),table.numtbl th:nth-child(n+3){text-align:right}td:first-child,td:nth-child(2){white-space:nowrap}table.roster td{white-space:nowrap}table.roster td:last-child{white-space:normal;min-width:240px}
.c-ok{color:var(--good)}.c-bad{color:var(--gap);font-weight:600}.c-miss{color:var(--muted)}
h3{font-size:15px;margin:18px 0 6px}ul.plain{margin:6px 0;padding-left:18px}ul.plain li{margin:3px 0}
.loop{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin:10px 0}
.loop div{border:1px solid var(--lineStrong);border-top:4px solid var(--teal);padding:8px 10px;font-size:12px;background:var(--panel2)}
.loop b{display:block;font-size:13px}
"""


def render_page(root: Path, rows: list[dict], doc: dict, history: list[dict], slides: dict) -> str:
    theme, s = slides["theme"], doc["요약"]
    src = f'{slides["source"]} · 장표 기준일 {slides["slide_asof"]}'
    by_group: dict[str, list[dict]] = {}
    for r in rows:
        by_group.setdefault(r["묶음"], []).append(r)
    top = (f'<div class="top"><span><a href="index.html">← 대시보드</a> · 테마 「{esc(theme)}」</span>'
           f'<span>측정일 <b data-era="measured_on">{esc(doc["measured_on"])}</b> · 장표 읽은 날 {esc(slides["read_on"])}'
           f' · <code>{esc(OUT_CSV)}</code></span></div>')
    parts = [top]

    # ① 요약
    b = s["상태별"]
    tiles = [("장표 등재", s["등재"], f'일곱 묶음 · 장표 세 조건 모두 {s["장표3조건"]}', "등재"),
             ("시스템 명단에 있음", s["시스템등록"], f'코어 {b[ST_CORE]} · 대기·관찰 {b[ST_CORE_WAIT]} · 유니버스 {b[ST_UNI]} · 가격전용 {b[ST_WATCH]}', "시스템등록"),
             ("미등록", b[ST_NONE], f'티커 미확인 {s["티커미확인"]}(세션 기억)', "미등록"),
             ("이익 실측 대조", f'{s["이익일치"]}/{s["이익측정"]}', f'불일치 {s["이익불일치"]} · 재지 못함 {s["등재"] - s["이익측정"]}', "이익"),
             ("환원 실측 대조", f'{s["환원일치"]}/{s["환원측정"]}', f'불일치 {s["환원불일치"]} · 재지 못함 {s["등재"] - s["환원측정"]}', "환원")]
    keys = [("AI기업", "장표가 AI 가치사슬의 일곱 묶음에 실은 기업. 이 화면은 장표 등재 여부만 적는다 — 세션이 따로 분류하지 않는다."),
            ("돈을 버는 기업 (지속적인 이익)", "장표: 27F 영업이익이 0보다 큰가. 실측: 최근 4분기 영업이익 · 순이익(SEC 유니버스만 잴 수 있다)."),
            ("주주환원을 하는 기업", "장표: 배당성향 또는 FCF 대비 환원율이 0보다 큰가. 실측: 배당 조회 기록 · XBRL 배당 지급 · 자사주 매입.")]
    parts.append('<section class="slide">' + _slide_head("요약", "세 조건과 지금의 대조 상태", theme)
                 + '<div class="tiles">' + "".join(
                     f'<div class="tile"><div class="l">{esc(lab)}</div><div class="n" data-era="{esc(k)}">{esc(n)}</div>'
                     f'<div class="s">{esc(sub)}</div></div>' for lab, n, sub, k in tiles) + "</div>"
                 + '<div class="keys">' + "".join(f'<div class="key"><b>{esc(k)}</b><span>{esc(v)}</span></div>' for k, v in keys) + "</div>"
                 + '<p class="asof">조건 충족 수는 <b>장표가 그렇게 그렸다</b>는 사실을 센 것이다 — 매수 기준 · 순위 · 추천이 아니다. '
                   '좌표는 사진 눈금에서 읽은 근사값이고, 실측이 없는 칸은 「미측정」으로 둔다(통과가 아니다). '
                   + esc(slides.get("formula_note", "")) + "</p>"
                 + '<div class="legend">거품 · 표의 색: ' + " ".join(_chip(st) for st in STATUS_ORDER) + "</div></section>")

    # ② 장표와 같은 틀의 거품 차트 — 장표 한 장에 묶음 둘
    for no in dict.fromkeys(g["slide"] for g in slides["groups"]):
        gs = [g for g in slides["groups"] if g["slide"] == no]
        charts = "".join(_chart(g, by_group.get(g["id"], []), src) for g in gs)
        parts.append(f'<section class="slide" data-era-slide="{esc(no)}">'
                     + _slide_head(no, "시대의 주식(AI + 지속적인 이익 + 주주환원)", theme)
                     + (charts if len(gs) == 1 else f'<div class="pair">{charts}</div>') + "</section>")

    # ③ 종목 표
    body = []
    for r in rows:
        tk = esc(r["티커"]) + ('' if r["티커근거"] == BASIS_SYSTEM else ' <span class="c-miss" title="세션 기억으로 적은 코드 — 확인 전">?</span>')
        real = "—" if not r["실측_영업이익TTM"] else f'{esc(r["실측_영업이익TTM"])} / {esc(r["실측_순이익TTM"])}'
        body.append([esc(r["장표"]), esc(r["묶음"]), f'<b>{esc(r["종목명"])}</b>', tk, esc(r["거래소"]), _chip(r["시스템상태"]),
                     esc(r["장표_27F영업이익_억달러"]), esc(r["장표_환원값_pct"]), esc(r["장표조건충족"]), real, _cmp(r["이익대조"]),
                     esc(r["배당조회"]), _cmp(r["환원대조"]), esc(r["메모"])])
    parts.append('<section class="slide">' + _slide_head("명단", f'장표 {s["등재"]}개 기업 — 시스템 명단 · 실측 대조', theme)
                 + '<p class="asof">실측 손익은 <code>ops/quant/fundamentals_lineup.csv</code>(백만 달러 · 최근 4분기), 배당 조회는 '
                   '<code>ops/ledgers/av_dividend_coverage.csv</code>. 조회 기록이 없는 종목은 「무배당」이 아니라 「미측정」이다.</p>'
                 + _table(["장표", "묶음", "종목", "티커", "거래소", "시스템 상태", "27F 영업이익(억$·근사)", "환원값(%·근사)", "장표 조건",
                           "실측 영업이익/순이익 TTM", "이익 대조", "배당 조회", "환원 대조", "판독 메모"], body, "roster") + "</section>")

    # ④ 루프
    hist_body = [[esc(h.get(c, "")) for c in HIST_COLS] for h in history[-12:]]
    grp_body = [[esc(g["장표"]), esc(g["묶음"]), str(g["등재"]), str(g["시스템등록"]), str(g["코어"]), str(g["장표3조건"]),
                 esc(" · ".join(g["미등록"]) or "—")] for g in doc["묶음"]]
    hd = doc["사람결정"]
    hd_text = ("결정함 사본이 없어 사람 결정을 세지 못했다(미측정)" if hd["상태"] == UNMEASURED else
               ("이 테마 제안에 대한 사람 결정: " + (" · ".join(f"{k} {v}" for k, v in sorted(hd["집계"].items())) or "아직 0건")))
    mk = " · ".join(f"{k} {v}" for k, v in sorted(doc["상장시장"].items(), key=lambda kv: -kv[1]))
    parts.append('<section class="slide">' + _slide_head("루프", "재고 → 제안 → 사람 결정 → 다시 재고", theme)
                 + '<div class="loop"><div><b>① 재고</b>매주 파이프라인 뒤 이 도구가 장표 명단을 시스템 명단 · 실측과 다시 대조한다</div>'
                   '<div><b>② 제안</b>미등록 묶음 · 불일치를 자기진단이 결정함 제안으로 붙인다</div>'
                   '<div><b>③ 사람 결정</b>시트 「결정함」에서 승인 · 기각 · 보류. 편입 · 채점은 사람 몫</div>'
                   '<div><b>④ 반영</b>승인된 편입만 세션이 add_ticker.py로. 규칙 · 사람 파일은 손대지 않는다</div>'
                   '<div><b>⑤ 돌아봄</b>아래 회차 표에 한 줄 — 등록 · 측정 범위가 늘었는지 숫자로 본다</div></div>'
                 + f'<p class="asof" data-era="human">{esc(hd_text)} · 상장 시장 분포(본사 지역이 아니다 — 거래소 기준 참고): {esc(mk)}</p>'
                 + "<h3>지금 사람이 볼 것</h3><ul class=\"plain\">" + ("".join(f"<li>{esc(t)}</li>" for t in doc["할일"]) or "<li>없음</li>") + "</ul>"
                 + "<h3>묶음별 재고</h3>" + _table(["장표", "묶음", "등재", "시스템 등록", "코어", "장표 세 조건", "미등록 종목"], grp_body)
                 + "<h3>회차 기록</h3>" + _table(HIST_COLS, hist_body, "numtbl") + "</section>")

    # ⑤ 배경 장표와 부록 표
    sl_body = [[esc(x["no"]), esc(x["kind"]), f'<b>{esc(x["title"])}</b>', esc(x["read"])] for x in slides["slides"]]
    appx = ""
    for t in slides.get("appendix_tables", []):
        tb = [[esc(c) for c in row] for row in t["rows"]]
        appx += (f'<h3>{esc(t["title"])}</h3>' + _table(t["head"], tb, "numtbl")
                 + f'<p class="src">자료: {esc(t["source"])} — 장표 시점의 기록(오늘 값으로 고치지 않는다)</p>')
    parts.append('<section class="slide">' + _slide_head("배경", "장표 목록과 부록 표", theme)
                 + f'<p class="asof">{esc(slides["read_caveat"])} 장표 원본 · 사진은 레포에 두지 않는다.</p>'
                 + _table(["장표", "구분", "제목", "읽은 내용"], sl_body) + appx + "</section>")

    return ('<!doctype html><html lang="ko"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title>시대의 주식</title>'
            f"<style>{PAGE_CSS}</style></head><body><main>{''.join(parts)}</main></body></html>\n")


def page_from_outputs(root: Path) -> str | None:
    """커밋된 산출물(era_theme.csv · json · history)과 장표 대장으로 한 장을 굽는다. 하나라도 없으면 None — 다시 계산하지 않는다."""
    rows, hist = soft_rows(root / OUT_CSV), soft_rows(root / OUT_HIST)
    jp, sp = root / OUT_JSON, root / SLIDES
    if not rows or not jp.is_file() or not sp.is_file():
        return None
    return render_page(root, rows, json.loads(jp.read_text(encoding="utf-8")), hist or [],
                       json.loads(sp.read_text(encoding="utf-8")))


# ── 자체검사 ────────────────────────────────────────────────────────────────
def make_fixture(root: Path) -> None:
    (root / "ops/ledgers").mkdir(parents=True)
    (root / "ops/quant").mkdir(parents=True)
    (root / SLIDES).write_text(json.dumps({
        "theme": "시험 테마", "source": "시험", "slide_asof": "2026-01-02", "read_on": "2026-01-03", "read_caveat": "근사",
        "groups": [{"id": "가", "slide": "1-1", "title": "가 기업들", "y_metric": "배당성향(%)", "x": [0, 100, 20], "y": [-10, 60, 10]}],
        "slides": [{"no": "1-1", "kind": "기업", "title": "가", "read": "세 기업"}], "appendix_tables": []}, ensure_ascii=False), encoding="utf-8")
    led = [["1-1", "가", "코어사", "AAA", "NYSE", BASIS_SYSTEM, "50", "30", "3", "", "세션", "2026-01-03"],
           ["1-1", "가", "적자사", "BBB", "NASDAQ", BASIS_SYSTEM, "20", "0", "2", "", "세션", "2026-01-03"],
           ["1-1", "가", "바깥사", "000001", "KRX", BASIS_MEMORY, "10", "40", "1", "", "세션", "2026-01-03"]]
    write_csv(root / LEDGER, LEDGER_COLS, [dict(zip(LEDGER_COLS, r)) for r in led])
    write_csv(root / "ops/ledgers/universe_members.csv", ["ticker", "status"], [{"ticker": "AAA", "status": "active"}, {"ticker": "BBB", "status": "active"}])
    write_csv(root / "ops/ledgers/core_watch.csv", ["ticker", "status"], [{"ticker": "AAA", "status": "편입"}])
    write_csv(root / "ops/quant/fundamentals_lineup.csv", ["티커", "기준분기", "영업이익TTM", "순이익TTM"],
              [{"티커": "AAA", "기준분기": "2025-12-31", "영업이익TTM": "10", "순이익TTM": "8"},
               {"티커": "BBB", "기준분기": "2025-12-31", "영업이익TTM": "-5", "순이익TTM": "-6"}])
    write_csv(root / "ops/ledgers/av_dividend_coverage.csv", ["ticker", "checked_on", "n_exdates", "last_ex", "note"],
              [{"ticker": "AAA", "checked_on": "2026-01-01", "n_exdates": "4", "last_ex": "2025-12-01", "note": ""},
               {"ticker": "BBB", "checked_on": "2026-01-01", "n_exdates": "0", "last_ex": "", "note": ""}])


def self_test() -> int:
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        make_fixture(root)
        rows, doc = run(root, date(2026, 1, 5))
        by = {r["티커"]: r for r in rows}
        assert by["AAA"]["시스템상태"] == ST_CORE and by["BBB"]["시스템상태"] == ST_UNI and by["000001"]["시스템상태"] == ST_NONE
        assert by["AAA"]["이익대조"].startswith("일치") and by["BBB"]["이익대조"].startswith("불일치")
        assert by["000001"]["이익대조"] == UNMEASURED and by["000001"]["환원대조"] == UNMEASURED
        assert by["AAA"]["환원대조"].startswith("일치") and by["BBB"]["환원대조"] == UNMEASURED   # 무배당 조회만으로는 판정하지 않는다
        assert by["AAA"]["장표조건충족"] == "3/3" and by["BBB"]["장표조건충족"] == "2/3"
        s = doc["요약"]
        assert (s["등재"], s["시스템등록"], s["이익불일치"], s["티커미확인"]) == (3, 2, 1, 1)
        assert len(doc["제안"]) == 2 and all(p["proposal"].startswith(PROPOSAL_HEAD) and len(p["proposal"]) <= 300 for p in doc["제안"])
        run(root, date(2026, 1, 5))                              # 같은 날 다시 → history 한 줄 그대로
        run(root, date(2026, 1, 12))
        assert [h["run_date"] for h in read_rows(root / OUT_HIST)] == ["2026-01-05", "2026-01-12"]
        page = page_from_outputs(root)
        assert page and page.count("<circle") == 3 and 'data-era="등재">3<' in page
        bad = read_rows(root / LEDGER)
        bad[0]["x_op27f_usd100m"] = "999"
        assert check_ledger(bad, load_slides(root), system_status(root))
        # 미등록이던 종목이 편입돼도(명단만 바뀌고 장표 대장은 그대로) 다음 회차가 돈다 — 재고가 새 숫자로 바뀐다
        write_csv(root / "ops/ledgers/universe_members.csv", ["ticker", "status"],
                  [{"ticker": t, "status": "active"} for t in ("AAA", "BBB", "000001")])
        rows2, doc2 = run(root, date(2026, 1, 19))
        assert {r["티커"]: r["시스템상태"] for r in rows2}["000001"] == ST_UNI
        assert (doc2["요약"]["시스템등록"], doc2["요약"]["티커미확인"]) == (3, 0) and len(doc2["제안"]) == 1
        # 명단에서 빠지면 멈추지 않고 「할 일」에 한 줄
        write_csv(root / "ops/ledgers/universe_members.csv", ["ticker", "status"], [{"ticker": "AAA", "status": "active"}])
        _, doc3 = run(root, date(2026, 1, 26))
        assert any("지금은 없다" in t and "BBB" in t for t in doc3["할일"])
        # 자사주 0 하나만으로는 「환원 없음」이 아니다 — 배당 조회가 있으면 「있음」, 없으면 미측정
        (root / "ops/facts").mkdir()
        fcols = ["ticker", "concept", "tag", "unit", "start", "end", "val", "accn", "form", "filed", "fy", "fp"]

        def fact(t: str, c: str, v: str) -> dict:
            return dict(zip(fcols, [t, c, c, "USD", "2025-01-01", "2025-12-31", v, "a", "10-K", "2026-02-01", "2025", "FY"], strict=True))

        write_csv(root / "ops/facts/facts.csv", fcols, [fact("AAA", "BUYBACK", "0"), fact("BBB", "BUYBACK", "0")])
        by3 = {r["티커"]: r for r in run(root, date(2026, 1, 26), write=False)[0]}
        assert by3["AAA"]["환원대조"].startswith("일치 — 실측 환원 있음")
        write_csv(root / "ops/facts/facts.csv", fcols, [fact("BBB", "BUYBACK", "0"), fact("BBB", "DIVPAID", "0")])
        write_csv(root / "ops/ledgers/universe_members.csv", ["ticker", "status"],
                  [{"ticker": "AAA", "status": "active"}, {"ticker": "BBB", "status": "active"}])
        by4 = {r["티커"]: r for r in run(root, date(2026, 1, 26), write=False)[0]}
        assert by4["BBB"]["환원대조"] == "일치 — 실측 환원 없음"      # 두 길이 다 0 · 장표도 0
    print("era_theme self-test OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--today", type=date.fromisoformat, help="측정일(생략하면 오늘, UTC)")
    ap.add_argument("--check", action="store_true", help="장표 명단 검사만 — 아무것도 쓰지 않는다")
    ap.add_argument("--page", type=Path, help="커밋된 산출물로 대시보드 한 장을 이 경로에 굽는다")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    root = a.root.resolve()
    try:
        if a.check:
            ledger = read_rows(root / LEDGER)
            probs = check_ledger(ledger, load_slides(root), system_status(root))
            if probs:
                print("\n".join(["테마 명단 NG:"] + [f"   {p}" for p in probs]), file=sys.stderr)
                return 1
            print(f"테마 명단 OK — {len(ledger)}행")
            return 0
        if a.page:
            page = page_from_outputs(root)
            if page is None:
                print("산출물이 없다 — 먼저 인자 없이 한 번 돌린다", file=sys.stderr)
                return 1
            a.page.parent.mkdir(parents=True, exist_ok=True)
            a.page.write_text(page, encoding="utf-8", newline="\n")
            print(f"{a.page} 씀")
            return 0
        _, doc = run(root, a.today or datetime.now(UTC).date())
    except (LedgerError, OSError) as e:
        print(f"테마 대조 실패:\n{e}", file=sys.stderr)
        return 1
    s = doc["요약"]
    print(f"테마 「시대의 주식」 등재 {s['등재']} · 시스템 등록 {s['시스템등록']} · 미등록 {s['상태별'][ST_NONE]} · "
          f"이익 대조 {s['이익일치']}/{s['이익측정']} · 환원 대조 {s['환원일치']}/{s['환원측정']} · 제안 {len(doc['제안'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
