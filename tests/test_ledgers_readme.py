"""`ops/ledgers/README.md`가 적어 둔 원본 목록이 실물과 맞는지 대조한다.

★ 왜 이 시험이 있는가 (2026-09-21)
  그 README는 「원본은 `terms.json`·`decision_roles.json`·`sla.json`·`tag_vocab.json`·
  `assets.jsonl`」이라고 적어 두었는데, **앞의 셋은 MANIFEST에 행이 있었다.**
  README 자신의 기준으로 사본이고, 백업이 덮는 파일들이다. 그 셋을 원본으로 믿고
  레포 쪽에서 고쳤다면 다음 백업에 되돌아간다 — 2026-09-13에 실제로 그렇게 났다.

  README 자신이 「손으로 적은 목록은 낡는다」고 적어 두었으므로, 그 목록만은
  손으로 두지 않고 실물과 맞댄다.

★ 잡지 못하는 것
  README의 다른 문장이 낡는 것. 여기서 보는 것은 원본/사본 목록 하나뿐이다.
"""

import csv
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LEDGERS = REPO_ROOT / "ops" / "ledgers"
README = LEDGERS / "README.md"
MANIFEST = LEDGERS / "MANIFEST.csv"


def _manifest_names() -> set[str]:
    with MANIFEST.open(encoding="utf-8", newline="") as handle:
        return {row["file"] for row in csv.DictReader(handle)}


def _originals_on_disk() -> set[str]:
    """MANIFEST에 행이 없는 파일 = 여기가 원본. README가 말하는 그 기준 그대로."""
    named = _manifest_names()
    return {p.name for p in LEDGERS.iterdir() if p.is_file() and p.name not in named}


def _originals_declared() -> set[str]:
    """README의 「**원본 목록**:」 **한 줄**에서 백틱으로 감싼 이름을 뽑는다.

    한 줄로 못박아 둔 이유가 있다. 처음엔 문장 안에 흩어 놓고 정규식으로 긁었더니
    옆 문단의 `terms.json`·`sla.json`까지 딸려 와 시험이 헛것을 잡았다.
    뽑을 자리를 좁히는 쪽이 정규식을 정교하게 만드는 쪽보다 낫다.
    """
    text = README.read_text(encoding="utf-8")
    match = re.search(r"^>?\s*\*\*원본 목록\*\*:(.*)$", text, re.MULTILINE)
    assert match, "README에서 「**원본 목록**:」 줄을 찾지 못했다 — 그 줄을 지우면 이 시험도 고쳐야 한다"
    return set(re.findall(r"`([^`]+)`", match.group(1)))


def test_the_readme_original_list_matches_what_is_actually_there() -> None:
    declared, actual = _originals_declared(), _originals_on_disk()
    assert declared == actual, (
        "ops/ledgers/README.md의 원본 목록이 실물과 다릅니다.\n"
        f"  적혀 있는데 실제로는 사본: {sorted(declared - actual) or '없음'}\n"
        f"  실제 원본인데 안 적힘   : {sorted(actual - declared) or '없음'}\n"
        "기준은 MANIFEST.csv에 행이 있으면 사본, 없으면 원본입니다."
    )


def test_the_declared_originals_really_have_no_manifest_row() -> None:
    """목록이 서로 맞기만 하고 둘 다 틀릴 수는 없게, 기준 자체를 한 번 더 건다."""
    named = _manifest_names()
    wrong = sorted(name for name in _originals_declared() if name in named)
    assert not wrong, (
        f"원본이라고 적혔는데 MANIFEST에 행이 있습니다: {wrong} — 백업이 덮는 파일입니다."
    )


def test_the_readme_warns_that_copies_are_not_edited_in_the_repo() -> None:
    """규칙이 글로 남아 있는지 본다. 2026-09-13에 이 문장이 없어서 421줄이 사라졌다."""
    text = README.read_text(encoding="utf-8")
    assert "사본은 레포 쪽에서 고치지 않는다" in text
    assert "bad4b04" in text, "무슨 일이 있었는지 근거가 없으면 다음 사람이 규칙을 무시한다"
