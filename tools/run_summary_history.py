"""run_summary 추세 파일 — 회차마다 ok · ng · died · ran 한 줄을 쌓는다 (2026-10-15, 피드백 루프 설계 ③).

★ 왜
  ops/quant/run_summary.json은 **가장 최근 회차 하나**만 담아 「NG 5 · 터진 12가 3회차째 같은 값인지」를 볼 수 없었다.
  이 도구는 그 한 줄을 ops/quant/run_summary_history.csv에 쌓아 추세를 읽을 수 있게 한다. **해석하지 않는다** — 숫자만 적는다.

★ 규칙
  · 한 줄 = 한 measured_on(측정일). 같은 날짜를 다시 돌리면 그 줄을 **덮는다**(하루에 두 번 돌아도 한 줄 — 마지막 회차 값).
  · run_summary.json이 없거나 측정일 · 숫자를 못 읽으면 아무것도 쓰지 않고 종료코드 1(지어내지 않는다).
  · 날짜 오름차순으로 다시 쓴다. 줄바꿈은 LF.
  · 이 도구는 run_summary.json을 읽기만 한다. 파이프라인 값을 바꾸지 않는다.

★ 산출 ops/quant/run_summary_history.csv
  measured_on · ok · ng · died · ran

★ 쓰는 법
  python3 tools/run_summary_history.py --summary ops/quant/run_summary.json --out ops/quant/run_summary_history.csv
  python3 tools/run_summary_history.py --self-test
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import tempfile

COLS = ["measured_on", "ok", "ng", "died", "ran"]
NUM_COLS = COLS[1:]
OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def row_from_summary(summary: dict) -> dict:
    """run_summary.json 내용 → 한 줄. 측정일이 날짜가 아니거나 숫자가 아니면 ValueError(지어내지 않는다)."""
    try:
        day = dt.date.fromisoformat(str(summary["measured_on"]))
        nums = {c: int(summary[c]) for c in NUM_COLS}
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"run_summary를 읽지 못했다: {e!r}") from e
    return {"measured_on": day.isoformat(), **{c: str(v) for c, v in nums.items()}}


def upsert(row: dict, path: str) -> int:
    """같은 measured_on 줄을 덮고 날짜 오름차순으로 쓴다. 돌려주는 것: 쓴 뒤 줄 수."""
    rows: list[dict] = []
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f)
            if rd.fieldnames != COLS:
                raise ValueError(f"{path}: 머리글이 {COLS}가 아니다 — 덮지 않는다")
            rows = [r for r in rd if r["measured_on"] != row["measured_on"]]
    rows.append(row)
    rows.sort(key=lambda r: r["measured_on"])
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def self_test() -> bool:
    base = {"measured_on": "2026-10-13", "ok": 774, "ng": 5, "died": 12, "ran": 77, "skipped": 29}
    chk("한 줄 변환(다른 키는 버린다)", row_from_summary(base),
        {"measured_on": "2026-10-13", "ok": "774", "ng": "5", "died": "12", "ran": "77"})
    for name, bad in [("측정일 없음", {k: v for k, v in base.items() if k != "measured_on"}),
                      ("측정일이 날짜가 아님", dict(base, measured_on="어제")),
                      ("숫자가 아님", dict(base, ng="많음")),
                      ("숫자 키 없음", {k: v for k, v in base.items() if k != "died"})]:
        try:
            row_from_summary(bad)
            chk(name + " → ValueError", "통과함", "ValueError")
        except ValueError:
            chk(name + " → ValueError", "ValueError", "ValueError")
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "h.csv")
        chk("첫 쓰기는 1줄", upsert(row_from_summary(base), p), 1)
        chk("나중 날짜가 뒤로", upsert(row_from_summary(dict(base, measured_on="2026-10-20", ng=4)), p), 2)
        chk("이른 날짜가 앞으로(오름차순)", upsert(row_from_summary(dict(base, measured_on="2026-10-06", ng=6)), p), 3)
        chk("같은 날짜는 덮는다(줄 수 그대로)", upsert(row_from_summary(dict(base, ng=9)), p), 3)
        with open(p, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        chk("날짜 순서", [r["measured_on"] for r in rows], ["2026-10-06", "2026-10-13", "2026-10-20"])
        chk("덮은 값", [r["ng"] for r in rows], ["6", "9", "4"])
        with open(p, "rb") as f:
            chk("LF 줄바꿈", b"\r\n" in f.read(), False)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write("a,b\n1,2\n")
        try:
            upsert(row_from_summary(base), p)
            chk("머리글이 다르면 덮지 않는다", "덮음", "ValueError")
        except ValueError:
            chk("머리글이 다르면 덮지 않는다", "ValueError", "ValueError")
    print(f"  자체검사 OK {OK} · NG {NG}")
    return NG == 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", default="ops/quant/run_summary.json")
    ap.add_argument("--out", default="ops/quant/run_summary_history.csv")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return 0 if self_test() else 1
    try:
        with open(a.summary, encoding="utf-8") as f:
            row = row_from_summary(json.load(f))
        n = upsert(row, a.out)
    except (OSError, ValueError) as e:
        print(f"run_summary_history: 쓰지 않았다 — {e}", file=sys.stderr)
        return 1
    print(f"{a.out}: {row['measured_on']} ok {row['ok']} · ng {row['ng']} · died {row['died']} · ran {row['ran']} ({n}줄)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
