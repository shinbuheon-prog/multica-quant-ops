"""제약 대장에 박힌 숫자가 실물과 갈라지지 않는가 — 칸이 아니라 **값**을 본다.

## 왜 (2026-09-23)

`constraints_ledger.json`은 스키마를 100% 지키고 있었다 — FIXED 8건에 재검토조건이 8/8,
GOAL 6건에 다음행동이 6/6, DONE 3건에 해소일이 3/3. **그런데 값이 낡아 있었다.**

2026-09-18에 Actions가 장기 시세 110,012줄을 넣었는데(`43f0c7e`) 대장은 16일 동안 그것을
몰랐다. `long-series-1000-rows`는 「1,000행 이상 4종목 · 중앙값 501행」이라 적혀 있었지만
실측은 73종목 · 1,500행이었다 — **GOAL이 이미 해소돼 있었다.** `av-overseas-coverage`는
「관심종목 16행은 자동 수집 대상이 될 수 없다」고 적었지만 도쿄 9종목은 이미 들어와 있었다.

아무도 몰랐던 이유는 하나다 — **대장의 숫자를 다시 세는 것이 없었다.**

## 이 시험이 세지 않는 것

**「관측일이 며칠째 안 바뀌었나」는 안 센다.** 낡지 않은 항목도 있다 —
`outcome-axis-empty-until-2027`은 2027년 1월까지 구조적으로 그대로이고, 날짜로 조르는
검사는 사람이 관측일만 갱신하게 만든다. 그건 대장을 쓰레기로 만드는 가장 빠른 길이다.
여기서 세는 것은 **값이 실물과 같은가**뿐이다.

## 그리고 「좋아짐」은 실패가 아니다

이 레포에는 **「성공하면 깨지는 시험」 금지** 규칙이 있다. 중앙값 501 → 1,500행은
**성공**이므로 그것으로 CI를 빨갛게 만들지 않는다. 나빠진 쪽만 막고, 좋아진 쪽은
`constraints_staleness.json`에 일감으로 낸다.
"""

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
LEDGER = REPO / "ops/ledgers/constraints_ledger.json"
FLOOR = REPO / "ops/constraints_floor.json"
STALENESS = REPO / "ops/ledgers/constraints_staleness.json"
TOOL = REPO / "tools/check_constraints_ledger.py"


def _tool():
    """도구를 **경로로** 불러온다 — 이 레포는 `tools/`를 패키지로 두지 않는다.

    `test_merge_routines.py`·`test_defect_ledger.py`가 쓰는 모양을 따른다. `from tools...`로
    써도 pytest가 뿌리를 sys.path에 넣어 주는 덕에 우연히 돌지만, 그건 부르는 방법에
    기대는 것이라 다른 자리에서 돌리면 깨진다.
    """
    spec = importlib.util.spec_from_file_location("ccl", TOOL)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def 항목() -> list[dict]:
    return json.loads(LEDGER.read_text(encoding="utf-8"))["항목"]


@pytest.fixture(scope="module")
def 바닥() -> dict:
    return json.loads(FLOOR.read_text(encoding="utf-8"))


def test_종류마다_선언한_칸이_다_있다(항목: list[dict]) -> None:
    """① 대장의 `_종류`가 요구하는 칸.

    ★ 이 시험이 통과하는 것 자체가 결과다 — 저(세션)는 「GOAL에 재검토조건이 비어 있다」고
    두 번 말했고 두 번 다 틀렸다. `재검토조건`과 `대응`은 **FIXED**의 칸이고 GOAL이
    요구하는 것은 `다음행동`이다. 손으로 세는 대신 이 시험이 센다.
    """
    assert _tool().필수칸(항목) == []


def test_차단요인이_실재하는_FIXED를_가리킨다(항목: list[dict]) -> None:
    """② 칸은 있어야 하고 `null`은 된다 — 「막힌 데 없음」과 「안 적음」은 다르다."""
    assert _tool().차단요인(항목) == []


def test_숫자가_박힌_항목에_재는_법이_바닥만큼_있다(항목: list[dict], 바닥: dict) -> None:
    """③ 0을 요구하지 않는다 — 참이 될 때까지 기다리면 그 사이에 늘어난 것을 못 센다."""
    없는 = _tool().재는법_없는(항목)
    한도 = 바닥["max_재는법_없는_항목"]
    assert len(없는) <= 한도, f"다시 셀 수 없는 숫자가 {len(없는)}건으로 바닥 {한도}을 넘었습니다: {없는}"


def test_대장이_실제보다_좋게_말하지_않는다(항목: list[dict]) -> None:
    """★ ④의 본체. 값이 **나빠졌는데** 대장이 모르는 것은 막는다.

    좋아진 쪽은 여기서 안 본다 — 그건 `constraints_staleness.json`이 일감으로 낸다.
    좋아짐까지 실패로 만들면 「성공하면 깨지는 시험」이 된다.
    """
    나쁨, _ = _tool().대조(항목)
    assert 나쁨 == [], f"대장이 실제보다 좋게 말하고 있습니다: {나쁨}"


def test_재는_법이_가리키는_측정이_코드에_있다(항목: list[dict]) -> None:
    """이름만 적고 세는 법이 없으면 ④가 조용히 건너뛴다 — 검사가 있으나 마나가 된다."""
    t = _tool()
    없는 = sorted({
        it["재는_법"]["측정"] for it in 항목
        if it.get("재는_법") and it["재는_법"].get("측정") not in t.MEASURES
    })
    assert 없는 == [], f"MEASURES에 없는 측정 이름입니다: {없는}"


def test_낡음_목록에_이미_사실이_아닌_줄이_없다(항목: list[dict]) -> None:
    """알림이 **없는 일을 있다고** 말하지 않는가.

    ★ 여기서 「커밋된 목록 == 지금 실측」을 요구하지 않는다. 처음엔 그렇게 썼는데,
    깨뜨려 보니 값이 **좋아졌을 때** 빨개졌다 — 대장보다 실물이 좋아지면 목록에 줄이 늘고
    재현성 검사가 그것을 실패로 셌다. 그게 바로 이 레포가 금지한
    **「성공하면 깨지는 시험」**이라 자기 설계와 모순이었다.

    그래서 방향을 갈랐다. **덜 적힌 것은 시험이 안 본다** — 알림 쪽은 remind-routines.yml이
    알릴 때마다 `--write`로 다시 만들어 쓰는 것으로 막는다. 여기서 막는 것은 **더 적힌 것**,
    즉 이미 해결된 일이 목록에 남아 알림이 헛되게 조르는 경우다.
    """
    t = _tool()
    커밋 = json.loads(STALENESS.read_text(encoding="utf-8"))
    지금 = t.staleness_payload(커밋["generated"], t.measure_all(항목))
    헛것 = [ln for ln in 커밋["낡은_항목"] if ln not in 지금["낡은_항목"]]
    assert 헛것 == [], (
        "낡음 목록에 이미 사실이 아닌 줄이 남아 있습니다 — 알림이 없는 일을 있다고 말합니다. "
        f"python3 tools/check_constraints_ledger.py --write 로 다시 만드십시오: {헛것}"
    )
    assert 커밋["낡은_항목수"] == len(커밋["낡은_항목"]), "건수와 줄 수가 안 맞습니다"


def test_universe_사본이_원천보다_더_벌어지지_않았다(바닥: dict) -> None:
    """⑤ `px_obs`는 0층이 prices_long에서 세어 만드는 값이다. 손으로 고치지 않는다.

    지금 69종목 전부가 어긋나 있어 0을 요구하면 상시 빨강이 된다. 바닥으로 두어
    **더 나빠지는 것**만 막는다 — 0층을 돌려 산출물을 갱신하면 내려간다.
    """
    어긋남 = _tool().px_obs_어긋남()
    한도 = 바닥["max_px_obs_어긋남"]
    assert len(어긋남) <= 한도, f"px_obs 어긋남이 {len(어긋남)}종목으로 바닥 {한도}을 넘었습니다"


def test_이_대장의_필드_이름이_바닥만큼_선언돼_있다(항목: list[dict], 바닥: dict) -> None:
    """⑥ `check_ledger_fields.py`는 `routines*.json`만 본다 — 이 대장의 필드는 아무도 안 봤다."""
    미선언 = _tool().미선언_필드(항목)
    한도 = 바닥["max_미선언_제약필드"]
    assert len(미선언) <= 한도, f"미선언 필드가 {len(미선언)}건으로 바닥 {한도}을 넘었습니다: {미선언}"


def test_해소된_GOAL은_지우지_않고_DONE으로_남는다(항목: list[dict]) -> None:
    """대장의 `_종류` DONE 선언이 「**지우지 않고 종류만 바꾼다**」고 못 박은 자리.

    `long-series-1000-rows`가 2026-09-18에 해소됐다. 지웠으면 「왜 어려웠고 어떻게 풀렸나」가
    사라지고, 다음에 같은 종류의 벽을 만났을 때 참고할 것이 없어진다.
    """
    x = next((i for i in 항목 if i["id"] == "long-series-1000-rows"), None)
    assert x is not None, "해소된 항목을 지웠습니다 — DONE으로 남겨야 합니다"
    assert x["종류"] == "DONE"
    assert x["해소일"] and x["무엇이_해소됐나"] and x["남은_것"]


def _res(낡음: list[tuple[str, str, int, int]]) -> dict:
    return {"낡은_것": [{"id": i, "칸": c, "기대": a, "실측": b} for i, c, a, b in 낡음], "px_obs_어긋남": []}


def test_다시_만들기는_목록이_그대로면_날짜도_그대로() -> None:
    """파이프라인이 매주 부른다 — 줄이 같으면 날짜만 바뀐 커밋을 만들지 않는다."""
    t = _tool()
    기존 = t.staleness_payload("2026-10-06", _res([("x", "칸", 1, 2)]))
    assert t.refresh_payload(기존, "2026-10-12", _res([("x", "칸", 1, 2)])) == 기존


def test_다시_만들기는_해소된_줄을_빼고_날짜를_올린다() -> None:
    """2026-10-09 실제로 난 일 — 장기 시세가 자라 해소된 줄이 남아 시험이 main에서 빨개졌다."""
    t = _tool()
    기존 = t.staleness_payload("2026-10-06", _res([("x", "칸", 1, 2), ("y", "칸", 5, 9)]))
    새것 = t.refresh_payload(기존, "2026-10-12", _res([("y", "칸", 5, 10)]))
    assert 새것["generated"] == "2026-10-12"
    assert 새것["낡은_항목"] == ["y 칸 — 대장 5 · 실측 10"] and 새것["낡은_항목수"] == 1


def test_다시_만들기는_빈_원장에서도_오늘로_쓴다() -> None:
    t = _tool()
    assert t.refresh_payload({}, "2026-10-12", _res([]))["generated"] == "2026-10-12"


def test_파이프라인은_커밋할_때_낡음_목록을_같은_판으로_다시_만든다() -> None:
    """성공 회차·실패 회차 둘 다 장기 시세를 커밋한다 — 둘 다 목록을 다시 만들어 같이 올려야 한다."""
    yaml = pytest.importorskip("yaml")
    wf = REPO / ".github/workflows/run-pipeline.yml"
    steps = {s.get("name"): s.get("run", "") for s in yaml.safe_load(wf.read_text(encoding="utf-8"))["jobs"]["run"]["steps"]}
    for 이름 in ("레포에 커밋", "기준선 미달이어도 집계는 남긴다"):
        run = steps[이름]
        다시 = run.index("check_constraints_ledger.py --refresh-on")
        올림 = run.index("git add ops/ledgers/constraints_staleness.json")
        assert 다시 < 올림 < run.index("git commit"), 이름
        assert 'date -u +%F' in run[다시 - 80 : 다시 + 120], f"{이름}: 측정일은 실행 날짜여야 한다(날짜 리터럴 금지)"
    성공 = steps["레포에 커밋"]
    assert 성공.index("cp out/universe.csv     ops/fundamentals/universe.csv") < 성공.index("--refresh-on"), \
        "universe.csv를 되쓴 뒤에 세야 같은 판이다"
