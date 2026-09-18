"""스캐너 인터페이스.

스캐너는 **R 블록만 만든다.** 사람 라벨(H)도 가이드 라벨(G)도 내지 않는다 — 그 경계가
`models.py`가 적어 둔 H/R/G 분리의 실행 지점이다.
"""

from pathlib import Path
from typing import Protocol

from multica_quant_ops.tagging.models import Asset


class Scanner(Protocol):
    """한 로커스를 훑어 자산 목록을 낸다."""

    def scan(self, root: Path) -> list[Asset]:
        ...


class ScannerNotReady(NotImplementedError):
    """아직 구현하지 않은 로커스. 「할 수 없다」와 「안 했다」를 갈라 두기 위해 따로 둔다."""
