"""`loop_health.py`의 「밀림」 경계 — 허용_경과일은 **다음 예정일 뒤의 유예**다(2026-10-12).

★ 왜 이 파일이 생겼나
  ark-refresh가 「경과 35일 / 허용 30일」인데 「임박」으로 떴다(loop_health.json 2026-10-09). 대조해 보니 코드는
  routines.json의 계약 그대로였다 — `_주기_규칙`: 다음_예정 = 마지막_실행 + 주기일, 오늘 > 다음_예정 + 허용_경과일 → 밀림.
  즉 「경과일」(마지막 실행부터 센 날)과 「허용_경과일」(예정일 뒤의 유예)은 다른 축이라 35와 30을 바로 비교하면 안 된다.
  ark-refresh는 09-04 실행 → 10-04 예정 → 11-03까지 유예 → 11-04부터 밀림이다.

  어긋남은 코드가 아니라 **값**에 있다: sla.json의 ARK 허용일 30은 「데이터 나이 30일」(s9_sheet_export ARK_STALE_DAYS —
  넘으면 시트에 ⚠만료)인데, routines.json의 ark-refresh 허용 30은 계약상 「예정일 뒤 30일」이다. 그래서 시트가 이미
  ⚠만료를 띄우는 동안 루틴은 「임박」이다. 값을 바꾸는 것은 대표의 일이라 제안 파일
  (ops/ledgers/routines.proposed_20261012.json)로 두고, 여기서는 계약의 경계를 시험으로 박는다 —
  누가 판정식을 바꾸면(예: 경과일과 허용을 직접 비교) 이 시험이 깨져서 계약도 같이 고치게 한다.

★ 같은 계약을 쓰는 두 구현 — 판정식은 같고 예정일이 다르다
  기기의 loop_health.py와 Actions의 s9ae_routine_calendar.py. 「예정일 + 허용을 넘으면 밀림」이라는 판정식은 같다
  (예정일을 지났지만 유예 안인 상태를 s9ae는 「지금」, loop_health는 「임박」이라 부른다).
  그러나 **예정일 계산이 다르다** — loop_health는 마지막+주기일(09-04 → 10-04), s9ae next_due()는 monthly 행의
  「일자」 창 첫날(일자 [1, 7] → 10-01)이다. 그래서 ark-refresh는 loop_health가 11-04, s9ae가 11-01부터 밀림이다
  (Codex 리뷰 #148, 2026-10-12 실측). 어느 쪽에 맞출지는 이 PR 밖의 결정이라, 차이를 시험으로 박아 두고
  한쪽을 고치면 이 시험이 깨져 둘을 같이 보게 한다.
"""

import datetime as dt
import importlib.util
import json
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

# 2026-10-09 loop_health.json의 ark-refresh 실측 사례 — 마지막 ARK 스냅샷 날짜와 그 대장을 잰 날
ARK_LAST_SNAPSHOT = dt.date(2026, 9, 4)
LOOP_HEALTH_CHECKED_ON = dt.date(2026, 10, 9)
MONTHLY_DAYS = 30
ARK_ALLOW = 30


def _load(name: str, rel: str) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def lh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    """기기 폴더(AI투자시스템/06_데이터·대장)를 흉내 낸 작업 폴더에 물린 loop_health."""
    mod = _load("loop_health_boundary", "fundamentals_pipeline/loop_health.py")
    ledger = tmp_path / "AI투자시스템" / "06_데이터·대장"
    ledger.mkdir(parents=True)
    monkeypatch.setattr(mod, "ROOT", str(ledger.parent))
    monkeypatch.setattr(mod, "L", str(ledger))
    monkeypatch.setattr(mod, "OUT", str(ledger / "loop_health.json"))
    monkeypatch.delenv("QUANT_REPO", raising=False)
    return mod


def _ark_routine(allow: int) -> dict:
    return {"id": "ark-refresh", "이름": "ARK 보유 공시 갱신", "주기": "monthly", "허용_경과일": allow,
            "마지막_실행_출처": {"파일": "ark_holdings_latest", "방식": "ark_asof"}}


def _state(lh: types.ModuleType, last: dt.date, today: dt.date, allow: int) -> dict:
    ledger = Path(lh.L)
    (ledger / "routines.json").write_text(json.dumps({"루틴": [_ark_routine(allow)]}, ensure_ascii=False),
                                          encoding="utf-8")
    (ledger / f"ark_holdings_{last:%Y%m%d}.json").write_text("{}", encoding="utf-8")
    return lh.build(today)["루틴"][0]


@pytest.mark.parametrize(
    ("grace_used", "want"),
    [
        (ARK_ALLOW - 1, "임박"),   # 허용 − 1일: 예정일은 지났지만 유예 안
        (ARK_ALLOW, "임박"),       # 허용 당일: 계약은 「오늘 > 예정 + 허용」이라 아직 밀림이 아니다
        (ARK_ALLOW + 1, "밀림"),   # 허용 + 1일: 밀림
    ],
)
def test_밀림_경계는_예정일_더하기_허용(lh: types.ModuleType, grace_used: int, want: str) -> None:
    due = ARK_LAST_SNAPSHOT + dt.timedelta(days=MONTHLY_DAYS)
    row = _state(lh, ARK_LAST_SNAPSHOT, due + dt.timedelta(days=grace_used), ARK_ALLOW)
    assert row["상태"] == want
    assert row["다음_예정"] == due.isoformat()
    assert row["경과일"] == MONTHLY_DAYS + grace_used


def test_ark_실측_사례는_계약상_임박이고_11월_4일부터_밀림(lh: types.ModuleType) -> None:
    """2026-10-09 대장의 「경과 35 · 허용 30 · 임박」은 계약 그대로다 — 경과일과 허용을 바로 비교하지 않는다."""
    row = _state(lh, ARK_LAST_SNAPSHOT, LOOP_HEALTH_CHECKED_ON, ARK_ALLOW)
    assert (row["경과일"], row["허용_경과일"], row["상태"]) == (35, 30, "임박")
    assert _state(lh, ARK_LAST_SNAPSHOT, dt.date(2026, 11, 3), ARK_ALLOW)["상태"] == "임박"
    assert _state(lh, ARK_LAST_SNAPSHOT, dt.date(2026, 11, 4), ARK_ALLOW)["상태"] == "밀림"


def test_허용_0이면_데이터_나이_30일을_넘는_날_밀림(lh: types.ModuleType) -> None:
    """제안 안(routines.proposed_20261012.json): ark-refresh 허용 0 → sla.json의 「데이터 나이 30일」과 같은 날 밀림."""
    assert _state(lh, ARK_LAST_SNAPSHOT, ARK_LAST_SNAPSHOT + dt.timedelta(days=30), 0)["상태"] == "임박"
    assert _state(lh, ARK_LAST_SNAPSHOT, ARK_LAST_SNAPSHOT + dt.timedelta(days=31), 0)["상태"] == "밀림"


@pytest.mark.parametrize(("grace_used", "late"), [(ARK_ALLOW - 1, False), (ARK_ALLOW, False), (ARK_ALLOW + 1, True)])
def test_s9ae도_예정일_더하기_허용으로_판정한다(grace_used: int, late: bool) -> None:
    """판정식만 본다 — 예정일은 같은 값을 준다. 예정일 계산의 차이는 아래 시험이 따로 박는다."""
    s9ae = _load("s9ae_boundary", "fundamentals_pipeline/s9ae_routine_calendar.py")
    due = ARK_LAST_SNAPSHOT + dt.timedelta(days=MONTHLY_DAYS)
    st = s9ae.status_of(_ark_routine(ARK_ALLOW), ARK_LAST_SNAPSHOT, due, "ark_holdings 스냅샷 파일명",
                        due + dt.timedelta(days=grace_used))
    assert (st == "밀림") is late
    assert st in ("지금", "밀림")


def test_ark_예정일은_두_구현이_3일_다르다(lh: types.ModuleType) -> None:
    """실제 ark-refresh 행(일자 [1, 7])으로 s9ae next_due()를 거친다 — loop_health 10-04 · s9ae 10-01."""
    s9ae = _load("s9ae_due", "fundamentals_pipeline/s9ae_routine_calendar.py")
    row = {**_ark_routine(ARK_ALLOW), "일자": [1, 7]}
    s9ae_due = s9ae.next_due(row, ARK_LAST_SNAPSHOT, LOOP_HEALTH_CHECKED_ON)
    lh_due = dt.date.fromisoformat(_state(lh, ARK_LAST_SNAPSHOT, LOOP_HEALTH_CHECKED_ON, ARK_ALLOW)["다음_예정"])
    assert (s9ae_due, lh_due) == (dt.date(2026, 10, 1), dt.date(2026, 10, 4))

    def s9ae_state(today: dt.date) -> str:
        return s9ae.status_of(row, ARK_LAST_SNAPSHOT, s9ae.next_due(row, ARK_LAST_SNAPSHOT, today), "x", today)

    assert (s9ae_state(dt.date(2026, 10, 31)), s9ae_state(dt.date(2026, 11, 1))) == ("지금", "밀림")
    assert _state(lh, ARK_LAST_SNAPSHOT, dt.date(2026, 11, 3), ARK_ALLOW)["상태"] == "임박"


# ── 원인 후보 셋을 하나씩 지운다 (2026-10-12) ──────────────────────────────────────────────
# 「경과 35 · 허용 30인데 임박」의 원인 후보는 ① 경계(> 대 ≥) ② 단위(일 대 영업일) ③ 기준일(KST 대 UTC)이었다.
# ①은 위 시험들이 박는다(허용 당일까지 임박). 아래 둘은 ②·③이 원인이 **아니라는** 것을 재현으로 남긴다 —
# 둘 다 어긋나 봐야 하루~열흘이라 「예정일 뒤 유예 5일 대 허용 30일」의 25일 차이를 메우지 못한다.
# 원인은 ④ 축이다: 경과일(마지막부터 센 날)과 허용_경과일(예정일 뒤의 유예)은 다른 축이다.


def test_경과일은_달력일이다_영업일이_아니다(lh: types.ModuleType) -> None:
    """09-04(금) → 10-09(금)은 달력 35일 · 영업일 25일. loop_health는 달력일을 센다."""
    row = _state(lh, ARK_LAST_SNAPSHOT, LOOP_HEALTH_CHECKED_ON, ARK_ALLOW)
    assert row["경과일"] == (LOOP_HEALTH_CHECKED_ON - ARK_LAST_SNAPSHOT).days == 35
    days = (ARK_LAST_SNAPSHOT + dt.timedelta(days=i) for i in range(row["경과일"]))
    assert sum(d.weekday() < 5 for d in days) == 25
    # 영업일로 셌다면 경과가 더 **짧아져** 밀림에서 더 멀어진다 — 단위는 「밀림이어야 할 것이 임박」의 원인일 수 없다
    assert row["다음_예정"] == "2026-10-04"


@pytest.mark.parametrize(
    ("utc_now", "kst_day"),
    [
        (dt.datetime(2026, 10, 8, 14, 59, tzinfo=dt.UTC), dt.date(2026, 10, 8)),
        (dt.datetime(2026, 10, 8, 15, 0, tzinfo=dt.UTC), dt.date(2026, 10, 9)),  # KST 자정
    ],
)
def test_오늘은_서울_날짜다(lh: types.ModuleType, monkeypatch: pytest.MonkeyPatch,
                     utc_now: dt.datetime, kst_day: dt.date) -> None:
    class _Now(dt.datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return utc_now.astimezone(tz) if tz else utc_now.replace(tzinfo=None)

    monkeypatch.setattr(lh, "dt", types.SimpleNamespace(datetime=_Now, date=dt.date, timedelta=dt.timedelta))
    assert lh.today_kst() == kst_day


@pytest.mark.parametrize("shift", [-1, 0, 1])
def test_기준일이_하루_어긋나도_ark는_임박이다(lh: types.ModuleType, shift: int) -> None:
    """UTC로 돌아 하루 밀리거나 당겨져도 10-09 ark-refresh는 임박 — 기준일은 원인이 아니다."""
    today = LOOP_HEALTH_CHECKED_ON + dt.timedelta(days=shift)
    assert _state(lh, ARK_LAST_SNAPSHOT, today, ARK_ALLOW)["상태"] == "임박"


def test_경과일과_허용을_바로_비교하면_밀림이_된다_그것이_어긋남의_정체() -> None:
    """원인 ④ — 같은 숫자(35 · 30)를 두 축 중 어느 쪽으로 읽느냐만 다르다. 판정식 자체를 바꾸는 것은 계약 변경이다."""
    age, per, allow = (LOOP_HEALTH_CHECKED_ON - ARK_LAST_SNAPSHOT).days, MONTHLY_DAYS, ARK_ALLOW
    contract_late = (age - per) > allow   # routines.json _주기_규칙 — 예정일 뒤 유예
    data_age_late = age > allow           # sla.json ARK_STALE_DAYS — 데이터 나이
    assert (contract_late, data_age_late) == (False, True)
