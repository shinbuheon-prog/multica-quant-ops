"""결함 대장이 하는 주장을 실물과 대조한다 — 「막는다」가 사실인가.

## 왜 (2026-09-23)

`defect_ledger.json`은 64건이 「무엇이 틀렸나」로 끝나지 않고 **「지금 무엇이 그것을
막는가」**를 파일·문구로 적어 둔, 이 레포에서 가장 잘 설계된 원장이다.
**그런데 그 주장이 사실인지는 아무도 안 봤다.** 처음 대조하니 둘이 어긋나 있었고
(하나는 검사가 이사, 하나는 정말로 사라짐) 대장은 15일 동안 둘 다 「막힘」이라 말하고 있었다.

더 큰 것은 대장이 2026-09-08 이후 멈춰 있었다는 점이다. 그 뒤 결함이 여럿 있었고
검사까지 붙였는데 대장에는 한 줄도 안 들어갔다. **「같은 실수가 반복되는가」를 셀 수
없으면** `온톨로지.md`가 적어 둔 온톨로지 에이전트 부활 조건을 판정할 근거가 없다.

## 이 시험이 세지 않는 것

「결함이 며칠째 안 들어왔나」는 안 센다. 결함이 정말 없는 날도 있고, 날짜로 조르는
검사는 사람이 빈 줄을 채워 넣게 만든다 — 그건 대장을 쓰레기로 만드는 가장 빠른 길이다.
여기서 세는 것은 **대장이 지금 하는 주장이 사실인가**뿐이다.
"""

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
LEDGER = REPO / "ops/ledgers/defect_ledger.json"
FLOOR = REPO / "ops/defect_floor.json"
TOOL = REPO / "tools/check_defect_ledger.py"


def _judge():
    """도구를 **경로로** 불러온다 — 이 레포는 `tools/`를 패키지로 두지 않는다.

    `from tools....`로 써도 pytest가 뿌리를 sys.path에 넣어 주는 덕에 우연히 돌지만,
    그건 부르는 방법에 기대는 것이라 `python -m pytest`를 다른 자리에서 돌리면 깨진다.
    `test_merge_routines.py`·`test_check_project_skills.py`가 쓰는 모양을 따른다.
    """
    spec = importlib.util.spec_from_file_location("cdl", TOOL)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.judge


@pytest.fixture(scope="module")
def 항목() -> list[dict]:
    return json.loads(LEDGER.read_text(encoding="utf-8"))["항목"]


def test_대장이_없는_검사를_있다고_적지_않는다(항목: list[dict]) -> None:
    """★ 이것이 이 시험의 본체다.

    「막는 검사」가 가리키는 문구가 레포 어디에도 없으면 대장이 거짓말하는 것이다.
    검사가 이사만 했다면 포인터를 고치면 되고, 정말로 사라졌다면 `막는 검사: null`로
    두어 **안막힘으로 세어야** 한다. 어느 쪽이든 「있다」고 적어 두면 안 된다.
    """
    files = [
        p for p in subprocess.run(
            ["git", "-c", "core.quotepath=off", "ls-files"],
            cwd=REPO, capture_output=True, text=True, check=True,
        ).stdout.splitlines()
        if p and not p.endswith(".pyc")
    ]
    나쁜 = [v for v in _judge()(항목, files) if v["판정"] in {"이사", "끊김"}]
    assert 나쁜 == [], (
        "대장이 사실과 다릅니다 — 「이사」는 포인터를 고치고, 「끊김」은 "
        f"막는 검사를 null로 두어 안막힘으로 세십시오: {나쁜}"
    )


def test_막지_못하는_결함이_바닥보다_늘지_않았다(항목: list[dict]) -> None:
    """검사 없이 적은 결함(안막힘)은 부끄럽지만 정직하다 — 다만 늘면 알아야 한다."""
    바닥 = json.loads(FLOOR.read_text(encoding="utf-8"))["max_안막힘"]
    안막힘 = [x["id"] for x in 항목 if not x.get("막는 검사")]
    assert len(안막힘) <= 바닥, (
        f"막지 못하는 결함이 {len(안막힘)}건으로 바닥 {바닥}을 넘었습니다: {안막힘}"
    )


def test_결함마다_무엇이_왜_안_잡혔나가_적혀_있다(항목: list[dict]) -> None:
    """「무엇이 틀렸나」만 적으면 대장이 아니라 일기다 — 왜 못 잡았는지가 다음 검사를 만든다."""
    빈칸 = [
        x.get("id") for x in 항목
        if not str(x.get("무엇이") or "").strip() or not str(x.get("왜 안 잡혔나") or "").strip()
    ]
    assert 빈칸 == [], f"「무엇이」와 「왜 안 잡혔나」는 비울 수 없습니다: {빈칸}"


def test_id와_날짜가_겹치거나_비지_않는다(항목: list[dict]) -> None:
    ids = [x.get("id") for x in 항목]
    assert len(ids) == len(set(ids)), "id가 겹칩니다"
    assert all(str(x.get("날짜") or "").strip() for x in 항목), "날짜가 빈 항목이 있습니다"
