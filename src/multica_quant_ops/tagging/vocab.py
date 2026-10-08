"""어휘 사전 — 라벨에 쓸 수 있는 이름과 그 정의.

`ops/ledgers/terms.json`의 구조와 규칙을 그대로 따른다. 그 파일의 `_왜`가 적어 둔 사고가
이 파일이 있는 이유이기도 하다 — 같은 것을 가리키는 두 이름이 선언 없이 자라면, 코드를
다 읽기 전에는 충돌이 안 보인다.

특히 이 시스템에는 **「태그」라는 말이 이미 다른 뜻으로 쓰이고 있다** —
`fundamentals_pipeline/s9m_tag_stall.py`의 태그는 SEC XBRL 개념 태그다. 그래서 이 서비스가
붙이는 것은 「자산라벨」이라 부르고, 두 이름을 헷갈리는 짝으로 양쪽에 박아 둔다.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# 어휘 사전이 반드시 채워야 하는 갈래. 하나라도 비면 스캔 결과를 검증할 수 없다.
REQUIRED_CATEGORIES = ("scope", "locus", "kind", "class", "sensitivity", "소속", "적은이")


class VocabError(ValueError):
    """어휘 사전 자체가 규칙을 어겼을 때 — 자산이 아니라 사전의 결함이다."""


@dataclass(frozen=True)
class VocabTerm:
    name: str
    category: str
    definition: str
    negative: str
    owner: str
    where: tuple[str, ...]
    confusable: tuple[str, ...]


@dataclass(frozen=True)
class Vocab:
    terms: dict[str, VocabTerm]

    def names_for(self, category: str) -> set[str]:
        return {name for name, term in self.terms.items() if term.category == category}

    def get(self, name: str) -> VocabTerm | None:
        return self.terms.get(name)

    def unknown_value(self, category: str, value: str) -> bool:
        """이 값이 해당 갈래에 선언돼 있지 않은가.

        같은 낱말이 두 갈래에 걸리면 사전은 키에 갈래 접두를 붙여 푼다 — 자리 `desk`는
        `locus_desk`로 적혀 있다(스코프 `desk`와 키가 겹쳐서). 그 접두 키도 선언으로 센다.
        안 세면 기기 자산을 하나라도 들이는 순간 검사 ①이 「locus=desk 가 사전에 없습니다」로
        막는다 — 2026-10-06 기기 자산을 처음 들일 때 그렇게 났다.
        """
        names = self.names_for(category)
        return value not in names and f"{category}_{value}" not in names

    def one_sided_pairs(self) -> list[tuple[str, str]]:
        """헷갈리는 짝을 한쪽만 선언한 경우 (terms.json 규칙 ②).

        한쪽만 적으면 반대쪽에서 볼 때 안 보인다 — 그래서 안 보이는 쪽을 찾아 준다.
        """
        findings: list[tuple[str, str]] = []
        for name, term in sorted(self.terms.items()):
            for other in term.confusable:
                mate = self.terms.get(other)
                if mate is None or name not in mate.confusable:
                    findings.append((name, other))
        return findings

    def missing_negative(self) -> list[str]:
        """「무엇이 아닌가」가 빠진 항목 (terms.json 규칙 ④)."""
        return sorted(name for name, term in self.terms.items() if not term.negative.strip())

    def missing_categories(self) -> list[str]:
        return [name for name in REQUIRED_CATEGORIES if not self.names_for(name)]


def _term_from_json(name: str, payload: Any) -> VocabTerm:
    if not isinstance(payload, dict):
        raise VocabError(f"어휘 {name!r}의 내용이 객체가 아닙니다")
    category = str(payload.get("갈래") or "")
    if not category:
        raise VocabError(f"어휘 {name!r}에 「갈래」가 없습니다")
    where = payload.get("어디") or []
    confusable = payload.get("헷갈리는_짝") or []
    if not isinstance(where, list) or not isinstance(confusable, list):
        raise VocabError(f"어휘 {name!r}의 「어디」·「헷갈리는_짝」은 목록이어야 합니다")
    return VocabTerm(
        name=name,
        category=category,
        definition=str(payload.get("정의") or ""),
        negative=str(payload.get("무엇이_아닌가") or ""),
        owner=str(payload.get("소유자") or ""),
        where=tuple(str(item) for item in where),
        confusable=tuple(str(item) for item in confusable),
    )


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """같은 이름이 두 번 나오면 막는다.

    ★ 2026-09-21 — 조용히 사라지는 구멍이었다
      `json.loads`는 키가 겹치면 **뒤엣것만 남기고 앞엣것을 버린다.** 사전이 이름으로
      키를 잡으므로, 갈래가 달라도 값 이름이 같으면 한쪽이 말없이 없어진다.
      영업 지침의 활동태그 「이벤트」와 유입 「이벤트」가 실제로 그럴 뻔했다.
      이름이 겹치는 것 자체가 사전이 막으려는 사고이므로, 읽는 자리에서 잡는다.
    """
    seen: dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise VocabError(
                f"어휘 이름 {key!r}가 두 번 나옵니다. 갈래가 달라도 이름은 하나여야 합니다 "
                "— 겹치면 뒤엣것만 남고 앞엣것이 조용히 사라집니다."
            )
        seen[key] = value
    return seen


def load_vocab(path: Path) -> Vocab:
    """어휘 사전을 읽는다. 사전 자체의 규칙 위반은 여기서 바로 막는다."""
    raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys)
    if not isinstance(raw, dict):
        raise VocabError(f"{path}: 최상위가 객체가 아닙니다")
    entries = raw.get("어휘")
    if not isinstance(entries, dict):
        raise VocabError(f"{path}: 「어휘」 항목이 없습니다")
    terms = {str(name): _term_from_json(str(name), body) for name, body in entries.items()}
    return Vocab(terms=terms)
