"""원장이 지금 무엇을 담고 있는지 **개수와 분포로만** 센다.

## 왜 따로 세나

공유 정본 페이지·디스코드 아침 알림·팀 가이드가 같은 숫자(자산 수, 의미 적힘, 민감도 분포,
루틴 수, 주당 시간 …)를 말한다. 전에는 그 숫자를 **사람이 손으로** 옮겨 적었고,
원장이 바뀔 때마다 한두 자리씩 낡았다(2026-09-23 하루에만 503→504→507→508, 2.1→2.9시간,
포인터 24→12). 숫자의 원천을 이 모듈 하나로 두고, 나머지는 여기서 뽑거나 여기에 대조한다.

## 이름을 내지 않는다

분포와 개수만 낸다. 자산 id·파일명·루틴 이름은 하나도 내보내지 않는다 — 이 출력은
디스코드와 공유 페이지로 나가는 자리이고, 거기에는 이름이 갈 이유가 없다.

## 두 벌을 두지 않으려고

루틴 포인터 셈은 `tools/check_ledger_fields.py`의 `pointers()`와 **같은 규칙**이다
(`ops/ledgers/routines*.json` 전부의 reads·writes). 그 도구는 레포 뿌리의 스크립트라
패키지에서 불러 쓰지 않는다. 대신 `tests/test_tagging_stats.py`가 둘의 결과가 같은지 맞댄다.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from multica_quant_ops.tagging.models import Asset

ROUTINES = Path("ops/ledgers/routines.json")
ROUTINE_GLOB = "ops/ledgers/routines*.json"
FLOOR = Path("ops/tag_floor.json")
BIZ_COUNTS = Path("ops/ledgers/scans/biz_counts.json")

# 주당 분으로 바꿀 때의 곱. daily는 **영업일 5일**이다 — 日報는 평일에 쓴다.
# 달력 7일로 곱한 값은 `weekly_hours_calendar`로 따로 낸다(페이지 캡션이 둘 다 말한다).
PER_WEEK = {"daily": 5.0, "weekly": 1.0, "monthly": 12 / 52, "quarterly": 4 / 52, "yearly": 1 / 52}
PER_WEEK_CALENDAR = {**PER_WEEK, "daily": 7.0}
WORK_DOMAINS = ("영업", "백오피스")


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("루틴") if isinstance(payload, dict) else payload
    return [r for r in rows or [] if isinstance(r, dict)]


def _sensitivity(asset: Asset) -> str:
    return asset.human.sensitivity.strip() or "빈칸"


def asset_stats(assets: Sequence[Asset]) -> dict[str, Any]:
    meaningful = sum(1 for a in assets if a.human.meaning.strip())
    return {
        "total": len(assets),
        "meaningful": meaningful,
        "unmeaning": len(assets) - meaningful,
        "scope": dict(sorted(Counter(a.scope.value for a in assets).items())),
        "locus": dict(sorted(Counter(a.locus.value for a in assets).items())),
        "kind": dict(sorted(Counter(a.kind.value for a in assets).items())),
        "sensitivity": dict(sorted(Counter(_sensitivity(a) for a in assets).items())),
    }


def routine_stats(root: Path) -> dict[str, Any]:
    rows = _rows(root / ROUTINES)
    work = [r for r in rows if r.get("업무") in WORK_DOMAINS]

    def minutes(table: dict[str, float]) -> float:
        return sum(float(r.get("시간_분") or 0) * table.get(str(r.get("주기")), 0.0) for r in work)

    weekly = minutes(PER_WEEK)
    return {
        "total": len(rows),
        "domain": dict(sorted(Counter(str(r.get("업무") or "빈칸") for r in rows).items())),
        "invocation": dict(sorted(Counter(str(r.get("호출") or "빈칸") for r in rows).items())),
        "no_record": sum(1 for r in rows if str(r.get("기록_없는_이유") or "").strip()),
        "with_pointers": sum(1 for r in rows if r.get("reads") or r.get("writes")),
        "work_count": len(work),
        "weekly_minutes": round(weekly, 1),
        "weekly_hours": round(weekly / 60, 1),
        "weekly_hours_calendar": round(minutes(PER_WEEK_CALENDAR) / 60, 1),
    }


def pointer_stats(root: Path, assets: Sequence[Asset]) -> dict[str, Any]:
    ids = {a.asset_id for a in assets}
    pointers: list[str] = []
    for path in sorted(root.glob(ROUTINE_GLOB)):
        for row in _rows(path):
            for field in ("reads", "writes"):
                pointers.extend(str(p) for p in row.get(field) or [])
    unresolved = [p for p in pointers if p not in ids]
    return {"total": len(pointers), "unresolved": len(unresolved), "distinct": len(set(unresolved))}


def floor_stats(root: Path) -> dict[str, Any]:
    path = root / FLOOR
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {"max_unmeaning": payload.get("max_unmeaning"), "min_assets": payload.get("min_assets")}


def biz_stats(root: Path) -> dict[str, Any]:
    """영업 자료는 레포에 들이지 않고 **개수만** 둔다 — 그 개수 요약을 옮긴다."""
    path = root / BIZ_COUNTS
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    counts = payload.get("개수") or {}
    return {
        "measured_on": payload.get("잰날"),
        "counts": {k: v for k, v in counts.items() if isinstance(v, int)},
        "total": sum(v for v in counts.values() if isinstance(v, int)),
    }


def compute(root: Path, assets: Sequence[Asset], *, measured_on: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "measured_on": measured_on or date.today().isoformat(),
        "assets": asset_stats(assets),
        "routines": routine_stats(root),
        "pointers": pointer_stats(root, assets),
        "floor": floor_stats(root),
    }
    biz = biz_stats(root)
    if biz:
        out["biz"] = biz
    return out


def flatten(stats: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """`{"assets": {"total": 513}}` → `{"assets.total": 513}`. 페이지의 data-measure 키가 이것이다."""
    flat: dict[str, Any] = {}
    for key, value in stats.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            flat.update(flatten(value, f"{name}."))
        else:
            flat[name] = value
    return flat


def render(stats: dict[str, Any]) -> str:
    a, r, p = stats["assets"], stats["routines"], stats["pointers"]

    def dist(d: dict[str, int]) -> str:
        return " · ".join(f"{k} {v}" for k, v in sorted(d.items(), key=lambda kv: (-kv[1], kv[0])))

    lines = [
        f"자산 {a['total']}개 · 의미 적힘 {a['meaningful']} · 아직 {a['unmeaning']}",
        f"  scope     {dist(a['scope'])}",
        f"  locus     {dist(a['locus'])}",
        f"  민감도     {dist(a['sensitivity'])}",
        f"  kind      {dist(a['kind'])}",
        f"루틴 {r['total']}개 · 업무 {dist(r['domain'])} · 호출 {dist(r['invocation'])}",
        f"  영업·백오피스 {r['work_count']}개 — 주당 {r['weekly_minutes']}분 ≈ {r['weekly_hours']}시간"
        f" (달력 7일이면 {r['weekly_hours_calendar']}시간)",
        f"  「왜 못 읽는지」 {r['no_record']}/{r['total']} · reads·writes 있음 {r['with_pointers']}",
        f"포인터 {p['total']}회 · 미해소 {p['unresolved']}회 · {p['distinct']}종",
    ]
    if stats.get("floor"):
        f = stats["floor"]
        lines.append(f"바닥 — 의미 빈칸 ≤ {f['max_unmeaning']} · 자산 ≥ {f['min_assets']}")
    if stats.get("biz"):
        b = stats["biz"]
        lines.append(f"영업 (개수만, 잰 날 {b['measured_on']}) — {dist(b['counts'])}")
    return "\n".join(lines)
