#!/usr/bin/env python3
"""기기 `routines.json`의 **한 행**을 패치 파일대로 고친다 — 사람이 쓰는 도구다.

## 왜 필요한가 (2026-09-29)

`routines.json`은 기기 원본이고 레포에 있는 것은 사본이다. 사본을 레포에서 고치면 다음 백업이 덮어써
사라진다(09-26 사고). 그렇다고 원본을 손으로 고치면 JSON 한 줄을 틀리는 순간 루틴 22개가 통째로 읽히지
않는다. 그래서 「무엇을 어떻게 바꾸는지」를 **패치 파일**로 적고, 이 도구가 그 한 행만 바꾼다.
기존 `merge_routines.py`는 새 행을 **더하기만** 하고 기존 행을 못 고친다 — 이 도구가 그 빈자리다.

## 안전장치 (하나라도 걸리면 아무것도 쓰지 않는다)

1. **기본은 미리보기**다. `--write`를 줘야 쓴다.
2. 파일이 `json.dumps(ensure_ascii=False, indent=1) + "\\n"`과 **바이트까지 같지 않으면 거부**한다 —
   다시 쓰면 고치려던 행 말고 다른 줄까지 바뀌기 때문이다(BOM · CRLF · 다른 들여쓰기).
3. 패치의 **`이전` 값이 지금 값과 같을 때만** 바꾼다. 이미 `이후`와 같으면 「이미 반영됨」으로 끝낸다.
   둘 다 아니면(누가 그사이 다르게 고쳤다) 거부한다 — 남의 수정을 덮지 않는다.
4. 패치가 건드리는 키는 **그 행에 이미 있는 키**여야 한다(오타로 새 키가 생기지 않게).
   예외: `ADDABLE_KEYS`(기록_없는_이유 · 확인_방식)는 행에 없을 때 새로 더할 수 있다 —
   그때는 패치의 이전이 `null`이고 이후가 빈 문자열이 아니어야 한다(2026-09-29 관문 「사유 미기재」 5건).
   `확인_방식`은 값도 정해져 있다(`ADDABLE_VALUES` — 지금은 「수동확인」 하나, 2026-10-12 기록없음 분류).
   한 파일에 여러 행을 담으려면 `{"행들": [{id, 이전, 이후}, ...]}`로 쓴다. 한 행이라도 거부되면 **아무것도 쓰지 않는다**.
   대표가 고를 안이 여럿인 제안 파일은 `{"안_A": {"routines": {…}}, "안_B": {…}}`로 쓰고 `--안 안_A`로 하나를 고른다
   (2026-10-12 external-jobs 제안). 고른 안 안의 `routines`가 위 모양(한 행 또는 행들)이다.
5. 쓰기 전에 백업을 **대상 폴더 밖(임시 폴더)**에 둔다. 06 폴더에 `.bak`이 생기면 다음 백업이 그것을
   레포로 끌고 간다. 경로는 화면에 출력한다.
6. 쓴 뒤 다시 읽어 **다른 행이 하나도 안 바뀌었는지** 확인한다.

종료코드: 0 = 미리보기/반영/이미 반영됨, 1 = 거부.
"""

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path


# 행에 없어도 새로 더할 수 있는 키 — 루틴 계약(routines.json)의 선택 칸. 오타 방지 규칙의 유일한 예외다.
ADDABLE_KEYS = frozenset({"기록_없는_이유", "확인_방식"})
# 값이 정해진 칸 — loop_health가 이 값만 상태로 읽는다. 오타(「수동 확인」)가 조용히 기록없음으로 남지 않게 막는다.
ADDABLE_VALUES = {"확인_방식": frozenset({"수동확인"})}


class Refusal(Exception):
    """이 도구가 쓰기를 거부하는 이유. 메시지는 그대로 사람에게 보인다."""


def dumps(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def load_exact(raw: bytes) -> tuple[dict, str]:
    """바이트 왕복이 되는 파일만 받는다. 아니면 거부."""
    if raw.startswith(b"\xef\xbb\xbf"):
        raise Refusal("파일 맨 앞에 BOM이 있다 — 이 도구가 다시 쓰면 BOM이 사라진다. 손대지 않았다")
    text = raw.decode("utf-8")
    data = json.loads(text)
    if dumps(data) != text:
        raise Refusal(
            "이 파일은 이 도구가 다시 쓰면 고치려던 행 말고 다른 줄까지 바뀐다"
            "(줄바꿈 · 들여쓰기 · 끝 개행이 다르다). 손대지 않았다"
        )
    if not isinstance(data.get("루틴"), list):
        raise Refusal("「루틴」 목록이 없는 파일이다")
    return data, text


def plan(data: dict, patch: dict) -> tuple[int, list[tuple[str, object, object]], bool]:
    """(행 위치, 바꿀 키 목록[(키, 이전, 이후)], 이미 반영됐는가)."""
    rid, before, after = patch.get("id"), patch.get("이전"), patch.get("이후")
    if not rid or not isinstance(before, dict) or not isinstance(after, dict) or not after:
        raise Refusal("패치 파일에 id · 이전 · 이후가 있어야 한다")
    if set(before) != set(after):
        raise Refusal(f"이전과 이후의 키가 같아야 한다: {sorted(set(before) ^ set(after))}")
    idx = next((i for i, r in enumerate(data["루틴"]) if r.get("id") == rid), None)
    if idx is None:
        raise Refusal(f"routines.json에 id `{rid}`가 없다")
    row = data["루틴"][idx]
    unknown = [k for k in after if k not in row and not (k in ADDABLE_KEYS and before[k] is None)]
    if unknown:
        raise Refusal(f"`{rid}` 행에 없는 키다(오타 방지로 새 키는 만들지 않는다 — 더할 수 있는 키: {sorted(ADDABLE_KEYS)}): {unknown}")
    empty = [k for k in after if k not in row and not (isinstance(after[k], str) and after[k].strip())]
    if empty:
        raise Refusal(f"`{rid}`에 새로 더하는 키의 이후 값이 비어 있다: {empty}")
    bad = [k for k, allowed in ADDABLE_VALUES.items() if k in after and after[k] not in allowed]
    if bad:
        raise Refusal(f"`{rid}`의 {bad} 값이 정해진 값이 아니다 — 쓸 수 있는 값: "
                      f"{ {k: sorted(ADDABLE_VALUES[k]) for k in bad} }")

    changes = []
    applied = [row.get(k) == after[k] for k in after]
    if all(applied):
        return idx, [], True
    for key in after:
        if row.get(key) == after[key]:
            continue
        if row.get(key) != before[key]:
            raise Refusal(
                f"`{rid}`.{key}가 패치가 기대한 이전 값이 아니다 — 그사이 다른 사람이 고쳤을 수 있다. "
                "덮지 않았다. 지금 값과 패치의 이전 값을 대조해 패치 파일을 고치자"
            )
        changes.append((key, row.get(key), after[key]))
    return idx, changes, False


def row_patches(patch: dict) -> list[dict]:
    """패치 파일 하나가 담은 행 패치들. `행들`이 없으면 파일 자체가 한 행의 패치다."""
    rows = patch.get("행들")
    if rows is None:
        return [patch]
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise Refusal("「행들」는 비어 있지 않은 목록(각 항목은 id · 이전 · 이후)이어야 한다")
    ids = [r.get("id") for r in rows]
    if len(set(ids)) != len(ids):
        raise Refusal(f"「행들」에 같은 id가 두 번 있다: {sorted({i for i in ids if ids.count(i) > 1})}")
    return rows


def select_plan(patch: dict, key: str | None) -> dict:
    """`--안`으로 고른 안의 routines 패치. key가 없으면 파일 전체가 패치다."""
    if key is None:
        return patch
    names = sorted(k for k, v in patch.items() if k.startswith("안_") and isinstance(v, dict))
    chosen = patch.get(key)
    if not key.startswith("안_") or not isinstance(chosen, dict):
        raise Refusal(f"이 파일에 `{key}` 안이 없다 — 있는 안: {names or '없음'}")
    rp = chosen.get("routines")
    if not isinstance(rp, dict):
        raise Refusal(f"`{key}`에 routines 패치가 없다")
    return rp


def _short(v: object, n: int = 90) -> str:
    s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
    return s if len(s) <= n else s[:n] + "…"


def run(path: Path, patch: dict, write: bool, backup_dir: Path | None = None) -> int:
    try:
        raw = path.read_bytes()
        data, _text = load_exact(raw)
        # 한 행이라도 거부되면 여기서 끝난다 — 일부만 고치는 일이 없다
        plans = [(rp["id"], *plan(data, rp)) for rp in row_patches(patch)]
    except Refusal as why:
        print(f"거부 — {why}")
        return 1

    pending = [(rid, idx, changes) for rid, idx, changes, done in plans if not done]
    if not pending:
        ids = " · ".join(f"`{rid}`" for rid, *_ in plans)
        print(f"이미 반영됨 — {ids}는 패치의 이후 값과 같다. 아무것도 하지 않았다.")
        return 0
    for rid, _idx, _changes, done in plans:
        if done:
            print(f"`{rid}`: 이미 반영됨 — 건너뛴다")
    for rid, _idx, changes in pending:
        print(f"`{rid}` 행에서 바뀌는 것:")
        for key, old, new in changes:
            print(f"  · {key}\n      전: {_short(old)}\n      후: {_short(new)}")
    if not write:
        print("\n미리보기다. 아무것도 쓰지 않았다. 반영하려면 --write를 붙인다.")
        return 0

    try:
        target_dir = path.resolve().parent
        bdir = (backup_dir or Path(tempfile.gettempdir())).resolve()
        if bdir == target_dir:
            raise Refusal("백업 폴더가 대상 폴더와 같다 — 다음 백업이 .bak을 끌고 가지 않게 다른 곳에 둔다")
        bdir.mkdir(parents=True, exist_ok=True)
        backup = bdir / f"{path.name}.bak_{datetime.now():%Y%m%d_%H%M%S}"
        backup.write_bytes(raw)

        new_data = json.loads(raw.decode("utf-8"))
        for _rid, idx, changes in pending:
            for key, _old, new in changes:
                new_data["루틴"][idx][key] = new
        new_bytes = dumps(new_data).encode("utf-8")   # 바이트로 쓴다 — Windows에서 줄바꿈이 CRLF로 바뀌지 않게

        # 패치가 건드리지 않은 행은 한 글자도 안 바뀌어야 한다 — 쓰기 전에 확인한다
        touched = {idx for _rid, idx, _changes in pending}
        others_before = [r for i, r in enumerate(data["루틴"]) if i not in touched]
        others_after = [r for i, r in enumerate(json.loads(new_bytes)["루틴"]) if i not in touched]
        if others_before != others_after or len(data["루틴"]) != len(new_data["루틴"]):
            raise Refusal("다른 행이 바뀌게 되어 있다 — 쓰지 않았다")

        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_bytes(new_bytes)
        os.replace(tmp, path)
    except Refusal as why:
        print(f"거부 — {why}")
        return 1

    print(f"\n반영했다. 백업: {backup}")
    print("확인: 같은 명령을 다시 돌리면 「이미 반영됨」이 나온다.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--file", required=True, type=Path, help="고칠 routines.json (기기 원본)")
    ap.add_argument("--patch", required=True, type=Path, help="패치 파일")
    ap.add_argument("--write", action="store_true", help="실제로 쓴다(기본은 미리보기)")
    ap.add_argument("--backup-dir", type=Path, help="백업을 둘 폴더(기본: 임시 폴더)")
    ap.add_argument("--안", dest="plan", help="안이 여럿인 제안 파일에서 고를 안(예: 안_A)")
    args = ap.parse_args(argv)
    try:
        patch = json.loads(args.patch.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"거부 — 패치 파일을 읽지 못했다: {exc}")
        return 1
    try:
        patch = select_plan(patch, args.plan)
    except Refusal as why:
        print(f"거부 — {why}")
        return 1
    return run(args.file, patch, args.write, args.backup_dir)


if __name__ == "__main__":
    sys.exit(main())
