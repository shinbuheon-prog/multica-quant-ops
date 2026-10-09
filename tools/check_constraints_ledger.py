#!/usr/bin/env python3
"""제약 대장에 박힌 숫자를 다시 세서 대장과 대조한다 — 대장이 낡았는지 본다.

## 왜 필요했나 (2026-09-23)

`constraints_ledger.json`은 「못 하는 것」과 「안 한 것」을 FIXED·GOAL·DONE으로 가르는,
이 레포에서 가장 오래 쓰인 판단 원장이다. **스키마는 잘 지켜지고 있었다** — FIXED 8건에
재검토조건이 8/8, GOAL 6건에 다음행동이 6/6, DONE 3건에 해소일이 3/3 있었다.

**틀린 것은 칸이 아니라 값이었다.** 2026-09-18에 Actions가 장기 시세 110,012줄을 넣었는데
(`43f0c7e`, `backfill-prices.yml`) 대장은 그것을 모른 채 16일을 보냈다:

  · long-series-1000-rows  「1,000행 이상 4종목 · 중앙값 501행」 → 실측 73종목 · 1,500행
                            **GOAL이 이미 해소돼 있었다**
  · av-overseas-coverage   「관심종목 16행은 자동 수집 대상이 될 수 없다」
                            → 도쿄 9종목은 이미 1,500행씩 들어와 있다
  · guide-cols-empty       「가이드 3열」 → 실측 4열 · 「주간관측 59/59」 → 58/69
  · dividend-records-partial 「59개 중 22개」 → universe는 69종목이다

아무도 몰랐던 이유는 하나다 — **세는 것이 없었다.** `verify_pipeline.py`가 이 대장에서
보는 것은 개별 id 2개(`drive-upload-must-be-typed`·`repo-visibility`)뿐이고, 본문에 박힌
숫자(17건 중 15건에 있다)를 다시 세는 검사는 없었다. 이 레포가 반복해 맞는 실패 모양
(**「선언과 실물이 갈라진 것」**)이 제약 대장 자신에서 난 것이다.

## 검사 다섯

| # | 무엇을 보나 | 판정 |
|---|---|---|
| ① | 종류별 필수 칸 — FIXED 6칸 · GOAL `다음행동` · DONE 3칸 | 빠지면 **NG** |
| ② | `차단요인`이 실재하는 **FIXED** id를 가리킨다 (칸은 있어야 하고 `null`은 된다) | 어긋나면 **NG** |
| ③ | 숫자가 박힌 항목에 `재는_법`이 있다 | 바닥 초과면 **NG** |
| ④ | `재는_법`대로 다시 세서 `기대`와 대조 | **한쪽만 NG** (아래) |
| ⑤ | `universe.csv`의 `px_obs` ↔ `prices_long_history.csv` 실측 | 바닥 초과면 **NG** |
| ⑥ | 이 대장의 필드 이름이 `tag_vocab.json`에 선언돼 있다 | 바닥 초과면 **NG** |

## ④ 는 왜 한쪽만 NG인가

이 레포에는 **「성공하면 깨지는 시험」 금지** 규칙이 있다. 값이 *좋아졌을 때* 빨개지면
그 규칙에 정면으로 걸린다 — 위 long-series가 정확히 그 경우였다(중앙값 501 → 1,500행은
**성공**이다). 그래서 방향으로 가른다:

  · 값이 **나빠졌는데** 대장이 모른다  → **NG.** 대장이 실제보다 좋게 말하고 있다
  · 값이 **좋아졌는데** 대장이 모른다  → **초록.** 다만 「대장이 낡았다」로 일감을 낸다

일감을 내는 자리는 `constraints_staleness.json`이다. `routines.json`의 루틴 하나가
그 파일을 `queue_open` 방식으로 읽으므로 **새 배관 없이** 아침 알림에 뜬다
(`s9ae_routine_calendar.py`). 「낡은_항목수」가 0이면 알림에서 사라진다.

그 목록이 커밋된 것보다 늘어난 것은 **NG가 아니다.** 처음에 tag scan 식 재현성 검사를
두었다가 물렀다 — 깨뜨려 보니 값이 **좋아졌을 때** 빨개졌고, 그게 바로 이 도구가 피하려던
「성공하면 깨지는 시험」이었다. 알림이 낡은 목록을 쓰는 것은 다른 방법으로 막는다:
`remind-routines.yml`이 알릴 때마다 `--write`로 다시 만들어 쓴다. 반대로 **이미 사실이
아닌 줄이 남아 있는 것**은 NG다 — 알림이 없는 일을 있다고 말하면 사람이 알림을 안 본다.

## 왜 `기대`를 대장에 적고 세는 법은 코드에 두나

날짜와 마찬가지로, 숫자를 코드에 박으면 무슨 숫자인지 모른 채 남는다. 그래서
**대장에는 「무엇을 기대하는가」만** 적고(`재는_법.기대`), **어떻게 세는가는 코드**에 둔다
(`MEASURES`). 대장을 읽는 사람은 기대값을 보고, 검사는 세는 법을 안다.

## 쓰는 법

    python3 tools/check_constraints_ledger.py           # 세고 보여 준다
    python3 tools/check_constraints_ledger.py --write    # 낡음 목록을 원장에 쓴다
    python3 tools/check_constraints_ledger.py --json     # 기계가 읽을 모양
    python3 tools/check_constraints_ledger.py --refresh-on 2026-10-09   # 파이프라인용 — 목록이 바뀐 때만 날짜를 올린다
"""

import argparse
import csv
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmarks

REPO = Path(__file__).resolve().parents[1]
BENCHMARKS = REPO / "ops/benchmarks.txt"
LEDGER = REPO / "ops/ledgers/constraints_ledger.json"
FLOOR = REPO / "ops/constraints_floor.json"
STALENESS = REPO / "ops/ledgers/constraints_staleness.json"

PRICES_LONG = REPO / "ops/prices/prices_long_history.csv"
UNIVERSE = REPO / "ops/fundamentals/universe.csv"
SHEET = REPO / "ops/fundamentals/sheet_export.csv"
WATCHLIST = REPO / "ops/ledgers/watchlist_priceonly_export.csv"
DIVIDENDS = REPO / "ops/ledgers/av_dividend_coverage.csv"
ROLES = REPO / "ops/ledgers/decision_roles.json"
VOCAB = REPO / "ops/ledgers/tag_vocab.json"

# 종류마다 대장의 `_종류` 선언이 요구하는 칸. 여기 있는 이름은 선언문에서 그대로 왔다 —
# 「실측 근거와 관측일, 그리고 '무엇이 달라지면 다시 볼 것인가'」 = 근거·관측일·재검토조건.
REQUIRED = {
    "FIXED": ("근거", "관측일", "영향", "대응", "재검토조건", "이게_사라지면"),
    "GOAL": ("다음행동", "관측일"),
    "DONE": ("관측일", "해소일", "무엇이_해소됐나", "남은_것"),
}

# 본문에 「숫자 + 단위」가 박혀 있으면 그 숫자는 낡을 수 있다 — `재는_법`을 요구한다.
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?\s*(?:종목|행|열|개|일|%|건)")

# 숫자를 세지만 `재는_법`을 요구하지 않는 칸. `관측일`·`해소일`은 날짜이고,
# `id`·`종류`는 값이 아니다.
NOT_A_VALUE = ("id", "종류", "관측일", "해소일")


def _rows(path: Path) -> list[dict]:
    """주석(`#`)으로 시작하는 줄을 버리고 읽는다 — 이 레포의 CSV 몇 개가 머리에 출처를 적는다."""
    text = path.read_text(encoding="utf-8-sig")
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    return list(csv.DictReader(lines))


def _long_rows_by_ticker() -> Counter:
    """종목별 행 수. 벤치마크 전용 목록(ops/benchmarks.txt)의 이력은 종목이 아니라 세지 않는다."""
    bench = {b.key for b in benchmarks.load(BENCHMARKS)} if BENCHMARKS.exists() else set()
    return Counter(r["ticker"] for r in _rows(PRICES_LONG) if r["ticker"] not in bench)


# ══════════════════════════════════ 세는 법 ══════════════════════════════════
# 대장의 `재는_법.측정`이 이 이름을 가리킨다. 각 함수는 {이름: 숫자}를 낸다.

def prices_long_분포() -> dict[str, int]:
    """장기 가격 이력의 종목 수와 행 수 분포. 0층(s0_universe.py)이 px_obs를 세는 것과 같은 파일이다."""
    c = _long_rows_by_ticker()
    return {
        "종목수": len(c),
        "행1000이상_종목수": sum(1 for v in c.values() if v >= 1000),
        "중앙값_행": int(statistics.median(c.values())),
    }


def 관심종목_장기이력() -> dict[str, int]:
    """시세만 보는 관심종목(KRX·도쿄·SIX) 중 장기 이력이 들어온 것. 도쿄 행 키는 접미사를 뗀다."""
    c = _long_rows_by_ticker()
    tickers = [str(next(iter(r.values()))).strip() for r in _rows(WATCHLIST)]
    있 = [t for t in tickers if c.get(t.split(".")[0], 0) > 0]
    return {"이력있는_관심종목": len(있), "이력없는_관심종목": len(tickers) - len(있)}


def 가이드열_채움() -> dict[str, int]:
    """시트 45열 중 역할이 G(가이드)인 열이 실제로 채워져 있는지. 빈 열에는 검사가 닿지 못한다."""
    roles = json.loads(ROLES.read_text(encoding="utf-8"))["열"]
    g = [k for k, v in roles.items() if (v if isinstance(v, str) else v.get("역할")) == "G"]
    rows = _rows(SHEET)
    채움 = {c: sum(1 for r in rows if str(r.get(c) or "").strip()) for c in g if c in rows[0]}
    return {
        "가이드열": len(채움),
        "빈_가이드열": sum(1 for n in 채움.values() if n == 0),
        "주간관측_채움": 채움.get("주간관측", 0),
    }


def 배당커버리지() -> dict[str, int]:
    """배당 유무를 확인한 종목 수. 확인 못 한 종목의 수정주가는 아직 아무 출처로도 검산되지 않았다."""
    확인 = len(_rows(DIVIDENDS))
    전체 = len(_rows(UNIVERSE))
    return {"확인한_종목": 확인, "안_확인한_종목": 전체 - 확인}


MEASURES = {
    "prices_long_분포": prices_long_분포,
    "관심종목_장기이력": 관심종목_장기이력,
    "가이드열_채움": 가이드열_채움,
    "배당커버리지": 배당커버리지,
}


# ══════════════════════════════════ 검사 ══════════════════════════════════

def 필수칸(items: list[dict]) -> list[str]:
    """① 종류마다 대장이 선언한 칸이 있는가. 빈 문자열은 「안 적은 것」으로 센다."""
    나쁜 = []
    for it in items:
        종 = it.get("종류")
        for k in REQUIRED.get(종, ()):
            v = it.get(k)
            if v is None or not str(v).strip():
                나쁜.append(f"{it.get('id')} [{종}] — 「{k}」가 비어 있습니다")
    return 나쁜


def 차단요인(items: list[dict]) -> list[str]:
    """② GOAL의 `차단요인`은 칸이 있어야 하고, 적었다면 실재하는 FIXED를 가리켜야 한다.

    칸을 아예 안 두면 「막힌 데가 없다」와 「안 적었다」가 구분되지 않는다. `null`은 된다 —
    그것이 「막힌 데 없음」을 **적은 것**이다.
    """
    종류 = {it["id"]: it.get("종류") for it in items}
    나쁜 = []
    for it in items:
        if it.get("종류") != "GOAL":
            continue
        if "차단요인" not in it:
            나쁜.append(f"{it['id']} — 「차단요인」 칸이 없습니다. 막힌 데가 없으면 null로 적으십시오")
            continue
        v = it["차단요인"]
        if v is None:
            continue
        if not str(v).strip():
            나쁜.append(f"{it['id']} — 「차단요인」이 빈 문자열입니다. 없으면 null로 적으십시오")
        elif v not in 종류:
            나쁜.append(f"{it['id']} — 「차단요인: {v}」가 대장에 없는 id입니다")
        elif 종류[v] != "FIXED":
            나쁜.append(f"{it['id']} — 「차단요인: {v}」는 FIXED가 아니라 {종류[v]}입니다")
    return 나쁜


def 재는법_없는(items: list[dict]) -> list[str]:
    """③ 본문에 숫자가 박혀 있는데 다시 세는 법이 안 적힌 항목."""
    나쁜 = []
    for it in items:
        if it.get("재는_법"):
            continue
        본문 = " ".join(str(v) for k, v in it.items() if k not in NOT_A_VALUE)
        if NUM.search(본문):
            나쁜.append(it.get("id", ""))
    return 나쁜


def _방향(재는_법: dict, key: str) -> str:
    d = 재는_법.get("좋은_방향")
    if isinstance(d, dict):
        return str(d.get(key, "클수록"))
    return str(d or "클수록")


def 대조(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """④ `재는_법`대로 다시 세서 `기대`와 맞춰 본다. (나빠진 것, 낡은 것)을 낸다."""
    나쁨, 낡음 = [], []
    for it in items:
        법 = it.get("재는_법")
        if not 법:
            continue
        이름 = 법.get("측정")
        fn = MEASURES.get(이름)
        if fn is None:
            나쁨.append({"id": it["id"], "왜": f"「측정: {이름}」을 세는 법이 코드에 없습니다"})
            continue
        실측 = fn()
        for key, 기대 in (법.get("기대") or {}).items():
            if key not in 실측:
                나쁨.append({"id": it["id"], "왜": f"「{이름}」이 「{key}」를 세지 않습니다"})
                continue
            got = 실측[key]
            if got == 기대:
                continue
            좋아짐 = (got > 기대) if _방향(법, key) == "클수록" else (got < 기대)
            (낡음 if 좋아짐 else 나쁨).append({
                "id": it["id"], "측정": 이름, "칸": key, "기대": 기대, "실측": got,
                "왜": ("좋아졌는데 대장이 모릅니다" if 좋아짐 else "나빠졌는데 대장이 모릅니다"),
            })
    return 나쁨, 낡음


def 미선언_필드(items: list[dict]) -> list[str]:
    """⑥ 이 대장에 쓰인 필드 이름이 `tag_vocab.json`에 선언돼 있는가.

    `check_ledger_fields.py`는 `routines*.json`만 본다 — 제약 대장의 필드는 아무도 안 봤다.
    `온톨로지.md`가 적어 둔 부활 신호(「이 문서 없이 만들어진 필드가 발견되면」)가 여기에도
    걸리므로, **새로 느는 것**을 바닥으로 막는다. 기존 미선언 필드는 숨기지 않고 센다.
    """
    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))["어휘"]
    쓰인: set[str] = set()
    for it in items:
        쓰인 |= set(it)
        if isinstance(it.get("재는_법"), dict):
            쓰인 |= set(it["재는_법"])
    if STALENESS.exists():
        쓰인 |= {k for k in json.loads(STALENESS.read_text(encoding="utf-8")) if not k.startswith("_")}
    return sorted(n for n in 쓰인 if n not in vocab)


def px_obs_어긋남() -> list[dict]:
    """⑤ `universe.csv`의 `px_obs`는 0층이 prices_long에서 세어 만든 값이다.

    커밋된 `universe.csv`는 그 산출물의 **사본**이라, 0층이 안 돌면 원천보다 낡는다.
    2026-09-18 백필 뒤 0층을 부르는 워크플로가 없어 69종목 전부가 어긋나 있었다.
    """
    c = _long_rows_by_ticker()
    나쁜 = []
    for r in _rows(UNIVERSE):
        적힘 = str(r.get("px_obs") or "").strip()
        if not 적힘.isdigit():
            continue
        실측 = c.get(r["ticker"], 0)
        if int(적힘) != 실측:
            나쁜.append({"ticker": r["ticker"], "대장": int(적힘), "실측": 실측})
    return 나쁜


# ══════════════════════════════════ 실행 ══════════════════════════════════

def measure_all(items: list[dict]) -> dict:
    나쁨, 낡음 = 대조(items)
    px = px_obs_어긋남()
    return {
        "필수칸": 필수칸(items),
        "차단요인": 차단요인(items),
        "재는법_없는": 재는법_없는(items),
        "미선언_필드": 미선언_필드(items),
        "나빠진_것": 나쁨,
        "낡은_것": 낡음,
        "px_obs_어긋남": px,
    }


def staleness_payload(측정일: str, res: dict) -> dict:
    """아침 알림이 읽을 모양. `queue_open` 방식이 `generated`와 건수를 본다."""
    항목 = [f"{x['id']} {x['칸']} — 대장 {x['기대']} · 실측 {x['실측']}" for x in res["낡은_것"]]
    if res["px_obs_어긋남"]:
        항목.append(
            f"universe.csv px_obs — {len(res['px_obs_어긋남'])}종목이 prices_long과 다릅니다"
            " (0층 s0_universe.py를 돌려야 합니다)"
        )
    return {
        "_설명": "제약 대장의 숫자가 실물과 갈라진 것. check_constraints_ledger.py --write 가 만든다."
                 " 값이 좋아진 쪽은 NG가 아니라 일감이다 — 대장을 실물에 맞추면 0이 된다.",
        "generated": 측정일,
        "낡은_항목수": len(항목),
        "낡은_항목": 항목,
    }


def refresh_payload(기존: dict, 오늘: str, res: dict) -> dict:
    """파이프라인이 매 회차 부르는 모양 — 목록이 **바뀐 때만** 측정일을 오늘로 올린다.

    2026-10-09: 장기 시세가 주간 파이프라인에서 자라게 되자(#103) 손으로 다시 만들던 이 목록이
    바로 낡았다. 실물이 좋아진 줄이 남아 `test_낡음_목록에_이미_사실이_아닌_줄이_없다`가
    main에서 빨개졌다(#113·#114가 같은 날 손으로 다시 만듦). 그래서 실물을 바꾸는 쪽
    (`run-pipeline.yml`)이 커밋할 때 같이 다시 만든다.
    줄이 그대로면 날짜도 그대로 둔다 — 날짜만 바뀐 커밋이 매주 쌓이지 않게.
    """
    새것 = staleness_payload(기존.get("generated") or 오늘, res)
    if 새것["낡은_항목"] != 기존.get("낡은_항목"):
        새것["generated"] = 오늘
    return 새것


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="제약 대장에 박힌 숫자를 실물과 대조합니다.")
    ap.add_argument("--json", action="store_true", help="기계가 읽을 모양으로 냅니다")
    ap.add_argument("--write", action="store_true",
                    help=f"낡음 목록을 {STALENESS.relative_to(REPO)} 에 씁니다")
    ap.add_argument("--measured-on", metavar="ISO",
                    help="측정일. 안 주면 원장에 이미 적힌 날을 그대로 둡니다")
    ap.add_argument("--refresh-on", metavar="ISO",
                    help="파이프라인용 --write — 목록이 바뀐 때만 측정일을 이 날로 올립니다")
    args = ap.parse_args(argv)

    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    items = ledger["항목"]
    res = measure_all(items)
    tally = Counter(it.get("종류") for it in items)

    floor = json.loads(FLOOR.read_text(encoding="utf-8")) if FLOOR.exists() else {}
    max_재는법 = floor.get("max_재는법_없는_항목")
    max_px = floor.get("max_px_obs_어긋남")
    max_미선언 = floor.get("max_미선언_제약필드")

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(f"제약 {len(items)}건 — " + " · ".join(f"{k} {v}" for k, v in sorted(tally.items())))
        print(f"  재는_법 있음 {sum(1 for it in items if it.get('재는_법'))}"
              f" · 없음(숫자 있는데) {len(res['재는법_없는'])}")
        print(f"  미선언 필드 {len(res['미선언_필드'])}건" +
              (f" — {' · '.join(res['미선언_필드'])}" if res["미선언_필드"] else ""))
        for 줄 in res["필수칸"]:
            print(f"  [①칸] {줄}")
        for 줄 in res["차단요인"]:
            print(f"  [②차단] {줄}")
        for x in res["나빠진_것"]:
            꼬리 = f" — 대장 {x['기대']} · 실측 {x['실측']}" if "기대" in x else ""
            print(f"  [④나쁨] {x['id']} {x.get('칸', '')}{꼬리} — {x['왜']}")
        for x in res["낡은_것"]:
            print(f"  [④낡음] {x['id']} {x['칸']} — 대장 {x['기대']} · 실측 {x['실측']} ({x['왜']})")
        if res["px_obs_어긋남"]:
            보기 = " · ".join(f"{x['ticker']} {x['대장']}→{x['실측']}"
                            for x in res["px_obs_어긋남"][:4])
            print(f"  [⑤사본] universe.csv px_obs {len(res['px_obs_어긋남'])}종목 어긋남 — {보기} …")
            print("          0층(fundamentals_pipeline/pipeline/s0_universe.py)이 세어 만드는 값입니다."
                  " 손으로 고치면 두 벌이 됩니다")

    if args.refresh_on:
        기존 = json.loads(STALENESS.read_text(encoding="utf-8")) if STALENESS.exists() else {}
        새것 = refresh_payload(기존, args.refresh_on, res)
        STALENESS.write_text(json.dumps(새것, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        바뀜 = "바뀌어 측정일을 올렸습니다" if 새것["generated"] != 기존.get("generated") else "그대로입니다"
        print(f"     다시 만들었습니다: {STALENESS.relative_to(REPO)} (낡은 항목 {새것['낡은_항목수']}건 · {바뀜})")
    elif args.write:
        기존 = json.loads(STALENESS.read_text(encoding="utf-8")) if STALENESS.exists() else {}
        측정일 = args.measured_on or 기존.get("generated") or ""
        if not 측정일:
            print("NG  --write 에 --measured-on 이 필요합니다 (원장에 아직 측정일이 없습니다)")
            return 1
        STALENESS.write_text(
            json.dumps(staleness_payload(측정일, res), ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8")
        n = len(staleness_payload(측정일, res)["낡은_항목"])
        print(f"     썼습니다: {STALENESS.relative_to(REPO)} (낡은 항목 {n}건)")
    elif STALENESS.exists():
        # 커밋된 낡음 목록과 지금 실측을 맞대 본다. 두 방향을 **다르게** 다룬다.
        #
        # ★ 2026-09-23 — 여기에 재현성 검사(tag scan 방식)를 두었다가 물렀다.
        #   깨뜨려 보니 「값이 좋아졌을 때」 종료코드가 1이 됐다. 대장보다 실물이 좋아지면
        #   낡음 목록에 줄이 늘고, 재현성 검사가 그것을 빨갛게 만든 것이다 — 이 레포가
        #   금지한 **「성공하면 깨지는 시험」** 바로 그것이라 자기 설계와 모순이었다.
        #
        #   · 덜 적힌 것(새 낡음이 안 실림) → **NG 아님.** 알림 쪽은 따로 막는다:
        #     remind-routines.yml이 알릴 때마다 --write 로 다시 만들어 쓴다.
        #   · 더 적힌 것(이미 사실이 아닌 줄이 남음) → **NG.** 알림이 없는 일을 있다고
        #     말하는 쪽이라, 몇 번 겪으면 사람이 알림을 안 본다.
        커밋 = json.loads(STALENESS.read_text(encoding="utf-8"))
        지금 = staleness_payload(커밋.get("generated", ""), res)
        헛것 = [ln for ln in 커밋.get("낡은_항목", []) if ln not in 지금["낡은_항목"]]
        빠짐 = [ln for ln in 지금["낡은_항목"] if ln not in 커밋.get("낡은_항목", [])]
        if 헛것:
            res["_헛낡음"] = 헛것
        if 빠짐:
            print(f"     낡음 목록에 아직 안 실린 것 {len(빠짐)}건 — --write 로 다시 만드십시오"
                  " (알림은 매번 다시 만들어 쓰므로 이것만으로 알림이 틀리지는 않습니다)")
            for ln in 빠짐:
                print(f"       + {ln}")

    ng = 0
    for 이름, 줄들 in (("①필수칸", res["필수칸"]), ("②차단요인", res["차단요인"])):
        if 줄들:
            print(f"NG  {이름} {len(줄들)}건 — 대장이 자기 스키마를 안 지킵니다")
            ng += 1
    if res["나빠진_것"]:
        print(f"NG  ④나빠진 것 {len(res['나빠진_것'])}건 — 대장이 실제보다 좋게 말하고 있습니다")
        ng += 1
    if max_재는법 is not None and len(res["재는법_없는"]) > max_재는법:
        print(f"NG  ③재는_법 없는 항목 {len(res['재는법_없는'])} > 바닥 {max_재는법}"
              f" — 다시 셀 수 없는 숫자가 늘었습니다: {res['재는법_없는']}")
        ng += 1
    if max_미선언 is not None and len(res["미선언_필드"]) > max_미선언:
        print(f"NG  ⑥미선언 필드 {len(res['미선언_필드'])} > 바닥 {max_미선언}"
              f" — tag_vocab.json에 선언하십시오: {res['미선언_필드']}")
        ng += 1
    if max_px is not None and len(res["px_obs_어긋남"]) > max_px:
        print(f"NG  ⑤px_obs 어긋남 {len(res['px_obs_어긋남'])} > 바닥 {max_px}")
        ng += 1
    if res.get("_헛낡음"):
        print(f"NG  낡음 목록에 이미 사실이 아닌 줄이 {len(res['_헛낡음'])}건 남아 있습니다"
              " — 알림이 없는 일을 있다고 말합니다. --write 로 다시 만드십시오")
        for ln in res["_헛낡음"]:
            print(f"      - {ln}")
        ng += 1
    if res["낡은_것"] or res["px_obs_어긋남"]:
        print(f"    ※ 낡음 {len(res['낡은_것']) + bool(res['px_obs_어긋남'])}건은 NG가 아닙니다"
              " — 값이 좋아진 쪽이라 아침 알림에 일감으로 냅니다")
    print("OK" if not ng else f"NG {ng}")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
