#!/usr/bin/env python3
"""제안한 루틴을 `ops/ledgers/routines.json`에 **더하기만** 한다.

## 왜 도구가 필요한가 — 두 가지 때문이다

**① `routines.json`은 사본이다.** `MANIFEST.csv`에 행이 있으니 기기가 원본이고,
`ops/ledgers/README.md`가 **「사본 파일은 레포 쪽에서 고치지 않는다」**고 적어 두었다.
2026-09-13에 그 규칙을 어겨 온톨로지.md에서 411줄이 조용히 사라진 적이 있다.
그래서 세션은 **제안만 쓰고**, 합치는 것은 기기에서 이 도구가 한다.

**② 9ae층이 키를 `.get`이 아니라 `[]`로 읽는다.** 필수 키가 하나라도 빠지면
`s9ae_routine_calendar.py`가 KeyError로 터진다. 층이 터진 뒤에 알면 늦으니 **쓰기 전에** 막는다.

## 9ae층과의 계약 (코드를 읽어 확인한 것, 2026-09-21)

| 무엇 | 어디서 확인했나 |
|---|---|
| 필수 9키를 `r[k]`로 뽑는다 | `s9ae_routine_calendar.py` 176행 |
| `마지막_실행_출처`도 `r[...]`로 읽는다 | 175행 |
| 출처가 **`null`**이라야 「출처 없음」 분기를 탄다 | `last_done()` 57행 — `{"방식": null}`은 「알 수 없는 방식」이 된다 |
| 출처 없는 루틴은 `기록_없는_이유`가 있어야 자체검사를 통과한다 | 211행 |
| 모르는 키를 더하는 것은 안전하다 | 176행이 필요한 키만 뽑아 쓴다 |

새 키(`업무`·`자리`·`호출`·`reads`·`writes`)는 그래서 9ae를 건드리지 않는다.
`fundamentals_pipeline/`은 한 글자도 고치지 않는다.
"""

import argparse
import json
from pathlib import Path
from typing import Any

ROUTINES = Path("ops/ledgers/routines.json")
PROPOSAL = Path("ops/ledgers/routines.백오피스제안.json")
AXES = Path("ops/ledgers/routines.축보강제안.json")
FLOOR = Path("ops/routines_floor.json")
VOCAB = Path("ops/ledgers/tag_vocab.json")

# 9ae 176행이 `r[k]`로 뽑는 키. 하나라도 없으면 층이 KeyError로 터진다.
REQUIRED = ("id", "이름", "주기", "언제", "누가", "시간_분", "무엇", "허용_경과일", "근거")

# 주기마다 예정일을 정하는 칸이 다르다 (9ae 자체검사 ④).
PERIOD_FIELD = {"weekly": "요일", "monthly": "일자", "quarterly": "월", "yearly": "월"}
PERIODS = ("daily", "weekly", "monthly", "quarterly", "yearly")

# `last_done()`이 아는 방식. 모르는 것을 쓰면 「알 수 없는 방식」이 되어 근거 문구가 지저분해진다.
KNOWN_KINDS = frozenset(
    {"ark_asof", "json", "max_col", "mtime", "drive_sync", "external_runs", "queue_open"}
)

# 어휘로 검사할 새 칸.
VOCAB_FIELDS = {"업무": "업무", "자리": "자리", "호출": "호출"}


def _vocab_names(path: Path) -> dict[str, set[str]]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, set[str]] = {}
    for name, term in doc["어휘"].items():
        out.setdefault(term["갈래"], set()).add(name)
    return out


def _period_shape(per: str, value: Any) -> list[str]:
    """주기 칸의 **모양**까지 본다. 있는지만 보면 부족하다 — 2026-09-21에 그걸로 층을 터뜨렸다.

    `일자`를 정수 하나로 적었더니 검사는 통과하고 `next_due()`의 `lo, hi = r['일자']`가
    TypeError로 터졌다. `routines.json`의 `_주기_규칙`이 **「monthly는 일자 창(12~18일)」**
    이라고 이미 적어 두었는데 검사가 그것을 안 읽고 있었다.
    """
    field = PERIOD_FIELD[per]
    if value is None:
        return [f"{per} 루틴은 「{field}」가 있어야 한다 (9ae 자체검사 ④)"]
    if per == "weekly":
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 6:
            return [f"요일은 0(월)~6(일) 정수여야 한다 (지금 {value!r})"]
        return []
    if per == "monthly":
        if (
            not isinstance(value, list)
            or len(value) != 2
            or not all(isinstance(x, int) and not isinstance(x, bool) for x in value)
            or not 1 <= value[0] <= value[1] <= 31
        ):
            return [
                (
                    f"일자는 **창**이라 [시작, 끝] 두 정수여야 한다 (지금 {value!r}). "
                    "예: 「10일 전후」 → [8, 12]"
                )
            ]
        return []
    if not isinstance(value, list) or not value or not all(
        isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= 12 for x in value
    ):
        return [f"월은 1~12 정수 목록이어야 한다 (지금 {value!r}). 예: 분기 → [2, 5, 8, 11]"]
    return []


def problems(r: dict[str, Any], vocab: dict[str, set[str]]) -> list[str]:
    """이 루틴을 합치면 안 되는 이유들. 비면 합쳐도 된다."""
    out: list[str] = []
    for key in REQUIRED:
        if key not in r:
            out.append(f"필수 키 없음: {key} — 9ae가 KeyError로 터진다")
        elif r[key] in ("", None):
            out.append(f"필수 키가 비었음: {key}")

    if "마지막_실행_출처" not in r:
        out.append("필수 키 없음: 마지막_실행_출처 — 9ae 175행이 [] 로 읽는다")
    else:
        src = r["마지막_실행_출처"]
        if not src:  # null 또는 {} → 「출처 없음」 분기
            if not r.get("기록_없는_이유"):
                out.append("출처가 없으면 기록_없는_이유가 있어야 한다 (9ae 자체검사 211행)")
        elif not isinstance(src, dict):
            out.append("마지막_실행_출처는 객체이거나 null이어야 한다")
        else:
            kind = src.get("방식")
            if kind is None:
                out.append(
                    "출처를 쓸 거면 방식이 있어야 한다. 「모른다」를 적으려면 "
                    "{\"방식\": null}이 아니라 마지막_실행_출처 자체를 null로 둔다"
                )
            elif kind not in KNOWN_KINDS:
                out.append(f"9ae가 모르는 방식: {kind} (아는 것: {', '.join(sorted(KNOWN_KINDS))})")

    per = r.get("주기")
    if per not in PERIODS:
        out.append(f"주기는 {PERIODS} 중 하나여야 한다 (지금 {per!r})")
    elif per in PERIOD_FIELD:
        out.extend(_period_shape(per, r.get(PERIOD_FIELD[per])))

    if not isinstance(r.get("허용_경과일"), int):
        out.append("허용_경과일은 정수여야 한다")

    for field, category in VOCAB_FIELDS.items():
        value = r.get(field)
        if value is None:
            out.append(f"새 칸이 비었음: {field}")
        elif value not in vocab.get(category, set()):
            out.append(f"{field}={value!r} 가 어휘에 없다 (tag_vocab.json 갈래 {category})")

    # `호출_결함`은 **거부 사유가 아니다.** 결함이 있어도 등록은 돼야 한다 — 그게 사실이고,
    # 적어 두지 않으면 아무도 세지 않는다(2026-09-21에 「커넥터가 안 붙었다」를 즉석 칸에
    # 적어 뒀다가 그렇게 묻힐 뻔했다). 모양만 본다.
    defect = r.get("호출_결함")
    if defect is not None and (not isinstance(defect, str) or not defect.strip()):
        out.append("호출_결함은 비어 있지 않은 문자열이어야 한다 (없으면 키를 아예 쓰지 않는다)")

    return out


def defects(rows: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """「저절로 돈다고 적어 놓고 실은 못 도는」 루틴들. 이 목록이 비는 것이 목표다."""
    return [
        (r["id"], str(r["호출_결함"]))
        for r in rows
        if r.get("호출_결함") and r.get("호출") in ("자동", "반자동")
    ]


def missing_floor(existing: list[dict[str, Any]], root: Path) -> list[str]:
    """원장에서 **사라진** 루틴 id. 바닥 아래로 내려가면 그 자체가 사고다.

    ★ 2026-09-21 — `tag-refresh`가 조용히 사라졌다
      기기에서 돈 Cowork 세션이 routines.json을 통째로 다시 쓰면서 한 줄을 흘렸다.
      서식까지 함께 바뀌어 diff가 「+45 −212」로 보였고, **사람이 루틴 수를 손으로
      세기 전까지 아무도 몰랐다.** 원장을 통째로 다시 쓰면 무엇이 빠졌는지 diff로는
      안 보인다 — 2026-09-13 온톨로지 411줄과 같은 모양이다.

    더하는 것은 자유다. 이건 바닥이지 정답이 아니다.
    """
    path = root / FLOOR
    if not path.exists():
        return []
    floor = json.loads(path.read_text(encoding="utf-8"))["있어야_하는_id"]
    have = {r.get("id") for r in existing}
    return [rid for rid in floor if rid not in have]


AXIS_FIELDS = ("업무", "자리", "호출")


def backfill_axes(
    existing: list[dict[str, Any]], root: Path
) -> tuple[list[tuple[str, dict[str, str]]], list[tuple[str, list[str]]]]:
    """기존 루틴의 빈 업무·자리·호출을 제안 파일에서 채운다.

    ★ 왜 이 도구에 붙였나 (2026-09-21)
      어휘에 세 축을 만들고 새 루틴에만 붙였더니 원장 20행 중 16행이 빈칸이었다.
      채우려고 버튼을 새로 만들면 사람이 눌러야 할 것이 하나 더 는다 — 기기에서
      `add-routines.ps1`이 이미 이 도구를 부르므로 **같은 버튼에 태운다.**

    두 가지는 하지 않는다: 이미 채워진 칸을 덮지 않고, 어휘에 없는 값은 쓰지 않는다.
    """
    path = root / AXES
    if not path.exists():
        return [], []
    vocab = _vocab_names(root / VOCAB)
    제안 = json.loads(path.read_text(encoding="utf-8"))["축"]
    by_id = {r["id"]: r for r in existing}

    채울것: list[tuple[str, dict[str, str]]] = []
    거부: list[tuple[str, list[str]]] = []
    for rid, 값 in 제안.items():
        row = by_id.get(rid)
        if row is None:
            거부.append((rid, ["원장에 없는 id"]))
            continue
        이미 = [f for f in AXIS_FIELDS if str(row.get(f) or "").strip()]
        if 이미:
            continue  # 사람이 이미 적은 것은 건드리지 않는다
        why = [
            f"{f}={값.get(f)!r} — 어휘 {f}에 없습니다"
            for f in AXIS_FIELDS
            if 값.get(f) not in vocab.get(f, set())
        ]
        (거부.append((rid, why)) if why else 채울것.append((rid, 값)))
    return 채울것, 거부


def run(root: Path, *, write: bool) -> int:
    routines_path = root / ROUTINES
    doc = json.loads(routines_path.read_text(encoding="utf-8"))
    existing = doc["루틴"]
    have = {r["id"] for r in existing}

    사라진 = missing_floor(existing, root)
    if 사라진:
        print(f"★ 원장에서 루틴 {len(사라진)}개가 사라졌습니다 — {', '.join(사라진)}")
        print("  바닥(ops/routines_floor.json) 아래로 내려갔습니다. 합치기 전에 이것부터 봅니다.")
        print("  되살리려면: git checkout origin/<브랜치> -- ops/ledgers/routines.json")
        print("  정말로 그만둔 루틴이면 바닥 목록에서 빼고 「지운_것」에 왜인지 적으십시오.")
        return 1

    proposal_path = root / PROPOSAL
    if not proposal_path.exists():
        print(f"제안 파일이 없습니다: {PROPOSAL}")
        return 0
    proposed = json.loads(proposal_path.read_text(encoding="utf-8"))["루틴"]
    vocab = _vocab_names(root / VOCAB)

    ok: list[dict[str, Any]] = []
    refused: list[tuple[str, list[str]]] = []
    already: list[str] = []
    for r in proposed:
        rid = r.get("id", "(id 없음)")
        if rid in have:
            # ★ 2026-09-21 — 이건 결함이 아니라 **이미 끝난 상태**다.
            #   전에는 거부로 세어 종료코드 1을 냈고, 기기의 add-routines.ps1이 그걸
            #   「거부됐다」로 읽어 노란 경고를 띄웠다. 합친 뒤 한 번 더 눌러 확인하는
            #   것이 정상인데, 그때마다 실패처럼 보였다.
            already.append(rid)
            continue
        why = problems(r, vocab)
        (ok.append(r) if not why else refused.append((rid, why)))

    채울것, 축거부 = backfill_axes(existing, root)

    print(f"지금 루틴 {len(existing)}개  ·  제안 {len(proposed)}개")
    print(f"합칠 수 있는 것 {len(ok)}  ·  거부 {len(refused)}")
    if already:
        print(f"이미 합쳐져 있는 것 {len(already)} — {', '.join(sorted(already))}")
    if 채울것 or 축거부:
        print(f"기존 행에 채울 축 {len(채울것)}  ·  거부 {len(축거부)}")
    for rid, why in refused:
        print(f"\n  ✗ {rid}")
        for line in why:
            print(f"      {line}")
    if ok:
        print()
        for r in ok:
            print(f"  + {r['id']:20s} {r['주기']:10s} {r['업무']}·{r['자리']}·호출 {r['호출']}")
        for rid, why in defects(ok):
            print(f"\n  ⚠ {rid} — 저절로 돈다고 적혀 있지만 아직 제구실을 못 합니다")
            print(f"      {why}")

    for rid, why in 축거부:
        print(f"\n  ✗ (축) {rid}")
        for line in why:
            print(f"      {line}")

    if refused or 축거부:
        print("\n거부된 것이 있어 아무것도 쓰지 않았습니다 — 반쯤 합치면 9ae가 터집니다.")
        return 1
    if not ok and not 채울것:
        print("\n더할 것도 채울 것도 없습니다.")
        return 0
    if not write:
        print("\n(--write 를 주면 실제로 씁니다. 지금은 아무것도 쓰지 않았습니다)")
        return 0

    for rid, 값 in 채울것:
        row = next(r for r in existing if r["id"] == rid)
        for field in AXIS_FIELDS:
            row[field] = 값[field]
        row["축_근거"] = 값.get("근거", "")
    doc["루틴"] = existing + ok
    indent = len(routines_path.read_text(encoding="utf-8").split("\n")[1].rstrip()) - len(
        routines_path.read_text(encoding="utf-8").split("\n")[1].strip()
    )
    routines_path.write_text(
        json.dumps(doc, ensure_ascii=False, indent=indent or 1) + "\n", encoding="utf-8"
    )
    print(f"\n{ROUTINES} — {len(ok)}개를 더하고 {len(채울것)}행의 축을 채웠습니다 "
          f"(루틴 {len(doc['루틴'])}개).")
    print("※ 커밋은 사람이 합니다. 이 파일은 사본이라 기기가 원본입니다.")
    return 0


def self_test() -> int:
    """이 도구는 자체검사가 관례다 (`ledger_backup.py`와 같다)."""
    vocab = {"업무": {"백오피스"}, "자리": {"Gmail"}, "호출": {"수동", "반자동", "자동"}}
    base = {
        "id": "x", "이름": "x", "주기": "weekly", "요일": 3, "언제": "x", "누가": "사람",
        "시간_분": 5, "무엇": "x", "허용_경과일": 7, "근거": "x",
        "마지막_실행_출처": None, "기록_없는_이유": "아직 기록이 없다",
        "업무": "백오피스", "자리": "Gmail", "호출": "수동",
    }
    cases: list[tuple[str, dict[str, Any], str]] = [
        ("온전한 것은 통과", base, ""),
        ("필수 키가 빠지면 잡는다", {k: v for k, v in base.items() if k != "누가"}, "필수 키 없음: 누가"),
        ("출처 없는데 이유가 없으면 잡는다",
         {**base, "기록_없는_이유": ""}, "기록_없는_이유"),
        ("{\"방식\": null} 은 출처 없음이 아니다",
         {**base, "마지막_실행_출처": {"방식": None}}, "마지막_실행_출처 자체를 null"),
        ("모르는 방식은 잡는다",
         {**base, "마지막_실행_출처": {"방식": "텔레파시", "파일": "x"}}, "모르는 방식"),
        ("weekly인데 요일이 없으면 잡는다",
         {k: v for k, v in base.items() if k != "요일"}, "「요일」가 있어야"),
        ("어휘에 없는 자리는 잡는다", {**base, "자리": "팩스"}, "어휘에 없다"),
        ("허용_경과일이 글자면 잡는다", {**base, "허용_경과일": "7"}, "정수여야"),
        # ↓ 2026-09-21에 실제로 9ae를 터뜨린 값. 도구는 통과시켰고 층이 거부했다.
        ("monthly 일자를 정수로 적으면 잡는다 (실제로 층을 터뜨린 값)",
         {**base, "주기": "monthly", "요일": None, "일자": 5}, "[시작, 끝]"),
        ("monthly 일자 창이 뒤집히면 잡는다",
         {**base, "주기": "monthly", "요일": None, "일자": [12, 3]}, "[시작, 끝]"),
        ("monthly 일자 창이 맞으면 통과", {**base, "주기": "monthly", "요일": None, "일자": [8, 12]}, ""),
        ("요일이 범위를 넘으면 잡는다", {**base, "요일": 9}, "0(월)~6(일)"),
        ("quarterly 월이 정수 하나면 잡는다",
         {**base, "주기": "quarterly", "요일": None, "월": 5}, "정수 목록"),
        ("quarterly 월 목록이 맞으면 통과",
         {**base, "주기": "quarterly", "요일": None, "월": [2, 5, 8, 11]}, ""),
        ("호출_결함이 있어도 거부하지 않는다 (사실이니까)",
         {**base, "호출": "반자동", "호출_결함": "커넥터가 안 붙었다"}, ""),
        ("호출_결함이 빈 문자열이면 잡는다",
         {**base, "호출_결함": "  "}, "비어 있지 않은 문자열"),
    ]
    bad = 0
    for label, row, expect in cases:
        found = problems(row, vocab)
        hit = (not found) if not expect else any(expect in f for f in found)
        print(f"  {'OK' if hit else 'NG'} {label}" + ("" if hit else f"  → {found}"))
        bad += 0 if hit else 1
    print(f"\n  OK {len(cases) - bad} · NG {bad}")
    return 1 if bad else 0


def gap(root: Path) -> int:
    """①번 갭을 **숫자로** 낸다 — 「업무 n개 중 자동 호출 m개」.

    지금까지 이 갭은 말로만 있었다. 말로 있는 것은 좋아졌는지 나빠졌는지 알 수 없다.
    """
    doc = json.loads((root / ROUTINES).read_text(encoding="utf-8"))
    rows = doc["루틴"]
    registry = root / "ops/ledgers/assets.jsonl"
    known: set[str] = set()
    if registry.exists():
        known = {
            json.loads(line)["asset_id"]
            for line in registry.read_text(encoding="utf-8").splitlines()
            if line.strip()
        }

    def tally(field: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in rows:
            counts[r.get(field) or "(안 적힘)"] = counts.get(r.get(field) or "(안 적힘)", 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    print(f"루틴 {len(rows)}개")
    for field in ("업무", "자리", "호출", "누가"):
        line = " · ".join(f"{k} {v}" for k, v in tally(field).items())
        print(f"  {field:4s} {line}")

    auto = sum(1 for r in rows if r.get("호출") == "자동")
    half = sum(1 for r in rows if r.get("호출") == "반자동")
    unwritten = sum(1 for r in rows if not r.get("호출"))
    broken = defects(rows)
    print(f"\n  ── 호출 갭 : 자동 {auto} · 반자동 {half} · 나머지 {len(rows) - auto - half}")
    if unwritten:
        print(f"     (그중 {unwritten}개는 호출 칸이 아직 비어 있습니다 — 세기 전에 적어야 합니다)")
    print(f"  ── 그중 결함이 적힌 것 {len(broken)} — 저절로 돈다고 적혀 있지만 못 돕니다")
    for rid, why in broken:
        print(f"     {rid:18s} {why[:72]}")

    pointers = [(r["id"], a) for r in rows for a in (r.get("reads", []) + r.get("writes", []))]
    missing = [(rid, a) for rid, a in pointers if a not in known]
    print(f"  ── 자산 포인터 {len(pointers)}개 중 원장에 없는 것 {len(missing)}")
    for rid, a in missing:
        print(f"     {rid:18s} → {a}")
    if missing:
        print("     이 포인터들이 곧 다음 일감입니다 — 들이면 업무와 자산이 이어집니다.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="제안한 루틴을 routines.json에 더합니다.")
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--write", action="store_true", help="실제로 합칩니다 (기본은 점검)")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--gap", action="store_true", help="업무·자리·호출 분포와 빈 칸을 셉니다")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.gap:
        return gap(args.root)
    return run(args.root, write=args.write)


if __name__ == "__main__":
    raise SystemExit(main())
