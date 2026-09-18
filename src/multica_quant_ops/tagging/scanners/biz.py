"""영업·업무 로커스 스캐너 — 아직 없다.

## 인터페이스 (v3에서 구현)

CMKR 활동로그·고객사 원장·메일로그가 대상이다. 이 셋은 구글 시트에 있고 Apps Script가
자동으로 쌓는다 — 레포 파일도 기기 파일도 아니라 `locus=external`이 된다.

민감도가 다른 유일한 스코프이기도 하다. 고객사 이름과 담당자 정보가 들어가므로
`human.sensitivity`를 반드시 채워야 하고, 검사가 그것을 강제한다 (v3에서 검사 ⑦로 추가).
"""

from pathlib import Path

from multica_quant_ops.tagging.models import Asset
from multica_quant_ops.tagging.scanners.base import ScannerNotReady


def scan_biz(root: Path, *, export: Path | None = None) -> list[Asset]:
    del root, export
    raise ScannerNotReady("영업 데이터 스캐너는 v3입니다. 민감도 검사를 먼저 세워야 합니다.")
