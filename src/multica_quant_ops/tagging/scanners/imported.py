"""바깥에서 내보낸 목록을 자산 후보로 바꾼다 — desk · stream · biz 공용 한 벌.

## 왜 세 벌이 아니라 한 벌인가

`desk`·`stream`·`biz` 스텁 셋은 저마다 「아직 없다」고만 적어 두었는데, 막상 셋을 나란히
놓고 보니 **계약이 같았다**: 바깥이 내보내고 레포가 받는다. 다른 것은 내보내는 주체뿐이다.

    기기   ops\\scan-desk.ps1        → ops/ledgers/scans/desk.json
    세션   (MCP로 Drive·Gmail)      → ops/ledgers/scans/drive.json · gmail.json
    세션   (MCP로 시트)             → ops/ledgers/scans/biz.json

파이썬이 MCP를 못 부른다는 제약(`s9t_drive_sync.py`)이 이 모양을 강제한다. 그래서
스캐너를 세 벌 만들 이유가 없다 — 읽는 형식을 하나로 정하고 한 벌만 둔다.

## 입도: 파일 하나가 아니라 **주제 하나**

레포는 파일 하나가 자산 하나였다. 바깥은 그러면 안 된다 —
Gmail 스레드 3,047개를 그대로 넣으면 원장이 제2의 받은편지함이 되고, 성공 기준
⑤(0줄 diff)·⑥(재현성)이 깨진다.

그래서 **같은 것의 여러 벌을 하나로 묶어** 자산 하나로 센다(`grouping.normalize_title`).
2026-09-21 Drive 실측에서 파일 133개가 묶음 70개로 줄었고, 그중 19묶음이 85개를 삼켰다.

## 스코프는 여기서 고르지 않는다

파일 대부분이 My Drive 뿌리에 그냥 떨어져 있어 폴더로 주제를 추론할 근거가 없다.
근거 없이 넷 중 하나를 고르면 **R이 H를 흉내 내는 것**이라, `Scope.UNKNOWN`(미정)을 붙이고
사람이 답할 것으로 남긴다. G가 제안하고 H가 확정하는 자리다.

## 생존성(class)은 비운다

「생산자유실」·「재생성가능」은 층 지도가 있어야 뜻이 있는 말이다. Drive 파일에는 만든 층이
없다. 값을 모르면서 아는 척하지 않는다 — `미분류` 그대로 둔다.
"""

import json
from collections import defaultdict
from pathlib import Path

from multica_quant_ops.tagging.grouping import normalize_title
from multica_quant_ops.tagging.models import (
    Asset,
    Kind,
    Locus,
    RuleLabels,
    Scope,
)
from multica_quant_ops.tagging.scanners.base import ScannerNotReady

# 내보낸 `kind` 또는 제목 확장자 → 형식. 「어떻게 열어 읽는가」만 묻는다.
_KIND_BY_NAME = {
    "spreadsheet": Kind.TABLE,
    "csv": Kind.TABLE,
    "tsv": Kind.TABLE,
    "document": Kind.DOC,
    "presentation": Kind.DOC,
    "md": Kind.DOC,
    "html": Kind.DOC,
    "json": Kind.RECORD,
    "jsonl": Kind.RECORD,
    "py": Kind.CODE,
    "python": Kind.CODE,
    "gs": Kind.CODE,
    "js": Kind.CODE,
    "ps1": Kind.CODE,
    "pdf": Kind.BINARY,
    "xlsx": Kind.BINARY,
    "shortcut": Kind.BINARY,
}


class ScanFormatError(ValueError):
    """내보낸 파일이 약속한 형식이 아닐 때 — 자산이 아니라 입력의 결함이다."""


def load_scan(path: Path) -> list[dict[str, object]]:
    """내보낸 목록을 읽는다. 없으면 `ScannerNotReady` — 「못 한다」와 「안 했다」를 가른다."""
    if not path.exists():
        raise ScannerNotReady(
            f"{path} 가 없습니다. 바깥에서 먼저 내보내야 합니다 "
            "(Drive는 tools/drive_scan_import.py, 기기는 ops\\scan-desk.ps1)."
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    files = payload.get("files")
    if not isinstance(files, list):
        raise ScanFormatError(f"{path}: 'files' 가 배열이 아닙니다")
    for row in files:
        if not isinstance(row, dict) or "id" not in row or "title" not in row:
            raise ScanFormatError(f"{path}: id·title 이 없는 행이 있습니다")
    return files


def _int(value: object) -> int:
    """내보낸 값은 `object`로 들어온다 — 숫자가 아니면 0으로 본다, 터뜨리지 않는다."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return 0
    try:
        return int(value)
    except ValueError:
        return 0


def _kind_of(row: dict[str, object]) -> Kind:
    title = str(row.get("title", ""))
    suffix = title.rsplit(".", 1)[-1].lower() if "." in title else ""
    if suffix in _KIND_BY_NAME:  # 제목의 확장자가 `kind`보다 정확하다
        return _KIND_BY_NAME[suffix]  # (내보낸 kind는 `plain`으로 뭉개져 온다)
    return _KIND_BY_NAME.get(str(row.get("kind", "")).lower(), Kind.BINARY)


def group(files: list[dict[str, object]]) -> dict[str, list[dict[str, object]]]:
    """같은 것끼리 묶는다. 각 묶음은 **최신순**으로 정렬한다.

    최신순 고정이 「어느 벌이 지금 것인가」를 새 필드 없이 답하게 해 준다.
    같은 시각이면 id로 갈라 — 재현성이 입력 순서에 기대면 안 된다.
    """
    buckets: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row in files:
        buckets[normalize_title(str(row["title"]))].append(row)
    return {
        key: sorted(rows, key=lambda r: (str(r.get("modified", "")), str(r["id"])), reverse=True)
        for key, rows in sorted(buckets.items())
    }


def assets_from_scan(
    files: list[dict[str, object]],
    *,
    prefix: str,
    measured_on: str,
    locus: Locus = Locus.EXTERNAL,
    scope: Scope = Scope.UNKNOWN,
) -> list[Asset]:
    """묶음마다 자산 후보 하나. **H·G는 건드리지 않는다** — 스캐너는 R만 만든다."""
    assets: list[Asset] = []
    for key, rows in group(files).items():
        newest = rows[0]
        parents = {str(r.get("parent", "")) for r in rows}
        assets.append(
            Asset(
                asset_id=f"{prefix}:{key}",
                scope=scope,
                locus=locus,
                kind=_kind_of(newest),
                rule=RuleLabels(
                    size=_int(newest.get("bytes")),
                    tracked=False,
                    # 한 묶음이 폴더 둘 이상에 걸치면 같은 것이라 단정할 수 없다.
                    # `repo.py`가 홑이름 충돌에 이 칸을 쓰는 것과 같은 뜻이다.
                    basename_ambiguous=len(parents) > 1,
                    measured_on=measured_on,
                    members=tuple(str(r["id"]) for r in rows),
                ),
            )
        )
    return assets
