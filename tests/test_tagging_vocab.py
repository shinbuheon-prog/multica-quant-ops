import json
from pathlib import Path

import pytest

from multica_quant_ops.tagging.vocab import VocabError, load_vocab

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_VOCAB = REPO_ROOT / "ops" / "ledgers" / "tag_vocab.json"


def _term(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "갈래": "class",
        "정의": "무엇인가",
        "무엇이_아닌가": "무엇이 아닌가",
        "소유자": "사람",
        "어디": ["assets.jsonl"],
        "헷갈리는_짝": [],
    }
    base.update(overrides)
    return base


def _write(tmp_path: Path, terms: dict[str, object]) -> Path:
    path = tmp_path / "tag_vocab.json"
    path.write_text(json.dumps({"어휘": terms}, ensure_ascii=False), encoding="utf-8")
    return path


def test_the_shipped_vocabulary_obeys_its_own_rules() -> None:
    vocab = load_vocab(REAL_VOCAB)

    assert vocab.one_sided_pairs() == [], "규칙 ② — 짝은 양쪽에 적는다"
    assert vocab.missing_negative() == [], "규칙 ④ — 「무엇이 아닌가」를 비워 두지 않는다"
    assert vocab.missing_categories() == []


def test_the_shipped_vocabulary_declares_the_tag_name_collision() -> None:
    """이 사전이 존재하는 이유 자체 — 「태그」가 이미 XBRL 뜻으로 쓰이고 있다."""
    vocab = load_vocab(REAL_VOCAB)

    asset_label = vocab.get("자산라벨")
    xbrl = vocab.get("XBRL태그")
    assert asset_label is not None and xbrl is not None
    assert "XBRL태그" in asset_label.confusable
    assert "자산라벨" in xbrl.confusable


def test_a_one_sided_pair_is_reported_from_the_side_that_declared_it(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {"가": _term(헷갈리는_짝=["나"]), "나": _term()},
    )

    assert load_vocab(path).one_sided_pairs() == [("가", "나")]


def test_a_pair_pointing_at_a_name_that_does_not_exist_is_reported(tmp_path: Path) -> None:
    path = _write(tmp_path, {"가": _term(헷갈리는_짝=["없는것"])})

    assert load_vocab(path).one_sided_pairs() == [("가", "없는것")]


def test_a_symmetric_pair_is_accepted(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {"가": _term(헷갈리는_짝=["나"]), "나": _term(헷갈리는_짝=["가"])},
    )

    assert load_vocab(path).one_sided_pairs() == []


def test_an_empty_negative_definition_is_reported(tmp_path: Path) -> None:
    path = _write(tmp_path, {"가": _term(무엇이_아닌가="   "), "나": _term()})

    assert load_vocab(path).missing_negative() == ["가"]


def test_missing_categories_are_named(tmp_path: Path) -> None:
    path = _write(tmp_path, {"가": _term(갈래="class")})

    missing = load_vocab(path).missing_categories()

    assert "scope" in missing and "class" not in missing


def test_unknown_value_checks_within_a_category(tmp_path: Path) -> None:
    path = _write(tmp_path, {"고아입력": _term(갈래="class")})
    vocab = load_vocab(path)

    assert vocab.unknown_value("class", "생산자유실") is True
    assert vocab.unknown_value("class", "고아입력") is False
    assert vocab.unknown_value("kind", "고아입력") is True, "갈래가 다르면 같은 이름도 남이다"


def test_a_category_prefixed_key_declares_the_bare_value(tmp_path: Path) -> None:
    """자리 `desk`는 스코프 `desk`와 키가 겹쳐 `locus_desk`로 적는다 — 그 키가 값 `desk`의 선언이다."""
    path = _write(tmp_path, {"desk": _term(갈래="scope"), "locus_desk": _term(갈래="locus")})
    vocab = load_vocab(path)

    assert vocab.unknown_value("locus", "desk") is False
    assert vocab.unknown_value("scope", "desk") is False
    assert vocab.unknown_value("kind", "desk") is True, "접두는 그 갈래에서만 선언이다"
    assert vocab.unknown_value("locus", "repo") is True, "안 적은 값까지 풀어 주지 않는다"


def test_the_shipped_vocabulary_declares_every_locus_the_code_can_emit() -> None:
    """기기 자산을 처음 들인 날(2026-10-06) 검사 ①이 locus=desk를 모른다고 막았다."""
    from multica_quant_ops.tagging.models import Locus

    vocab = load_vocab(REAL_VOCAB)
    assert [locus.value for locus in Locus if vocab.unknown_value("locus", locus.value)] == []


def test_a_term_without_a_category_is_a_vocabulary_defect(tmp_path: Path) -> None:
    path = tmp_path / "v.json"
    path.write_text(json.dumps({"어휘": {"가": {"정의": "x"}}}, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(VocabError, match="갈래"):
        load_vocab(path)


def test_a_file_without_the_vocabulary_key_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "v.json"
    path.write_text(json.dumps({"_설명": "x"}, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(VocabError, match="어휘"):
        load_vocab(path)


def test_a_list_field_given_as_a_string_is_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, {"가": _term(어디="시트")})

    with pytest.raises(VocabError, match="목록"):
        load_vocab(path)


def test_같은_이름이_두_번_나오면_막는다(tmp_path: Path) -> None:
    """★ 2026-09-21 — 조용히 사라지는 구멍이었다.

    `json.loads`는 키가 겹치면 뒤엣것만 남기고 앞엣것을 **말없이 버린다.** 그래서
    「어휘가 늘었다」고 세면서 정작 한쪽이 없어질 수 있다. 영업 지침의 활동태그
    「이벤트」와 유입 「이벤트」가 실제로 그럴 뻔했다.

    `json.dumps`로는 겹친 키를 만들 수 없으므로 **원문을 직접 쓴다.**
    """
    path = tmp_path / "v.json"
    body = json.dumps(_term(갈래="class"), ensure_ascii=False)
    inflow = json.dumps(_term(갈래="유입"), ensure_ascii=False)
    path.write_text(
        '{"어휘": {"이벤트": ' + body + ', "이벤트": ' + inflow + "}}",
        encoding="utf-8",
    )

    with pytest.raises(VocabError, match="두 번"):
        load_vocab(path)


def test_겹친_이름을_막지_않으면_한쪽이_사라진다(tmp_path: Path) -> None:
    """막는 이유를 값으로 보인다 — 기본 파서는 앞엣것을 버린다.

    이 시험이 깨지면 `json`의 동작이 바뀐 것이고, 그때는 위 시험도 다시 봐야 한다.
    """
    raw = '{"이벤트": {"갈래": "활동태그"}, "이벤트": {"갈래": "유입"}}'

    assert json.loads(raw) == {"이벤트": {"갈래": "유입"}}, "뒤엣것만 남는다"
