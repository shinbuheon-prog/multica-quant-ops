"""검사가 「유도한 날짜」를 「박은 날짜」와 대조하고 있지 않은지 — 새로 박는 것을 막는다.

## 왜 (2026-09-23)

결함 대장의 `check-pinned-a-date-the-data-outgrew`:

>  "XOM의 TTM 창은 2025-12-31에서 끝난다"를 날짜째로 박아 뒀다. … 창이 2026-06-30으로
>  나아갔고, **데이터가 좋아졌는데 검사가 실패했다.** 창 끝은 공시일 레지스트리가 정하는
>  파생값인데 그 시점의 값을 상수로 적었다.

그 결함을 막던 검사는 2026-09-19 리팩터에서 **사라졌고**, 대장은 그 뒤로도 「막힘」이라
말하고 있었다. `check_defect_ledger.py`가 그것을 잡아 안막힘으로 되돌렸고, 이 시험이
그 자리를 다시 채운다. CLAUDE.md의 절대 규칙(「날짜 리터럴 금지」)에 대응하는 장치이기도 하다.

## 왜 0이 아니라 바닥인가

지금 7건이 박혀 있고 전부 `fundamentals_pipeline/`(부분 복구본) 안이다. 그것을 고치는
일은 따로다. **여기서 막는 것은 「새로 박는 것」**이다 — 바닥이 그 일을 한다.
「0이 될 때까지 기다리면 그 사이에 늘어난 것을 아무도 못 센다」는 이 레포의 다른
바닥들과 같은 이유다.
"""

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools/check_pinned_dates.py"
FLOOR = REPO / "ops/pinned_date_floor.json"


def _tool():
    """경로로 불러온다 — 이 레포는 tools/를 패키지로 두지 않는다."""
    spec = importlib.util.spec_from_file_location("cpd", TOOL)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def 센것() -> tuple[list[dict], list[dict]]:
    mod = _tool()
    floor = json.loads(FLOOR.read_text(encoding="utf-8"))
    allowed = {(x["파일"], x["검사"]) for x in floor["허용"]}
    hits = [h for p in mod.tracked_py() for h in mod.pinned_in(p)]
    return hits, [h for h in hits if (h["파일"], h["검사"]) not in allowed]


def test_날짜를_박은_검사가_바닥보다_늘지_않았다(센것: tuple[list[dict], list[dict]]) -> None:
    """★ 이 시험의 본체 — 새로 박는 것을 막는다."""
    바닥 = json.loads(FLOOR.read_text(encoding="utf-8"))["max_박힌날짜"]
    _, 세는것 = 센것
    assert len(세는것) <= 바닥, (
        f"기대값에 날짜를 박은 검사가 {len(세는것)}건으로 바닥 {바닥}을 넘었습니다. "
        "기대값을 원천에서 유도하십시오(scored_target.py가 쓰는 모양) — "
        f"모의 데이터라 박아도 되면 ops/pinned_date_floor.json의 「허용」에 이유를 적으십시오: {세는것}"
    )


def test_허용한_것에는_왜가_적혀_있다() -> None:
    """허용은 예외다 — 이유 없는 예외는 다음 사람이 늘린다."""
    floor = json.loads(FLOOR.read_text(encoding="utf-8"))
    빈칸 = [x.get("검사") for x in floor["허용"] if not str(x.get("왜") or "").strip()]
    assert 빈칸 == [], f"허용에는 「왜」가 있어야 합니다: {빈칸}"


def test_허용목록이_실재하는_검사를_가리킨다(센것: tuple[list[dict], list[dict]]) -> None:
    """검사가 지워지거나 이름이 바뀌면 허용도 같이 낡는다 — 결함 대장에서 겪은 것과 같다."""
    hits, _ = 센것
    실재 = {(h["파일"], h["검사"]) for h in hits}
    floor = json.loads(FLOOR.read_text(encoding="utf-8"))
    낡음 = [(x["파일"], x["검사"]) for x in floor["허용"] if (x["파일"], x["검사"]) not in 실재]
    assert 낡음 == [], f"허용이 없는 검사를 가리킵니다 — 이름이 바뀌었거나 지워졌습니다: {낡음}"


def test_모의_데이터로_박은_것은_안_센다() -> None:
    """인자 자리의 날짜는 입력이지 기대값이 아니다 — 거짓 경보를 내면 아무도 안 본다."""
    mod = _tool()
    hits = mod.pinned_in("fundamentals_pipeline/pipeline/factorlib.py")
    이름 = {h["검사"] for h in hits}
    assert "기준일 당일 종가가 있으면 그것을 쓴다" in 이름, "기대값 자리의 날짜는 세야 한다"
    assert "기준일 이하 마지막 종가를 고른다" not in 이름, (
        "인자 자리의 날짜를 세면 안 된다 — 그 검사의 기대값은 11.0이다"
    )
