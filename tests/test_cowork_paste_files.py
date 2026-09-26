"""Cowork 붙여넣기 파일이 세팅 문서의 지침 코드블록과 같은 글자인지 본다.

원본은 `docs/Cowork_통합프로젝트_세팅_20260926.md`의 코드블록이다. 붙여넣기 파일은 사람이 복사하기 쉽게
뽑아 둔 사본이라, 한쪽만 고치면 두 벌이 어긋난다 — 그러면 앱에 붙은 지침과 레포의 원본이 달라진다.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DOC = REPO / "docs/Cowork_통합프로젝트_세팅_20260926.md"


def _blocks() -> list[str]:
    return re.findall(r"```\n(.*?)```", DOC.read_text(encoding="utf-8"), re.S)


def test_개인_지침_파일은_문서_코드블록과_같다() -> None:
    own = next(b for b in _blocks() if b.startswith("# AI투자시스템 통합 운영 — 지침"))
    assert (REPO / "docs/cowork/개인_지침_붙여넣기.md").read_text(encoding="utf-8") == own


def test_영업_메시지는_문서_코드블록으로_끝난다() -> None:
    biz = next(b for b in _blocks() if b.startswith("# 영업활동 운영 — 지침"))
    assert (REPO / "docs/cowork/영업_채팅에_보낼_메시지.md").read_text(encoding="utf-8").endswith(biz)


def test_두_지침의_공통_규칙은_같은_문장이다() -> None:
    def common(block: str) -> str:
        return block[block.index("## 공통 규칙"):].split("\n## ", 1)[0]

    own, biz = _blocks()[:2]
    assert common(own) == common(biz)
