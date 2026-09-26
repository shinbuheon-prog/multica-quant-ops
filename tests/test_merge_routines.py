"""루틴 병합 도구 — 9ae층 계약을 쓰기 전에 지키는지.

## 왜 이 시험이 있나

2026-09-21에 백오피스 루틴 넷을 더하면서 `일자`를 정수 하나로 적었다. 도구는 통과시켰고
**9ae층이 `lo, hi = r['일자']`에서 TypeError로 터졌다.** `routines.json`의 `_주기_규칙`이
「monthly는 일자 창(12~18일)」이라고 이미 적어 두었는데 검사가 그것을 안 읽고 있었다.

통과만 보고 「됐다」고 하면 안 된다는 것을 그 자리에서 다시 배웠고, 그 값을 고정물로 박았다.
"""

import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest

LAYER = Path("fundamentals_pipeline/s9ae_routine_calendar.py")
PROPOSAL = Path("ops/ledgers/routines.백오피스제안.json")
VOCAB = Path("ops/ledgers/tag_vocab.json")


def _tool():
    spec = importlib.util.spec_from_file_location("mr", "tools/merge_routines.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _vocab() -> dict[str, set[str]]:
    return _tool()._vocab_names(VOCAB)


def _base() -> dict[str, Any]:
    return {
        "id": "x", "이름": "x", "주기": "weekly", "요일": 3, "언제": "x", "누가": "사람",
        "시간_분": 5, "무엇": "x", "허용_경과일": 7, "근거": "x",
        "마지막_실행_출처": None, "기록_없는_이유": "아직 기록이 없다",
        "업무": "백오피스", "자리": "CLI", "호출": "수동",
    }


def test_필수_키_목록이_9ae_소스와_일치한다() -> None:
    """**손으로 적은 목록은 낡는다** — 그래서 층의 소스에서 직접 캐내 대조한다.

    9ae가 뽑는 키가 늘거나 줄면 이 시험이 먼저 깨진다. 층이 터지는 것보다 낫다.
    """
    source = LAYER.read_text(encoding="utf-8")
    m = re.search(r"rec\s*=\s*\{k:\s*r\[k\]\s*for k in \(([^)]*)\)\}", source)
    assert m, "9ae에서 필수 키 튜플을 못 찾았습니다 — 층이 바뀌었으면 도구도 따라가야 합니다"
    from_layer = tuple(x.strip().strip("'\"") for x in m.group(1).split(",") if x.strip())
    assert set(_tool().REQUIRED) == set(from_layer), (
        f"도구 {_tool().REQUIRED} != 층 {from_layer}"
    )


def test_마지막_실행_출처도_층이_대괄호로_읽는다() -> None:
    """`.get`이 아니라 `[]`라서 키가 없으면 KeyError다. 그 사실이 유지되는지 본다."""
    source = LAYER.read_text(encoding="utf-8")
    assert "r['마지막_실행_출처']" in source


def test_온전한_루틴은_통과한다() -> None:
    assert _tool().problems(_base(), _vocab()) == []


@pytest.mark.parametrize("key", ["id", "이름", "주기", "언제", "누가", "시간_분", "무엇", "허용_경과일", "근거"])
def test_필수_키가_하나라도_빠지면_거부한다(key: str) -> None:
    row = {k: v for k, v in _base().items() if k != key}
    assert any("필수 키 없음" in p for p in _tool().problems(row, _vocab()))


def test_마지막_실행_출처_키가_없으면_거부한다() -> None:
    row = {k: v for k, v in _base().items() if k != "마지막_실행_출처"}
    assert any("마지막_실행_출처" in p for p in _tool().problems(row, _vocab()))


def test_출처가_없는데_이유가_없으면_거부한다() -> None:
    """9ae 자체검사가 「지어내지 않는다」를 확인하는 바로 그 지점이다."""
    row = {**_base(), "기록_없는_이유": ""}
    assert any("기록_없는_이유" in p for p in _tool().problems(row, _vocab()))


def test_방식_null은_출처_없음이_아니다() -> None:
    """`{"방식": null}`은 「알 수 없는 방식」이 된다 — 출처 자체를 null로 둬야 한다."""
    row = {**_base(), "마지막_실행_출처": {"방식": None}}
    assert any("null로 둔다" in p for p in _tool().problems(row, _vocab()))


def test_monthly_일자를_정수로_적으면_거부한다() -> None:
    """실제로 9ae를 TypeError로 터뜨린 값(2026-09-21). 고정물이다."""
    row = {**_base(), "주기": "monthly", "요일": None, "일자": 5}
    assert any("[시작, 끝]" in p for p in _tool().problems(row, _vocab()))


@pytest.mark.parametrize(
    ("per", "field", "good", "bad"),
    [
        ("weekly", "요일", 3, 9),
        ("monthly", "일자", [8, 12], [12, 3]),
        ("quarterly", "월", [2, 5, 8, 11], 5),
        ("yearly", "월", [1], []),
    ],
)
def test_주기마다_예정일_칸의_모양을_본다(per: str, field: str, good: Any, bad: Any) -> None:
    row = {**_base(), "주기": per, "요일": None}
    assert _tool().problems({**row, field: good}, _vocab()) == []
    assert _tool().problems({**row, field: bad}, _vocab()) != []


def test_어휘에_없는_값은_거부한다() -> None:
    for field, wrong in (("업무", "잡무"), ("자리", "팩스"), ("호출", "텔레파시")):
        assert any("어휘에 없다" in p for p in _tool().problems({**_base(), field: wrong}, _vocab()))


def test_제안_블록이_지금_그대로_통과한다() -> None:
    """커밋된 제안이 계약을 어기고 있으면 여기서 걸린다."""
    rows = json.loads(PROPOSAL.read_text(encoding="utf-8"))["루틴"]
    assert rows, "제안이 비어 있습니다"
    for row in rows:
        assert _tool().problems(row, _vocab()) == [], f"{row.get('id')}: {_tool().problems(row, _vocab())}"


def test_원장에_같은_id가_두_번_있지_않다() -> None:
    """★ 2026-09-21 — 「제안 id가 원장에 없다」를 불변으로 박았던 자리.

    합치기 **전**의 상태를 시험이 불변으로 적어 두었다. 그런데 합치는 것이 이 도구의
    목적이라, 기기에서 실제로 합치자마자 시험이 깨졌다 — **성공하면 실패하는 시험**이었다.

    진짜 불변은 「제안이 아직 안 합쳐졌다」가 아니라 **「원장에 같은 id가 두 번 있지
    않다」**이다. 그건 합치기 전에도 후에도 참이고, 9ae층이 실제로 기대는 것이기도 하다.
    """
    ids = [r["id"] for r in json.loads(
        Path("ops/ledgers/routines.json").read_text(encoding="utf-8"))["루틴"]]

    겹침 = sorted({i for i in ids if ids.count(i) > 1})

    assert not 겹침, f"원장에 같은 id가 두 번: {겹침}"


def test_제안의_id는_전부_원장에_있거나_전부_없다() -> None:
    """반쯤 합쳐진 상태는 사람이 중간에 멈췄다는 뜻이라, 그대로 두면 다음 실행이 헷갈린다."""
    have = {r["id"] for r in json.loads(
        Path("ops/ledgers/routines.json").read_text(encoding="utf-8"))["루틴"]}
    new = {r["id"] for r in json.loads(PROPOSAL.read_text(encoding="utf-8"))["루틴"]}

    겹친것 = have & new

    # 예외 하나 — settlement-check는 기기에서 합친 것이 아니라 d67b423이 레포 사본을 **직접**
    # 고쳐 들어갔다. 2026-09-26 사용자가 되돌리지 않고 기기 반영(사람답 4번)으로 덮기로 정했다.
    # 기기가 제안 전체를 합치고 백업이 사본을 덮으면 겹친것 == new가 되어 이 예외는 저절로 안 쓰인다.
    사본을_직접_고친_것 = {"settlement-check"}
    assert 겹친것 in (set(), new, 사본을_직접_고친_것 & new), f"반쯤 합쳐져 있습니다 — 합친 것만: {sorted(겹친것)}"


def test_제안_파일은_MANIFEST에_행이_없다() -> None:
    """행이 있으면 사본이 되어 백업이 덮는다. 제안은 레포가 주인이어야 한다."""
    manifest = Path("ops/ledgers/MANIFEST.csv").read_text(encoding="utf-8", errors="replace")
    assert "routines.백오피스제안.json" not in manifest


def test_routines_json은_사본이라_레포가_주인이_아니다() -> None:
    """이 사실이 바뀌면 병합을 기기에서 할 이유도 바뀐다 — 그때 다시 생각하라는 표시다."""
    manifest = Path("ops/ledgers/MANIFEST.csv").read_text(encoding="utf-8", errors="replace")
    assert "routines.json" in manifest


# ── 축 보강 (2026-09-21 신설) ─────────────────────────────────────────
# 어휘에 세 축을 만들고 새 루틴에만 붙였더니 원장 20행 중 16행이 빈칸이었다.
# 채우는 일을 **같은 버튼**(기기의 add-routines.ps1 → 이 도구)에 태웠으므로,
# 그 버튼이 원장을 망가뜨리지 않는지를 여기서 고정한다.


def _axes_root(tmp_path, 루틴, 축):
    """원장·어휘·축 제안을 갖춘 임시 뿌리."""
    ledgers = tmp_path / "ops" / "ledgers"
    ledgers.mkdir(parents=True)
    (ledgers / "routines.json").write_text(
        json.dumps({"루틴": 루틴}, ensure_ascii=False), encoding="utf-8"
    )
    (ledgers / "routines.축보강제안.json").write_text(
        json.dumps({"축": 축}, ensure_ascii=False), encoding="utf-8"
    )
    (ledgers / "tag_vocab.json").write_text(
        json.dumps(
            {
                "어휘": {
                    "개인": {"갈래": "업무"},
                    "영업": {"갈래": "업무"},
                    "CLI": {"갈래": "자리"},
                    "기기": {"갈래": "자리"},
                    "수동": {"갈래": "호출"},
                    "자동": {"갈래": "호출"},
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_빈_축을_채운다(tmp_path) -> None:
    root = _axes_root(
        tmp_path,
        [{"id": "가"}],
        {"가": {"업무": "개인", "자리": "CLI", "호출": "수동", "근거": "왜냐하면"}},
    )
    채울것, 거부 = _tool().backfill_axes(
        json.loads((root / "ops/ledgers/routines.json").read_text(encoding="utf-8"))["루틴"], root
    )

    assert 거부 == []
    assert [rid for rid, _ in 채울것] == ["가"]


def test_사람이_이미_적은_축은_덮지_않는다(tmp_path) -> None:
    """★ 되살릴 수 없는 값을 기계가 덮는 것이 이 레포에서 가장 나쁜 실패다."""
    root = _axes_root(
        tmp_path,
        [{"id": "가", "자리": "기기"}],
        {"가": {"업무": "개인", "자리": "CLI", "호출": "수동"}},
    )
    채울것, 거부 = _tool().backfill_axes(
        json.loads((root / "ops/ledgers/routines.json").read_text(encoding="utf-8"))["루틴"], root
    )

    assert 채울것 == [] and 거부 == [], "한 칸이라도 차 있으면 그 행은 통째로 건너뛴다"


def test_축_보강도_어휘에_없는_값은_거부한다(tmp_path) -> None:
    root = _axes_root(
        tmp_path,
        [{"id": "가"}],
        {"가": {"업무": "개인", "자리": "바탕화면", "호출": "수동"}},
    )
    _, 거부 = _tool().backfill_axes(
        json.loads((root / "ops/ledgers/routines.json").read_text(encoding="utf-8"))["루틴"], root
    )

    assert 거부 and "바탕화면" in 거부[0][1][0]


def test_원장에_없는_id는_거부한다(tmp_path) -> None:
    root = _axes_root(
        tmp_path, [{"id": "가"}], {"나": {"업무": "개인", "자리": "CLI", "호출": "수동"}}
    )
    _, 거부 = _tool().backfill_axes(
        json.loads((root / "ops/ledgers/routines.json").read_text(encoding="utf-8"))["루틴"], root
    )

    assert 거부 == [("나", ["원장에 없는 id"])]


def test_제안_파일이_없으면_조용히_건너뛴다(tmp_path) -> None:
    root = _axes_root(tmp_path, [{"id": "가"}], {})
    (root / "ops/ledgers/routines.축보강제안.json").unlink()

    assert _tool().backfill_axes([{"id": "가"}], root) == ([], [])


def test_실물_제안이_실물_원장의_id와_맞는다() -> None:
    """손으로 적은 16개 id가 원장과 어긋나면 기기에서 조용히 아무것도 안 채워진다."""
    repo = Path(__file__).resolve().parents[1]
    원장 = {
        r["id"]
        for r in json.loads(
            (repo / "ops/ledgers/routines.json").read_text(encoding="utf-8")
        )["루틴"]
    }
    제안 = set(
        json.loads(
            (repo / "ops/ledgers/routines.축보강제안.json").read_text(encoding="utf-8")
        )["축"]
    )

    # 합친 뒤에는 원장이 더 크다(영업 루틴 4개). 축 제안이 원장에 **없는 id**를 가리키는
    # 것만 결함이다 — 그러면 기기에서 조용히 아무것도 안 채워진다.
    assert 제안 <= 원장, f"원장에 없는 제안 id: {sorted(제안 - 원장)}"


def test_이미_합쳐진_것은_거부가_아니다(tmp_path) -> None:
    """★ 2026-09-21 — 기기 버튼을 두 번 누르면 실패처럼 보이던 결함.

    합친 뒤 한 번 더 눌러 확인하는 것이 정상인데, 「이미 있는 id」를 거부로 세어
    종료코드 1을 냈고 `add-realtines.ps1`이 그걸 노란 경고로 띄웠다.
    이미 끝난 상태는 결함이 아니다.
    """
    ledgers = tmp_path / "ops" / "ledgers"
    ledgers.mkdir(parents=True)
    루틴 = {
        "id": "가",
        "이름": "가",
        "주기": "weekly",
        "요일": 4,
        "일자": None,
        "월": None,
        "시간_분": 10,
        "허용_경과일": 9,
        "마지막_실행_출처": None,
        "업무": "개인",
        "자리": "CLI",
        "호출": "수동",
    }
    (ledgers / "routines.json").write_text(
        json.dumps({"루틴": [루틴]}, ensure_ascii=False), encoding="utf-8"
    )
    (ledgers / "routines.백오피스제안.json").write_text(
        json.dumps({"루틴": [루틴]}, ensure_ascii=False), encoding="utf-8"
    )
    (ledgers / "tag_vocab.json").write_text(
        json.dumps(
            {"어휘": {"개인": {"갈래": "업무"}, "CLI": {"갈래": "자리"}, "수동": {"갈래": "호출"}}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    before = (ledgers / "routines.json").read_bytes()

    assert _tool().run(tmp_path, write=True) == 0, "이미 합쳐진 것은 실패가 아니다"
    assert (ledgers / "routines.json").read_bytes() == before, "쓸 것이 없으면 건드리지 않는다"


# ── 바닥 (2026-09-21 사고에서 나온 것) ────────────────────────────────
# 기기에서 돈 Cowork 세션이 routines.json을 통째로 다시 쓰면서 `tag-refresh` 한 줄을
# 흘렸다. 서식까지 함께 바뀌어 diff가 「+45 −212」로 보였고, 사람이 루틴 수를 손으로
# 세기 전까지 아무도 몰랐다. 손으로 센 그 일을 검사로 옮긴다.


def _floor_root(tmp_path, 루틴_ids, 바닥_ids):
    ledgers = tmp_path / "ops" / "ledgers"
    ledgers.mkdir(parents=True)
    (ledgers / "routines.json").write_text(
        json.dumps({"루틴": [{"id": i} for i in 루틴_ids]}, ensure_ascii=False), encoding="utf-8"
    )
    (tmp_path / "ops" / "routines_floor.json").write_text(
        json.dumps({"있어야_하는_id": 바닥_ids}, ensure_ascii=False), encoding="utf-8"
    )
    return tmp_path


def test_사라진_루틴을_이름까지_대며_잡는다(tmp_path) -> None:
    root = _floor_root(tmp_path, ["가", "다"], ["가", "나", "다"])
    존재 = json.loads(
        (root / "ops/ledgers/routines.json").read_text(encoding="utf-8")
    )["루틴"]

    assert _tool().missing_floor(존재, root) == ["나"]


def test_더하는_것은_막지_않는다(tmp_path) -> None:
    """바닥은 정답이 아니다 — 오늘도 영업 루틴 4개를 더하는 중이다."""
    root = _floor_root(tmp_path, ["가", "나", "새것"], ["가", "나"])
    존재 = json.loads(
        (root / "ops/ledgers/routines.json").read_text(encoding="utf-8")
    )["루틴"]

    assert _tool().missing_floor(존재, root) == []


def test_바닥_파일이_없으면_건너뛴다(tmp_path) -> None:
    root = _floor_root(tmp_path, ["가"], ["가"])
    (root / "ops" / "routines_floor.json").unlink()

    assert _tool().missing_floor([{"id": "가"}], root) == []


def test_사라졌으면_아무것도_쓰지_않는다(tmp_path) -> None:
    """★ 반쯤 합치면 9ae가 터진다. 사라진 것을 본 순간 멈춘다."""
    root = _floor_root(tmp_path, ["가"], ["가", "나"])
    before = (root / "ops/ledgers/routines.json").read_bytes()

    assert _tool().run(root, write=True) == 1
    assert (root / "ops/ledgers/routines.json").read_bytes() == before


def test_실물_바닥이_실물_원장_안에_있다() -> None:
    """바닥이 원장보다 크면 기기에서 버튼이 영영 안 눌린다."""
    repo = Path(__file__).resolve().parents[1]
    원장 = {
        r["id"]
        for r in json.loads(
            (repo / "ops/ledgers/routines.json").read_text(encoding="utf-8")
        )["루틴"]
    }
    바닥 = json.loads(
        (repo / "ops/routines_floor.json").read_text(encoding="utf-8")
    )["있어야_하는_id"]

    assert set(바닥) <= 원장, f"원장에 없는 바닥 id: {set(바닥) - 원장}"
    assert "tag-refresh" in 바닥, "오늘 사라졌던 바로 그 루틴이 바닥에 있어야 한다"
