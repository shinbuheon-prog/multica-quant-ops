"""헤드라인 수집기 — 종목별 공시·뉴스의 **제목·날짜·링크만** 주 단위 CSV로 둔다 (마스터플랜 §5 H-1, 2026-10-09 신설).

★ 저장하는 것 / 안 하는 것
  저장: ticker · date · source · title · url   → ops/news/headlines_<ISO주>.csv  (예: headlines_2026-W41.csv)
        같은 내용을 ops/news/headlines_latest.csv에도 쓴다(2026-10-11) — 주마다 이름이 바뀌는 파일을
        GAS(부대표 Drive 사본, ops/ledgers/vp_mirror.json)가 고정 경로로 집어 가게 하려고.
  안 함: 본문. 원문은 url을 따라가 읽는다. 요약·판단·점수도 여기서 하지 않는다(H-2의 일).
  title은 원천이 준 한 줄이다. SEC에는 헤드라인이 없어 제출 양식 + 8-K 항목명(양식이 정한 고정 이름)으로 만든다.

★ 원천 (ops/ledgers/news_sources.csv — ticker · source_kind · url · terms_note)
  sec_8k / sec_6k  SEC EDGAR submissions JSON(`filings.recent`)에서 양식이 8-K / 6-K인 건. 우선 경로.
  edinet           EDINET API v2 documents.json(날짜별 목록)에서 url의 secCode와 같은 건. 키는 환경변수 EDINET_API_KEY(Secrets).
                   키가 없으면 그 원천만 「건너뜀」으로 알리고 실패로 세지 않는다. 호출은 61초 간격(1분 1회 이하).
  dart             DART OpenAPI list.json(url의 corp_code). 키는 환경변수 DART_API_KEY(Secrets). 없으면 건너뜀.
                   (이번 코어 22종목에는 한국 종목이 없어 표에 행이 없다 — 한국 종목이 코어에 들어오면 corp_code와 함께 행을 넣는다.)
  회사 IR RSS      URL을 확인한 곳이 아직 없어 표에 행이 없다(링크를 추측해 만들지 않는다). 확인된 주소가 생기면 그때 source_kind와 파서를 함께 추가한다.
  efts(전문검색)   보조. `--efts-fallback`을 켜면 submissions가 실패한 SEC 종목만 efts로 다시 시도한다(비공식 API).
  범위 밖          GDELT · Google News (이번 판 아님).

★ 예절
  SEC: User-Agent에 연락처 · 요청 사이 0.2초(초당 5건, 10건 이하) · 429/5xx는 쉬었다 다시.
  비밀값: 키는 환경변수에서만 읽고, 오류·로그에 찍기 전에 값을 지운다(redact).

★ 오류는 전문
  원천이 실패하면 어떤 종목·원천인지와 예외 전문(키만 지움)을 그대로 출력한다. 하나라도 실패하면 종료코드 1 —
  단, 성공한 원천의 결과는 쓴다(워크플로가 커밋 단계를 `if: always()`로 둔다).

★ 쓰는 법
  python3 tools/collect_headlines.py --sources ops/ledgers/news_sources.csv --out ops/news [--as-of YYYY-MM-DD] [--days 7] [--ticker XOM] [--efts-fallback]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

UA = "multica-quant-ops headline collector (shin.buheon@classmethod.jp)"
SEC_INTERVAL = 0.2        # 초당 5건 — SEC 한도(10 req/s) 이하
EDINET_INTERVAL = 61.0    # EDINET 1분 1회 이하
DART_INTERVAL = 0.5
SOURCE_COLS = ["ticker", "source_kind", "url", "terms_note"]
OUT_COLS = ["ticker", "date", "source", "title", "url"]
LATEST_NAME = "headlines_latest.csv"   # 방금 쓴 주 파일의 사본 — vp_mirror.json이 이 이름을 가리킨다
KINDS = {"sec_8k": "8-K", "sec_6k": "6-K"}
SECRET_ENVS = ("EDINET_API_KEY", "DART_API_KEY")

# Form 8-K 항목 이름 — 양식이 정한 고정 이름(SEC Form 8-K 지침). 모르는 번호는 번호만 적는다.
ITEM_NAMES = {
    "1.01": "Entry into a Material Definitive Agreement",
    "1.02": "Termination of a Material Definitive Agreement",
    "1.03": "Bankruptcy or Receivership",
    "2.01": "Completion of Acquisition or Disposition of Assets",
    "2.02": "Results of Operations and Financial Condition",
    "2.03": "Creation of a Direct Financial Obligation",
    "2.05": "Costs Associated with Exit or Disposal Activities",
    "2.06": "Material Impairments",
    "3.01": "Notice of Delisting or Failure to Satisfy a Listing Rule",
    "3.02": "Unregistered Sales of Equity Securities",
    "4.01": "Changes in Registrant's Certifying Accountant",
    "4.02": "Non-Reliance on Previously Issued Financial Statements",
    "5.01": "Changes in Control of Registrant",
    "5.02": "Departure or Election of Directors or Officers",
    "5.03": "Amendments to Articles of Incorporation or Bylaws",
    "5.07": "Submission of Matters to a Vote of Security Holders",
    "7.01": "Regulation FD Disclosure",
    "8.01": "Other Events",
    "9.01": "Financial Statements and Exhibits",
}

Getter = Callable[[str, dict], dict]


# ───────────────────────── 비밀값
def redact(text: str, secrets: list[str] | None = None) -> str:
    """오류 문구에서 키 값을 지운다. 환경변수 값과 URL의 key 파라미터를 모두 본다."""
    vals = list(secrets or [])
    vals += [os.environ.get(n, "") for n in SECRET_ENVS]
    for v in vals:
        if v and len(v) >= 4:
            text = text.replace(v, "***")
            text = text.replace(urllib.parse.quote(v, safe=""), "***")
    return re.sub(r"(?i)((?:subscription-key|crtfc_key)=)[^&\s'\"]+", r"\1***", text)


# ───────────────────────── 읽기·간격
class Throttle:
    """원천별 최소 간격. clock/sleep을 주입할 수 있어 시험이 실제로 기다리지 않는다."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.clock, self.sleep, self.last = clock, sleep, {}

    def wait(self, bucket: str, interval: float) -> None:
        now = self.clock()
        prev = self.last.get(bucket)
        if prev is not None and now - prev < interval:
            self.sleep(interval - (now - prev))
            now = self.clock()
        self.last[bucket] = now


def http_get_json(url: str, headers: dict, tries: int = 3, sleep: Callable[[float], None] = time.sleep) -> dict:
    """JSON GET. 429/5xx/네트워크 오류는 쉬었다 다시, 끝내 실패하면 예외를 그대로 올린다."""
    req = urllib.request.Request(url, headers={"Accept": "application/json", **headers})
    for n in range(1, tries + 1):
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                raw = resp.read()
                if raw[:2] == b"\x1f\x8b":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and n < tries:
                sleep(8 * n)
                continue
            body = e.read(500).decode("utf-8", "replace") if e.fp else ""
            raise RuntimeError(f"HTTP {e.code} {e.reason} · {url} · 응답 앞부분: {body!r}") from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            if n < tries:
                sleep(4 * n)
                continue
            raise RuntimeError(f"{type(e).__name__}: {e} · {url}") from e
    raise AssertionError("unreachable")


# ───────────────────────── 원천별 → [(date, source, title, url)]
def _cik_from_url(url: str) -> str:
    m = re.search(r"CIK(\d{10})\.json", url)
    if not m:
        raise ValueError(f"SEC submissions URL이 아니다: {url}")
    return m.group(1)


def _title_8k(form: str, items: str, desc: str) -> str:
    nums = [x.strip() for x in (items or "").split(",") if x.strip()]
    if nums:
        return f"{form} · " + "; ".join(f"{n} {ITEM_NAMES[n]}" if n in ITEM_NAMES else n for n in nums)
    return f"{form} · {desc}" if desc else form


def parse_sec_submissions(doc: dict, cik10: str, form_name: str, since: dt.date, until: dt.date) -> list[tuple]:
    recent = (doc.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []

    def col(name: str, i: int) -> str:
        c = recent.get(name) or []
        return (c[i] if i < len(c) else "") or ""

    out = []
    for i, form in enumerate(forms):
        if form.split("/")[0].strip().upper() != form_name:
            continue
        fd = col("filingDate", i)
        try:
            d = dt.date.fromisoformat(fd)
        except ValueError:
            continue
        if not (since <= d <= until):
            continue
        acc, doc_name = col("accessionNumber", i), col("primaryDocument", i)
        if not acc or not doc_name:
            continue
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik10)}/{acc.replace('-', '')}/{doc_name}"
        out.append((fd, "sec", _title_8k(form, col("items", i), col("primaryDocDescription", i)), url))
    return out


def parse_efts(doc: dict, since: dt.date, until: dt.date, form_name: str) -> list[tuple]:
    """efts 전문검색(비공식) 응답 → 같은 형태. 필드가 없으면 그 건은 건너뛴다."""
    out = []
    for h in ((doc.get("hits") or {}).get("hits") or []):
        s = h.get("_source") or {}
        fd, adsh = s.get("file_date") or "", s.get("adsh") or ""
        hid = h.get("_id") or ""
        fname = hid.split(":", 1)[1] if ":" in hid else ""
        ciks = s.get("ciks") or []
        try:
            d = dt.date.fromisoformat(fd)
        except ValueError:
            continue
        if not (since <= d <= until) or not adsh or not fname or not ciks:
            continue
        items = ",".join(s.get("items") or []) if isinstance(s.get("items"), list) else (s.get("items") or "")
        url = f"https://www.sec.gov/Archives/edgar/data/{int(ciks[0])}/{adsh.replace('-', '')}/{fname}"
        out.append((fd, "sec", _title_8k(s.get("form") or form_name, items, s.get("file_description") or ""), url))
    return out


def parse_edinet(doc: dict, sec_code: str) -> list[tuple]:
    out = []
    for r in doc.get("results") or []:
        if (r.get("secCode") or "") != sec_code or not r.get("docID"):
            continue
        sub = (r.get("submitDateTime") or "")[:10]
        title = (r.get("docDescription") or "").strip()
        if not sub or not title:
            continue
        out.append((sub, "edinet", title, f"https://api.edinet-fsa.go.jp/api/v2/documents/{r['docID']}"))
    return out


def parse_dart(doc: dict) -> list[tuple]:
    # status 000 정상 · 013 조회 결과 없음(오류 아님). 그 밖은 오류로 올린다.
    st = doc.get("status")
    if st == "013":
        return []
    if st != "000":
        raise RuntimeError(f"DART status {st}: {doc.get('message')}")
    out = []
    for r in doc.get("list") or []:
        d, no, title = r.get("rcept_dt") or "", r.get("rcept_no") or "", (r.get("report_nm") or "").strip()
        if len(d) != 8 or not no or not title:
            continue
        out.append((f"{d[:4]}-{d[4:6]}-{d[6:]}", "dart", title, f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={no}"))
    return out


# ───────────────────────── 수집
def load_sources(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        if [c.strip() for c in (rd.fieldnames or [])] != SOURCE_COLS:
            raise SystemExit(f"{path}: 머리글이 기대와 다르다 — {rd.fieldnames} (기대 {SOURCE_COLS})")
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in rd]
    bad = [r for r in rows if r["source_kind"] not in (*KINDS, "edinet", "dart")]
    if bad:
        raise SystemExit(f"{path}: 모르는 source_kind — {sorted({r['source_kind'] for r in bad})}")
    return rows


def collect(rows: list[dict], since: dt.date, until: dt.date, get: Getter, throttle: Throttle,
            env: dict | None = None, efts_fallback: bool = False, log=print) -> tuple[list[dict], list[str], list[str]]:
    """돌려주는 것: (헤드라인 행, 실패 문장 목록, 건너뜀 문장 목록)."""
    env = os.environ if env is None else env
    got: list[dict] = []
    fails: list[str] = []
    skips: list[str] = []
    secrets = [env.get(n, "") for n in SECRET_ENVS]

    def add(ticker: str, items: list[tuple]) -> None:
        for d, src, title, url in items:
            got.append({"ticker": ticker, "date": d, "source": src, "title": title, "url": url})

    def fail(r: dict, e: Exception) -> None:
        msg = redact(f"{r['ticker']} {r['source_kind']} 실패 — {type(e).__name__}: {e}", secrets)
        fails.append(msg)
        log("  NG " + msg)

    edinet_rows = [r for r in rows if r["source_kind"] == "edinet"]
    for r in rows:
        k, t = r["source_kind"], r["ticker"]
        if k in KINDS:
            cik = ""
            try:
                cik = _cik_from_url(r["url"])
                throttle.wait("sec", SEC_INTERVAL)
                doc = get(r["url"], {"User-Agent": UA})
                add(t, parse_sec_submissions(doc, cik, KINDS[k], since, until))
            except Exception as e:  # noqa: BLE001 — 종목 하나의 실패가 나머지를 막지 않는다
                if efts_fallback and cik:
                    try:
                        q = urllib.parse.urlencode({"q": "", "ciks": cik, "forms": KINDS[k],
                                                    "dateRange": "custom", "startdt": since.isoformat(),
                                                    "enddt": until.isoformat()})
                        throttle.wait("sec", SEC_INTERVAL)
                        add(t, parse_efts(get(f"https://efts.sec.gov/LATEST/search-index?{q}", {"User-Agent": UA}),
                                          since, until, KINDS[k]))
                        log(f"  -- {t} submissions 실패 → efts로 받음 (submissions 오류: {redact(str(e), secrets)})")
                        continue
                    except Exception as e2:  # noqa: BLE001
                        e = RuntimeError(f"submissions: {e} || efts: {e2}")
                fail(r, e)
        elif k == "dart":
            key = env.get("DART_API_KEY", "")
            if not key:
                skips.append(f"{t} dart 건너뜀 — DART_API_KEY 없음(GitHub Secrets)")
                continue
            try:
                corp = urllib.parse.parse_qs(urllib.parse.urlparse(r["url"]).query).get("corp_code", [""])[0]
                if not corp:
                    raise ValueError(f"url에 corp_code가 없다: {r['url']}")
                q = urllib.parse.urlencode({"crtfc_key": key, "corp_code": corp, "page_count": 100,
                                            "bgn_de": since.strftime("%Y%m%d"), "end_de": until.strftime("%Y%m%d")})
                throttle.wait("dart", DART_INTERVAL)
                add(t, parse_dart(get(f"https://opendart.fss.or.kr/api/list.json?{q}", {})))
            except Exception as e:  # noqa: BLE001
                fail(r, e)

    if edinet_rows:
        key = env.get("EDINET_API_KEY", "")
        if not key:
            for r in edinet_rows:
                skips.append(f"{r['ticker']} edinet 건너뜀 — EDINET_API_KEY 없음(GitHub Secrets)")
        else:
            codes = {}
            for r in edinet_rows:
                m = re.search(r"secCode=(\d{5})", r["url"])
                if not m:
                    fail(r, ValueError(f"url에 secCode(5자리)가 없다: {r['url']}"))
                    continue
                codes[m.group(1)] = r["ticker"]
            day = since
            while codes and day <= until:       # 날짜별 목록이라 하루 한 번 — 1분 1회 이하로 호출
                try:
                    throttle.wait("edinet", EDINET_INTERVAL)
                    q = urllib.parse.urlencode({"date": day.isoformat(), "type": 2, "Subscription-Key": key})
                    doc = get(f"https://api.edinet-fsa.go.jp/api/v2/documents.json?{q}", {})
                    for sc, tk in codes.items():
                        add(tk, parse_edinet(doc, sc))
                except Exception as e:  # noqa: BLE001
                    msg = redact(f"edinet {day} 실패 — {type(e).__name__}: {e}", secrets)
                    fails.append(msg)
                    log("  NG " + msg)
                day += dt.timedelta(days=1)
    return got, fails, skips


def iso_week_name(d: dt.date) -> str:
    y, w, _ = d.isocalendar()
    return f"headlines_{y}-W{w:02d}.csv"


def merge_write(path: Path, new_rows: list[dict]) -> tuple[int, int]:
    """같은 주 파일이 있으면 합친다((ticker, url)이 같으면 한 줄). 돌려주는 것: (전체 줄, 새로 늘어난 줄)."""
    old: list[dict] = []
    if path.exists():
        with open(path, encoding="utf-8-sig", newline="") as f:
            rd = csv.DictReader(f)
            if rd.fieldnames != OUT_COLS:
                raise SystemExit(f"{path}: 머리글이 기대와 다르다 — {rd.fieldnames} (기대 {OUT_COLS})")
            old = list(rd)
    seen = {(r["ticker"], r["url"]) for r in old}
    merged = list(old)
    added = 0
    for r in new_rows:
        key = (r["ticker"], r["url"])
        if key not in seen:
            seen.add(key)
            merged.append({c: r[c] for c in OUT_COLS})
            added += 1
    merged.sort(key=lambda r: (r["ticker"], r["date"], r["url"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUT_COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(merged)
    return len(merged), added


def main(argv: list[str] | None = None, get: Getter | None = None, throttle: Throttle | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sources", default="ops/ledgers/news_sources.csv")
    ap.add_argument("--out", default="ops/news")
    ap.add_argument("--as-of", default="", help="기준일 YYYY-MM-DD(비우면 오늘). 파일 이름의 ISO 주가 이 날짜로 정해진다")
    ap.add_argument("--days", type=int, default=7, help="기준일 포함 최근 며칠")
    ap.add_argument("--ticker", default="")
    ap.add_argument("--efts-fallback", action="store_true")
    a = ap.parse_args(argv)

    until = dt.date.fromisoformat(a.as_of) if a.as_of else dt.datetime.now(dt.UTC).date()
    since = until - dt.timedelta(days=a.days - 1)
    rows = load_sources(Path(a.sources))
    if a.ticker:
        rows = [r for r in rows if r["ticker"] == a.ticker]
        if not rows:
            print(f"{a.ticker}: 원천 표에 행이 없다", file=sys.stderr)
            return 2
    print(f"헤드라인 수집 — {since}~{until} · 원천 {len(rows)}줄 / 종목 {len({r['ticker'] for r in rows})}")
    got, fails, skips = collect(rows, since, until, get or http_get_json, throttle or Throttle(),
                                efts_fallback=a.efts_fallback)
    path = Path(a.out) / iso_week_name(until)
    total, added = merge_write(path, got)
    (Path(a.out) / LATEST_NAME).write_bytes(path.read_bytes())
    print(f"{path}: 전체 {total}줄 (이번에 새로 {added}줄) · 사본 {LATEST_NAME}")
    for s in skips:
        print("  -- " + s)
    if fails:
        print(f"실패 {len(fails)}건:")
        for f in fails:
            print("  NG " + f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
