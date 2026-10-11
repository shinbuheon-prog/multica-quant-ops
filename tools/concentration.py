"""집중도(가상) — 코어 종목을 동일가중으로 놓고 종목 · 바구니 · 섹터 단위 쏠림을 잰다 (2026-10-12 마스터플랜 §5 R-2).

★ 왜
  실제 보유 비중은 레포에 없고 올리지도 않는다. 그래서 「코어 종목을 똑같이 담았다면」이라는 **가상 비중**으로
  어디에 쏠려 있는지만 본다(대표 결정 2026-10-12: 가상 비중 = 코어 동일가중).
  종목 단위 UCITS 5/10/40(Directive 2009/65/EC Art. 52)은 동일가중이면 종목 수만으로 답이 정해진다(20종목 미만이면
  전 종목이 5% 초과라 늘 초과, 20종목 이상이면 늘 정상) — 정보가 없으므로 표에 「참고」로만 두고, 경고는
  **바구니 · 섹터 단위**로 낸다: 한 바구니 또는 섹터가 가상 비중 40% 초과면 「집중 주의」.
  새 점수가 아니다 — 명단과 매핑을 세어 옮긴 값이다.

★ 입력 (읽기만 한다)
  코어 명단   ops/ledgers/core_watch.csv에서 status가 「편입」·「보유」인 ticker만 — fundamentals_pipeline/s9ac_core_screen.py ·
              tools/build_web_dash.py의 CORE_STATUS와 같은 정의(대기 · 관찰은 같은 파일에 적혀도 코어가 아니다).
              사람 소유라 쓰지 않고, Excel 저장본을 위해 utf-8-sig → cp949 순으로 읽는다(human_csv.py와 같은 규칙).
  바구니      fundamentals_pipeline/baskets_seed.csv (ticker → basket · basket_name) — 파이프라인 basket_build가 잇는 씨앗
  섹터        ops/fundamentals/universe.csv (ticker → sector)
  매핑이 없는 종목은 지어내지 않는다 — 「(바구니 없음)」 · 「(섹터 없음)」 줄에 모으고 상태를 「매핑 없음」으로 둔다.

★ 산출  ops/quant/concentration.csv
  단위    UCITS(5/10/40 요약 한 줄) · 바구니 · 섹터 · 종목
  이름    바구니는 「B1 테크·소프트웨어·반도체」처럼 코드+이름, 섹터는 universe의 코드 그대로
  가상비중 % (소수 둘째 자리) · 종목수 · 상태 · 종목(공백 구분)
  상태    바구니 · 섹터: 「집중 주의」(> 40%) / 「정상」 / 「매핑 없음」
          종목: 「10% 초과」 / 「5% 초과」 / 「정상」
          UCITS: 5% 초과 종목의 합이 40% 초과이거나 10% 초과 종목이 있으면 「참고: 초과」, 아니면 「정상」 — 경고가 아니다
  보유 · 평단 · NAV · 평가금액은 입력에도 출력에도 없다.

★ 쓰는 법
  python3 tools/concentration.py [--core …] [--baskets …] [--universe …] [--out ops/quant/concentration.csv]
  python3 tools/concentration.py --self-test
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import sys

COLS = ["단위", "이름", "가상비중", "종목수", "상태", "종목"]
GROUP_LIMIT = 40.0       # 바구니 · 섹터 · UCITS 묶음 합 한도(%)
NAME_5, NAME_10 = 5.0, 10.0
NO_BASKET, NO_SECTOR = "(바구니 없음)", "(섹터 없음)"
CORE_STATUS = ("편입", "보유")   # s9ac_core_screen.py · build_web_dash.py와 같은 정의
UCITS_OVER = "참고: 초과"


def read_rows(path: str) -> list[dict]:
    """utf-8-sig로 읽고, 안 되면 cp949(사람이 Excel로 저장한 판 — 2026-09-08 실제로 터졌다)."""
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        return list(csv.DictReader(io.StringIO(text, newline="")))
    raise UnicodeDecodeError("concentration", raw, 0, 1, f"{path}: utf-8도 cp949도 아니다")


def load_core(path: str) -> list[str]:
    """status가 편입 · 보유인 고유 티커(파일 순서)."""
    seen, out = set(), []
    for r in read_rows(path):
        t = (r.get("ticker") or "").strip()
        if t and t not in seen and (r.get("status") or "").strip() in CORE_STATUS:
            seen.add(t)
            out.append(t)
    return out


def _pct(x: float) -> str:
    return f"{x:.2f}"


def build(core: list[str], baskets: dict[str, str], sectors: dict[str, str]) -> list[dict]:
    """core: 티커 목록 · baskets: 티커 → 「B1 이름」 · sectors: 티커 → 섹터 코드. 순수 계산."""
    if not core:
        raise ValueError("코어 명단이 비었다 — 가상 비중을 낼 수 없다")
    w = 100.0 / len(core)
    rows: list[dict] = []

    over5 = [t for t in core if w > NAME_5]
    over10 = [t for t in core if w > NAME_10]
    s5 = w * len(over5)
    rows.append({"단위": "UCITS", "이름": "5% 초과 종목 합(5/10/40)", "가상비중": _pct(s5), "종목수": len(over5),
                 "상태": UCITS_OVER if s5 > GROUP_LIMIT or over10 else "정상", "종목": " ".join(sorted(over5))})

    for unit, mapping, missing in (("바구니", baskets, NO_BASKET), ("섹터", sectors, NO_SECTOR)):
        groups: dict[str, list[str]] = {}
        for t in core:
            groups.setdefault(mapping.get(t) or missing, []).append(t)
        for name, ts in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            share = w * len(ts)
            status = "매핑 없음" if name == missing else ("집중 주의" if share > GROUP_LIMIT else "정상")
            rows.append({"단위": unit, "이름": name, "가상비중": _pct(share), "종목수": len(ts),
                         "상태": status, "종목": " ".join(sorted(ts))})

    for t in sorted(core):
        status = "10% 초과" if w > NAME_10 else ("5% 초과" if w > NAME_5 else "정상")
        rows.append({"단위": "종목", "이름": t, "가상비중": _pct(w), "종목수": 1, "상태": status, "종목": t})
    return rows


def write_csv(rows: list[dict], path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        wr.writeheader()
        wr.writerows(rows)


def self_test() -> bool:
    ok = ng = 0

    def chk(name, a, b):
        nonlocal ok, ng
        good = a == b
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
        ok += good
        ng += (not good)

    core = [f"T{i:02d}" for i in range(22)]
    bk = {t: ("B1 테크" if i < 10 else "B3 금융") for i, t in enumerate(core)}
    sc = {t: ("semi" if i < 5 else "soft") for i, t in enumerate(core) if i < 21}
    rows = build(core, bk, sc)
    by = {(r["단위"], r["이름"]): r for r in rows}
    chk("22종목 동일가중 → 종목당 4.55% · 정상", (by[("종목", "T00")]["가상비중"], by[("종목", "T00")]["상태"]), ("4.55", "정상"))
    chk("종목 단위 UCITS는 구조상 정상", (by[("UCITS", "5% 초과 종목 합(5/10/40)")]["상태"]), "정상")
    chk("바구니 10/22 = 45.45% → 집중 주의", (by[("바구니", "B1 테크")]["가상비중"], by[("바구니", "B1 테크")]["상태"]), ("45.45", "집중 주의"))
    chk("바구니 12/22 = 54.55% → 집중 주의", by[("바구니", "B3 금융")]["상태"], "집중 주의")
    chk("섹터 16/22 → 집중 주의 · 5/22 → 정상", (by[("섹터", "soft")]["상태"], by[("섹터", "semi")]["상태"]), ("집중 주의", "정상"))
    chk("섹터 매핑 없는 종목은 지어내지 않고 「매핑 없음」", (by[("섹터", NO_SECTOR)]["종목"], by[("섹터", NO_SECTOR)]["상태"]), ("T21", "매핑 없음"))
    chk("정확히 40%는 집중 주의가 아니다(초과만)",
        {r["이름"]: r["상태"] for r in build(list("ABCDE"), {"A": "X", "B": "X", "C": "Y", "D": "Y", "E": "Z"}, {}) if r["단위"] == "바구니"}["X"], "정상")
    small = {(r["단위"], r["이름"]): r for r in build(list("ABCD"), {}, {})}
    chk("4종목이면 종목당 25% → 10% 초과 · UCITS는 「참고: 초과」(경고 아님)", (small[("종목", "A")]["상태"], small[("UCITS", "5% 초과 종목 합(5/10/40)")]["상태"]), ("10% 초과", UCITS_OVER))
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        cw = os.path.join(d, "cw.csv")
        with open(cw, "wb") as f:
            f.write("ticker,status,since,memo\nAAA,편입,,\nBBB,대기,,\nCCC,관찰,,\nDDD,보유,,\nAAA,편입,,\n".encode("cp949"))
        chk("코어 = 편입 · 보유만 · cp949 저장본도 읽는다", load_core(cw), ["AAA", "DDD"])
    chk("가상비중 합(종목) = 100", round(sum(float(r["가상비중"]) for r in rows if r["단위"] == "종목")), 100)
    chk("금칙 열 없음(보유 · 평단 · NAV)", [c for c in COLS if any(b in c for b in ("보유", "평단", "NAV", "평가", "손익"))], [])
    try:
        build([], {}, {})
        chk("빈 명단은 멈춘다", False, True)
    except ValueError:
        chk("빈 명단은 멈춘다", True, True)
    print(f"  OK {ok} · NG {ng}")
    return ng == 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--core", default="ops/ledgers/core_watch.csv")
    ap.add_argument("--baskets", default="fundamentals_pipeline/baskets_seed.csv")
    ap.add_argument("--universe", default="ops/fundamentals/universe.csv")
    ap.add_argument("--out", default="ops/quant/concentration.csv")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return 0 if self_test() else 1
    core = load_core(a.core)
    baskets = {r["ticker"].strip(): f"{r['basket'].strip()} {r['basket_name'].strip()}".strip()
               for r in read_rows(a.baskets) if (r.get("ticker") or "").strip() and (r.get("basket") or "").strip()}
    sectors = {r["ticker"].strip(): r["sector"].strip()
               for r in read_rows(a.universe) if (r.get("ticker") or "").strip() and (r.get("sector") or "").strip()}
    rows = build(core, baskets, sectors)
    write_csv(rows, a.out)
    warn = [f"{r['단위']} {r['이름']} {r['가상비중']}%" for r in rows if r["상태"] == "집중 주의"]
    miss = [r["이름"] for r in rows if r["상태"] == "매핑 없음"]
    print(f"{a.out}: 코어(편입·보유) {len(core)}종목 · 종목당 {100 / len(core):.2f}% · 집중 주의 {len(warn)}"
          + (f" ({' / '.join(warn)})" if warn else "") + (f" · 매핑 없음 {' / '.join(miss)}" if miss else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
