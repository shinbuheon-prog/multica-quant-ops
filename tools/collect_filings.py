#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""공시 접수일 레지스트리 수집 — SEC EDGAR 제출 인덱스에서.

왜 있나 (2026-09-18)
--------------------
파이프라인 1층은 재무 숫자마다 **그 숫자가 언제 알려졌는지**(known_date)를 붙인다. 그게
없으면 백테스트가 룩어헤드 편향에 그대로 오염된다. 그 근거가 `filings/*.txt`(정기보고서의
접수일 레지스트리)인데, 컨테이너 초기화로 사라졌다. 없으면 1층이 known_date를 하나도 못
붙이고(실측 0/688행), 그 상태로는 아래 층이 전부 의미가 없다.

SEC 제출 인덱스는 무료·공개라 다시 받을 수 있다. 이 스크립트가 그 한 번을 한다.

어디서 도는가
-------------
**GitHub Actions에서만 돈다.** Cowork 컨테이너와 데스크톱 작업공간은 둘 다 data.sec.gov가
프록시에서 403으로 막힌다(2026-09-18 실측). 가격 백필과 같은 사정이다.

무엇을 받나
-----------
종목별 `https://data.sec.gov/submissions/CIK##########.json` 의 `filings.recent` 에서
정기보고서만 고른다(10-K·10-Q·20-F·40-F 및 각 /A). 1층이 원제출본과 정정신고(/A)를
구분해 **처음 알려진 날**을 고르므로 /A도 같이 담되 양식을 그대로 적는다.
6-K는 뺀다 — 이유는 아래 PERIODIC 주석에 있다.

`recent` 는 최근 약 1,000건이다. 정기보고서는 연 4~8건이라 우리 관심 구간(2~4년)에는
충분하지만, 종목당 건수가 비정상적으로 적으면 그 사실을 보고한다 — 조용히 넘기지 않는다.

출력
----
`ops/filings/filings.txt` 한 파일. 형식은 1층 파서가 읽는 그대로다:

    ticker|form|reportDate|filingDate|accession

1층은 파일 이름이 아니라 **줄 안의 티커**를 쓰므로 한 파일로 충분하다.
reportDate가 빈 줄(6-K가 흔히 그렇다)은 애초에 적지 않는다 — 1층에서 파싱 실패로 잡히느니
여기서 세지 않는 편이 정직하다.

실행
----
    python3 tools/collect_filings.py --self-test     # 네트워크 없이 로직만
    python3 tools/collect_filings.py --limit 3       # 3종목만
    python3 tools/collect_filings.py                 # 본 실행
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

HEADER = "# ticker|form|reportDate|filingDate|accession   (SEC EDGAR submissions)"
# ★ 2026-09-18 실측 — 6-K는 넣지 않는다.
#   처음엔 CCJ·MUFG의 분기 실적이 6-K로 furnish된다는 이유로 넣었는데, 6-K의 reportDate는
#   회계기간말이 아니라 **사건 발생일**이다. 그래서 1층 검사가 무더기로 깨졌다:
#   접수일이 기간말보다 앞선 행 4건, 접수일 == 기간말(지연 0일 = 룩어헤드) 978건.
#   빼고 나니 2,064줄 · 69종목으로 **종목 수는 그대로**이고 두 검사 모두 0이 됐다
#   (6-K만 있던 종목은 하나도 없었다). CCJ·MUFG의 연차 자료는 40-F·20-F로 들어온다.
PERIODIC = {"10-K", "10-Q", "20-F", "40-F"}
UA = "multica-quant-ops filing-date registry (shin.buheon@classmethod.jp)"

# (cik10) -> submissions JSON. 시험은 가짜를 주입해 네트워크를 타지 않는다.
Fetcher = Callable[[str], dict]


def decode_body(raw: bytes, content_encoding: str | None = None) -> str:
    """응답 본문을 문자열로. 압축돼 와도 읽는다.

    ★ 2026-09-18 실측 — 요청 헤더에 `Accept-Encoding: gzip`을 넣었더니 SEC가 압축해 보냈고,
      urllib은 그것을 풀어 주지 않아 `UnicodeDecodeError: byte 0x8b in position 1`로 죽었다
      (0x1f 0x8b가 gzip 매직이다). 헤더를 뺐고, 그래도 압축이 오면 여기서 푼다.
    """
    if (content_encoding or "").lower() == "gzip" or raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8")


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(decode_body(resp.read(), resp.headers.get("Content-Encoding")))


def sec_fetcher(cik10: str) -> dict:
    return _get_json(f"https://data.sec.gov/submissions/CIK{cik10}.json")


def older_pages(doc: dict) -> list[str]:
    """`filings.files`에 실린 과거분 페이지 이름들 (오래된 것부터 나중에 받는다).

    ★ 2026-09-18 실측 — `filings.recent`는 최근 약 1,000건만 담는다. JPM처럼 서류를 많이
      내는 회사는 **10-Q가 그 창 밖으로 밀려난다.** 실제로 JPM은 4건(2025-09-30 이후)만
      잡혀 2024-03~2025-06의 6개 분기가 공시일을 못 받았다. XOM·CCJ·MUFG도 같은 상태였다.
      SEC가 그 과거분을 별도 JSON으로 쪼개 두므로 필요한 종목만 더 받는다.
    """
    files = (doc.get("filings") or {}).get("files") or []
    return [f["name"] for f in files if f.get("name")]


def is_periodic(form: str) -> bool:
    """10-K, 10-Q/A 처럼 /A가 붙은 것도 정기보고서로 본다."""
    return form.split("/")[0].strip().upper() in PERIODIC


def rows_from(ticker: str, doc: dict) -> list[str]:
    """submissions JSON → 파이프 구분 줄 목록. reportDate가 없는 건은 버린다."""
    recent = (doc.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    reports = recent.get("reportDate") or []
    fileds = recent.get("filingDate") or []
    accns = recent.get("accessionNumber") or []
    out: list[str] = []
    for i, form in enumerate(forms):
        if not is_periodic(form):
            continue
        rd = (reports[i] if i < len(reports) else "") or ""
        fd = (fileds[i] if i < len(fileds) else "") or ""
        an = (accns[i] if i < len(accns) else "") or ""
        if len(rd) != 10 or len(fd) != 10 or not an:
            continue  # 기간말이 없는 6-K 등 — 세지 않는다
        out.append(f"{ticker}|{form}|{rd}|{fd}|{an}")
    return sorted(set(out))


def read_universe(path: Path) -> list[tuple[str, str]]:
    """(ticker, cik10). cik가 비었으면 건너뛰고 호출부가 보고한다."""
    out: list[tuple[str, str]] = []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            cik = (r.get("cik") or "").strip()
            if cik:
                out.append((r["ticker"].strip(), cik.zfill(10)))
    return out


def self_test() -> int:
    ok = ng = 0

    def check(name: str, got: object, want: object) -> None:
        nonlocal ok, ng
        good = got == want
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({got!r} vs {want!r})"))
        ok += good
        ng += not good

    check("10-K는 정기보고서", is_periodic("10-K"), True)
    check("10-Q/A도 정기보고서", is_periodic("10-Q/A"), True)
    check("20-F·40-F도 포함", [is_periodic(f) for f in ("20-F", "40-F")], [True] * 2)
    check("8-K는 아니다", is_periodic("8-K"), False)
    check("S-1은 아니다", is_periodic("S-1"), False)
    # 2026-09-18 실패에서 나온 검사 — 6-K를 넣었더니 1층이 룩어헤드 978건으로 깨졌다.
    check("6-K는 아니다 (reportDate가 기간말이 아니라 사건일)", is_periodic("6-K"), False)
    check("6-K/A도 아니다", is_periodic("6-K/A"), False)

    doc = {"filings": {"recent": {
        "form":            ["10-Q", "8-K", "10-Q/A", "6-K",         "10-K"],
        "reportDate":      ["2026-06-30", "2026-07-02", "2026-03-31", "2026-08-01", "2025-12-31"],
        "filingDate":      ["2026-07-24", "2026-07-02", "2026-05-02", "2026-08-01", "2026-02-14"],
        "accessionNumber": ["a-1", "a-2", "a-3", "a-4", "a-5"],
    }}}
    got = rows_from("TEST", doc)
    check("정기보고서만 3건 남는다 (8-K·6-K 제외)", len(got), 3)
    check("6-K는 기간말이 있어도 빠진다", any("6-K" in r for r in got), False)
    check("형식이 파이프 5칸", got[0].count("|"), 4)
    check("정정신고도 담긴다(1층이 원제출본을 고르므로)",
          any("10-Q/A" in r for r in got), True)
    check("빈 응답은 빈 목록", rows_from("X", {}), [])
    # 2026-09-18 실패에서 나온 검사 — JPM이 recent 창 밖으로 밀려 6개 분기를 잃었다.
    check("과거분 페이지 이름을 읽는다",
          older_pages({"filings": {"files": [{"name": "CIK0000019617-submissions-001.json"}]}}),
          ["CIK0000019617-submissions-001.json"])
    check("과거분이 없으면 빈 목록", older_pages({"filings": {}}), [])
    check("중복 줄은 하나로", len(rows_from("TEST", doc)), len(set(rows_from("TEST", doc))))

    # 2026-09-18 실패에서 나온 검사 — 압축 응답을 못 읽어 전 종목이 죽었다.
    plain = b'{"a": 1}'
    check("압축 안 된 본문을 그대로 읽는다", decode_body(plain), '{"a": 1}')
    check("gzip 본문을 푼다 (헤더 없이 매직만으로)", decode_body(gzip.compress(plain)), '{"a": 1}')
    check("gzip 본문을 푼다 (Content-Encoding 헤더로)",
          decode_body(gzip.compress(plain), "gzip"), '{"a": 1}')
    check("푼 본문이 JSON으로 파싱된다", json.loads(decode_body(gzip.compress(plain))), {"a": 1})
    print(f"\n  OK {ok} · NG {ng}")
    return 1 if ng else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--universe", default="ops/fundamentals/universe.csv")
    ap.add_argument("--output", default="ops/filings/filings.txt")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=0.15, help="SEC 권장 10req/s 이하")
    ap.add_argument("--since", default="2023-01-01",
                    help="이 기간말까지 덮이도록 과거분 페이지를 더 받는다 (서류 많은 회사 대비)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()

    uni_path = Path(args.universe)
    if not uni_path.exists():
        print(f"유니버스 파일이 없습니다: {uni_path}")
        return 1
    pairs = read_universe(uni_path)
    if args.limit:
        pairs = pairs[: args.limit]
    print(f"대상 {len(pairs)}종목 (universe.csv의 cik 기준)\n")

    lines: list[str] = []
    failed: list[tuple[str, str]] = []
    thin: list[str] = []
    for i, (ticker, cik10) in enumerate(pairs, 1):
        try:
            doc = sec_fetcher(cik10)
        except Exception as exc:
            failed.append((ticker, f"{type(exc).__name__}: {exc}"[:110]))
            print(f"  [{i:>3}/{len(pairs)}] {ticker:<8} 실패 — 건너뜀")
            continue
        got = rows_from(ticker, doc)
        # recent 창이 목표 구간을 못 덮으면 과거분 페이지를 더 받는다(서류 많은 회사 대비).
        pages = 0
        while got and min(r.split("|")[2] for r in got) > args.since:
            names = older_pages(doc)
            if pages >= len(names):
                break
            try:
                extra = _get_json(f"https://data.sec.gov/submissions/{names[pages]}")
            except Exception:
                break
            pages += 1
            got = sorted(set(got) | set(rows_from(ticker, {"filings": {"recent": extra}})))
            time.sleep(args.sleep)
        lines.extend(got)
        if len(got) < 4:
            thin.append(f"{ticker}({len(got)})")
        span = f"{min(r.split('|')[2] for r in got)}~{max(r.split('|')[2] for r in got)}" if got else "—"
        print(f"  [{i:>3}/{len(pairs)}] {ticker:<8} {len(got):>4}건 {span}"
              + (f" (과거분 {pages}쪽 추가)" if pages else ""))
        time.sleep(args.sleep)

    print(f"\n합계 {len(lines)}건 · 종목 {len({l.split('|')[0] for l in lines})} · 실패 {len(failed)}종목")
    if thin:
        print(f"정기보고서가 4건 미만인 종목({len(thin)}): {' '.join(thin)}")
    for t, why in failed:
        print(f"  실패 {t}: {why}")

    if args.dry_run:
        print("\n--dry-run 이므로 파일을 쓰지 않았습니다.")
        return 0
    if not lines:
        print("\n받은 것이 없어 파일을 쓰지 않습니다.")
        return 1
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(HEADER + "\n" + "\n".join(sorted(lines)) + "\n", encoding="utf-8")
    print(f"\n{out} 에 {len(lines)}줄을 썼습니다.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
