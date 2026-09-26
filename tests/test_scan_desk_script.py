"""기기 스캔 스크립트(`ops/scan-desk.ps1`)가 약속을 지키는지 — **윈도가 없어도** 볼 수 있는 것만.

이 레포의 CI는 리눅스라 PowerShell을 돌리지 못한다. 그래서 여기서 보는 것은 셋이다.

1. 차단 낱말이 `tools/drive_scan_import.py`의 `BLOCKED_WORDS`와 **같은 목록**인가.
   두 벌이라 한쪽만 고치면 기기 쪽 구멍이 조용히 열린다
2. 내보내는 행이 `scanners/imported.py:load_scan()`의 계약(id·title 필수, 나머지 선택)을
   **키 이름 그대로** 쓰는가. 철자 하나 틀리면 크기·날짜가 조용히 0이 된다
3. 스크립트가 낼 모양의 JSON(떨군 것은 개수만)을 읽는 쪽이 실제로 받아 자산으로 만드는가

**실제로 돌았는지는 여기서 모른다** — 기기에서 첫 실행이 필요하다.
"""

import importlib.util
import json
import re
from pathlib import Path

from multica_quant_ops.tagging.models import Locus, Scope
from multica_quant_ops.tagging.scanners.imported import assets_from_scan, load_scan

SCRIPT = Path("ops/scan-desk.ps1")


def _text() -> str:
    return SCRIPT.read_bytes().decode("utf-8-sig")


def _drive_words() -> tuple[str, ...]:
    spec = importlib.util.spec_from_file_location("dsi_words", "tools/drive_scan_import.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return tuple(module.BLOCKED_WORDS)


def _ps1_words() -> tuple[str, ...]:
    m = re.search(r"^\$BlockedWords\s*=\s*@\(([^)]*)\)", _text(), re.MULTILINE)
    assert m, "$BlockedWords = @(...) 줄을 못 찾았습니다"
    return tuple(re.findall(r"'([^']*)'", m.group(1)))


def test_차단_낱말이_드라이브_도구와_같은_목록이다() -> None:
    ps1 = _ps1_words()
    assert len(ps1) >= 5, f"낱말이 {len(ps1)}개뿐입니다 — 뽑기가 망가졌습니다"
    assert ps1 == _drive_words()


def test_행의_키가_읽는_쪽_계약과_같다() -> None:
    text = _text()
    for key in ("id", "title", "kind", "bytes", "created", "modified", "parent"):
        assert re.search(rf"^\s+{key}\s+=", text, re.MULTILINE), f"행에 {key} 가 없습니다"
    assert "ops\\ledgers\\scans\\desk.json" in text


def test_떨군_것은_이름을_남기지_않는다() -> None:
    text = _text()
    # 떨군 자리에서 하는 일은 사유별 개수를 올리고 돌아가는 것뿐이어야 한다
    m = re.search(r"^  if \(\$why\) \{\n(.*?)\n  \}$", text, re.MULTILINE | re.DOTALL)
    assert m, "떨구는 블록을 못 찾았습니다"
    body = m.group(1)
    assert "return" in body, "블록을 끝까지 못 잘랐습니다"
    assert "$f." not in body and "$rel" not in body


def test_파일_내용을_읽지_않는다() -> None:
    text = _text()
    for reader in ("Get-Content", "ReadAllText", "ReadAllBytes", "Import-Csv", "Open-"):
        assert reader not in text, f"{reader} — 이 스크립트는 목록만 내보냅니다"


def test_스크립트가_낼_모양을_읽는_쪽이_받는다(tmp_path: Path) -> None:
    payload = {
        "_설명": "합성",
        "_떨군것": {"이름에 「MTG」": 2},
        "files": [
            {"id": "02_엑셀/분석.xlsx", "title": "분석.xlsx", "kind": "xlsx", "bytes": 2048,
             "created": "2026-09-01T00:00:00Z", "modified": "2026-09-02T00:00:00Z",
             "parent": "02_엑셀"},
            {"id": "04_문서/안내.md", "title": "안내.md", "kind": "md", "bytes": 10,
             "created": "2026-09-01T00:00:00Z", "modified": "2026-09-01T00:00:00Z",
             "parent": "04_문서"},
        ],
    }
    path = tmp_path / "desk.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    rows = load_scan(path)
    assets = assets_from_scan(rows, prefix="desk", measured_on="2026-09-23",
                              locus=Locus.DESK, scope=Scope.DESK)
    assert len(assets) == 2
    assert {a.rule.size for a in assets} == {2048, 10}
