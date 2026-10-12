"""9s층 기준선 · 9g층 레포 거울 입력 — 레포만으로 세운 작업 공간에서 조용히 비지 않는가 (2026-10-12).

★ 왜
  · s9s_doc_guard: 대장에 없는 실종 문서가 하나라도 있으면 남아 있는 문서(README·온톨로지)의 기준선까지
    못 썼다. CI처럼 doc_baseline.json이 없는 새 작업 공간에서는 기준선이 끝내 비어 가드가 아무것도
    지키지 않았고, 같은 원인을 NG 2건으로 셌다.
  · s9g_ticker_detail: light_valuation.json · watchlist_researched_manifest.json은 레포 ops/ledgers/에 있고
    bootstrap이 작업 공간 바로 아래로 펴는데, 9g는 detail_inputs/ · pipeline/out/만 봐서 채점 종목이
    전부 valuation=unavailable로 비었다. 같은 층의 OII·CRCL 검사는 chk에 튜플을 넘겨 늘 통과했다.

★ 어떻게
  층은 BASE='/home/claude'를 박고 있다. 층 파일을 임시 폴더에 복사하면서 그 경로만 임시 폴더로 바꿔 돌린다.
  고친 것을 되돌리면 각 시험이 깨진다(아래 주석).
"""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PIPE = REPO / "fundamentals_pipeline"


def _layer(tmp: Path, name: str) -> Path:
    base = tmp / "ws"
    (base / "pipeline" / "out").mkdir(parents=True, exist_ok=True)
    src = (PIPE / name).read_text(encoding="utf-8").replace("/home/claude", str(base))
    (base / name).write_text(src, encoding="utf-8")
    return base


def _run(base: Path, name: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, name], cwd=base, capture_output=True, text=True,
                          check=False)


# ───────────────────────────── 9s
def _docs(base: Path) -> None:
    (base / "README.md").write_text("# r\n## a\n## b\n", encoding="utf-8")
    (base / "온톨로지.md").write_text("# o\n## a\n### b\n## c\n", encoding="utf-8")


def test_s9s_writes_baseline_for_present_docs_despite_unknown_missing(tmp_path: Path) -> None:
    base = _layer(tmp_path, "s9s_doc_guard.py")
    _docs(base)   # 나머지 4개 문서는 없고 doc_lost.json도 없다 — 미지 실종
    r = _run(base, "s9s_doc_guard.py")
    assert r.returncode == 1, r.stdout              # 미지 실종은 여전히 실패다(면제하지 않는다)
    assert "OK 3 · NG 1" in r.stdout, r.stdout      # 되돌리면 「OK 2 · NG 2」 — 기준선이 비어서
    bl = json.loads((base / "doc_baseline.json").read_text(encoding="utf-8"))
    assert sorted(bl) == ["README.md", "온톨로지.md"]


def test_s9s_keeps_old_entry_and_never_lowers(tmp_path: Path) -> None:
    base = _layer(tmp_path, "s9s_doc_guard.py")
    _docs(base)
    old = {"자동감지_구조설계.md": {"bytes": 9999, "sections": 9, "lines": 99},
           "README.md": {"bytes": 1, "sections": 1, "lines": 1}}
    (base / "doc_baseline.json").write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    _run(base, "s9s_doc_guard.py")
    bl = json.loads((base / "doc_baseline.json").read_text(encoding="utf-8"))
    assert bl["자동감지_구조설계.md"] == old["자동감지_구조설계.md"]   # 없는 문서의 옛 기준선은 그대로
    assert bl["README.md"]["sections"] == 2                          # 늘어난 것만 올린다


def test_s9s_does_not_write_when_a_doc_shrank(tmp_path: Path) -> None:
    base = _layer(tmp_path, "s9s_doc_guard.py")
    _docs(base)
    old = {"README.md": {"bytes": 10, "sections": 5, "lines": 3}}
    (base / "doc_baseline.json").write_text(json.dumps(old), encoding="utf-8")
    r = _run(base, "s9s_doc_guard.py")
    assert r.returncode == 1
    assert json.loads((base / "doc_baseline.json").read_text(encoding="utf-8")) == old


# ───────────────────────────── 9g
def _csv(p: Path, header: list[str], rows: list[list[str]]) -> None:
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _s9g_inputs(base: Path, light: dict[str, dict[str, object]]) -> None:
    names = ["OII", "CRCL", "AAA", "HOLD"]
    _csv(base / "universe_members.csv", ["ticker"], [[t] for t in names])
    _csv(base / "sheet_export.csv", ["티커", "종목명"], [[t, t] for t in names])
    (base / "unscored_reasons.json").write_text(json.dumps({"종목": {"HOLD": {}}}), encoding="utf-8")
    # 레포 ops/ledgers/의 거울이 bootstrap으로 펴진 자리 — detail_inputs/ · pipeline/out/ 에는 없다
    (base / "light_valuation.json").write_text(json.dumps({"tickers": light}), encoding="utf-8")


def _detail(base: Path) -> dict[str, dict[str, object]]:
    return json.loads((base / "pipeline" / "out" / "ticker_detail.json").read_text(encoding="utf-8"))["tickers"]


def test_s9g_reads_light_valuation_from_flattened_ledger(tmp_path: Path) -> None:
    base = _layer(tmp_path, "s9g_ticker_detail.py")
    none = {"fair_value": None, "upside_pct": None, "reason": "입력 없음"}
    _s9g_inputs(base, {"OII": none, "CRCL": none, "AAA": {"fair_value": 10.0, "upside_pct": 5.0}})
    r = _run(base, "s9g_ticker_detail.py")
    d = _detail(base)
    assert d["AAA"]["valuation"]["method"] == "graham_formula"     # 되돌리면 unavailable
    assert d["AAA"]["valuation"]["fair_value"] == 10.0
    assert d["HOLD"]["valuation"]["method"] == "unavailable"
    assert "  OK valuation이 unavailable인 종목은 정확히 채점 보류 종목이다" in r.stdout, r.stdout
    assert "  OK OII·CRCL은" in r.stdout, r.stdout


def test_s9g_oii_crcl_check_is_not_vacuous(tmp_path: Path) -> None:
    base = _layer(tmp_path, "s9g_ticker_detail.py")
    _s9g_inputs(base, {"AAA": {"fair_value": 10.0, "upside_pct": 5.0}})   # OII·CRCL이 대상군 밖 → unavailable
    r = _run(base, "s9g_ticker_detail.py")
    assert _detail(base)["OII"]["valuation"]["method"] == "unavailable"
    assert "  NG OII·CRCL은" in r.stdout, r.stdout                 # 되돌리면 튜플이 참이라 OK가 찍힌다
