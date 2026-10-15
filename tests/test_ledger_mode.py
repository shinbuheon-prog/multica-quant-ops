"""원장 지문은 PR이 아니라 main의 재스캔 봇이 맞춘다 — Verify tags의 이벤트별 모드 (결정 13 · A안).

설계: docs/원장충돌구조_설계_20261015.md. 이 시험이 지키는 것:
- PR · push: 임시 스캔 → 씨앗 적용 → 스캔 → verify → 사람 의미 보존. 바이트 일치는 걸지 않는다.
- 주간 예약 · 수동: 커밋된 원장과 바이트 일치(재현성)만 센다.
- 사람이 적은 의미가 재스캔에 바뀌면 PR이 막힌다(바이트 일치가 덤으로 막아 주던 것을 이어받은 대조).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
VERIFY_TAGS = ROOT / ".github" / "workflows" / "verify-tags.yml"
CHECK = ROOT / "tools" / "check_ledger_human_preserved.py"

PR_PUSH = "github.event_name == 'pull_request' || github.event_name == 'push'"
SCHEDULED = "github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'"


@pytest.fixture(scope="module")
def steps() -> list[dict]:
    wf = yaml.safe_load(VERIFY_TAGS.read_text(encoding="utf-8"))
    return wf["jobs"]["verify"]["steps"]


def find(steps: list[dict], needle: str) -> int:
    hits = [i for i, s in enumerate(steps) if needle in s.get("name", "")]
    assert len(hits) == 1, f"{needle!r} 단계가 {len(hits)}개"
    return hits[0]


def test_임시_스캔은_PR_push에서만_돌고_verify보다_먼저다(steps):
    scan, verify = find(steps, "임시 스캔"), find(steps, "검사 ①~⑦")
    assert steps[scan]["if"] == PR_PUSH
    assert scan < verify
    run = steps[scan]["run"]
    # 스캔 → 씨앗 적용 → 스캔 순서, 그리고 사람 의미 대조용 사본이 스캔 전에 떠 있다
    assert run.index("cp ops/ledgers/assets.jsonl /tmp/committed.jsonl") < run.index("scan --write")
    assert run.index("scan --write") < run.index("seed_asset_meanings.py --write") < run.rindex("scan --write")
    assert "git add" not in run and "git commit" not in run  # 커밋하지 않는다


def test_verify는_모든_이벤트에서_돈다(steps):
    assert "if" not in steps[find(steps, "검사 ①~⑦")]


def test_바이트_일치_재현성은_예약_수동에서만이고_PR_push에는_없다(steps):
    repro = steps[find(steps, "재현성")]
    assert repro["if"] == SCHEDULED
    assert "cmp -s" in repro["run"]
    # PR · push 모드의 어떤 단계도 cmp로 커밋된 원장과 바이트를 맞추지 않는다
    for s in steps:
        if s.get("if") == PR_PUSH:
            assert "cmp -s" not in s.get("run", ""), s["name"]


def test_사람_의미_보존_대조가_verify_뒤_PR_push에서_돈다(steps):
    keep = find(steps, "사람이 적은 의미 보존")
    assert steps[keep]["if"] == PR_PUSH
    assert keep > find(steps, "검사 ①~⑦")
    assert "check_ledger_human_preserved.py /tmp/committed.jsonl ops/ledgers/assets.jsonl" in steps[keep]["run"]


def test_paths에_새_입력이_있다():
    wf = yaml.safe_load(VERIFY_TAGS.read_text(encoding="utf-8"))
    on = wf.get("on") or wf.get(True)
    need = {"ops/ledgers/asset_meanings.seed.json", "tools/seed_asset_meanings.py",
            "tools/check_ledger_human_preserved.py", "tests/test_ledger_mode.py"}
    for event in ("push", "pull_request"):
        assert need <= set(on[event]["paths"]), event


# ── 사람 의미 보존 대조 ────────────────────────────────────────────────────────
def load_checker():
    spec = importlib.util.spec_from_file_location("check_ledger_human_preserved", CHECK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def row(asset_id: str, meaning: str = "", sha: str = "a") -> dict:
    return {"asset_id": asset_id, "rule": {"sha256": sha}, "human": {"meaning": meaning, "owner": "사람"} if meaning else {}}


def write(path: Path, rows: list[dict]) -> Path:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return path


def test_지문만_달라지면_통과한다(tmp_path):
    mod = load_checker()
    old = write(tmp_path / "old.jsonl", [row("repo:a", "의미 A", sha="1")])
    new = write(tmp_path / "new.jsonl", [row("repo:a", "의미 A", sha="2")])
    assert mod.main([str(old), str(new)]) == 0


def test_사람이_적은_의미가_바뀌면_막는다(tmp_path, capsys):
    mod = load_checker()
    old = write(tmp_path / "old.jsonl", [row("repo:a", "의미 A")])
    new = write(tmp_path / "new.jsonl", [row("repo:a", "다른 의미")])
    assert mod.main([str(old), str(new)]) == 1
    out = capsys.readouterr().out
    assert "repo:a" in out and "::error::" in out


def test_사람이_적은_의미가_지워져도_막는다(tmp_path):
    mod = load_checker()
    old = write(tmp_path / "old.jsonl", [row("repo:a", "의미 A")])
    new = write(tmp_path / "new.jsonl", [row("repo:a", "")])
    assert mod.main([str(old), str(new)]) == 1


def test_빈칸이던_자리를_씨앗이_채우는_것은_통과한다(tmp_path):
    mod = load_checker()
    old = write(tmp_path / "old.jsonl", [row("repo:new", "")])
    new = write(tmp_path / "new.jsonl", [row("repo:new", "씨앗이 채움")])
    assert mod.main([str(old), str(new)]) == 0


def test_없어진_자산과_새_자산은_대상이_아니다(tmp_path):
    mod = load_checker()
    old = write(tmp_path / "old.jsonl", [row("repo:gone", "의미")])
    new = write(tmp_path / "new.jsonl", [row("repo:added", "")])
    assert mod.main([str(old), str(new)]) == 0


def test_실물_원장은_자기_자신과_같다():
    mod = load_checker()
    ledger = ROOT / "ops" / "ledgers" / "assets.jsonl"
    assert mod.main([str(ledger), str(ledger)]) == 0


def test_인자가_틀리면_2를_낸다():
    assert load_checker().main([]) == 2
