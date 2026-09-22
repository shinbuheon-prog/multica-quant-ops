"""기기 로커스 스캐너 — 내보낸 목록을 읽는다.

기기(`Desktop/AI투자시스템`)는 이 컨테이너에서 닿지 않는다. 그래서 기기에서 도는
스크립트가 JSON을 내보내면 그걸 읽어 자산으로 바꾼다:

    기기에서:  ops\\scan-desk.ps1  →  ops/ledgers/scans/desk.json  →  커밋
    여기에서:  scan_desk(root)

`폴더안내.md`의 7개 폴더가 그대로 하위 구분이 되고, 83개 밸류에이션 워크북이 첫 대상이다.

실제 묶는 일은 `imported.py`가 한다 — desk·drive·biz가 계약이 같아 한 벌로 합쳤다
(2026-09-21). 이 파일에 남은 것은 **어느 파일을 어떤 스코프·로커스로 읽느냐**뿐이다.
"""


from pathlib import Path

from multica_quant_ops.tagging.models import Asset, Locus, Scope
from multica_quant_ops.tagging.scanners.imported import assets_from_scan, load_scan


def scan_desk(root: Path, *, export: Path | None = None, measured_on: str = "") -> list[Asset]:
    path = export or (root / "ops/ledgers/scans/desk.json")
    return assets_from_scan(
        load_scan(path),
        prefix="desk",
        measured_on=measured_on,
        locus=Locus.DESK,
        scope=Scope.DESK,
    )
