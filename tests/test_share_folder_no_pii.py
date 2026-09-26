"""팀 공유 폴더에 개인정보·고객 정보가 **모양으로** 없는지 센다.

## 왜 이름이 아니라 모양인가

막을 이름을 적어 두면 **그 목록 자체가 유출**이다. 고객사 이름을 테스트 파일에 나열하면,
그 파일을 공유하는 순간 지키려던 것을 그대로 내주는 셈이다.
(2026-09-21에 `test_skill_frontmatter.py`를 처음 쓸 때 실제로 그렇게 썼다가 고쳤다.)

그래서 **모양**만 본다 — 메일 주소의 모양, 전화번호의 모양, 법인 표기의 모양.

## 잡지 못하는 것

맥락 없는 사람 이름 석 자는 못 잡는다. 그건 사람이 읽어야 한다.
이 시험이 지키는 것은 **기계가 셀 수 있는 것만**이고, 그 경계를 적어 두는 것까지가 이 시험의 일이다.
"""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARE = REPO_ROOT / "share"
# 실제로 공개되는 것은 정본 페이지다 — 그 파일이 검사 밖에 있으면 이 시험은 반쪽이다.
검사할_확장자 = (".md", ".html")
날리지 = SHARE / "팀공유_도메인날리지"

SHAPES = {
    "메일 주소": r"[\w.+-]+@[\w-]+\.[\w.]+",
    "전화번호": r"0\d{1,2}[-. ]?\d{3,4}[-. ]?\d{4}",
    "법인 표기": r"㈜|주식회사|株式会社",
    "윈도 개인 경로": r"[Cc]:\\+Users\\+[A-Za-z0-9._-]+",
}


def _docs() -> list[Path]:
    return sorted(
        p for p in SHARE.rglob("*")
        if p.is_file() and p.suffix.lower() in 검사할_확장자
    )


def test_공유_폴더가_비어_있지_않다() -> None:
    """0건을 세고 통과하는 것이 가장 나쁜 실패 모양이다 — 먼저 입력을 센다."""
    found = _docs()
    assert len(found) >= 7, f"문서가 {len(found)}개뿐입니다 — 폴더가 비었거나 경로가 틀렸습니다"
    assert any(p.suffix == ".html" for p in found), "정본 페이지가 검사 범위에 없습니다"


@pytest.mark.parametrize("label,pattern", sorted(SHAPES.items()))
def test_공유_문서에_해당_모양이_없다(label: str, pattern: str) -> None:
    hits: list[str] = []
    for path in _docs():
        for match in re.findall(pattern, path.read_text(encoding="utf-8")):
            hits.append(f"{path.relative_to(REPO_ROOT)}: {match}")
    assert not hits, f"{label} 모양이 공유 폴더에 있습니다:\n  " + "\n  ".join(hits)


def test_공유_폴더에_원장_실물이_섞여_있지_않다() -> None:
    """값은 안 옮긴다. 구조와 이유만 옮긴다 — README가 그렇게 선언했다."""
    strays = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for p in 날리지.rglob("*")
        if p.is_file() and p.suffix.lower() in {".csv", ".jsonl", ".xlsx", ".pdf"}
    )
    assert not strays, f"공유 폴더에 데이터 파일이 있습니다: {strays}"


def test_README가_무엇이_없는지를_적어_두었다() -> None:
    """「없다」는 선언이 사라지면 다음 사람이 여기에 실물을 넣는다."""
    text = (날리지 / "README.md").read_text(encoding="utf-8")
    assert "무엇이 여기 **없는가**" in text
    assert "모양으로" in text, "이름이 아니라 모양으로 막는다는 근거가 문서에 없습니다"


# ── 바깥 내보내기도 같은 모양으로 본다 (2026-09-23, 검사 ⑦과 함께) ─────────────────
# docs/통합레포_검수와운영설계_20260922.md 6절: 「검사 ⑦을 세울 때 share/에만 걸린
# PII 시험의 범위도 같이 넓힌다.」 세션이 커넥터로 읽어 내보낸 파일은 레포에 커밋된다 —
# 이름을 떨구는 차단 목록이 한 번 빗나가면 여기서 잡아야 한다.
SCANS = REPO_ROOT / "ops" / "ledgers" / "scans"


def _scans() -> list[Path]:
    return sorted(p for p in SCANS.glob("*.json") if p.is_file())


def test_바깥_내보내기가_비어_있지_않다() -> None:
    assert _scans(), "ops/ledgers/scans/에 내보내기가 하나도 없습니다 — 경로가 틀렸습니다"


@pytest.mark.parametrize("label,pattern", sorted(SHAPES.items()))
def test_바깥_내보내기에_해당_모양이_없다(label: str, pattern: str) -> None:
    hits = [f"{p.relative_to(REPO_ROOT)}: {m}"
            for p in _scans() for m in re.findall(pattern, p.read_text(encoding="utf-8"))]
    assert not hits, f"{label} 모양이 바깥 내보내기에 있습니다:\n  " + "\n  ".join(hits)

