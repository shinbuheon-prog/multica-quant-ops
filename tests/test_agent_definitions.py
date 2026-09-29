"""P0 서브에이전트 정의와 보호 훅이 약속을 지키는지.

- 에이전트 셋이 있고, 앞머리가 규격 안에 있고, 설명이 「언제 부르나」로 시작한다(skills와 같은 SDO 규칙)
- red-team은 쓰기 도구가 없다 — 「반박만 한다」를 도구 목록으로 보장한다
- 에이전트가 쓰는 곳에 사람 소유 파일이 없다
- 훅은 자체 검사를 통과하고, 보호 목록 실물을 읽는다
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
AGENTS = REPO / ".claude" / "agents"
EXPECTED = {"fundamental-analyst", "valuation-checker", "red-team"}
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit", "Bash"}

_SPEC = importlib.util.spec_from_file_location("protect_hook", REPO / "tools" / "hooks" / "protect_human_files.py")
assert _SPEC and _SPEC.loader
hook = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(hook)


def _front(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, f"{path.name}: 앞머리(---)가 없습니다"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def _tools(path: Path) -> set[str]:
    return {t.strip() for t in _front(path).get("tools", "").split(",") if t.strip()}


def test_세_에이전트가_있다() -> None:
    assert {p.stem for p in AGENTS.glob("*.md")} >= EXPECTED


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_앞머리가_규격을_지킨다(name: str) -> None:
    fields = _front(AGENTS / f"{name}.md")
    assert fields.get("name") == name
    desc = fields.get("description", "")
    assert desc and len(desc) <= 500
    # 설명이 절차를 요약하면 본문이 안 읽힌다 — 「언제」로 시작한다(tests/test_skill_frontmatter.py와 같은 규칙)
    assert not re.search(r"(하는 에이전트|만드는 에이전트)", desc)
    assert "model" not in fields, "model은 P1 비용 결정 전까지 비워 둔다"


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_본문이_지침을_가리키고_베끼지_않는다(name: str) -> None:
    body = (AGENTS / f"{name}.md").read_text(encoding="utf-8").split("---\n", 2)[2]
    assert body.lstrip().startswith("CLAUDE.md · AGENTS.md를 따른다")
    assert "protected_files.json" in body, "사람 소유 목록은 한 곳을 가리킨다(목록을 베끼지 않는다)"


def _raw_front(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, f"{path.name}: 앞머리(---)가 없습니다"
    return match.group(1)


def test_red_team은_쓰기_도구가_없다() -> None:
    """파일 쓰기 도구는 없다. Bash는 원문 대조(tools/ir_cat.py) 때문에 주되, 전용 가드 훅이 있을 때만이다."""
    path = AGENTS / "red-team.md"
    tools = _tools(path)
    assert not (tools & (WRITE_TOOLS - {"Bash"}))
    raw = _raw_front(path)
    if "Bash" in tools:
        disallowed = re.search(r"^disallowedTools:\s*(.+)$", raw, re.MULTILINE)
        assert disallowed, "Bash를 주면서 disallowedTools가 없다"
        for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            assert tool in disallowed.group(1), f"disallowedTools에 {tool}이 없다"
        assert "matcher: \"Bash\"" in raw and "red_team_bash_guard.py" in raw, "red-team의 Bash를 좁히는 가드 훅이 앞머리에 없다"


def test_red_team_가드가_ir_cat만_통과시킨다(capsys: pytest.CaptureFixture[str]) -> None:
    guard_spec = importlib.util.spec_from_file_location("rt_guard", REPO / "tools" / "hooks" / "red_team_bash_guard.py")
    assert guard_spec and guard_spec.loader
    guard = importlib.util.module_from_spec(guard_spec)
    guard_spec.loader.exec_module(guard)
    assert guard.self_test() == 0
    assert "NG 0" in capsys.readouterr().out


def test_settings의_허용_목록이_ir_도구만_연다() -> None:
    settings = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    allow = settings["permissions"]["allow"]
    assert "Bash(python tools/ir_cat.py:*)" in allow and "Bash(python3 tools/ir_cat.py:*)" in allow
    ir_rules = [rule for rule in allow if "ir_" in rule]
    assert all(("ir_cat.py" in r or "ir_unpack.py" in r) for r in ir_rules)


def test_fundamental_analyst가_인용과_검증을_요구한다() -> None:
    body = (AGENTS / "fundamental-analyst.md").read_text(encoding="utf-8")
    assert "`quote`" in body and "ir_cat.py verify" in body and "인용불일치" in body


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_쓰는_곳에_사람_소유_파일이_없다(name: str) -> None:
    protected = hook.load_protected(REPO / "ops" / "ledgers" / "protected_files.json")
    assert protected, "보호 목록을 못 읽었다"
    body = (AGENTS / f"{name}.md").read_text(encoding="utf-8")
    written = re.findall(r"쓰는 곳은 `([^`]+)`", body)
    for path in written:
        assert hook.base(path) not in protected, f"{name}이 사람 소유 파일 {path}에 쓴다고 적었다"


def test_보호_목록이_CLAUDE_md의_사람_소유_파일을_모두_담는다() -> None:
    protected = hook.load_protected(REPO / "ops" / "ledgers" / "protected_files.json")
    claude_md = (REPO / "CLAUDE.md").read_text(encoding="utf-8")
    line = next(ln for ln in claude_md.splitlines() if "사람 소유 파일은 덮어쓰지 않는다" in ln)
    named = {n.lower() for n in re.findall(r"`([\w.]+\.(?:csv|json))`", line)}
    assert named and named <= protected, f"목록에 빠진 것: {sorted(named - protected)}"


def test_훅_자체검사가_통과한다(capsys: pytest.CaptureFixture[str]) -> None:
    assert hook.self_test() == 0
    assert "NG 0" in capsys.readouterr().out


PROTECTED = {"judgment_scores.csv", "core_watch.csv"}


@pytest.mark.parametrize(
    "command",
    [
        "git mv a.csv ops/ledgers/core_watch.csv",
        "dd if=/tmp/a of=ops/ledgers/core_watch.csv",
        "rsync -a /tmp/x.csv ops/ledgers/core_watch.csv",
        "python3 -c \"open('ops/ledgers/core_watch.csv','w').write('x')\"",
        'echo x > "ops/ledgers/core_watch.csv"',
        "(cd /tmp && cp a ops/ledgers/core_watch.csv)",
        "perl -pi -e 's/a/b/' ops/ledgers/judgment_scores.csv",
        "git commit -F - <<'EOF'\nx\nEOF\nrm ops/ledgers/core_watch.csv",
    ],
)
def test_훅이_이전에_새던_쓰기를_막는다(command: str) -> None:
    deny, _ = hook.decide({"tool_name": "Bash", "tool_input": {"command": command}}, PROTECTED)
    assert deny, command


@pytest.mark.parametrize(
    "command",
    [
        'echo "result > ops/ledgers/core_watch.csv 는 금지"',
        'git commit -m "승인 -> judgment_scores.csv 갱신"',
        "git commit -F - <<'EOF'\ncore_watch.csv 를 tee 로 쓰지 않는다 > judgment_scores.csv\nEOF",
        "cat ops/ledgers/core_watch.csv 2>/dev/null | grep AAPL > /tmp/x.csv",
        "python3 tools/quality_drafts.py --compose --judgment 06/judgment_scores.csv",
    ],
)
def test_훅이_따옴표_heredoc_읽기를_막지_않는다(command: str) -> None:
    deny, _ = hook.decide({"tool_name": "Bash", "tool_input": {"command": command}}, PROTECTED)
    assert not deny, command


def test_훅_파서가_깨져도_보호_파일명이_없으면_통과한다(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("parser bug")

    monkeypatch.setattr(hook, "scan", boom)
    ok = {"tool_name": "Bash", "tool_input": {"command": "pytest -q"}}
    bad = {"tool_name": "Bash", "tool_input": {"command": "cat core_watch.csv"}}
    assert hook.decide(ok, PROTECTED)[0] is False
    assert hook.decide(bad, PROTECTED)[0] is True


def test_훅이_settings에_등록돼_있다() -> None:
    settings = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    groups = settings["hooks"]["PreToolUse"]
    matchers = {g["matcher"] for g in groups}
    assert {"Write|Edit|MultiEdit|NotebookEdit", "Bash"} <= matchers
    assert all("protect_human_files.py" in h["command"] for g in groups for h in g["hooks"])
    assert settings["permissions"]["deny"], "기존 permissions 블록은 그대로 둔다"


def test_설정_사본이_원본과_같다() -> None:
    """tools/claude-config/settings.json은 .claude/settings.json의 사본이다 — 어긋나면 두 벌이 된다."""
    original = (REPO / ".claude" / "settings.json").read_bytes()
    copy = REPO / "tools" / "claude-config" / "settings.json"
    if copy.exists():
        assert copy.read_bytes() == original


def test_명령_사본이_원본과_같다() -> None:
    """tools/claude-config/commands/는 .claude/commands/의 사본이다 — 명령이 늘거나 고쳐져도 두 벌이 갈라지면 빨갛다.

    2026-09-29 발견: mockup.md 사본이 스킬로 옮긴 뒤에도 옛 절차 본문 그대로였다(설정 파일만 맞댔었다).
    """
    originals = {p.name: p.read_bytes() for p in (REPO / ".claude" / "commands").glob("*.md")}
    copies_dir = REPO / "tools" / "claude-config" / "commands"
    copies = {p.name: p.read_bytes() for p in copies_dir.glob("*.md")}
    assert originals, "원본 명령이 없다"
    assert set(originals) == set(copies), f"명령 목록이 다르다: {sorted(set(originals) ^ set(copies))}"
    differing = sorted(name for name in originals if originals[name] != copies[name])
    assert not differing, f"사본이 원본과 다르다: {differing}"


def test_에이전트_본문의_에이전트_수가_실물과_같다() -> None:
    """본문이 「세 에이전트 공통」이라 적었는데 실제가 셋이 아니면 문구가 낡은 것이다(2026-09-29 「네 에이전트」였다)."""
    words = {"두": 2, "세": 3, "네": 4, "다섯": 5}
    for path in AGENTS.glob("*.md"):
        match = re.search(r"## 계약 \((\S+) 에이전트 공통\)", path.read_text(encoding="utf-8"))
        assert match, f"{path.name}: 계약 절 제목이 없다"
        assert words[match.group(1)] == len(list(AGENTS.glob("*.md"))), path.name


def _orchestration() -> dict:
    """정본(사람이 2026-09-29 git mv로 확정) — 제안 파일 이름으로 되돌아가면 빨갛다."""
    ledgers = REPO / "ops" / "ledgers"
    assert not list(ledgers.glob("orchestration_proposed_*.json")), "제안 파일이 정본 옆에 남아 있다 — 정책이 두 벌이 된다"
    return json.loads((ledgers / "orchestration.json").read_text(encoding="utf-8"))


def test_오케스트레이션_정책이_실거래를_막는다() -> None:
    """AGENTS.md 「실거래 주문 금지」를 정책 값으로 — true가 아니면 빨갛다."""
    assert _orchestration()["no_trading"] is True


def test_오케스트레이션_상한은_양의_정수다() -> None:
    policy = _orchestration()
    assert isinstance(policy["enabled"], bool), "킬 스위치는 참/거짓이다"
    for key in ("max_agents_per_run", "max_tickers_per_run"):
        assert isinstance(policy[key], int) and not isinstance(policy[key], bool) and policy[key] > 0, key


def test_오케스트레이션_정본은_보호된다() -> None:
    protected = hook.load_protected(REPO / "ops" / "ledgers" / "protected_files.json")
    assert protected and "orchestration.json" in protected
