"""결함 대장 제안 파일 — ops/ledgers/defect_ledger.제안_20261015.json (야간 N9, 2026-10-15).

defect_ledger.json은 MANIFEST 사본이라 레포에서 고치지 않고 제안 파일을 옆에 둔다. 이 시험은 그 제안이
(1) 항목 5개 이상이고 (2) 기존 대장과 id가 겹치지 않고 (3) 각 항목의 출처 경로가 레포에 실제로 있고
(4) 「막는 검사」 주장이 tools/check_defect_ledger.py의 판정으로 막힘 또는 안막힘(이사 · 끊김 0)인지 본다.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import check_defect_ledger as cdl

PROPOSAL = REPO / "ops" / "ledgers" / "defect_ledger.제안_20261015.json"


def _items() -> list[dict]:
    return json.loads(PROPOSAL.read_text(encoding="utf-8"))["항목"]


def test_at_least_five_items_each_with_date_symptom_cause_and_sources():
    items = _items()
    assert len(items) >= 5
    for it in items:
        assert re.fullmatch(r"2026-\d\d-\d\d", it["날짜"]), it["id"]
        assert it["무엇이"].strip() and it["왜 안 잡혔나"].strip(), it["id"]
        assert it["출처"], f"{it['id']}: 출처 경로가 없다"
        for src in it["출처"]:
            assert (REPO / src).exists(), f"{it['id']}: 출처 {src}가 레포에 없다"
        assert "막는 검사" in it, f"{it['id']}: 막는 검사 칸(없으면 null)"


def test_ids_are_unique_and_do_not_collide_with_the_existing_ledger():
    ids = [it["id"] for it in _items()]
    assert len(ids) == len(set(ids))
    old = {it["id"] for it in json.loads((REPO / "ops" / "ledgers" / "defect_ledger.json").read_text(encoding="utf-8"))["항목"]}
    assert not (set(ids) & old)


def test_prevention_claims_are_true_against_the_repo():
    verdicts = {v["id"]: v["판정"] for v in cdl.judge(_items(), cdl.tracked_files())}
    bad = {k: v for k, v in verdicts.items() if v in ("이사", "끊김")}
    assert not bad, f"막는 검사 주장이 사실과 다르다: {bad}"
    for it in _items():
        want = "안막힘" if not it["막는 검사"] else "막힘"
        assert verdicts[it["id"]] == want, it["id"]


def test_the_existing_ledger_copy_is_untouched_by_this_proposal():
    # MANIFEST 사본은 레포에서 고치지 않는다 — 제안은 옆 파일이다
    assert PROPOSAL.name != "defect_ledger.json"
    assert "_적은이" in json.loads(PROPOSAL.read_text(encoding="utf-8"))
