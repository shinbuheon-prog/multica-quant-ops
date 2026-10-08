"""AI 게이트(`tagging.gate` · `tag check`) — 읽거나 내보내기 전에 원장에 묻는 자리.

지키는 것
- 회사 소속 · 기밀 · 이름에 차단 낱말이면 **차단** (읽기·내보내기 모두)
- 원장 밖 · 소속 미정 · 민감도 빈칸이면 **주의**
- 내보내기는 **공개만** 허용한다 — 비공개는 레포 안에만 둔다는 뜻이다
- 폴더는 그 아래 가장 나쁜 판정을 낸다
- 차단 낱말은 Drive 내보내기 · 기기 스캔 스크립트와 **같은 목록**이다

고객사 이름을 하나도 적지 않는다 — 합성 이름만 쓴다.
"""

import dataclasses
import importlib.util
import re
from pathlib import Path

import pytest

from multica_quant_ops.tagging import gate
from multica_quant_ops.tagging.cli import main as cli_main
from multica_quant_ops.tagging.models import Asset, HumanLabels, Kind, Locus, RuleLabels, Scope

REPO = Path(__file__).resolve().parents[1]


def _asset(path: str, *, scope: Scope = Scope.QUANT, sensitivity: str = "비공개",
           affiliation: str = "") -> Asset:
    return Asset(
        asset_id=f"repo:{path}", scope=scope, locus=Locus.REPO, kind=Kind.DOC,
        rule=RuleLabels(),
        human=HumanLabels(meaning="합성", sensitivity=sensitivity, affiliation=affiliation,
                          authored_by="세션"),
    )


ASSETS = [
    _asset("docs/a.md", sensitivity="공개"),
    _asset("docs/b.md"),
    _asset("ops/biz/c.csv", scope=Scope.BIZ),
    _asset("ops/x/secret.json", sensitivity="기밀"),
    _asset("ops/y/unknown.json", sensitivity=""),
    _asset("ops/z/who.json", affiliation="미정"),
]


def _j(target: str, purpose: str = "read") -> gate.Verdict:
    return gate.judge(target, ASSETS, purpose, REPO)


@pytest.mark.parametrize(("target", "purpose", "level"), [
    ("docs/a.md", "read", gate.ALLOW),
    ("docs/a.md", "share", gate.ALLOW),
    ("docs/b.md", "read", gate.ALLOW),
    ("docs/b.md", "share", gate.CAUTION),        # 비공개는 밖에 내기 전 사람 확인
    ("ops/biz/c.csv", "read", gate.BLOCK),       # 소속 회사
    ("ops/x/secret.json", "read", gate.BLOCK),   # 기밀
    ("ops/y/unknown.json", "read", gate.CAUTION),  # 민감도 빈칸
    ("ops/z/who.json", "read", gate.CAUTION),    # 소속 미정
    ("not/in/ledger.txt", "read", gate.CAUTION),  # 원장 밖
    ("합성고객_견적서.pdf", "read", gate.BLOCK),  # 이름에 차단 낱말 — 원장에 없어도
    ("repo:docs/a.md", "share", gate.ALLOW),     # 자산 id를 그대로 줘도 된다
])
def test_판정(target: str, purpose: str, level: str) -> None:
    assert _j(target, purpose).level == level


def test_폴더는_그_아래_가장_나쁜_판정을_낸다() -> None:
    assert _j("docs").level == gate.ALLOW
    assert _j("docs", "share").level == gate.CAUTION
    assert _j("ops").level == gate.BLOCK
    assert _j("ops/").assets == 4


def test_레포_안_절대경로도_같은_자산으로_찾는다() -> None:
    assert _j(str(REPO / "docs/a.md"), "share").level == gate.ALLOW


def test_종료코드로_멈출_수_있다() -> None:
    assert gate.exit_code([_j("docs/a.md")]) == 0
    assert gate.exit_code([_j("docs/a.md"), _j("not/in/ledger.txt")]) == 1
    assert gate.exit_code([_j("docs/a.md"), _j("ops/biz/c.csv")]) == 2


def test_모르는_용도는_거부한다() -> None:
    with pytest.raises(ValueError):
        gate.judge("docs/a.md", ASSETS, "publish", REPO)


def test_실물_원장에서_레포_코드는_읽기_허용이다(capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli_main(["--root", str(REPO), "check", "src/multica_quant_ops/tagging/verify.py"])
    assert rc == 0, capsys.readouterr().out


def test_차단_낱말이_세_벌_모두_같다() -> None:
    spec = importlib.util.spec_from_file_location("dsi_gate", REPO / "tools/drive_scan_import.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ps1 = (REPO / "ops/scan-desk.ps1").read_bytes().decode("utf-8-sig")
    m = re.search(r"^\$BlockedWords\s*=\s*@\(([^)]*)\)", ps1, re.MULTILINE)
    assert m
    assert gate.BLOCKED_WORDS == tuple(mod.BLOCKED_WORDS) == tuple(re.findall(r"'([^']*)'", m.group(1)))


def test_합성_자산은_실제_모델과_모양이_같다() -> None:
    # 필드 이름이 바뀌면 위 합성 자산이 조용히 기본값으로 떨어진다 — 먼저 잡는다
    names = {f.name for f in dataclasses.fields(HumanLabels)}
    assert {"sensitivity", "affiliation", "authored_by"} <= names


# ── 기기 경로 (2026-10-08) — 경로 꼬리를 기기 목록과 맞춘다. 합성 이름만 쓴다.
def _desk(member: str, name: str) -> Asset:
    return Asset(
        asset_id=f"desk:{name}", scope=Scope.DESK, locus=Locus.DESK, kind=Kind.DOC,
        rule=RuleLabels(members=(member,)),
        human=HumanLabels(meaning="합성", sensitivity="비공개", authored_by="세션"),
    )


DESK_FILES = ["06_대장/a.json", "06_대장/sub/b.json", "06_대장/sub/c.json", "06_대장/loose.csv", "README.md"]
DESK_ASSETS = [*ASSETS, _desk("06_대장/a.json", "a"), _desk("06_대장/sub/b.json", "b"), _desk("06_대장/sub/c.json", "c")]


def _d(target: str, purpose: str = "read") -> gate.Verdict:
    return gate.judge(target, DESK_ASSETS, purpose, REPO, DESK_FILES)


@pytest.mark.parametrize(("target", "level"), [
    ("/home/u/mnt/Desk/06_대장/a.json", gate.ALLOW),           # 등록된 기기 파일
    ("C:\\Users\\u\\Desktop\\Desk\\06_대장\\a.json", gate.ALLOW),  # 윈도 경로도 같은 파일
    ("/home/u/mnt/Desk/06_대장/sub", gate.ALLOW),               # 폴더 아래가 전부 등록됨
    ("/home/u/mnt/Desk/06_대장", gate.CAUTION),                 # 폴더 아래 원장 밖 파일이 있다
    ("/home/u/mnt/Desk/06_대장/loose.csv", gate.CAUTION),       # 목록에는 있지만 원장 밖
    ("/home/u/mnt/Desk/06_대장/없는.json", gate.CAUTION),       # 목록에도 없다
    ("/home/u/mnt/Desk/06_대장/합성_견적서.pdf", gate.BLOCK),   # 차단 낱말은 언제나 먼저
])
def test_기기_경로는_꼬리로_자산을_찾는다(target: str, level: str) -> None:
    assert _d(target).level == level


def test_레포_상대_경로는_기기_뿌리_파일로_넘어가지_않는다() -> None:
    """레포에 없는 docs/README.md가 기기 뿌리의 README.md로 잘못 맞춰지면 안 된다."""
    verdict = _d("docs/README.md")
    assert verdict.level == gate.CAUTION and "기기" not in verdict.reason


def test_드라이브_문자_경로는_자산_id가_아니다() -> None:
    assert _d("C:/Users/u/Desktop/Desk/06_대장/a.json").level == gate.ALLOW


def test_기기_목록이_없으면_예전처럼_원장_밖이다() -> None:
    assert gate.judge("/home/u/mnt/Desk/06_대장/a.json", DESK_ASSETS, "read", REPO).level == gate.CAUTION


def test_비공개_기기_파일도_내보내기는_주의다() -> None:
    assert _d("/home/u/mnt/Desk/06_대장/a.json", "share").level == gate.CAUTION
