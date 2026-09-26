"""`tagging.stats` — 원장을 개수와 분포로만 센다.

이 숫자가 공유 페이지·디스코드로 나가므로 두 가지를 지킨다.
**분포의 합이 총수와 같다**(세다가 빠뜨리지 않는다), **이름이 새지 않는다**(자산 id가 출력에 없다).
"""

import importlib.util
import json
import sys
from pathlib import Path

from multica_quant_ops.tagging import stats
from multica_quant_ops.tagging.cli import main
from multica_quant_ops.tagging.registry import load_registry

REPO = Path(__file__).resolve().parents[1]
REGISTRY = REPO / "ops" / "ledgers" / "assets.jsonl"


def _real() -> dict:
    return stats.compute(REPO, load_registry(REGISTRY), measured_on="2026-09-23")


def test_분포마다_합이_자산_총수와_같다() -> None:
    a = _real()["assets"]
    assert a["total"] > 0, "0건을 세고 통과하는 것이 가장 나쁜 실패 모양이다"
    assert a["meaningful"] + a["unmeaning"] == a["total"]
    for axis in ("scope", "locus", "kind", "sensitivity", "affiliation"):
        assert sum(a[axis].values()) == a["total"], f"{axis} 분포가 총수와 다릅니다"


def test_민감도_빈칸은_의미_빈칸과_같은_수다() -> None:
    """지금 원장은 의미를 적을 때 민감도도 같이 적는다 — 둘이 갈라지면 한쪽을 빠뜨린 것이다."""
    a = _real()["assets"]
    assert a["sensitivity"].get("빈칸", 0) == a["unmeaning"]


def test_포인터_셈이_check_ledger_fields와_같다() -> None:
    """같은 규칙을 두 곳에 둔 것이라 둘이 갈라지면 여기서 깨진다."""
    path = REPO / "tools" / "check_ledger_fields.py"
    spec = importlib.util.spec_from_file_location("check_ledger_fields", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_ledger_fields"] = mod
    spec.loader.exec_module(mod)

    ids, ptrs = mod.asset_ids(), mod.pointers()
    unresolved = [p["포인터"] for p in ptrs if p["포인터"] not in ids]
    got = _real()["pointers"]
    assert got == {"total": len(ptrs), "unresolved": len(unresolved), "distinct": len(set(unresolved))}


def test_제안_파일의_포인터도_센다(tmp_path: Path) -> None:
    """위 대조 시험은 지금 제안 파일에 포인터가 없어서 한쪽만 봐도 통과한다 — 규칙을 직접 찌른다.

    2026-09-23에 셈 범위를 `routines.json` 하나로 좁혀 봤는데 위 시험이 초록이었다.
    가드가 비어 있었다는 뜻이라 이 시험을 더했다.
    """
    ledgers = tmp_path / "ops" / "ledgers"
    ledgers.mkdir(parents=True)
    (ledgers / "routines.json").write_text(json.dumps(
        {"루틴": [{"id": "a", "reads": ["repo:x"]}]}), encoding="utf-8")
    (ledgers / "routines.백오피스제안.json").write_text(json.dumps(
        {"루틴": [{"id": "b", "reads": ["cal:y"], "writes": ["cal:y"]}]}), encoding="utf-8")
    got = stats.pointer_stats(tmp_path, [])
    assert got == {"total": 3, "unresolved": 3, "distinct": 2}


def test_주당_시간은_영업일_5일과_월_12분의52로_곱한다(tmp_path: Path) -> None:
    ledgers = tmp_path / "ops" / "ledgers"
    ledgers.mkdir(parents=True)
    (ledgers / "routines.json").write_text(json.dumps({"루틴": [
        {"id": "a", "주기": "daily", "시간_분": 15, "업무": "영업"},
        {"id": "b", "주기": "monthly", "시간_분": 120, "업무": "백오피스"},
        {"id": "c", "주기": "weekly", "시간_분": 60, "업무": "개인"},   # 셈에서 빠진다
    ]}, ensure_ascii=False), encoding="utf-8")
    r = stats.routine_stats(tmp_path)
    assert r["weekly_minutes"] == round(15 * 5 + 120 * 12 / 52, 1) == 102.7
    assert r["weekly_hours_calendar"] == round((15 * 7 + 120 * 12 / 52) / 60, 1)
    assert r["work_count"] == 2 and r["total"] == 3


def test_출력에_자산_이름이_하나도_없다() -> None:
    """디스코드와 공유 페이지로 나가는 자리다. 개수만 가고 이름은 안 간다."""
    assets = load_registry(REGISTRY)
    result = _real()
    text = stats.render(result) + json.dumps(result, ensure_ascii=False)
    leaked = [a.asset_id for a in assets if a.asset_id in text]
    assert not leaked, f"자산 id가 출력에 섞였습니다: {leaked[:3]}"


def test_영업_개수_요약은_정수만_옮긴다(tmp_path: Path) -> None:
    scans = tmp_path / "ops" / "ledgers" / "scans"
    scans.mkdir(parents=True)
    (scans / "biz_counts.json").write_text(json.dumps(
        {"잰날": "2026-09-23", "개수": {"Drive_차단폴더": 10, "메일_보낸스레드_30일": 3,
                                      "일정_팔로우업_30일": "문자열", "고객사": 5}},
        ensure_ascii=False), encoding="utf-8")
    b = stats.biz_stats(tmp_path)
    # 정해진 갈래 밖의 이름(「고객사」)과 정수가 아닌 값은 옮기지 않는다
    assert b == {"measured_on": "2026-09-23",
                 "counts": {"Drive_차단폴더": 10, "메일_보낸스레드_30일": 3}, "total": 13}


def test_영업_개수_요약이_없으면_비워_둔다(tmp_path: Path) -> None:
    assert stats.biz_stats(tmp_path) == {}


def test_flatten은_점으로_잇는다() -> None:
    assert stats.flatten({"assets": {"total": 1, "scope": {"quant": 1}}}) == {
        "assets.total": 1, "assets.scope.quant": 1}


def test_cli_stats_json은_읽히는_JSON을_낸다(capsys) -> None:
    assert main(["--root", str(REPO), "stats", "--json", "--measured-on", "2026-09-23"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["measured_on"] == "2026-09-23"
    assert out["assets"]["total"] == _real()["assets"]["total"]


def test_다이제스트_첫_줄은_개수만이고_이름이_없다() -> None:
    assets = load_registry(REGISTRY)
    text = stats.digest(_real(), verify_ng=0, page_stale=0, page_ng=0)
    assert text.startswith("*태깅* — 자산 ") and "검사 NG 0" in text
    assert stats.WARN not in text, "나빠진 것이 없으면 주의 줄이 없다"
    assert not [a.asset_id for a in assets if a.asset_id in text]


def test_다이제스트는_나빠진_것만_주의로_덧붙인다() -> None:
    s = _real()
    s = {**s, "assets": {**s["assets"], "unmeaning": s["floor"]["max_unmeaning"] + 1}}
    text = stats.digest(s, verify_ng=2, page_stale=3, page_ng=0)
    warns = [ln for ln in text.splitlines() if stats.WARN in ln]
    assert len(warns) == 3, warns    # 검사 NG · 바닥 넘음 · 페이지 낡음
