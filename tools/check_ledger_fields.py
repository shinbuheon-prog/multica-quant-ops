#!/usr/bin/env python3
"""원장의 **필드 이름**이 어휘에 선언돼 있는지 대조한다.

## 왜 (2026-09-23) — 온톨로지 에이전트 부활 신호가 찼다

`온톨로지.md` 803행이 상시 에이전트를 두지 않기로 하면서 조건을 적어 두었다:

>  나중에 실제로 용어 충돌이 반복되면 … 그때 전담 스케줄 작업 도입을 재검토하는 게
>  낫다고 판단합니다. **이 판단이 바뀔 만한 신호가 보이면(예: 이 문서 없이 만들어진
>  필드가 발견된다거나) 재검토하십시오.**

세어 보니 `routines.json`의 필드 **21개가 전부 선언돼 있지 않았다.** 검사 ①은 라벨의
**값**(quant·repo·영업…)만 보고 **이름**은 아무도 안 봤다. `_설명`·`_원칙`은 산문이라
검사가 못 읽는다. 이번 세션에 내가 더한 `자리`·`스킬`도 아무 데도 선언하지 않았다.

**답은 상시 에이전트가 아니라 검사다**(사용자 결정 2026-09-23). `온톨로지.md`가
「상시 에이전트는 운영 비용만 늘린다」고 적은 판단과 같은 줄이고, 그 문서가 든 대안
1번(「가벼운 용어 정합성 체크」)이 정확히 이 모양이다.

## 무엇을 대조하나

**둘을 본다 — 필드 이름과 자산 id 접두.**

| | 선언 | 실물 |
|---|---|---|
| 필드 이름 | 갈래 `루틴필드` | 각 행이 실제로 쓰는 키 |
| 자산 접두 | 갈래 `자산접두` (`접두_repo` …) | `reads`·`writes` 포인터의 앞머리 |

접두를 같이 보는 이유는 **낱말을 나눠 쓰기 때문**이다. `repo`·`desk`·`biz`는
scope·locus 라벨로도 쓰이는데 뜻이 다르다 — 접두는 **id를 짓는 규칙**이고 라벨은
**그 자산이 어떤 것인가**다. 선언하지 않으면 같은 이름이 세 가지를 가리키게 된다.
`locus_desk`가 이미 그 충돌을 키 접두로 푼 선례다.

- **미선언** — 원장이 쓰는데 어휘에 없다. 새 필드를 선언 없이 만든 것이다 → NG
- **안 쓰는 선언** — 어휘에 있는데 아무 행도 안 쓴다. 필드를 지우고 선언만 남은 것이다 → NG
- **미선언 접두** — 포인터의 앞머리가 어휘에 없다 → NG
- **설명 없는 미해소** — 포인터가 자산 원장에서 안 풀리는데 그 루틴에
  `기록_없는_이유`가 없다 → NG. **안 풀리는 것 자체는 NG가 아니다** —
  지금 12회 참조가 전부 안 풀리고, 그건 레포가 Cowork·캘린더·메일을 못 읽기 때문이다.
  막는 것은 **왜 못 읽는지 안 적고 포인터만 늘리는 것**이다

둘 다 0을 요구한다. 어느 쪽이든 **선언과 실물이 갈라진 것**이고, 고치는 비용이 한 줄이다.

`_`로 시작하는 최상위 키(`_설명`·`_원칙`·`_주기_규칙`·`_출처`)는 원장의 머리말이지
행의 필드가 아니므로 세지 않는다.

    python3 tools/check_ledger_fields.py
    python3 tools/check_ledger_fields.py --json
"""

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VOCAB = REPO / "ops/ledgers/tag_vocab.json"
갈래 = "루틴필드"
# 제안 파일(routines.백오피스제안.json 등)도 같은 어휘를 써야 한다 — 제안이 본 원장으로
# 옮겨 갈 때 선언 없는 필드가 같이 따라 들어오는 것이 정확히 막으려는 것이다.
LEDGERS = sorted(REPO.glob("ops/ledgers/routines*.json"))
ASSETS = REPO / "ops/ledgers/assets.jsonl"
접두갈래 = "자산접두"
# 어휘 키는 `접두_repo`인데 실제 id는 `repo:`로 시작한다 — locus_desk가 쓴 방식이다.
접두머리 = "접두_"


def declared() -> set[str]:
    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))["어휘"]
    return {k for k, x in vocab.items() if isinstance(x, dict) and x.get("갈래") == 갈래}


def declared_prefixes() -> set[str]:
    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))["어휘"]
    return {
        k[len(접두머리):] for k, x in vocab.items()
        if isinstance(x, dict) and x.get("갈래") == 접두갈래 and k.startswith(접두머리)
    }


def asset_ids() -> set[str]:
    if not ASSETS.exists():
        return set()
    return {
        json.loads(line)["asset_id"]
        for line in ASSETS.read_text(encoding="utf-8").splitlines() if line.strip()
    }


def pointers() -> list[dict]:
    """reads·writes 포인터 — 어느 루틴의 것이고 그 루틴이 왜 못 읽는지 적었는가."""
    out = []
    for path in LEDGERS:
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = payload.get("루틴") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            continue
        name = path.relative_to(REPO).as_posix()
        for row in rows:
            if not isinstance(row, dict):
                continue
            사유 = str(row.get("기록_없는_이유") or "").strip()
            for 칸 in ("reads", "writes"):
                for ptr in row.get(칸) or []:
                    out.append({"원장": name, "루틴": row.get("id"), "칸": 칸,
                                "포인터": ptr, "사유": 사유})
    return out


def used() -> dict[str, list[str]]:
    """필드 이름 → 그 이름을 쓰는 원장 파일들."""
    out: dict[str, list[str]] = {}
    for path in LEDGERS:
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = payload.get("루틴") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            continue
        name = path.relative_to(REPO).as_posix()
        for row in rows:
            if not isinstance(row, dict):
                continue
            for key in row:
                out.setdefault(key, [])
                if name not in out[key]:
                    out[key].append(name)
    # ★ 2026-10-12 — 행 패치 제안(`{"행들": [{id, 이전, 이후}]}`, tools/patch_routine.py 입력)의 `이후` 키도
    #   쓰임으로 센다. 전에는 이 모양을 통째로 건너뛰어, 패치가 선언 없는 새 칸을 원장에 넣어도 몰랐다.
    #   새 칸(확인_방식)을 선언만 하고 원본 반영을 기다리는 동안 「안 쓰는 선언」으로 막히지도 않는다.
    for path in LEDGERS:
        payload = json.loads(path.read_text(encoding="utf-8"))
        patches = payload.get("행들") if isinstance(payload, dict) else None
        if not isinstance(patches, list):
            continue
        name = path.relative_to(REPO).as_posix()
        for patch in patches:
            for key in (patch.get("이후") or {}) if isinstance(patch, dict) else {}:
                out.setdefault(key, [])
                if name not in out[key]:
                    out[key].append(name)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="원장 필드 이름이 선언돼 있는지 대조합니다.")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    선언, 쓰임 = declared(), used()
    미선언 = {k: v for k, v in sorted(쓰임.items()) if k not in 선언}
    안쓰는선언 = sorted(선언 - set(쓰임))

    접두선언, ids, ptrs = declared_prefixes(), asset_ids(), pointers()
    미선언접두 = sorted({p["포인터"].split(":")[0] for p in ptrs
                       if p["포인터"].split(":")[0] not in 접두선언})
    미해소 = [p for p in ptrs if p["포인터"] not in ids]
    설명없는미해소 = [p for p in 미해소 if not p["사유"]]

    if args.json:
        print(json.dumps({"선언": sorted(선언), "쓰임": 쓰임,
                          "미선언": 미선언, "안_쓰는_선언": 안쓰는선언,
                          "접두선언": sorted(접두선언), "미선언접두": 미선언접두,
                          "미해소": 미해소, "설명없는미해소": 설명없는미해소},
                         ensure_ascii=False, indent=1))
    else:
        print(f"루틴 원장 필드 — 선언 {len(선언)} · 쓰임 {len(쓰임)} "
              f"· 미선언 {len(미선언)} · 안 쓰는 선언 {len(안쓰는선언)}")
        for k, files in 미선언.items():
            print(f"  [미선언] {k}  — {', '.join(files)}")
        for k in 안쓰는선언:
            print(f"  [안 쓰는 선언] {k}")
        print(f"자산 접두 — 선언 {len(접두선언)} · 포인터 {len(ptrs)}회 "
              f"· 미해소 {len(미해소)} (설명 있음 {len(미해소) - len(설명없는미해소)})")
        for k in 미선언접두:
            print(f"  [미선언 접두] {k}:")
        for p in 설명없는미해소:
            print(f"  [설명 없는 미해소] {p['루틴']}.{p['칸']} → {p['포인터']}")

    ng = 0
    if 미선언접두:
        print(f"NG  미선언 접두 {len(미선언접두)}건 — tag_vocab.json에 갈래 「{접두갈래}」로 "
              f"「{접두머리}<이름>」을 적으십시오")
        ng += 1
    if 설명없는미해소:
        print(f"NG  설명 없는 미해소 {len(설명없는미해소)}건 — 포인터가 자산 원장에서 안 풀리면 "
              "그 루틴에 「기록_없는_이유」로 **왜 못 읽는지** 적으십시오")
        ng += 1
    if 미선언:
        print(f"NG  미선언 {len(미선언)}건 — tag_vocab.json에 갈래 「{갈래}」로 "
              "이름·정의·「무엇이 아닌가」를 적으십시오")
        ng += 1
    if 안쓰는선언:
        print(f"NG  안 쓰는 선언 {len(안쓰는선언)}건 — 필드를 지웠으면 선언도 지우십시오")
        ng += 1
    print("OK" if not ng else f"NG {ng}")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
