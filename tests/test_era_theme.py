"""테마 「시대의 주식」 — tools/era_theme.py · 웹 한 장 · 자기진단 연결 (2026-11-27)."""

from __future__ import annotations

import csv
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import build_web_dash as bw
import decision_inbox as inbox
import era_theme as et
import self_diagnosis as sd

DAY = date(2026, 11, 27)


def test_self_test_passes() -> None:
    assert et.self_test() == 0


def test_real_ledger_passes_check_and_matches_slide_counts() -> None:
    slides = et.load_slides(REPO)
    ledger = et.read_rows(REPO / et.LEDGER)
    assert et.check_ledger(ledger, slides, et.system_status(REPO)) == []
    per = {}
    for r in ledger:
        per[r["group"]] = per.get(r["group"], 0) + 1
    # 장표에서 센 묶음별 기업 수 — 명단을 고치면 이 숫자도 사람이 장표와 다시 맞춘다
    assert per == {"빅테크·메모리": 14, "피지컬 AI": 5, "전력기기": 11, "원전": 9, "AIDC 건설": 9, "ESS": 9, "반도체 기판": 10}
    assert {r["written_by"] for r in ledger} == {"세션"}


def test_ledger_keeps_crlf_and_bom() -> None:
    raw = (REPO / et.LEDGER).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")


def test_run_on_repo_does_not_write_when_asked_and_counts_add_up() -> None:
    rows, doc = et.run(REPO, DAY, write=False)
    s = doc["요약"]
    assert s["등재"] == len(rows) == sum(s["상태별"].values())
    assert s["시스템등록"] == s["등재"] - s["상태별"][et.ST_NONE]
    assert s["이익측정"] == s["이익일치"] + s["이익불일치"] <= s["시스템등록"]      # 미등록 종목은 실측하지 않는다
    assert s["환원측정"] == s["환원일치"] + s["환원불일치"]
    for r in rows:
        if r["시스템상태"] == et.ST_NONE:
            assert r["이익대조"] == r["환원대조"] == et.UNMEASURED and r["티커근거"] == et.BASIS_MEMORY
    assert sum(g["등재"] for g in doc["묶음"]) == s["등재"]


def test_proposals_fit_inbox_rules() -> None:
    assert et.PROPOSAL_MAX == inbox.PROPOSAL_MAX and et.SOURCE == sd.SOURCE and et.PROPOSAL_HEAD == sd.THEME_HEAD
    _, doc = et.run(REPO, DAY, write=False)
    for p in doc["제안"]:
        assert p["proposal"].startswith(et.PROPOSAL_HEAD) and len(p["proposal"]) <= inbox.PROPOSAL_MAX
        assert (REPO / p["evidence_path"]).is_file(), "근거 경로는 커밋된 산출물이어야 결정함 검사를 넘는다"


def test_long_unregistered_list_is_shortened_not_cut(tmp_path: Path) -> None:
    et.make_fixture(tmp_path)
    led = et.read_rows(tmp_path / et.LEDGER)
    extra = [dict(led[2], name_ko=f"아주긴이름의바깥회사{i:02d}", ticker=f"9{i:05d}") for i in range(30)]
    et.write_csv(tmp_path / et.LEDGER, et.LEDGER_COLS, led + extra)
    _, doc = et.run(tmp_path, DAY, write=False)
    text = doc["제안"][0]["proposal"]
    assert len(text) <= et.PROPOSAL_MAX and " 외 " in text and text.endswith("기각")


def test_web_build_adds_one_page_and_no_tab(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    bw.build(REPO, out, DAY, datetime(2026, 11, 27, 3, 0, tzinfo=UTC))
    assert [k for k, _ in bw.TABS] == ["today", "overview", "queue", "stocks", "ops"]      # 탭은 그대로
    page = (out / "era.html").read_text(encoding="utf-8")
    index = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="era-link"' in index
    # 개요 탭 맨 위에도 링크 한 줄 — 개요 패널 안, 첫 제목(입력 신선도)보다 앞
    overview = index[index.index('id="panel-overview"'):index.index('id="panel-queue"')]
    assert overview.count('id="era-banner"') == 1 and 'href="era.html"' in overview
    assert overview.index('id="era-banner"') < overview.index("<h2>")
    n = len(et.read_rows(REPO / et.OUT_CSV))
    assert page.count("<circle") == n and page.count('data-era-group="') == 7
    assert f'data-era="등재">{n}<' in page
    assert bw.forbidden_findings({"era.html": page}) == []


def test_web_build_without_theme_outputs_has_no_page_or_link(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    bw.make_fixture(root, DAY)
    out = tmp_path / "dist"
    bw.build(root, out, DAY, datetime(2026, 11, 27, 3, 0, tzinfo=UTC))
    assert not (out / "era.html").exists()
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "era-link" not in index and "era-banner" not in index


def test_self_diagnosis_asks_each_theme_proposal_only_once(tmp_path: Path) -> None:
    (tmp_path / "ops/ledgers").mkdir(parents=True)
    theme = {"요약": {}, "제안": [{"ticker": "", "proposal": f"{et.PROPOSAL_HEAD} 가", "evidence_path": et.OUT_CSV},
                               {"ticker": "AAA", "proposal": f"{et.PROPOSAL_HEAD} 나", "evidence_path": et.OUT_CSV}]}
    first = sd.theme_proposals(tmp_path, DAY, theme)
    assert [r["proposal"] for r in first] == [f"{et.PROPOSAL_HEAD} 가", f"{et.PROPOSAL_HEAD} 나"]
    assert {r["source"] for r in first} == {et.SOURCE} and {r["kind"] for r in first} == {"확인요청"}
    inbox.merge_proposed(tmp_path / "ops/ledgers/decision_inbox_proposed_20261127.csv", first[:1])
    again = sd.theme_proposals(tmp_path, date(2026, 12, 4), theme)
    assert [r["proposal"] for r in again] == [f"{et.PROPOSAL_HEAD} 나"]
    assert sd.theme_proposals(tmp_path, DAY, {"미측정": "없음"}) == []


def test_self_diagnosis_report_has_theme_section() -> None:
    _, text = sd.run(REPO, DAY, dry_run=True)
    assert "## ⑦ 테마 「시대의 주식」" in text
    doc = json.loads((REPO / et.OUT_JSON).read_text(encoding="utf-8"))
    assert f"장표 등재 {doc['요약']['등재']}" in text


def test_history_has_one_row_per_run_date() -> None:
    with open(REPO / et.OUT_HIST, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    dates = [r["run_date"] for r in rows]
    assert dates == sorted(set(dates)) and list(rows[0].keys()) == et.HIST_COLS
