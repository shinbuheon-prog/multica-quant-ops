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


def test_제안의_id가_기존_루틴과_겹치지_않는다() -> None:
    have = {r["id"] for r in json.loads(Path("ops/ledgers/routines.json").read_text(encoding="utf-8"))["루틴"]}
    new = {r["id"] for r in json.loads(PROPOSAL.read_text(encoding="utf-8"))["루틴"]}
    assert not (have & new), f"겹치는 id: {have & new}"


def test_제안_파일은_MANIFEST에_행이_없다() -> None:
    """행이 있으면 사본이 되어 백업이 덮는다. 제안은 레포가 주인이어야 한다."""
    manifest = Path("ops/ledgers/MANIFEST.csv").read_text(encoding="utf-8", errors="replace")
    assert "routines.백오피스제안.json" not in manifest


def test_routines_json은_사본이라_레포가_주인이_아니다() -> None:
    """이 사실이 바뀌면 병합을 기기에서 할 이유도 바뀐다 — 그때 다시 생각하라는 표시다."""
    manifest = Path("ops/ledgers/MANIFEST.csv").read_text(encoding="utf-8", errors="replace")
    assert "routines.json" in manifest
