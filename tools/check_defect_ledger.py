#!/usr/bin/env python3
"""결함 대장이 하는 주장을 실물과 대조한다 — 「지금 무엇이 그것을 막는가」가 사실인가.

## 왜 필요했나 (2026-09-23)

`defect_ledger.json`은 이 레포에서 가장 잘 설계된 원장이다. 64건이 「무엇이 틀렸나」로
끝나지 않고 **「지금 무엇이 그것을 막는가」**를 파일·문구로 적어 두었다.

그런데 **그 주장이 사실인지는 아무도 안 봤다.** 처음 대조해 보니 둘이 어긋나 있었다:

  · index-assumed-adjacency  → score11_full.py 의 그 문구가 없다
  · check-pinned-a-date-…    → 그 문구가 **레포 어디에도** 없다

앞의 것은 2026-09-19에 `score11_full.py`를 껍데기로 다시 지으면서 검사가
`rubric_edge_test.py`로 **이사한 것**이었다 — 검사는 살아 있고 대장의 포인터만 낡았다.
뒤의 것은 검사가 **정말로 사라졌다.** 대장은 15일 동안 둘 다 「막힘」이라고 말하고 있었다.

그리고 더 큰 것 — 대장의 마지막 기록이 2026-09-08이고, 그 뒤 15일간 결함이 **여럿**
있었는데(검사까지 붙였는데) 대장에는 한 줄도 안 들어갔다. 「같은 실수가 반복되는가」를
셀 수 없으면 `온톨로지.md`가 적어 둔 **온톨로지 에이전트 부활 조건을 판정할 근거**가 없다.

## 판정 넷

대장이 이미 `_판정`에 둘을 선언해 두었다 — `막힘`과 `안막힘`. 이 도구는 거기에
「주장이 사실인가」를 더해 넷으로 가른다.

| 판정 | 뜻 | 바닥 |
|---|---|---|
| `막힘` | 파일이 있고 그 안에 문구가 있다 | — |
| `안막힘` | `막는 검사: null` — **없다고 정직하게 적은 것** | 바닥으로 관리 |
| `이사` | 문구가 다른 파일에 있다. 검사는 살아 있고 포인터가 낡았다 | **0이어야 한다** |
| `끊김` | 문구가 레포 어디에도 없다. **대장이 거짓말하고 있다** | **0이어야 한다** |

`이사`와 `끊김`은 바닥을 안 둔다 — 둘 다 대장이 사실과 다른 상태이고, 고치는 비용이
한 줄이라 참아 줄 이유가 없다. `안막힘`만 바닥으로 센다: 「검사 없음」은 부끄럽지만
**적어 둔 것**이라 정직하고, 줄이는 데는 진짜 일이 든다.

## 쓰는 법

    python3 tools/check_defect_ledger.py            # 세고 보여 준다
    python3 tools/check_defect_ledger.py --json     # 기계가 읽을 모양
"""

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LEDGER = REPO / "ops/ledgers/defect_ledger.json"
FLOOR = REPO / "ops/defect_floor.json"

# 대장 자신과 그것을 설명하는 문서는 「검사」가 아니다. 여기서 문구를 찾으면
# 대장이 스스로를 근거로 삼는 셈이라, 어떤 거짓말도 참이 된다.
NOT_A_CHECK = {"ops/ledgers/defect_ledger.json", "ops/ledgers/온톨로지.md"}


def tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "-c", "core.quotepath=off", "ls-files"],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    return [p for p in out.stdout.splitlines() if p and not p.endswith(".pyc")]


def _read(path: str) -> str:
    try:
        return (REPO / path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def judge(items: list[dict], files: list[str]) -> list[dict]:
    """각 결함의 「막는 검사」 주장을 실물과 대조한다."""
    by_base: dict[str, list[str]] = defaultdict(list)
    for p in files:
        by_base[Path(p).name].append(p)
    searchable = [p for p in files if p not in NOT_A_CHECK]

    verdicts = []
    for item in items:
        claim = item.get("막는 검사")
        if not claim:
            verdicts.append({"id": item["id"], "판정": "안막힘", "어디": None})
            continue
        want, phrase = str(claim.get("파일", "")), str(claim.get("문구", ""))
        named = [p for p in by_base.get(Path(want).name, []) if p not in NOT_A_CHECK]
        if any(phrase in _read(p) for p in named):
            verdicts.append({"id": item["id"], "판정": "막힘", "어디": named[0]})
            continue
        # 이름 댄 파일에 없다 — 어디로 갔는지 찾아 준다. 「없다」보다 「저기 있다」가 고치기 쉽다.
        elsewhere = [p for p in searchable if phrase and phrase in _read(p)]
        if elsewhere:
            verdicts.append({"id": item["id"], "판정": "이사", "어디": elsewhere[0]})
        else:
            verdicts.append({"id": item["id"], "판정": "끊김", "어디": None})
    return verdicts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="결함 대장의 주장을 실물과 대조합니다.")
    ap.add_argument("--json", action="store_true", help="기계가 읽을 모양으로 냅니다")
    args = ap.parse_args(argv)

    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    items = ledger["항목"]
    verdicts = judge(items, tracked_files())
    tally: dict[str, int] = defaultdict(int)
    for v in verdicts:
        tally[v["판정"]] += 1

    floor = json.loads(FLOOR.read_text(encoding="utf-8")) if FLOOR.exists() else {}
    max_안막힘 = floor.get("max_안막힘")

    if args.json:
        print(json.dumps({"집계": dict(tally), "판정": verdicts}, ensure_ascii=False, indent=1))
    else:
        print(f"결함 {len(items)}건 — " + " · ".join(f"{k} {v}" for k, v in sorted(tally.items())))
        for v in verdicts:
            if v["판정"] == "이사":
                print(f"  [이사] {v['id']} — 포인터가 낡았습니다. 지금 문구가 있는 곳: {v['어디']}")
            elif v["판정"] == "끊김":
                print(f"  [끊김] {v['id']} — 그 문구가 레포 어디에도 없습니다. "
                      "검사를 되살리거나 「막는 검사」를 null로 두고 안막힘으로 적으십시오")

    ng = 0
    for 판정 in ("이사", "끊김"):
        if tally[판정]:
            print(f"NG  {판정} {tally[판정]}건 — 대장이 사실과 다릅니다")
            ng += 1
    if max_안막힘 is not None and tally["안막힘"] > max_안막힘:
        print(f"NG  안막힘 {tally['안막힘']} > 바닥 {max_안막힘} — 막지 못하는 결함이 늘었습니다")
        ng += 1
    print("OK" if not ng else f"NG {ng}")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
