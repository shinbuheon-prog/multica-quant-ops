"""공유 정본 페이지의 프롬프트가 레포 원본과 갈라지지 않았는지 센다.

`tools/check_share_prompts.py`와 같은 대조를 pytest에서 돌린다. 도구는 사람이 손으로
부르는 자리이고, 이 시험은 CI가 부르는 자리다 — `verify-tags.yml`이 이미 pytest를 돌린다.

계산은 도구에서 가져다 쓴다. 두 벌로 적으면 그 둘이 갈라지고, 갈라진 쪽이 검사면
사람은 틀린 것을 믿는다 — 이 시험이 막으려는 바로 그 실패다.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _도구():
    path = REPO_ROOT / "tools" / "check_share_prompts.py"
    spec = importlib.util.spec_from_file_location("check_share_prompts", path)
    assert spec and spec.loader, path
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_share_prompts"] = mod
    spec.loader.exec_module(mod)
    return mod


도구 = _도구()


def test_원본_프롬프트가_비어_있지_않다() -> None:
    """0건을 세고 통과하는 것이 가장 나쁜 실패 모양이다 — 먼저 입력을 센다."""
    원본 = 도구.원본을_읽는다()
    assert len(원본) >= 도구.최소_원본, f"원본이 {len(원본)}개뿐입니다 — 뽑기가 망가졌습니다"


def test_페이지가_프롬프트를_담고_있다() -> None:
    사본, 제것 = 도구.페이지를_읽는다()
    assert len(사본) + 제것 >= 도구.최소_페이지


def test_원본이_전부_페이지에_올라가_있다() -> None:
    원본 = 도구.원본을_읽는다()
    사본, _ = 도구.페이지를_읽는다()
    빠짐 = sorted(set(원본) - set(사본))
    헛것 = sorted(set(사본) - set(원본))
    assert not 빠짐, f"페이지에 안 올라간 원본: {빠짐}"
    assert not 헛것, f"원본이 없는데 페이지가 가리키는 것: {헛것}"


@pytest.mark.parametrize("이름", sorted(도구.원본을_읽는다()))
def test_프롬프트가_글자까지_같다(이름: str) -> None:
    원본 = 도구.원본을_읽는다()[이름]
    사본 = 도구.페이지를_읽는다()[0].get(이름)
    assert 사본 is not None, f"{이름} 이 페이지에 없습니다"
    assert 도구.고른다(원본) == 도구.고른다(사본), (
        f"{이름} 이 원본과 갈라졌습니다 — 자세한 자리는 "
        f"`python3 tools/check_share_prompts.py` 가 줄 번호로 짚어 줍니다"
    )
