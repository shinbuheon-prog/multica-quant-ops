"""내보내기가 고객 자료를 **코드로** 떨구는지.

CLAUDE.md: 「고객사 이름·주소·메일은 레지스트리 레코드에 들어가지 않는다」.
문서에 「넣지 말 것」이라고 적어 두는 것으로는 부족하다 — 다음에 돌리는 사람이 읽지 않는다.

이 시험은 **고객사 이름을 하나도 적지 않는다.** 적으면 막으려던 것을 레포에 넣는 꼴이다.
대신 ① 차단 장치가 실제로 도는지를 합성 이름으로 보고, ② 이미 커밋된 파일이 차단 규칙을
스스로 통과하는지를 본다.
"""

import importlib.util
import json
from pathlib import Path

import pytest

SCAN = Path("ops/ledgers/scans/drive.json")


def _tool():
    spec = importlib.util.spec_from_file_location("dsi", "tools/drive_scan_import.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _row(title: str, parent: str = "root") -> str:
    return f"ID\t{title}\tdocument\t10\t2026-09-01T00:00:00Z\t2026-09-01T00:00:00Z\t{parent}"


def test_고객자료_폴더에_있으면_떨군다() -> None:
    tool = _tool()
    parent = next(iter(tool.BLOCKED_PARENTS))
    kept, dropped = tool.parse([_row("아무 이름", parent)])
    assert kept == []
    assert dropped and dropped[0][1] == "고객자료폴더"


@pytest.mark.parametrize("word", ["견적서", "이용내역서", "MTG", "によるメモ"])
def test_폴더를_몰라도_이름으로_떨군다(word: str) -> None:
    """폴더를 새로 만들면 id 차단이 늦는다. 이름이 두 번째 겹이다."""
    tool = _tool()
    kept, dropped = tool.parse([_row(f"합성_{word}_파일")])
    assert kept == [], f"{word!r} 가 그냥 통과했습니다"
    assert dropped[0][1].startswith("이름에")


def test_떨군_것은_id와_사유만_남기고_이름은_안_남긴다() -> None:
    """떨군 기록 자체가 이름을 흘리면 막은 의미가 없다."""
    tool = _tool()
    _, dropped = tool.parse([_row("합성_견적서_비밀이름")])
    assert dropped == [("ID", "이름에 「견적서」")]
    assert "비밀이름" not in json.dumps(dropped, ensure_ascii=False)


def test_평범한_파일은_안_막힌다() -> None:
    """제일 중요한 시험이다 — 막느라 다 막으면 도구가 아니다."""
    tool = _tool()
    kept, dropped = tool.parse([_row("sheet_export.csv")])
    assert len(kept) == 1
    assert dropped == []


def test_페이지_경계에서_같은_행이_두_번_와도_한_번만_담는다() -> None:
    tool = _tool()
    kept, _ = tool.parse([_row("같은 파일"), _row("같은 파일")])
    assert len(kept) == 1


def test_커밋된_내보내기가_차단_규칙을_스스로_통과한다() -> None:
    """규칙을 나중에 넓혔을 때, 이미 담긴 파일이 새 규칙에 걸리는지 여기서 잡힌다."""
    if not SCAN.exists():
        pytest.skip("아직 내보낸 것이 없습니다")
    tool = _tool()
    rows = json.loads(SCAN.read_text(encoding="utf-8"))["files"]
    offending = [(r["id"], tool.blocked(r)) for r in rows if tool.blocked(r)]
    assert offending == [], f"차단 규칙에 걸리는 행이 담겨 있습니다: {offending}"


def test_내보낸_파일은_내용을_담지_않는다() -> None:
    """메타데이터만 담기로 한 약속. 본문이 섞여 들어오면 여기서 걸린다."""
    if not SCAN.exists():
        pytest.skip("아직 내보낸 것이 없습니다")
    rows = json.loads(SCAN.read_text(encoding="utf-8"))["files"]
    allowed = {"id", "title", "kind", "bytes", "created", "modified", "parent"}
    for row in rows:
        assert set(row) <= allowed, f"약속에 없는 열: {set(row) - allowed}"
