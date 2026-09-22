"""바깥 로커스 스캐너 — 지금은 Google Drive를 읽는다.

## 「Drive 스코프」는 틀린 말이다

`models.py`가 못 박아 두었다 — *「Locus는 있는 자리. 스코프와 다른 축이다」*.
Drive 안에는 네 스코프가 전부 섞여 있다: `sheet_export`·`주식 포트폴리오`는 quant,
영업 원장은 biz, 미팅 자료는 stream. 그래서 이 스캐너가 여는 것은 스코프가 아니라
**`external` 로커스**이고, 스코프는 `미정`으로 두어 사람이 답하게 한다.

## 계보가 없다

어느 층도 Drive 파일을 만들지 않는다. `producers`는 늘 비고, 생존성(class)도 뜻이 없어
`미분류` 그대로 둔다 — 값을 모르면서 아는 척하지 않는다.

## 입력

    세션에서:  (MCP로 Drive 읽기) → tools/drive_scan_import.py → scans/drive.json → 커밋
    여기에서:  scan_stream(root)

고객사 자료는 `drive_scan_import.py`가 **담기 전에 떨군다.** 문서로 약속하지 않고 코드로
막는다 — 2026-09-21에 미팅 폴더 바로가기 제목이 고객사·담당자 이름을 그대로 달고
들어올 뻔해서 잡았다.
"""


from pathlib import Path

from multica_quant_ops.tagging.models import Asset, Locus, Scope
from multica_quant_ops.tagging.scanners.imported import assets_from_scan, load_scan


def scan_stream(root: Path, *, export: Path | None = None, measured_on: str = "") -> list[Asset]:
    path = export or (root / "ops/ledgers/scans/drive.json")
    return assets_from_scan(
        load_scan(path),
        prefix="drive",
        measured_on=measured_on,
        locus=Locus.EXTERNAL,
        scope=Scope.UNKNOWN,
    )
