"""영업·업무 로커스 스캐너 — 내보낸 목록을 읽는다.

CMKR 활동로그·고객사 원장·메일로그가 대상이고, 셋 다 구글 시트에 있어 `locus=external`이다.

**아직 입력을 내보내지 않는다.** 민감도가 다른 유일한 스코프이기 때문이다 — 고객사 이름과
담당자 정보가 들어가므로 `human.sensitivity`를 반드시 채워야 하고, 그것을 강제하는
검사 ⑦이 먼저 서야 한다. 그 전까지 `tools/drive_scan_import.py`의 차단 목록이 이 자료를
아예 담지 않는다.

계약과 묶는 규칙은 `imported.py`와 같다.
"""


from pathlib import Path

from multica_quant_ops.tagging.models import Asset, Locus, Scope
from multica_quant_ops.tagging.scanners.imported import assets_from_scan, load_scan


def scan_biz(root: Path, *, export: Path | None = None, measured_on: str = "") -> list[Asset]:
    path = export or (root / "ops/ledgers/scans/biz.json")
    return assets_from_scan(
        load_scan(path),
        prefix="biz",
        measured_on=measured_on,
        locus=Locus.EXTERNAL,
        scope=Scope.BIZ,
    )
