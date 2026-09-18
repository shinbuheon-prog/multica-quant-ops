"""기기 로커스 스캐너 — 아직 없다.

## 인터페이스 (v2에서 구현)

기기(`Desktop/AI투자시스템`)는 이 컨테이너에서 닿지 않는다. 그래서 이 스캐너는 클라우드에서
돌지 못하고, 기기에서 도는 스크립트가 JSON을 내보내면 그걸 읽어 자산으로 바꾸는 형태가 된다:

    기기에서:  ops\\scan-desk.ps1  →  ops/ledgers/desk_scan.json  →  커밋
    여기에서:  scan_desk(root, export=Path("ops/ledgers/desk_scan.json"))

`폴더안내.md`가 적어 둔 7개 폴더(01_AppsScript코드 ~ 07_예약작업지시문)가 그대로 하위 구분이
되고, 83개 밸류에이션 워크북이 첫 대상이다.

지금 이것을 스텁으로 두는 이유는 `온톨로지.md`의 「못 하는 일과 안 한 일을 왜 갈라 두는가」와
같다 — 안 한 것을 못 하는 것처럼 적으면 다음 사람이 이유를 다시 찾아야 한다.
"""

from pathlib import Path

from multica_quant_ops.tagging.models import Asset
from multica_quant_ops.tagging.scanners.base import ScannerNotReady


def scan_desk(root: Path, *, export: Path | None = None) -> list[Asset]:
    del root, export
    raise ScannerNotReady(
        "기기 스캐너는 v2입니다. 기기에서 내보낸 desk_scan.json을 읽는 형태로 만듭니다."
    )
