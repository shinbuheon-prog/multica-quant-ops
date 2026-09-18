"""유입 정보 스트림 로커스 스캐너 — 아직 없다.

## 인터페이스 (v3에서 구현)

뉴스·메일·미팅 전사·리서치 링크처럼 **밖에서 들어와 쌓이는** 것이 대상이다. 레포 파일과
성질이 다르다 — 계보가 없고(어느 층도 만들지 않는다), 대신 출처와 받은 시각이 있다.

그래서 R 블록의 `producers`는 항상 비고, `class`는 언제나 `고아입력`이 된다.
커넥터(Gmail·Drive·LilysAI MCP)는 세션에서만 닿으므로, 세션이 목록을 내보내고 이 스캐너가
읽는 형태가 된다 — `s9t_drive_sync.py`가 「파이썬은 MCP를 부를 수 없다」고 적어 둔 제약 그대로다.
"""

from pathlib import Path

from multica_quant_ops.tagging.models import Asset
from multica_quant_ops.tagging.scanners.base import ScannerNotReady


def scan_stream(root: Path, *, export: Path | None = None) -> list[Asset]:
    del root, export
    raise ScannerNotReady("유입 스트림 스캐너는 v3입니다. 커넥터는 세션에서만 닿습니다.")
