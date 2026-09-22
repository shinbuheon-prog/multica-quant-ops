"""선별 등록 — 「대조는 전수로, 등록은 고른 것만」의 **고르는 자리**.

## 왜 이 파일이 생겼나

`outside`는 이미 `--admit`(glob)과 `--admit-top N`을 갖고 있었다. 그런데 2026-09-21
실측에서 Drive 묶음 70개 중 **등록된 것이 0개**였다. 도구가 없어서가 아니라
**고를 자리가 없어서**다 — glob은 「무엇을 들일지 이미 아는 사람」의 도구이고,
`--admit-top N`은 「많은 벌 순」이라는 기계의 기준을 사람의 판단으로 둔갑시킨다.

13벌짜리 `_watchlist`가 핵심인지 쓰레기인지는 **파일을 열어 본 사람만** 안다.
그래서 기계가 굽고 사람이 답하는 종이 한 장을 사이에 둔다 —
`routines.백오피스제안.json`과 같은 자세다.

## 반쯤 고른 상태로는 안 들인다

`들인다`가 하나라도 `null`이면 **거부하고 몇 개가 남았는지 말한다.**
`merge_routines.py`가 반쯤 합치기를 거부하는 것과 같다. 반쯤 고른 채로 등록하면
「안 고른 것」과 「안 들이기로 한 것」이 한 덩어리가 되어, 다음 사람이 그 차를 못 낸다.

## 제안 파일은 원장이 아니다

다시 구우면 통째로 갈린다 — 단, **사람이 적은 `들인다`·`왜`는 옮겨 붙인다**(`carry`).
그러지 않으면 스캔을 다시 낼 때마다 사람의 답이 지워지고, 그 도구는 곧 안 쓰이게 된다.
"""

import json
from pathlib import Path
from typing import Any

from multica_quant_ops.tagging.models import Asset

HEADER = {
    "_설명": "바깥 자산 묶음 중 원장에 아직 없는 것. 기계가 굽고 **사람이 「들인다」를 답한다.**",
    "_사람이_할_일": "`들인다`를 true 또는 false로 바꾸고 `왜`를 한 줄 적는다. null이 남아 있으면 등록이 거부된다.",
    "_다시_구우면": "`outside --propose <이 파일>`을 다시 돌리면 갱신되지만, 이미 적은 `들인다`·`왜`는 그대로 옮겨진다.",
    "_원장이_아니다": "이 파일은 제안이다. 등록은 `outside --admit-from <이 파일> --write`가 한다.",
}

FIELDS = ("id", "벌", "최신", "바이트", "부모가_여럿인가", "들인다", "왜")


class AdmissionPending(ValueError):
    """아직 사람이 답하지 않은 줄이 남아 있다 — 결함이 아니라 **차례가 아니라는 뜻**이다."""

    def __init__(self, remaining: int, total: int) -> None:
        super().__init__(f"아직 고르지 않은 줄이 {remaining}개 남았습니다 (전체 {total})")
        self.remaining = remaining
        self.total = total


class ProposalFormatError(ValueError):
    """제안 파일이 약속한 형식이 아닐 때 — 자산이 아니라 입력의 결함이다."""


def _row(asset: Asset, buckets: dict[str, list[dict[str, object]]]) -> dict[str, Any]:
    key = asset.asset_id.split(":", 1)[1]
    rows = buckets.get(key) or []
    newest = rows[0] if rows else {}
    return {
        "id": asset.asset_id,
        "벌": len(asset.rule.members) or 1,
        "최신": str(newest.get("modified") or "")[:16],
        "바이트": int(str(newest.get("bytes") or 0)),
        "부모가_여럿인가": bool(asset.rule.basename_ambiguous),
        "들인다": None,
        "왜": "",
    }


def bake(
    todo: list[Asset],
    buckets: dict[str, list[dict[str, object]]],
    *,
    carry: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """등록 안 된 묶음으로 제안을 굽는다. 순서는 **많은 벌 순 · 같으면 id 순**으로 고정한다.

    순서를 고정해야 다시 구웠을 때 0줄 diff가 난다(성공 기준 ⑤·⑥).
    """
    kept = carry or {}
    rows = [_row(a, buckets) for a in todo]
    for row in rows:
        old = kept.get(str(row["id"]))
        if not old:
            continue
        if old.get("들인다") is not None:
            row["들인다"] = old["들인다"]
        if old.get("왜"):
            row["왜"] = old["왜"]
    rows.sort(key=lambda r: (-int(r["벌"]), str(r["id"])))
    return {**HEADER, "묶음": rows}


def load(path: Path) -> list[dict[str, Any]]:
    """제안 파일을 읽어 줄들을 낸다. 형식이 어긋나면 **무엇이 어긋났는지** 말한다."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProposalFormatError(f"{path} 를 읽지 못했습니다: {exc}") from exc
    rows = payload.get("묶음")
    if not isinstance(rows, list):
        raise ProposalFormatError(f"{path} 에 `묶음` 배열이 없습니다")
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ProposalFormatError(f"{path} 의 {i}번째 줄이 객체가 아닙니다")
        missing = [f for f in FIELDS if f not in row]
        if missing:
            raise ProposalFormatError(
                f"{path} 의 {i}번째 줄에 없는 칸: {', '.join(missing)}"
            )
        if row["들인다"] not in (True, False, None):
            raise ProposalFormatError(
                f"{path} 의 {row['id']} — `들인다`는 true·false·null만 됩니다 "
                f"(지금: {row['들인다']!r})"
            )
    return rows


def chosen(rows: list[dict[str, Any]]) -> set[str]:
    """`들인다: true`인 id만. **하나라도 `null`이면 거부한다.**"""
    pending = [r for r in rows if r["들인다"] is None]
    if pending:
        raise AdmissionPending(len(pending), len(rows))
    return {str(r["id"]) for r in rows if r["들인다"] is True}


def save(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
