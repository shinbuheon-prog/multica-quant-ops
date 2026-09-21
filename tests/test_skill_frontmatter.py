"""레포 스킬의 앞머리가 규격을 지키는지.

정답지는 계정 스킬 `writing-skills`의 「SKILL.md Structure」·「SDO」 절이다. 핵심 둘:

- 앞머리 전체 **1024자 이하**, `description`은 **500자 이하**
- `description`은 **「언제 쓰나」만** 적는다. **절차를 요약하지 않는다** —
  설명이 워크플로를 요약하면 에이전트가 본문을 안 읽고 설명만 따른다(실측된 함정)

둘째는 기계가 못 재는 규칙이라 **셀 수 있는 대리물**로 잡는다: 「~하는 스킬」처럼
무엇을 하는가로 시작하면 잡고, 「~할 때 사용」처럼 방아쇠로 시작하면 통과시킨다.
완벽한 판정이 아니라 **되돌아가는 것을 막는 톱니**다.
"""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS = sorted((REPO_ROOT / "skills").glob("*/SKILL.md"))

MAX_FRONTMATTER = 1024
MAX_DESCRIPTION = 500

# 「언제」가 아니라 「무엇」으로 시작하는 표시. 규격의 ❌ BAD 패턴이다.
WHAT_IT_DOES = re.compile(r"(하는 스킬|만드는 스킬|수행하는 스킬|위한 스킬)")

# 계정에서 실제로 도는 스킬이라 레포 사본만 고치면 두 벌이 어긋난다.
# 고치려면 계정 쪽에서 한 번에 해야 하므로, 아는 예외로 **적어 두고** 지나간다.
KNOWN_EXCEPTIONS = {"stock-deep-analysis"}


def _frontmatter(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, f"{path}: 앞머리(---)가 없습니다"
    body = match.group(1)
    desc = re.search(r"^description:\s*(.*?)(?=^\w+:|\Z)", body, re.DOTALL | re.MULTILINE)
    assert desc, f"{path}: description이 없습니다"
    return match.group(0), desc.group(1).strip()


def test_스킬이_하나라도_있다() -> None:
    assert SKILLS, "skills/ 아래에 SKILL.md가 없습니다 — 이 시험이 아무것도 안 보고 있습니다"


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_앞머리가_규격_길이_안에_있다(path: Path) -> None:
    full, desc = _frontmatter(path)

    assert len(full) <= MAX_FRONTMATTER, f"앞머리 {len(full)}자 > {MAX_FRONTMATTER}"
    assert len(desc) <= MAX_DESCRIPTION, f"설명 {len(desc)}자 > {MAX_DESCRIPTION}"


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_설명이_언제_쓰나로_시작한다(path: Path) -> None:
    """★ 설명이 절차를 요약하면 본문이 안 읽힌다 (writing-skills의 SDO)."""
    _, desc = _frontmatter(path)
    if path.parent.name in KNOWN_EXCEPTIONS:
        pytest.skip("계정에서 도는 스킬 — 레포 사본만 고치면 두 벌이 어긋난다")

    assert not WHAT_IT_DOES.search(desc[:80]), (
        "설명이 「무엇을 하는가」로 시작합니다. 규격은 「언제 쓰나」만 적으라고 합니다 "
        f"— {desc[:60]}"
    )
    assert "할 때" in desc or "사용한다" in desc, "방아쇠(언제)가 안 보입니다"


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_이름이_폴더명과_같다(path: Path) -> None:
    full, _ = _frontmatter(path)
    name = re.search(r"^name:\s*(.+)$", full, re.MULTILINE)
    assert name and name.group(1).strip().strip('"') == path.parent.name


def test_뼈대는_겹침_경고를_달고_있다() -> None:
    """★ 2026-09-21 — `cmkr-monthly-activity`가 이미 같은 방아쇠를 쥐고 있다.

    그대로 설치하면 같은 말에 두 스킬이 달려든다. 경고를 지우고 설치하는 일을 막는다.
    """
    뼈대 = [p for p in SKILLS if p.parent.name.startswith("cmkr-")]
    assert 뼈대, "cmkr-* 뼈대가 없습니다"

    for path in 뼈대:
        text = path.read_text(encoding="utf-8")
        assert "설치 전에" in text, f"{path.parent.name}: 겹침 경고가 없습니다"
        assert "cmkr-monthly-activity" in text, f"{path.parent.name}: 겹치는 상대를 안 적었습니다"


# 사람·조직을 가리키는 **모양**. 이름을 적지 않고 모양으로 잡는다.
개인정보_모양 = (
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),           # 메일 주소
    re.compile(r"0\d{1,2}[-. ]?\d{3,4}[-. ]?\d{4}"),    # 전화번호
    re.compile(r"㈜|주식회사|株式会社"),                    # 법인 표기
)


def test_뼈대에_개인정보_모양이_없다() -> None:
    """뼈대는 팀에 공유할 것이다 — 고객·담당자 데이터가 한 줄도 없어야 한다.

    ★ 이 시험은 **고객사 이름을 하나도 적지 않는다.**
      적으면 막으려던 것을 레포에 넣는 꼴이다 — `test_drive_scan_export.py`가
      같은 이유로 같은 자세를 취한다. 그래서 이름 대신 **모양**으로 잡는다.
      이름 자체를 막는 일은 커밋 전 `grep`이 하고, 여기서는 구조만 본다.
    """
    for path in SKILLS:
        text = path.read_text(encoding="utf-8")
        for 모양 in 개인정보_모양:
            hit = 모양.search(text)
            assert hit is None, (
                f"{path.parent.name}에 개인정보로 보이는 것이 있습니다 "
                f"({모양.pattern}) — 뼈대에는 합성 예시만 둡니다"
            )
