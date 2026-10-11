"""`tools/collect_headlines.py` 시험 — 녹화된(형식을 맞춘) 응답으로만 돈다. 네트워크를 타지 않는다.

fixture(tests/fixtures/headlines/*.json)는 이 환경이 SEC·EDINET·DART에 닿지 못해 공개 문서의 응답 형식에 맞춰
손으로 적은 것이다(파일마다 `_fixture_note`). 실제 녹화본이 아니므로 Actions 첫 실행 뒤 실물과 대조해야 한다.
"""
from __future__ import annotations

import csv
import datetime as dt
import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / "tests" / "fixtures" / "headlines"
_spec = importlib.util.spec_from_file_location("collect_headlines", REPO / "tools" / "collect_headlines.py")
ch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ch)

SINCE, UNTIL = dt.date(2026, 9, 30), dt.date(2026, 10, 6)   # 화요일 기준 최근 7일
KEY = "SECRETKEY1234"


def fx(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


class FakeThrottle(ch.Throttle):
    def __init__(self):
        self.t = 0.0
        self.slept: list[float] = []
        super().__init__(clock=lambda: self.t, sleep=self._sleep)

    def _sleep(self, s):
        self.slept.append(s)
        self.t += s


def make_get(routes: dict, calls: list):
    def get(url, headers):
        calls.append((url, headers))
        for prefix, val in routes.items():
            if url.startswith(prefix):
                if isinstance(val, Exception):
                    raise val
                return val
        raise AssertionError(f"예상 못 한 URL {url}")
    return get


def row(t, kind, url, note=""):
    return {"ticker": t, "source_kind": kind, "url": url, "terms_note": note}


SEC_URL = "https://data.sec.gov/submissions/CIK0000320193.json"


def test_sec_8k_keeps_only_window_form_and_builds_title_and_link():
    got = ch.parse_sec_submissions(fx("sec_submissions_8k.json"), "0000320193", "8-K", SINCE, UNTIL)
    assert [(d, t) for d, _, t, _ in got] == [
        ("2026-10-06", "8-K · 2.02 Results of Operations and Financial Condition; 9.01 Financial Statements and Exhibits"),
        ("2026-10-05", "8-K/A · 5.02 Departure or Election of Directors or Officers"),
        ("2026-10-04", "8-K · 99.9"),   # 모르는 항목 번호는 번호만 — 이름을 지어내지 않는다
    ]
    assert got[0][3] == "https://www.sec.gov/Archives/edgar/data/320193/000032019326000101/aapl-20261006.htm"


def test_output_has_exactly_five_columns_and_no_body_fields(tmp_path):
    calls: list = []
    get = make_get({SEC_URL: fx("sec_submissions_8k.json")}, calls)
    rows, fails, skips = ch.collect([row("AAPL", "sec_8k", SEC_URL)], SINCE, UNTIL, get, FakeThrottle(), env={})
    assert not fails and not skips
    path = tmp_path / ch.iso_week_name(UNTIL)
    ch.merge_write(path, rows)
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        assert rd.fieldnames == ["ticker", "date", "source", "title", "url"]
        assert len(list(rd)) == 3


def test_sec_requests_declare_contact_and_are_spaced_under_10_per_second():
    calls: list = []
    urls = [f"https://data.sec.gov/submissions/CIK{n:010d}.json" for n in range(1, 6)]
    get = make_get({"https://data.sec.gov/": {"filings": {"recent": {}}}}, calls)
    th = FakeThrottle()
    ch.collect([row(f"T{i}", "sec_8k", u) for i, u in enumerate(urls)], SINCE, UNTIL, get, th, env={})
    assert all("@" in h["User-Agent"] for _, h in calls), "User-Agent에 연락처가 있어야 한다"
    assert len(calls) == 5
    # 요청 사이에 가짜 시계로 0.2초씩 — 5건이 1초 안에 10건 넘게 나가지 않는다
    assert sum(th.slept) == pytest.approx(0.2 * 4)


def test_6k_for_foreign_filer():
    calls: list = []
    url = "https://data.sec.gov/submissions/CIK0000067088.json"
    rows, fails, _ = ch.collect([row("MUFG", "sec_6k", url)], SINCE, UNTIL,
                                make_get({url: fx("sec_submissions_6k.json")}, calls), FakeThrottle(), env={})
    assert not fails and [r["title"] for r in rows] == ["6-K · Report of Foreign Issuer"]


def test_edinet_filters_sec_code_and_waits_61s_between_calls():
    calls: list = []
    th = FakeThrottle()
    r = row("MUFG", "edinet", "https://api.edinet-fsa.go.jp/api/v2/documents.json?secCode=83060")
    get = make_get({"https://api.edinet-fsa.go.jp/": fx("edinet_documents.json")}, calls)
    rows, fails, skips = ch.collect([r], dt.date(2026, 10, 4), dt.date(2026, 10, 6), get, th, env={"EDINET_API_KEY": KEY})
    assert not fails and not skips
    assert len(calls) == 3                                   # 3일 = 3번 호출
    assert th.slept == [61.0, 61.0]                          # 호출 사이 61초
    assert {x["title"] for x in rows} == {"臨時報告書"}       # 토요타(72030)·증권코드 없음은 제외
    assert rows[0]["url"] == "https://api.edinet-fsa.go.jp/api/v2/documents/S100AAAA"
    assert KEY not in rows[0]["url"]


def test_missing_keys_skip_without_failing_and_without_calling():
    calls: list = []
    rows = [row("MUFG", "edinet", "https://api.edinet-fsa.go.jp/api/v2/documents.json?secCode=83060"),
            row("005930", "dart", "https://opendart.fss.or.kr/api/list.json?corp_code=00126380")]
    got, fails, skips = ch.collect(rows, SINCE, UNTIL, make_get({}, calls), FakeThrottle(), env={})
    assert got == [] and fails == [] and calls == []
    assert len(skips) == 2 and any("EDINET_API_KEY" in x for x in skips) and any("DART_API_KEY" in x for x in skips)


def test_dart_parses_and_status_013_is_empty_not_error():
    calls: list = []
    r = row("005930", "dart", "https://opendart.fss.or.kr/api/list.json?corp_code=00126380")
    got, fails, _ = ch.collect([r], SINCE, UNTIL, make_get({"https://opendart.fss.or.kr/": fx("dart_list.json")}, calls),
                               FakeThrottle(), env={"DART_API_KEY": KEY})
    assert not fails
    assert got == [{"ticker": "005930", "date": "2026-10-05", "source": "dart",
                    "title": "주요사항보고서(자기주식취득결정)",
                    "url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261005000123"}]   # 제목 빈 줄은 버림
    got, fails, _ = ch.collect([r], SINCE, UNTIL, make_get({"https://opendart.fss.or.kr/": fx("dart_none.json")}, []),
                               FakeThrottle(), env={"DART_API_KEY": KEY})
    assert got == [] and fails == []


def test_failure_message_is_full_and_secret_is_redacted():
    r = row("005930", "dart", "https://opendart.fss.or.kr/api/list.json?corp_code=00126380")
    err = RuntimeError(f"HTTP 500 · https://opendart.fss.or.kr/api/list.json?crtfc_key={KEY}&corp_code=1 · 응답 앞부분: 'boom'")
    got, fails, _ = ch.collect([r], SINCE, UNTIL, make_get({"https://opendart.fss.or.kr/": err}, []),
                               FakeThrottle(), env={"DART_API_KEY": KEY}, log=lambda *_: None)
    assert got == [] and len(fails) == 1
    assert "HTTP 500" in fails[0] and "boom" in fails[0] and "corp_code=1" in fails[0]   # 전문
    assert KEY not in fails[0] and "crtfc_key=***" in fails[0]


def test_one_failing_ticker_does_not_stop_the_others():
    calls: list = []
    bad = "https://data.sec.gov/submissions/CIK0000000001.json"
    routes = {bad: RuntimeError("HTTP 503"), SEC_URL: fx("sec_submissions_8k.json")}
    rows, fails, _ = ch.collect([row("BAD", "sec_8k", bad), row("AAPL", "sec_8k", SEC_URL)], SINCE, UNTIL,
                                make_get(routes, calls), FakeThrottle(), env={}, log=lambda *_: None)
    assert len(rows) == 3 and len(fails) == 1 and fails[0].startswith("BAD sec_8k 실패")


def test_efts_is_only_a_fallback():
    bad_url = "https://data.sec.gov/submissions/CIK0000320193.json"
    routes = {bad_url: RuntimeError("HTTP 503"), "https://efts.sec.gov/": fx("efts_8k.json")}
    rows, fails, _ = ch.collect([row("AAPL", "sec_8k", bad_url)], SINCE, UNTIL, make_get(routes, []),
                                FakeThrottle(), env={}, efts_fallback=True, log=lambda *_: None)
    assert not fails and [r["title"] for r in rows] == [
        "8-K · 2.02 Results of Operations and Financial Condition; 9.01 Financial Statements and Exhibits"]
    # 꺼져 있으면 efts를 부르지 않고 실패로 센다
    calls: list = []
    _, fails, _ = ch.collect([row("AAPL", "sec_8k", bad_url)], SINCE, UNTIL, make_get(routes, calls),
                             FakeThrottle(), env={}, log=lambda *_: None)
    assert len(fails) == 1 and all("efts" not in u for u, _ in calls)


def test_merge_is_idempotent_and_dedupes_by_ticker_and_url(tmp_path):
    p = tmp_path / "headlines_2026-W41.csv"
    r = [{"ticker": "AAPL", "date": "2026-10-06", "source": "sec", "title": "t", "url": "u1"}]
    assert ch.merge_write(p, r) == (1, 1)
    assert ch.merge_write(p, r) == (1, 0)
    assert ch.merge_write(p, r + [{"ticker": "AAPL", "date": "2026-10-05", "source": "sec", "title": "t2", "url": "u2"}]) == (2, 1)


def test_week_name_is_iso_week():
    assert ch.iso_week_name(dt.date(2026, 10, 6)) == "headlines_2026-W41.csv"
    assert ch.iso_week_name(dt.date(2027, 1, 1)) == "headlines_2026-W53.csv"


def test_source_table_covers_the_22_core_tickers_and_is_well_formed():
    rows = ch.load_sources(REPO / "ops" / "ledgers" / "news_sources.csv")
    with open(REPO / "ops" / "ledgers" / "core_watch.csv", encoding="utf-8-sig", newline="") as f:
        core = [r["ticker"] for r in csv.DictReader(f)]
    assert len(core) == 22 and {r["ticker"] for r in rows} == set(core)
    members = {}
    with open(REPO / "ops" / "ledgers" / "universe_members.csv", encoding="utf-8-sig", newline="") as f:
        members = {r["ticker"]: r["cik"] for r in csv.DictReader(f)}
    for r in rows:
        assert r["terms_note"], f"{r['ticker']} 약관메모가 비었다"
        if r["source_kind"].startswith("sec_"):
            assert r["url"] == f"https://data.sec.gov/submissions/CIK{members[r['ticker']]}.json"   # 0층 명단의 CIK와 같다
    assert {r["ticker"] for r in rows if r["source_kind"] == "sec_6k"} == {"MUFG"}   # 외국민간발행인만 6-K


def test_main_writes_week_file_and_exit_codes(tmp_path):
    src = tmp_path / "s.csv"
    src.write_text("ticker,source_kind,url,terms_note\nAAPL,sec_8k," + SEC_URL + ",n\n", encoding="utf-8")
    get = make_get({SEC_URL: fx("sec_submissions_8k.json")}, [])
    assert ch.main(["--sources", str(src), "--out", str(tmp_path / "o"), "--as-of", "2026-10-06"], get=get,
                   throttle=FakeThrottle()) == 0
    week = tmp_path / "o" / "headlines_2026-W41.csv"
    assert week.exists()
    assert (tmp_path / "o" / ch.LATEST_NAME).read_bytes() == week.read_bytes(), "latest는 방금 쓴 주 파일과 같다"
    bad = make_get({SEC_URL: RuntimeError("HTTP 503")}, [])
    assert ch.main(["--sources", str(src), "--out", str(tmp_path / "o2"), "--as-of", "2026-10-06"], get=bad,
                   throttle=FakeThrottle()) == 1


def test_workflow_follows_collect_ir_and_keeps_keys_in_secrets():
    import yaml

    wf = yaml.safe_load((REPO / ".github" / "workflows" / "collect-headlines.yml").read_text(encoding="utf-8"))
    ir = yaml.safe_load((REPO / ".github" / "workflows" / "collect-ir.yml").read_text(encoding="utf-8"))
    on = wf[True]
    assert on["workflow_run"]["workflows"] == [ir["name"]], "collect-ir의 이름과 맞아야 화요일 그 뒤에 돈다"
    assert "schedule" in ir[True], "collect-ir이 예약 실행이어야 이 워크플로가 따라 돈다"
    steps = wf["jobs"]["run"]["steps"]
    collect = next(s for s in steps if s.get("id") == "collect")
    assert collect["env"]["EDINET_API_KEY"] == "${{ secrets.EDINET_API_KEY }}"
    assert collect["env"]["DART_API_KEY"] == "${{ secrets.DART_API_KEY }}"
    commit = next(s for s in steps if s.get("name") == "레포에 커밋")
    assert "always()" in commit["if"], "일부 원천이 실패해도 성공한 줄은 남긴다"
    assert "git add -A ops/news" in commit["run"] and "git push" in commit["run"]
    text = (REPO / ".github" / "workflows" / "collect-headlines.yml").read_text(encoding="utf-8")
    assert "git push origin main" not in text and "--force" not in text
