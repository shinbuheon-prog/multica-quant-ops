"""원장의 **필드 이름**이 어휘에 선언돼 있는지 — 온톨로지 에이전트 부활 신호에 답한다.

## 왜 (2026-09-23)

`온톨로지.md` 803행이 상시 에이전트를 두지 않기로 하면서 조건을 적어 두었다:

>  이 판단이 바뀔 만한 신호가 보이면(**예: 이 문서 없이 만들어진 필드가 발견된다거나**)
>  재검토하십시오.

세어 보니 `routines.json`의 필드 **21개가 전부 미선언**이었다. 검사 ①은 라벨의 **값**만
보고 **이름**은 아무도 안 봤고, `_설명`·`_원칙`은 산문이라 검사가 못 읽는다.
이번 세션에 더한 `자리`·`스킬`도 아무 데도 선언하지 않았다 — 신호가 찬 것이다.

**답은 상시 에이전트가 아니라 검사다**(사용자 결정). `온톨로지.md`가 든 대안 1번
(「가벼운 용어 정합성 체크」)이 정확히 이 모양이고, 상시 에이전트를 두지 않기로 한
판단은 그대로 둔다.

## 왜 양방향인가

미선언만 막으면 **선언만 남고 필드는 사라진 경우**를 못 잡는다. 그건 결함 대장에서
겪은 것과 같은 낡음이다 — 대장이 「이 검사가 막는다」고 적었는데 그 검사가 이사·소멸한
것을 15일 동안 아무도 몰랐다. 어느 쪽이든 **선언과 실물이 갈라진 것**이라 둘 다 센다.
"""

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools/check_ledger_fields.py"
VOCAB = REPO / "ops/ledgers/tag_vocab.json"


def _tool():
    """경로로 불러온다 — 이 레포는 tools/를 패키지로 두지 않는다."""
    spec = importlib.util.spec_from_file_location("clf", TOOL)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def 대조() -> tuple[set[str], dict[str, list[str]]]:
    mod = _tool()
    return mod.declared(), mod.used()


def test_원장이_쓰는_필드가_전부_선언돼_있다(대조: tuple[set[str], dict[str, list[str]]]) -> None:
    """★ 이 시험의 본체 — 「이 문서 없이 만들어진 필드」를 막는다."""
    선언, 쓰임 = 대조
    미선언 = {k: v for k, v in sorted(쓰임.items()) if k not in 선언}
    assert 미선언 == {}, (
        "원장이 선언 없는 필드를 씁니다 — tag_vocab.json에 갈래 「루틴필드」로 "
        f"이름·정의·「무엇이 아닌가」를 적으십시오: {미선언}"
    )


def test_안_쓰는_선언이_남아_있지_않다(대조: tuple[set[str], dict[str, list[str]]]) -> None:
    """필드를 지웠으면 선언도 지운다 — 한쪽만 남으면 다음 사람이 있는 줄 안다."""
    선언, 쓰임 = 대조
    안쓰는 = sorted(선언 - set(쓰임))
    assert 안쓰는 == [], f"선언만 남고 원장에서 사라진 필드입니다: {안쓰는}"


def test_루틴필드마다_무엇이_아닌가가_적혀_있다() -> None:
    """검사 ③이 이미 보는 것이지만, 이 갈래에서 특히 중요해서 여기서도 센다.

    필드 이름은 서로 헷갈리기 쉽다 — 업무/자리 · 누가/호출 · reads/writes ·
    id/이름 · 주기/언제. 「무엇인가」만 적으면 그 경계가 안 보인다.
    """
    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))["어휘"]
    필드 = {k: x for k, x in vocab.items()
            if isinstance(x, dict) and x.get("갈래") == "루틴필드"}
    assert 필드, "갈래 「루틴필드」가 비어 있습니다"
    빈칸 = [k for k, x in 필드.items() if not str(x.get("무엇이_아닌가") or "").strip()]
    assert 빈칸 == [], f"「무엇이 아닌가」가 비었습니다: {빈칸}"


def test_제안_원장도_같은_어휘를_쓴다() -> None:
    """제안이 본 원장으로 옮겨 갈 때 선언 없는 필드가 따라 들어오는 것을 막는다."""
    mod = _tool()
    files = {p.name for p in mod.LEDGERS}
    assert "routines.json" in files
    assert len(files) > 1, (
        "제안 파일(routines.*제안.json)이 대조에서 빠졌습니다 — "
        f"본 원장만 보면 제안에서 새 필드가 흘러들어 옵니다: {sorted(files)}"
    )


def test_포인터_접두가_전부_선언돼_있다() -> None:
    """★ 접두는 scope·locus와 낱말을 나눠 쓰는데 뜻이 다르다.

    `repo`·`desk`·`biz`는 라벨로도 쓰이는데, 접두는 **id를 짓는 규칙**이고 라벨은
    **그 자산이 어떤 것인가**다. 선언하지 않으면 같은 이름이 세 가지를 가리킨다.
    `locus_desk`가 이미 그 충돌을 키 접두로 푼 선례다.
    """
    mod = _tool()
    선언 = mod.declared_prefixes()
    쓰는것 = {p["포인터"].split(":")[0] for p in mod.pointers()}
    미선언 = sorted(쓰는것 - 선언)
    assert 미선언 == [], (
        "포인터가 선언 없는 접두를 씁니다 — tag_vocab.json에 갈래 「자산접두」로 "
        f"「접두_<이름>」을 적으십시오: {미선언}"
    )


def test_안_풀리는_포인터에는_왜_못_읽는지가_적혀_있다() -> None:
    """**안 풀리는 것 자체는 실패가 아니다.**

    지금 24회 참조가 전부 안 풀리는데, 그건 레포가 Cowork·캘린더·메일을 못 읽기
    때문이다. 그건 사실이고 고칠 일감이지 숨길 것이 아니다. 여기서 막는 것은
    **왜 못 읽는지 안 적고 포인터만 늘리는 것**이다 — 그러면 다음 사람이
    「이게 왜 비어 있지」에서 다시 시작한다.
    """
    mod = _tool()
    ids = mod.asset_ids()
    설명없음 = [
        f"{p['루틴']}.{p['칸']} → {p['포인터']}"
        for p in mod.pointers() if p["포인터"] not in ids and not p["사유"]
    ]
    assert 설명없음 == [], (
        "포인터가 자산 원장에서 안 풀리는데 「기록_없는_이유」가 없습니다: " + str(설명없음)
    )


def test_접두_선언이_헷갈리는_짝을_양쪽에_박았다() -> None:
    """검사 ②가 대칭을 보지만, 이 갈래에서 특히 중요해서 여기서도 센다.

    `접두_desk`는 scope `desk`와 locus `locus_desk` **둘 다**와 헷갈린다.
    한쪽만 적으면 반대쪽에서 볼 때 안 보인다.
    """
    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))["어휘"]
    접두 = {k: x for k, x in vocab.items()
            if isinstance(x, dict) and x.get("갈래") == "자산접두"}
    assert 접두, "갈래 「자산접두」가 비어 있습니다"
    한쪽만 = []
    for name, term in 접두.items():
        for other in term.get("헷갈리는_짝") or []:
            반대 = vocab.get(other) or {}
            if name not in (반대.get("헷갈리는_짝") or []):
                한쪽만.append(f"{name} → {other}")
    assert 한쪽만 == [], f"헷갈리는 짝을 한쪽만 적었습니다: {한쪽만}"
