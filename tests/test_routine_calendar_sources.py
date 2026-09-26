"""9ae층이 「마지막 실행일」을 어디서 읽는지 — 거짓 초록과 근거 없는 단언을 막는다.

## 왜 이 파일이 생겼나 (2026-09-23)

2026-09-23 아침 알림 네 줄이 사실과 달랐다. 넷 다 **판정 로직이 아니라 출처**의 문제였고,
넷 다 조용했다 — 워크플로는 초록이고 자기검사도 OK 9 · NG 0이었다.

| 무엇이 | 왜 |
|---|---|
| 「시세 수집」이 13일 밀림 | Actions가 안 건드리는 파일(`sheet_export.csv`)을 증거로 삼았다 |
| 「전략 E열」이 영원히 정상 | `mtime`은 사람이 한 날이 아니라 **러너가 파일을 받은 날**이다 |
| 「자산 라벨 갱신」이 영원히 기록 없음 | 작업공간이 `ops/ledgers`를 평평하게 펴는데 경로에 그게 안 반영됐다 |
| 「대기열에 열린 건 1」 | 출처 파일이 **없는데** 있다고 단언했다 |

이 시험들은 그 넷이 되살아나는 것을 막는다. 「성공하면 깨지는 시험」이 되지 않도록
**오늘 값이 아니라 성질**을 센다 — 날짜를 박지 않고, 출처가 가리키는 자리가 실제로
작업 공간에 생기는지를 본다.
"""

import datetime as dt
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
LEDGER = REPO / "ops/ledgers/routines.json"


def _모듈(이름: str, 경로: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(이름, 경로)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[이름] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def s9ae() -> types.ModuleType:
    return _모듈("s9ae_test", REPO / "fundamentals_pipeline/s9ae_routine_calendar.py")


@pytest.fixture(scope="module")
def 루틴() -> list[dict[str, object]]:
    return json.loads(LEDGER.read_text(encoding="utf-8"))["루틴"]


@pytest.fixture(scope="module")
def 작업공간자리() -> set[str]:
    """`bootstrap_workspace.py`가 작업 공간에 만드는 이름들 — 복사는 하지 않는다."""
    bw = _모듈("bw_test", REPO / "tools/bootstrap_workspace.py")
    jobs = bw.plan(str(REPO), "/HOME")
    import os
    return {os.path.relpath(dst, "/HOME") for _, dst in jobs}


def test_mtime을_쓰는_루틴이_하나도_없다(루틴: list[dict[str, object]]) -> None:
    """파일 수정일은 「사람이 한 날」이 아니라 「이 기계가 파일을 받은 날」이다.

    Actions는 매번 새로 체크아웃하므로 mtime이 늘 오늘이 되고, 그 루틴은 사람이
    1년을 안 해도 영원히 「정상」으로 뜬다. 실측(2026-09-23 run #26 로그):

        정상  전략 E열 재검토 …  마지막 2026-09-23  (strategy_allocation_applied.csv 수정일)

    같은 계산이 개발 컨테이너에서는 09-18을 냈다 — **기계마다 답이 다르다.**
    안 오는 알림보다 틀린 초록이 나쁘다.
    """
    쓴것 = [r["id"] for r in 루틴
            if (r.get("마지막_실행_출처") or {}).get("방식") == "mtime"]
    assert 쓴것 == [], f"mtime은 기계마다 답이 달라 못 쓴다: {쓴것}"


def test_출처_파일이_전부_작업공간에_실제로_생긴다(
    루틴: list[dict[str, object]], 작업공간자리: set[str]
) -> None:
    """레포에 파일이 있어도 **작업 공간의 이름이 다르면** 9ae는 못 찾는다.

    `ops/ledgers`는 평평하게 펴지므로 `ops/ledgers/assets.jsonl`이 아니라
    `assets.jsonl`이다. 이걸 틀리면 그 루틴은 영영 「기록 없음」이 되는데,
    「기록 없음」은 정상처럼 조용해서 아무도 모른다.

    아직 어느 층도 안 만드는 출력(`pipeline/out/*`)은 여기서 빼고 아래에서 따로 센다.
    """
    안생기는것 = []
    for r in 루틴:
        src = r.get("마지막_실행_출처")
        파일 = (src or {}).get("파일")
        if not src or not 파일 or (src.get("방식") == "ark_asof"):
            continue
        if str(파일).startswith("pipeline/out/"):
            continue
        if 파일 not in 작업공간자리:
            안생기는것.append((r["id"], 파일))
    assert 안생기는것 == [], (
        "출처가 가리키는 자리가 작업 공간에 없다 — 평평화(FLAT_DIRS)를 보라: "
        f"{안생기는것}"
    )


def test_없는_대기열_파일을_할_일_있음이라고_하지_않는다(s9ae: types.ModuleType) -> None:
    """★ 모르는 것을 있다고 말하지 않는다.

    `queue_open`은 「열린 건 N>0」과 「파일이 없어서 모름」을 둘 다 last=None으로 냈다.
    그래서 2026-09-23 알림이 「대기열에 열린 건이 있습니다 1」이라고 단언했는데,
    로그는 `(pipeline/out/rebuild_queue_latest.json 없음)`이었다 — 아무것도 몰랐다.
    """
    r = {"마지막_실행_출처": {"방식": "queue_open"}, "허용_경과일": 0}
    오늘 = dt.date(2026, 9, 23)

    모름 = s9ae.status_of(r, None, dt.date(2026, 11, 15), "rebuild_queue_latest.json 없음", 오늘)
    assert 모름 == "기록 없음", "파일이 없으면 모른다고 해야 한다"

    열림 = s9ae.status_of(r, None, dt.date(2026, 11, 15), "열린 건 3", 오늘)
    assert 열림 == "할 일 있음", "진짜로 열려 있을 때는 여전히 알려야 한다"

    닫힘 = s9ae.status_of(r, dt.date(2026, 9, 20), dt.date(2026, 11, 15), "열린 건 0", 오늘)
    assert 닫힘 == "정상"


def test_jsonl_max가_점_표기_키의_최대_날짜를_읽는다(
    s9ae: types.ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`assets.jsonl`의 `rule.measured_on` 최대값이 「마지막으로 훑은 날」이다."""
    (tmp_path / "x.jsonl").write_text(
        '{"rule": {"measured_on": "2026-09-18"}}\n'
        "\n"
        '{"rule": {"measured_on": "2026-09-22"}}\n'
        '{"rule": {}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(s9ae, "BASE", str(tmp_path))
    날, 왜 = s9ae.last_done({"파일": "x.jsonl", "방식": "jsonl_max", "키": "rule.measured_on"})
    assert 날 == dt.date(2026, 9, 22)
    assert "rule.measured_on" in 왜, "무엇을 근거로 삼았는지 사람이 읽을 수 있어야 한다"


def test_출처가_없으면_왜_없는지를_적어_둔다(루틴: list[dict[str, object]]) -> None:
    """지어내지 않는 것까지는 옳다. 다만 **왜 모르는지**는 남겨야 다음 사람이 고친다."""
    빈칸 = [r["id"] for r in 루틴
            if r.get("마지막_실행_출처") is None and not str(r.get("기록_없는_이유") or "").strip()]
    assert 빈칸 == [], f"출처가 없으면 「기록_없는_이유」를 적는다: {빈칸}"


def test_자동_루틴은_장_마감일이_아니라_실행_시각을_본다(루틴: list[dict[str, object]]) -> None:
    """★ 2026-09-23 — 같은 실수를 한 칸 옆에서 또 할 뻔했다.

    「시세 수집」의 출처를 sheet_export.csv에서 daily_prices.csv로 옮기면서 `date` 열을
    골랐다. 그런데 `date`는 **장 마감일**이지 수집이 돈 날이 아니다. 실측으로 드러났다 —
    main의 `Refresh daily prices (2026-09-22)` 커밋이 바꾼 것은 `updated_at`뿐이고
    (09-22T00:14 → 09-22T23:43) `date`는 그대로였다. 수집기는 한 번에 20종목씩 돌아
    date 분포가 09-16(9)·09-17(20)·09-18(29)·09-21(20)으로 갈려 있다.

    장이 한 주 쉬면 수집이 멀쩡히 돌아도 「밀렸다」가 된다 — 고치려던 것과 같은 종류의
    거짓말이다. **자동 루틴은 「일이 언제 돌았나」를 봐야 한다.**

    이 시험은 오늘 값을 박지 않는다. 자동으로 도는 루틴이 시세 CSV를 근거로 쓸 때
    **장 마감일 열을 고르지 않는다**는 성질만 센다.
    """
    장_마감일_열 = {"date", "가격일", "trade_date"}
    걸린것 = []
    for r in 루틴:
        src = r.get("마지막_실행_출처") or {}
        if r.get("호출") != "자동" or src.get("방식") != "max_col":
            continue
        if src.get("열") in 장_마감일_열:
            걸린것.append((r["id"], src.get("파일"), src.get("열")))
    assert 걸린것 == [], (
        "자동 루틴은 장 마감일이 아니라 실행 시각(updated_at 등)을 근거로 삼는다 — "
        f"장이 쉬면 조용히 「밀림」이 된다: {걸린것}"
    )


@pytest.mark.parametrize(("값", "기대"), [
    # 서울 목요일 08:54에 돈 수집 — UTC로는 수요일 23:54다
    ("2026-09-23T23:54:39.478973+00:00", dt.date(2026, 9, 24)),
    ("2026-09-23T23:54:39Z", dt.date(2026, 9, 24)),
    # 서울에서도 같은 날인 시각은 그대로
    ("2026-09-23T14:00:00+00:00", dt.date(2026, 9, 23)),
    # 시간대가 없는 값은 건드리지 않는다 — 사람이 적은 날짜다
    ("2026-09-24", dt.date(2026, 9, 24)),
    ("2026/09/24", dt.date(2026, 9, 24)),
    ("2026-09-23T10:00:00", dt.date(2026, 9, 23)),
])
def test_시간대가_붙은_타임스탬프는_서울_날짜로_읽는다(s9ae: types.ModuleType, 값: str, 기대: dt.date) -> None:
    """★ 2026-09-24 — 서울 목요일 아침의 시세 수집이 알림에 「임박」(아직 안 함)으로 떴다.

    `updated_at`은 UTC로 적히는데 앞 10자로 잘라 수요일로 읽었다. 루틴 요일은 서울 기준이다.
    """
    assert s9ae._parse(값) == 기대


def test_오늘도_서울_기준이다(s9ae: types.ModuleType) -> None:
    """러너는 UTC다. UTC 23시대에 돌면 `date.today()`는 서울보다 하루 늦다."""
    assert str(s9ae.LOCAL_TZ) == "Asia/Seoul"
    assert s9ae._local_today() == dt.datetime.now(s9ae.LOCAL_TZ).date()
