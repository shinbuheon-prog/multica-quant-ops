#!/usr/bin/env python3
"""사람이 적은 의미가 재스캔에 지워지거나 바뀌지 않았는지 대조한다 (결정 13 · A안).

PR · push의 Verify tags는 더 이상 「커밋된 원장 = 재스캔 결과」(바이트 일치)를 요구하지 않는다 —
지문은 main의 재스캔 봇이 맞춘다(docs/원장충돌구조_설계_20261015.md). 그 바이트 일치가 덤으로 막아 주던
「스캔이 사람 라벨을 지우는 사고」는 이 대조가 이어받는다.

규칙: 두 원장 모두에 있는 자산이고, 커밋된 쪽에 의미(human.meaning)가 적혀 있으면
다시 계산한 쪽의 human 블록이 **그대로**여야 한다. 커밋된 쪽 의미가 비어 있으면(씨앗 표가 채울 자리) 대조하지 않는다.
지문(rule)이 달라진 것은 대상이 아니다.

    python tools/check_ledger_human_preserved.py <커밋된 원장> <다시 계산한 원장>   # 종료코드 0 = 보존, 1 = 어긋남
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _load(path: Path) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["asset_id"]] = row
    return rows


def changed_human(committed: dict[str, dict], rescanned: dict[str, dict]) -> list[str]:
    """의미가 적혀 있던 자산 중 human 블록이 달라진 asset_id 목록."""
    bad: list[str] = []
    for asset_id, old in committed.items():
        new = rescanned.get(asset_id)
        if new is None:
            continue  # 파일이 사라진 자산 — 지문 쪽 일이다
        old_h = old.get("human") or {}
        if not str(old_h.get("meaning", "")).strip():
            continue
        if (new.get("human") or {}) != old_h:
            bad.append(asset_id)
    return sorted(bad)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("사용법: check_ledger_human_preserved.py <커밋된 원장> <다시 계산한 원장>", file=sys.stderr)
        return 2
    bad = changed_human(_load(Path(args[0])), _load(Path(args[1])))
    if bad:
        print(f"::error::재스캔이 사람이 적은 의미를 바꿨습니다 ({len(bad)}개). 스캔을 고치기 전에는 머지하지 않습니다.")
        for asset_id in bad[:20]:
            print(f"  · {asset_id}")
        return 1
    print("사람이 적은 의미는 재스캔 뒤에도 그대로입니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
