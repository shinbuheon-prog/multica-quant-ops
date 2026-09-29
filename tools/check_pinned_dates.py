#!/usr/bin/env python3
"""층 자체검사가 「유도한 날짜」를 「박은 날짜」와 대조하고 있지 않은지 센다.

## 왜 (2026-09-23)

결함 대장의 `check-pinned-a-date-the-data-outgrew`가 이것이다:

>  "XOM의 TTM 창은 2025-12-31에서 끝난다"를 날짜째로 박아 뒀다. 같은 날 2026-03-31
>  10-Q 접수일을 EDGAR에서 확인해 넣자 창이 2026-06-30으로 나아갔고,
>  **데이터가 좋아졌는데 검사가 실패했다.**
>  창 끝은 공시일 레지스트리가 정하는 **파생값**인데 그 시점의 값을 상수로 적었다.
>  한계를 기록한다면서 한계를 고정한 셈이다.

그 결함을 막던 검사는 2026-09-19에 `score11_full.py`를 껍데기로 다시 지으면서
**사라졌다.** 대장은 그 뒤로도 「막힘」이라고 말하고 있었고, 그것을
`tools/check_defect_ledger.py`가 잡아 안막힘으로 되돌렸다. 이 도구가 그 자리를 다시 채운다.

CLAUDE.md의 절대 규칙이기도 하다 — 「날짜 리터럴 금지: TODAY·NOW·AS_OF를 코드에 박지
않는다. 박아 둘 날짜는 무슨 날인지로 이름 짓는다」.

## 무엇을 세고 무엇을 안 세나

**`chk()`의 기대값 자리에 온 ISO 날짜만** 센다. 코드 전체의 날짜 리터럴은 362개인데
그것을 다 막으려 들면 거짓 경보에 묻혀 아무도 안 본다. 좁히는 기준은 실측에서 나왔다:

| 자리 | 예 | 세나 |
|---|---|:--|
| **기대값** | `chk("…", EVENT['AAPL']['last'].isoformat(), '2026-06-27')` | **센다** — 데이터가 나아가면 깨진다 |
| 인자 | `chk("…", price_view(ds, cl, '2026-09-05')['price'], 11.0)` | 안 센다 — 날짜는 입력이고 기대값은 11.0이다 |
| 주석·문서 | `# ★ 2026-09-23 —` | 안 센다 — 잰 날을 적는 것은 이 레포의 규율이다 |
| 원장 | `measured_on: "2026-09-22"` | 안 센다 — 그게 원장이 하는 일이다 |

`ast`로 판다. 정규식으로 괄호를 세려 들면 중첩 호출에서 틀린다.

## 바닥

지금 박혀 있는 것을 0으로 요구하지 않는다 — `fundamentals_pipeline/`은 부분 복구본이고,
그 안의 자체검사를 고치는 것은 따로 할 일이다. **새로 박는 것만 막는다.**
허용한 것은 `ops/pinned_date_floor.json`에 **이유와 함께** 적는다.

    python3 tools/check_pinned_dates.py
    python3 tools/check_pinned_dates.py --json
"""

import argparse
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FLOOR = REPO / "ops/pinned_date_floor.json"
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def tracked_py() -> list[str]:
    out = subprocess.run(
        ["git", "-c", "core.quotepath=off", "ls-files", "*.py"],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    return sorted(out.stdout.splitlines())


def pinned_in(path: str) -> list[dict]:
    """그 파일의 `chk()` 중 기대값이 ISO 날짜 리터럴인 것."""
    try:
        tree = ast.parse((REPO / path).read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return []
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = node.func.id if isinstance(node.func, ast.Name) else None
        if name != "chk" or len(node.args) < 2:
            continue
        last = node.args[-1]
        if isinstance(last, ast.Constant) and isinstance(last.value, str) and ISO.match(last.value):
            label = node.args[0]
            found.append({
                "파일": path,
                "줄": node.lineno,
                "검사": label.value if isinstance(label, ast.Constant) else "(이름을 못 읽음)",
                "박힌날짜": last.value,
            })
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="박아 둔 날짜를 기대값으로 쓰는 검사를 셉니다.")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    floor = json.loads(FLOOR.read_text(encoding="utf-8")) if FLOOR.exists() else {}
    # 허용은 「파일 + 검사 이름」으로 적는다. 줄 번호는 위아래가 바뀌면 바로 낡는다.
    allowed = {(x["파일"], x["검사"]) for x in floor.get("허용", [])}
    바닥 = floor.get("max_박힌날짜")

    hits = [h for p in tracked_py() for h in pinned_in(p)]
    세는것 = [h for h in hits if (h["파일"], h["검사"]) not in allowed]

    if args.json:
        print(json.dumps({"전체": hits, "세는것": 세는것}, ensure_ascii=False, indent=1))
    else:
        print(f"기대값에 날짜를 박은 검사 {len(hits)}건 — 허용 {len(hits) - len(세는것)} · 세는 것 {len(세는것)}")
        for h in 세는것:
            print(f"  {h['파일']}:{h['줄']}  {h['박힌날짜']}  — {h['검사'][:56]}")

    if 바닥 is not None and len(세는것) > 바닥:
        print(f"NG  {len(세는것)} > 바닥 {바닥} — 날짜를 박은 검사가 늘었습니다. "
              "기대값을 원천에서 유도하거나, 박아도 되는 이유를 ops/pinned_date_floor.json에 적으십시오")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
