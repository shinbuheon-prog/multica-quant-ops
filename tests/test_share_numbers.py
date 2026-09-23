"""공유 정본 페이지의 숫자 표식이 원장과 이어져 있는지 센다.

**값이 같은지는 여기서 안 본다.** 자산이 느는 것은 정상 진전이라, 그걸로 CI가 빨개지면
성공하면 깨지는 시험이 된다. 여기서 막는 것은 **구조가 깨진 것** — 원장에 없는 키,
지워진 표식 — 과, 고쳐 쓰기가 제대로 도는지다. 값은 발행 직전에 `--strict`가 막는다.
"""

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _tool():
    path = REPO / "tools" / "check_share_numbers.py"
    spec = importlib.util.spec_from_file_location("check_share_numbers", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_share_numbers"] = mod
    spec.loader.exec_module(mod)
    return mod


도구 = _tool()


def _m(key: str, value: str) -> str:
    return f'<span data-measure="{key}">{value}</span>'


def test_실물_페이지의_표식이_충분하고_전부_원장에_있는_키다() -> None:
    page = 도구.PAGE.read_text(encoding="utf-8")
    ng, _stale, count = 도구.check(page, 도구.expected())
    assert count >= 도구.최소_표식, f"표식이 {count}자리뿐입니다"
    assert not ng, ng


def test_고쳐_쓰면_낡은_값이_하나도_안_남는다() -> None:
    flat = {"assets.total": 515, "routines.weekly_hours": 2.9}
    page = f"자산 {_m('assets.total', '508')}개 · 주당 {_m('routines.weekly_hours', '2.1')}시간"
    new, changed = 도구.rewrite(page, flat)
    assert changed == 2
    assert 도구.check(new, flat)[1] == []
    assert "515" in new and "2.9" in new


def test_모르는_키는_구조_NG다() -> None:
    page = _m("assets.nope", "1") * 도구.최소_표식
    ng, _stale, _count = 도구.check(page, {"assets.total": 1})
    assert any("모르는 키" in line for line in ng)


def test_표식이_모자라면_구조_NG다() -> None:
    ng, _stale, count = 도구.check(_m("assets.total", "1"), {"assets.total": 1})
    assert count == 1 and ng and "최소" in ng[0]


def test_한_건도_없는_분포는_0으로_본다() -> None:
    assert 도구.lookup({"assets.total": 1}, "assets.scope.biz") == 0
    assert 도구.lookup({"assets.total": 1}, "assets.nope") is None


def test_낡은_값은_기본으로는_NG가_아니고_strict에서만_NG다(tmp_path: Path) -> None:
    page = tmp_path / "page.html"
    page.write_text(_m("assets.total", "1") * 도구.최소_표식, encoding="utf-8")
    assert 도구.main(["--page", str(page)]) == 0
    assert 도구.main(["--page", str(page), "--strict"]) == 1
    assert 도구.main(["--page", str(page), "--write", "--strict"]) == 0
