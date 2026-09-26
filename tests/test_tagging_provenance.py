"""라벨 출처 — H 블록의 「적은이」·「적은 날」 (2026-09-26).

지키는 것
- 의미가 있는 H는 적은이가 있어야 한다(검사 ④출처). 적은이는 어휘의 「사람」·「세션」뿐(검사 ①)
- **「사람」은 `tag confirm`과 `tag promote`만 쓴다.** 씨앗 도구는 「세션」만 — 사람이라고 적힌 행은 거부
- 씨앗 행에 `적은날`이 있으면 그 날을 쓴다(파일 전체 `_잰날` 하나로 뭉개지 않는다)
- `tag confirm`은 `--yes` 없이는 아무것도 쓰지 않는다
- 되채우기 도구는 커밋이 세션의 것인지를 작성자·트레일러로 가리고, 날짜를 서울 기준으로 낸다
"""

import importlib.util
import json
from pathlib import Path

from multica_quant_ops.tagging.cli import main
from multica_quant_ops.tagging.models import (
    AUTHORS,
    Asset,
    GuideLabels,
    HumanLabels,
    Kind,
    Locus,
    RuleLabels,
    Scope,
)
from multica_quant_ops.tagging.registry import load_registry, save_registry
from multica_quant_ops.tagging.verify import verify
from multica_quant_ops.tagging.vocab import load_vocab

REPO = Path(__file__).resolve().parents[1]


def _tool(name: str):  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(f"prov_{name}", REPO / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


seed_tool = _tool("seed_asset_meanings")
backfill = _tool("backfill_label_provenance")


def _asset(path: str = "a.md", *, meaning: str = "", authored_by: str = "",
           guide: GuideLabels | None = None) -> Asset:
    return Asset(
        asset_id=f"repo:{path}", scope=Scope.QUANT, locus=Locus.REPO, kind=Kind.DOC,
        rule=RuleLabels(cls="그래프밖", tracked=True, measured_on="2026-09-18"),
        human=HumanLabels(meaning=meaning, not_="아닌 것" if meaning else "",
                          evidence="근거.md" if meaning else "", authored_by=authored_by),
        guide=guide or GuideLabels(),
    )


def _workspace(tmp_path: Path, assets: list[Asset]) -> Path:
    save_registry(tmp_path / "ops/ledgers/assets.jsonl", assets)
    (tmp_path / "ops/ledgers/tag_vocab.json").write_bytes((REPO / "ops/ledgers/tag_vocab.json").read_bytes())
    return tmp_path


def _load(root: Path) -> list[Asset]:
    return load_registry(root / "ops/ledgers/assets.jsonl")


# ── 모델 · 어휘 · 검사 ──────────────────────────────────────────

def test_적은이는_비면_줄에_안_쓰고_적으면_왕복한다() -> None:
    blank = _asset(meaning="뜻").human.to_json()
    assert "authored_by" not in blank
    filled = _asset(meaning="뜻", authored_by="세션").human
    assert HumanLabels.from_json(json.loads(json.dumps(filled.to_json()))) == filled


def test_적은이_값은_어휘에_선언돼_있다() -> None:
    vocab = json.loads((REPO / "ops/ledgers/tag_vocab.json").read_text(encoding="utf-8"))
    text = json.dumps(vocab, ensure_ascii=False)
    for author in AUTHORS:
        assert f"적은이_{author}" in text


def test_검사4는_적은이_없는_의미를_잡는다() -> None:
    report = verify([_asset(meaning="뜻")], load_vocab(REPO / "ops/ledgers/tag_vocab.json"))
    assert [f.check for f in report.findings] == ["④출처"]


def test_검사1은_모르는_적은이를_잡는다() -> None:
    report = verify([_asset(meaning="뜻", authored_by="로봇")], load_vocab(REPO / "ops/ledgers/tag_vocab.json"))
    assert "①어휘" in [f.check for f in report.findings]


def test_의미가_없으면_적은이도_묻지_않는다() -> None:
    report = verify([_asset()], load_vocab(REPO / "ops/ledgers/tag_vocab.json"))
    assert "④출처" not in [f.check for f in report.findings]


def test_실물_원장에는_적은이_빈칸이_없다() -> None:
    missing = [a.asset_id for a in _load(REPO) if a.human.meaning.strip() and not a.human.authored_by]
    assert missing == []


# ── 씨앗 도구 — 「세션」만 ───────────────────────────────────────

def _row(name: str, **extra: str) -> dict[str, str]:
    row = {"파일": name, "블록": "H", "의미": "옮겨 적은 뜻", "아닌것": "이건 아니다", "근거": "근거.md"}
    row.update(extra)
    return row


def test_씨앗은_적은이를_세션으로_적고_행의_날짜를_쓴다() -> None:
    merged, _ = seed_tool.apply_seed([_asset("a.md")], [_row("a.md", 적은날="2026-09-24")], stamp="2026-09-18")
    assert merged[0].human.authored_by == "세션"
    assert merged[0].human.authored_on == "2026-09-24"


def test_씨앗_행에_날짜가_없으면_잰날을_쓴다() -> None:
    merged, _ = seed_tool.apply_seed([_asset("a.md")], [_row("a.md")], stamp="2026-09-18")
    assert merged[0].human.authored_on == "2026-09-18"


def test_씨앗은_사람이라고_적힌_행을_거부한다() -> None:
    merged, log = seed_tool.apply_seed([_asset("a.md")], [_row("a.md", 적은이="사람")], stamp="2026-09-18")
    assert merged[0].human.meaning == ""
    assert log["적은이 거부"] and "a.md" in log["적은이 거부"][0]


def test_실물_씨앗에는_사람이_적은_행이_없다() -> None:
    seed = json.loads((REPO / "ops/ledgers/asset_meanings.seed.json").read_text(encoding="utf-8"))
    assert [r.get("파일") for r in seed["항목"] if r.get("적은이", "세션") != "세션"] == []


# ── tag confirm · tag promote — 「사람」을 쓰는 두 길 ─────────────

def test_confirm은_yes_없이는_쓰지_않는다(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    root = _workspace(tmp_path, [_asset("a.md", meaning="뜻", authored_by="세션")])
    before = (root / "ops/ledgers/assets.jsonl").read_bytes()
    assert main(["--root", str(root), "confirm", "repo:a.md"]) == 0
    assert (root / "ops/ledgers/assets.jsonl").read_bytes() == before
    assert "--yes" in capsys.readouterr().out


def test_confirm은_사람과_날짜와_근거를_적는다(tmp_path: Path) -> None:
    root = _workspace(tmp_path, [_asset("a.md", meaning="뜻", authored_by="세션"),
                                 _asset("b.md", meaning="뜻", authored_by="세션")])
    assert main(["--root", str(root), "confirm", "repo:a.md", "--yes", "--on", "2026-09-27",
                 "--sensitivity", "공개"]) == 0
    a, b = _load(root)
    assert (a.human.authored_by, a.human.authored_on, a.human.sensitivity) == ("사람", "2026-09-27", "공개")
    assert a.human.evidence.endswith("사람 확인 2026-09-27")
    assert b.human.authored_by == "세션"  # 고른 것만


def test_confirm은_모르는_민감도를_거부한다(tmp_path: Path) -> None:
    root = _workspace(tmp_path, [_asset("a.md", meaning="뜻", authored_by="세션")])
    assert main(["--root", str(root), "confirm", "repo:a.md", "--yes", "--sensitivity", "일급"]) == 1
    assert _load(root)[0].human.authored_by == "세션"


def test_promote는_적은이를_사람으로_적는다(tmp_path: Path) -> None:
    guide = GuideLabels(topics=("추론",), summary="제안된 뜻", not_="제안된 아닌것", by="추론")
    root = _workspace(tmp_path, [_asset("a.md", guide=guide)])
    assert main(["--root", str(root), "promote", "repo:a.md", "--yes", "--on", "2026-09-27"]) == 0
    assert _load(root)[0].human.authored_by == "사람"


# ── 되채우기 도구 ────────────────────────────────────────────────

def test_세션_커밋은_작성자나_트레일러로_가린다() -> None:
    assert backfill.is_session_commit("noreply@anthropic.com", "msg")
    assert backfill.is_session_commit("someone@example.com", "msg\n\nClaude-Session: https://x")
    assert not backfill.is_session_commit("someone@example.com", "사람이 쓴 커밋")


def test_되채우기_날짜는_서울_기준이다() -> None:
    assert backfill.local_date("2026-09-23T23:54:39+00:00") == "2026-09-24"
    assert backfill.local_date("2026-09-24T08:54:39+09:00") == "2026-09-24"
