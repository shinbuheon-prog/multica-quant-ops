"""`tools/street_check.py`(월가 스냅샷 검사·요약)와 레포의 실제 HOOD 스냅샷을 검사한다.

★ 왜 (2026-09-29)
  웹 세션은 SEC·Yahoo에 못 닿고 검색 요약(2차 매체)만 본다. 그 값이 「사실」로 굳지 않게 스냅샷 한 행마다
  출처 URL · 날짜 · 등급 · 확인 매체 수를 강제한다. 여기서는 도구의 규칙과, 실제 표가 그 규칙을 지키는지를 본다.

  ① 도구 자체검사 통과  ② 실제 HOOD 표가 모양 검사를 통과  ③ 「사용자 제공」 행은 확인 전까지 미확인
  ④ `repo:` 출처는 실제로 있는 파일을 가리킨다  ⑤ 목표가 통화는 USD  ⑥ 요약은 「확인」 ⊆ 「단일출처 포함」이고 미확인은 안 센다
  ⑦ 모양이 깨지면 명령줄이 종료코드 1  ⑧ 표는 UTF-8(BOM) · LF(CSV는 원문 유지 규칙)
"""

import csv
import datetime as dt
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "street_check.py"
SNAPSHOT = REPO / "ops" / "analysis" / "street" / "HOOD_20260929.csv"

_spec = importlib.util.spec_from_file_location("street_check", TOOL)
assert _spec and _spec.loader
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)

TODAY = dt.date(2026, 9, 29)
IR_SOURCE = re.compile(r"^ops/ir/(?P<ticker>[A-Z0-9.]+)/(?P<filed>\d{4}-\d{2}-\d{2})_[A-Za-z0-9-]+\.txt\.gz$")


def _row(**kw: str) -> dict[str, str]:
    base = dict(ticker="T", collected_on="2026-09-29", kind="목표가", source_name="A사", item_date="2026-09-01",
                item="목표가 상향", value="100", unit="USD", prior_value="90", source_url="https://example.com/a",
                source_grade="B", confirmed_by="2", note="")
    base.update(kw)
    return base


def _write(path: Path, rows: list[dict[str, str]], header: list[str] | None = None) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header or sc.COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def test_tool_self_test_passes(capsys: pytest.CaptureFixture[str]) -> None:
    sc.OK = sc.NG = 0
    assert sc.self_test() is True
    assert "NG 0" in capsys.readouterr().out


def test_real_snapshot_passes_shape_check() -> None:
    header, rows = sc.load(SNAPSHOT)
    assert rows, "스냅샷이 비어 있다"
    assert sc.validate(header, rows, dt.date.today()) == []
    assert {r["ticker"] for r in rows} == {"HOOD"}


def test_user_supplied_rows_stay_unconfirmed_until_checked() -> None:
    _, rows = sc.load(SNAPSHOT)
    user_rows = [r for r in rows if r["source_name"].startswith("사용자 제공")]
    assert user_rows, "사용자 제공 행이 있어야 이 규칙을 시험할 수 있다"
    for r in user_rows:
        assert r["source_grade"] == "미확인" and r["confirmed_by"] == "0", r["item"]


def test_repo_sources_point_at_existing_files() -> None:
    _, rows = sc.load(SNAPSHOT)
    repo_rows = [r for r in rows if r["source_url"].startswith("repo:")]
    assert repo_rows
    live = 0
    for r in repo_rows:
        rel = r["source_url"][len("repo:"):]
        if (REPO / rel).exists():
            live += 1
            continue
        # ops/ir은 매주 종류별 최신 원문으로 교체된다(공시 수집 워크플로). 이 스냅샷은 2026-09-29의 기록이라
        # 그날 읽은 원문이 교체돼 없을 수 있다 — 기록을 고치지 않고, 「교체된 원문을 바르게 가리키는가」만 본다:
        # 같은 종목 폴더가 지금도 있고 · 이름이 수집 규칙(<공시일>_<종류>.txt.gz)이고 · 공시일이 수집일보다 늦지 않다.
        mo = IR_SOURCE.match(rel)
        assert mo, f"없는 파일인데 교체되는 원문 폴더도 아니다: {r['source_url']}"
        assert mo["ticker"] == r["ticker"] and (REPO / "ops" / "ir" / mo["ticker"]).is_dir(), r["source_url"]
        assert mo["filed"] <= r["collected_on"], r["source_url"]
    assert live, "살아 있는 repo: 출처가 하나도 없으면 이 검사는 빈 통과다"


def test_primary_document_rows_cite_a_real_filing() -> None:
    """등급 A는 1차 문서다 — 실제 있는 원문 파일이어야 한다(레포 밖 URL로 A를 주장하지 않는다)."""
    _, rows = sc.load(SNAPSHOT)
    a_rows = [r for r in rows if r["source_grade"] == "A"]
    assert a_rows
    for r in a_rows:
        assert r["source_url"].startswith("repo:ops/ir/"), r["source_url"]


def test_price_targets_are_usd() -> None:
    _, rows = sc.load(SNAPSHOT)
    for r in rows:
        if r["kind"] == "목표가" and r["source_grade"] != "미확인":
            assert r["unit"] == "USD"


def test_summary_confirmed_is_subset_and_skips_unconfirmed() -> None:
    _, rows = sc.load(SNAPSHOT)
    s = sc.summarize(rows, 119.40, 64.0, 88.8)
    conf, allv = s["확인만"], s["단일출처 포함"]
    assert conf and allv
    assert set(conf["기관"]) <= set(allv["기관"])
    assert conf["최저"] <= conf["중앙값"] <= conf["최고"]
    unconfirmed = {r["source_name"] for r in rows if r["kind"] == "목표가" and r["source_grade"] == "미확인"}
    assert not (unconfirmed & set(allv["기관"]))
    assert conf["중앙값_함의성장%"] is None or conf["중앙값_함의성장%"] > 0


def test_summary_keeps_latest_row_per_firm() -> None:
    rows = [_row(source_name="X", value="100", item_date="2026-08-01"), _row(source_name="X", value="120", item_date="2026-09-10")]
    assert sc.summarize(rows, 110.0)["확인만"]["중앙값"] == 120.0


@pytest.mark.parametrize("change,fragment", [
    ({"collected_on": "2026-09-30"}, "미래"),
    ({"item_date": "2026-09-30"}, "collected_on"),
    ({"source_url": "example.com/a"}, "source_url"),
    ({"source_grade": "S"}, "어휘 밖"),
    ({"kind": "소문"}, "어휘 밖"),
    ({"value": "많이"}, "숫자"),
    ({"unit": "JPY"}, "USD"),
    ({"source_grade": "미확인", "confirmed_by": "1"}, "0이어야"),
    ({"confirmed_by": "0"}, "확인 매체가 0"),
])
def test_validate_rejects_bad_rows(change: dict[str, str], fragment: str) -> None:
    problems = sc.validate(sc.COLUMNS, [_row(**change)], TODAY)
    assert any(fragment in p for p in problems), problems


def test_validate_rejects_wrong_header() -> None:
    assert sc.validate(sc.COLUMNS[:-1], [], TODAY)


def test_status_rules() -> None:
    assert sc.status(_row(source_grade="B", confirmed_by="2")) == "확인"
    assert sc.status(_row(source_grade="B", confirmed_by="1")) == "단일출처"
    assert sc.status(_row(source_grade="A", confirmed_by="1")) == "확인"
    assert sc.status(_row(source_grade="미확인", confirmed_by="0")) == "미확인"


def test_model_matches_report_appendix() -> None:
    """보고서 부록의 이익 기반 모형과 같은 값이어야 한다(Base $64.0, 현재가 역산 25.6%)."""
    assert round(sc.value_per_share(sc.NI0, 0.14, 0.10, 20), 1) == 64.0
    g = sc.implied_growth(119.40)
    assert g is not None and round(g * 100, 1) == 25.6
    assert sc.implied_growth(1e9) is None


def test_cli_check_exit_codes(tmp_path: Path) -> None:
    good = tmp_path / "good.csv"
    bad = tmp_path / "bad.csv"
    _write(good, [_row()])
    _write(bad, [_row(source_url="")])
    ok = subprocess.run([sys.executable, str(TOOL), "--check", str(good)], capture_output=True, text=True, encoding="utf-8")
    ng = subprocess.run([sys.executable, str(TOOL), "--check", str(bad)], capture_output=True, text=True, encoding="utf-8")
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert ng.returncode == 1 and "source_url" in ng.stdout


def test_snapshot_is_bom_and_lf_only() -> None:
    raw = SNAPSHOT.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in raw
