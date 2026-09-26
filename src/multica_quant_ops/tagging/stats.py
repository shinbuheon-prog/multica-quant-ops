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

from multica_quant_ops.tagging.models import Asset, affiliation_of

ROUTINES = Path("ops/ledgers/routines.json")
ROUTINE_GLOB = "ops/ledgers/routines*.json"
FLOOR = Path("ops/tag_floor.json")
BIZ_COUNTS = Path("ops/ledgers/scans/biz_counts.json")
# 영업 개수 요약에 올 수 있는 이름은 **이것뿐이다** — 이름 칸이 열려 있으면 「고객사X: 3」이
# 들어올 자리가 생긴다. 새 갈래가 필요하면 여기와 시험(test_tagging_biz_counts.py)을 같이 고친다.
#   Drive_차단폴더       drive_scan_import.BLOCKED_PARENTS 바로 아래 파일 수(폴더 제외, id로 중복 제거)
#   메일_보낸스레드_30일  Gmail `in:sent newer_than:30d` 스레드 수(id로 중복 제거)
#   일정_팔로우업_30일    캘린더 「CMKR 팔로우업」의 최근 30일 일정 수
BIZ_KEYS = ("Drive_차단폴더", "메일_보낸스레드_30일", "일정_팔로우업_30일")
VOCAB = Path("ops/ledgers/tag_vocab.json")
CONSTRAINTS = Path("ops/ledgers/constraints_ledger.json")
DEFECTS = Path("ops/ledgers/defect_ledger.json")
TERMS = Path("ops/ledgers/terms.json")
GRAPH = Path("ops/ledgers/layer_graph.json")
FLOOR_GLOB = "ops/*_floor.json"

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
        "affiliation": dict(sorted(Counter(affiliation_of(a) for a in assets).items())),
        # 의미가 있는 것만 센다 — 누가 적었나(사람이 확인했나)는 의미가 있어야 묻는 말이다
        "authored_by": dict(sorted(Counter(
            a.human.authored_by or "빈칸" for a in assets if a.human.meaning.strip()
        ).items())),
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


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _size(value: Any) -> int:
    return len(value) if isinstance(value, (list, dict)) else int(value or 0)


def ledger_stats(root: Path) -> dict[str, Any]:
    """나머지 원장의 크기 — 어휘·제약·결함·용어·파이프라인 그래프·바닥 파일 수.

    결함의 「막힘」은 **대장이 주장한 수**다(`막는 검사`가 null이 아닌 것). 그 주장이 실물과
    맞는지는 `tools/check_defect_ledger.py`가 CI에서 보고, 틀리면 거기서 빨개진다.
    """
    out: dict[str, Any] = {}
    vocab = _load(root / VOCAB)
    if vocab:
        entries = {k: v for k, v in vocab.get("어휘", {}).items() if isinstance(v, dict)}
        by = Counter(str(v.get("갈래")) for v in entries.values())
        out["vocab"] = {"total": len(entries), "categories": len(by), "routine_fields": by.get("루틴필드", 0)}
    cons = _load(root / CONSTRAINTS)
    if cons:
        items = [i for i in cons.get("항목", []) if isinstance(i, dict)]
        out["constraints"] = {"total": len(items),
                              **dict(sorted(Counter(str(i.get("종류")) for i in items).items()))}
    defects = _load(root / DEFECTS)
    if defects:
        items = [i for i in defects.get("항목", []) if isinstance(i, dict)]
        claimed = sum(1 for i in items if i.get("막는 검사"))
        out["defects"] = {"total": len(items), "blocked": claimed, "unblocked": len(items) - claimed}
    terms = _load(root / TERMS)
    if terms:
        out["terms"] = {"total": _size(terms.get("용어"))}
    graph = _load(root / GRAPH)
    if graph:
        out["graph"] = {"stages": _size(graph.get("단계")), "reads": _size(graph.get("읽기")),
                        "writes": _size(graph.get("쓰기")), "mismatch": _size(graph.get("어긋남"))}
    out["floors"] = {"files": len(list(root.glob(FLOOR_GLOB)))}
    out["tools"] = {"check": len(list(root.glob("tools/check_*.py")))}
    return out


def biz_stats(root: Path) -> dict[str, Any]:
    """영업 자료는 레포에 들이지 않고 **개수만** 둔다 — 그 개수 요약을 옮긴다.

    ★ 왜 해시도 아니고 개수만인가 (2026-09-23)
      항목별 해시를 두면 대조는 되지만, 소금 없는 해시는 고객사 이름을 추측해 넣어 보면
      되돌려진다(이름 → 해시 사전). 소금을 레포에 두면 같은 문제고, Secrets에 두면 CI가
      대조를 못 한다. 그래서 레포에는 정해진 갈래(`BIZ_KEYS`)의 **정수만** 둔다.
      이 파일은 사람이 커넥터로 세어 적는다 — 예약 세션에는 커넥터가 안 붙는다.
    """
    path = root / BIZ_COUNTS
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw = payload.get("개수") or {}
    counts = {k: raw[k] for k in BIZ_KEYS
              if isinstance(raw.get(k), int) and not isinstance(raw.get(k), bool)}
    return {
        "measured_on": payload.get("잰날"),
        "counts": counts,
        "total": sum(counts.values()),
    }


def compute(root: Path, assets: Sequence[Asset], *, measured_on: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "measured_on": measured_on or date.today().isoformat(),
        "assets": asset_stats(assets),
        "routines": routine_stats(root),
        "pointers": pointer_stats(root, assets),
        "floor": floor_stats(root),
        "ledgers": ledger_stats(root),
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
        f"  소속      {dist(a['affiliation'])}",
        f"  적은이    {dist(a['authored_by'])}  (사람 = 사람이 적었거나 tag confirm으로 확인)",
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
    led = stats.get("ledgers") or {}
    if led:
        v, c, d = led.get("vocab", {}), led.get("constraints", {}), led.get("defects", {})
        g, t = led.get("graph", {}), led.get("terms", {})
        lines.append(f"어휘 {v.get('total')}개 · {v.get('categories')}갈래 · 제약 {c.get('total')}건 · "
                     f"결함 {d.get('total')}건(막힘 {d.get('blocked')} · 안막힘 {d.get('unblocked')}) · "
                     f"용어 {t.get('total')} · 그래프 {g.get('stages')}단계 · 바닥 파일 {led['floors']['files']}")
    if stats.get("biz"):
        b = stats["biz"]
        lines.append(f"영업 (개수만, 잰 날 {b['measured_on']}) — {dist(b['counts'])}")
    return "\n".join(lines)


# 아침 알림에 붙는 한 줄 — 「주의:」 줄이 있으면 루틴이 없는 날에도 보낸다(routine_notify --append).
WARN = "주의:"


def digest(stats: dict[str, Any], *, verify_ng: int | None = None,
           page_stale: int | None = None, page_ng: int | None = None) -> str:
    """태깅 상태를 알림용으로 줄인다. 첫 줄은 늘 같은 모양이고, 나빠진 것만 「주의:」로 덧붙인다.

    이름은 하나도 안 낸다 — 개수만 간다.
    """
    a = stats["assets"]
    head = f"*태깅* — 자산 {a['total']} · 의미 {a['meaningful']} · 빈칸 {a['unmeaning']}"
    if verify_ng is not None:
        head += f" · 검사 NG {verify_ng}"
    lines = [head]
    biz = stats.get("biz")
    if biz:
        counts = " · ".join(f"{k} {v}" for k, v in biz["counts"].items())
        lines.append(f"  · 영업(개수만, {biz['measured_on']}) — {counts}")
    warn: list[str] = []
    if verify_ng:
        warn.append(f"검사 NG {verify_ng}건 — `tagging.cli verify` 로그를 보십시오")
    floor = stats.get("floor") or {}
    if floor.get("max_unmeaning") is not None and a["unmeaning"] > floor["max_unmeaning"]:
        warn.append(f"의미 빈칸 {a['unmeaning']} > 바닥 {floor['max_unmeaning']} — 새 파일에 의미를 적으십시오")
    if page_ng:
        warn.append(f"공유 페이지 숫자 표식이 깨졌습니다 ({page_ng}건)")
    if page_stale:
        warn.append(f"공유 페이지 숫자 {page_stale}자리 낡음 — 발행 전 `check_share_numbers.py --write`")
    lines += [f"  · {WARN} {w}" for w in warn]
    return "\n".join(lines)

