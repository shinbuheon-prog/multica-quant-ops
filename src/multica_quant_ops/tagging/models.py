"""자산 라벨의 자료형.

## 세 블록을 가르는 이유

`ops/ledgers/decision_roles.json`이 지표 시트의 열마다 H(사람 판단)·R(규칙)·G(가이드)를
선언하고, 그 원칙을 「가이드는 사람 판단과 규칙에 영향을 주지 않는다」로 적어 둔다.
그건 주장이 아니라 검사 대상이다 — `s9k_decision_boundary.py`가 가이드 입력을 전부 비우고
시트를 다시 만들어 H·R 열이 한 글자도 안 바뀌는지 대조한다.

자산 라벨에도 같은 경계를 둔다:

- `RuleLabels` (R)  관측된 사실과 결정적 계산. 스캔이 매 실행 통째로 다시 만든다.
- `HumanLabels` (H) 사람이 읽고 판단해 적은 값. **어떤 스캔도 건드리지 않는다.**
- `GuideLabels` (G) LLM·휴리스틱 제안. 명시적으로 요청할 때만 갱신하고, 위 둘에 못 흐른다.

H를 기계가 덮어쓰면 안 되는 이유는 이미 겪었다 — `judgment_scores.csv`(사람이 원문을 읽고
매긴 값)가 사라졌을 때 어떤 수집기도 그걸 다시 만들지 못했고, 층 검사가 452에서 170으로
떨어졌다. 되살릴 수 없는 값은 되살릴 수 없는 자리에 둔다.

## JSON 키가 필드 이름과 다른 곳

`class`와 `bytes`는 파이썬 예약어·내장 이름이라 필드 이름을 쓸 수 없다. JSON 쪽 키는
`ops/ledgers/MANIFEST.csv`의 열 이름과 맞춰 두었다 — 두 파일을 나란히 놓고 대조할 일이
많기 때문이다.

| JSON 키 | 필드 |
|---|---|
| `class` | `cls` |
| `bytes` | `size` |
| `not` | `not_` |
"""

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any

UNCLASSIFIED = "미분류"


class Scope(str, Enum):
    """주제 구분. 「무엇에 대한 자산인가」를 묻는다.

    `UNKNOWN`은 **기계가 모른다는 사실 자체를 적는 자리**다 (2026-09-21 추가).
    Drive를 열고 보니 파일 대부분이 My Drive 뿌리에 그냥 떨어져 있어, 폴더로 주제를
    추론할 근거가 없었다. 그때 넷 중 하나를 골라 적으면 그건 **R이 H를 흉내 내는 것**이다.
    `class`가 같은 이유로 이미 `미분류`를 갖고 있다 — 같은 원칙의 같은 모양이다.
    """

    QUANT = "quant"
    DESK = "desk"
    STREAM = "stream"
    BIZ = "biz"
    UNKNOWN = "미정"


# 소속 — 이 자산이 **회사 것인가 개인 것인가** (2026-09-23 신설).
#
# 이 레포는 개인 계정 소유라 회사 통제가 닿지 않는다(docs/통합레포_검수와운영설계_20260922.md 6절).
# 그래서 회사 자료는 원장에 들이지 않고 개수만 둔다. 그 선을 기계가 지키려면 먼저 「회사 것」을
# 가를 수 있어야 한다. scope는 주제라 N:M이지만(견적서 하나가 제안이면서 청구다), 소속은 1:1이다.
#
# **계산하고, 사람이 뒤집는다.** 대부분은 scope로 정해진다. 틀린 것만 human.affiliation에 적는다.
AFFILIATION_BY_SCOPE = {
    Scope.QUANT: "개인",    # AI투자시스템 — 개인 투자
    Scope.DESK: "개인",     # 기기의 바탕화면 폴더 — 개인 투자 워크북
    Scope.BIZ: "회사",      # 영업 원장·메일·캘린더
    Scope.STREAM: "미정",   # Drive — 개인 파일과 회사 파일이 섞여 있다
    Scope.UNKNOWN: "미정",
}
AFFILIATIONS = ("회사", "개인", "미정")
# 누가 적었나 — HumanLabels.authored_by의 값. 어휘에는 「적은이_사람」처럼 접두를 붙여 선언한다.
AUTHORS = ("사람", "세션")


class Locus(str, Enum):
    """있는 자리. 「사라지면 어떻게 되는가」를 묻는다 — 스코프와 다른 축이다."""

    REPO = "repo"
    DESK = "desk"
    CONTAINER = "container"
    EXTERNAL = "external"


class Kind(str, Enum):
    """형식. 「어떻게 열어 읽는가」를 묻는다 — 되살릴 수 있는가(class)와 다른 축이다."""

    TABLE = "table"
    RECORD = "record"
    DOC = "doc"
    CODE = "code"
    BINARY = "binary"


class Role(str, Enum):
    """라벨 블록의 역할. decision_roles.json의 H·R·G와 같은 뜻이다."""

    HUMAN = "H"
    RULE = "R"
    GUIDE = "G"


class AssetFormatError(ValueError):
    """레지스트리 한 줄이 자산으로 읽히지 않을 때."""


def _as_tuple(value: Any, *, where: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise AssetFormatError(f"{where}는 목록이어야 합니다: {value!r}")
    return tuple(str(item) for item in value)


def _as_str(value: Any) -> str:
    return "" if value is None else str(value)


def _enum(enum_cls: type[Enum], value: Any, *, where: str) -> Any:
    try:
        return enum_cls(value)
    except ValueError as exc:
        allowed = ", ".join(str(member.value) for member in enum_cls)
        raise AssetFormatError(f"{where}에 모르는 값 {value!r} (허용: {allowed})") from exc


@dataclass(frozen=True)
class RuleLabels:
    """R — 스캔이 계산한다. 손으로 적지 않는다."""

    cls: str = UNCLASSIFIED
    producers: tuple[str, ...] = ()
    consumers: tuple[str, ...] = ()
    size: int = 0
    sha256: str = ""
    tracked: bool = False
    basename_ambiguous: bool = False
    measured_on: str = ""
    members: tuple[str, ...] = ()
    """한 자산이 여러 벌로 존재할 때 그 실물들. **최신순**이다 (2026-09-21 추가).

    레포에는 없던 축이다 — git이 경로로 중복을 없애 주니 필요가 없었다. Drive는
    `_watchlist.md` 13벌, `sheet_export` 9벌처럼 같은 것이 여러 벌 있고, 거기서 물어야 할
    첫 질문은 「어느 것이 지금 것인가」다. 순서를 최신순으로 **고정**해 두면 그 답을
    새 필드 없이 낼 수 있다.

    비면 `to_json`이 키를 아예 안 쓴다. 기존 자산 449행을 바이트 그대로 두려는 것이다 —
    성공 기준 ⑤(0줄 diff)·⑥(재현성)은 스키마를 넓힐 때도 지켜야 한다.
    """

    def to_json(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "class": self.cls,
            "producers": list(self.producers),
            "consumers": list(self.consumers),
            "bytes": self.size,
            "sha256": self.sha256,
            "tracked": self.tracked,
            "basename_ambiguous": self.basename_ambiguous,
            "measured_on": self.measured_on,
        }
        if self.members:  # 비면 안 쓴다 — 위 주석 참고
            payload["members"] = list(self.members)
        return payload

    @classmethod
    def from_json(cls, payload: dict[str, Any]) -> "RuleLabels":
        return cls(
            cls=_as_str(payload.get("class")) or UNCLASSIFIED,
            producers=_as_tuple(payload.get("producers"), where="rule.producers"),
            consumers=_as_tuple(payload.get("consumers"), where="rule.consumers"),
            size=int(payload.get("bytes") or 0),
            sha256=_as_str(payload.get("sha256")),
            tracked=bool(payload.get("tracked")),
            basename_ambiguous=bool(payload.get("basename_ambiguous")),
            measured_on=_as_str(payload.get("measured_on")),
            members=_as_tuple(payload.get("members"), where="rule.members"),
        )


@dataclass(frozen=True)
class HumanLabels:
    """H — 사람만 적는다. 병합기가 절대 덮어쓰지 않는다."""

    meaning: str = ""
    not_: str = ""
    owner: str = ""
    sensitivity: str = ""
    terms: tuple[str, ...] = ()
    evidence: str = ""
    authored_on: str = ""
    affiliation: str = ""
    """소속을 사람이 뒤집을 때만 적는다 — 회사 · 개인 · 미정 (2026-09-23 추가).

    소속은 기본으로 `scope`에서 **계산**한다(`affiliation_of`). 계산이 틀린 자산만 여기 적는다.
    비면 `to_json`이 키를 아예 안 쓴다 — 기존 자산 줄을 바이트 그대로 두려는 것이다
    (`RuleLabels.members`와 같은 이유).
    """
    authored_by: str = ""
    """이 H를 누가 적었나 — 사람 · 세션 (2026-09-26 추가).

    H 블록은 「사람 판단」 칸이지만, 실제로는 세션(Claude)이 파일 머리글·코드를 근거로 옮겨 적은
    것이 대부분이다. 그 둘을 가르지 않으면 원칙 ①(H·R·G를 섞지 않는다)이 이름뿐이 된다.
    · 세션 — 옮겨 적었다. 근거가 있지만 사람이 확인하지 않았다(씨앗 도구가 쓰는 유일한 값)
    · 사람 — 사람이 적었거나 `tag confirm`으로 확인했다
    비면 키를 안 쓴다(affiliation과 같은 이유). 의미가 있는데 비어 있으면 검사 ④가 잡는다.
    """

    def is_empty(self) -> bool:
        return self == HumanLabels()

    def to_json(self) -> dict[str, Any]:
        return {
            "meaning": self.meaning,
            "not": self.not_,
            "owner": self.owner,
            "sensitivity": self.sensitivity,
            "terms": list(self.terms),
            "evidence": self.evidence,
            "authored_on": self.authored_on,
            **({"affiliation": self.affiliation} if self.affiliation else {}),
            **({"authored_by": self.authored_by} if self.authored_by else {}),
        }

    @classmethod
    def from_json(cls, payload: dict[str, Any]) -> "HumanLabels":
        return cls(
            meaning=_as_str(payload.get("meaning")),
            not_=_as_str(payload.get("not")),
            owner=_as_str(payload.get("owner")),
            sensitivity=_as_str(payload.get("sensitivity")),
            terms=_as_tuple(payload.get("terms"), where="human.terms"),
            evidence=_as_str(payload.get("evidence")),
            authored_on=_as_str(payload.get("authored_on")),
            affiliation=_as_str(payload.get("affiliation")),
            authored_by=_as_str(payload.get("authored_by")),
        )


@dataclass(frozen=True)
class GuideLabels:
    """G — 제안일 뿐이다. 판정의 근거로 쓰면 안 된다.

    `summary`와 `not_`가 H의 `meaning`·`not_`와 짝을 이룬다. 승격(`promote`)이 온전한
    복사가 되게 하려는 것이다 — 제안이 「무엇인가」만 싣고 「무엇이 아닌가」를 빼면,
    승격된 H는 태어날 때부터 terms.json 규칙 ④를 어긴 채로 들어온다.
    """

    topics: tuple[str, ...] = ()
    summary: str = ""
    not_: str = ""
    by: str = ""
    suggested_on: str = ""

    def is_empty(self) -> bool:
        return self == GuideLabels()

    def to_json(self) -> dict[str, Any]:
        return {
            "topics": list(self.topics),
            "summary": self.summary,
            "not": self.not_,
            "by": self.by,
            "suggested_on": self.suggested_on,
        }

    @classmethod
    def from_json(cls, payload: dict[str, Any]) -> "GuideLabels":
        return cls(
            topics=_as_tuple(payload.get("topics"), where="guide.topics"),
            summary=_as_str(payload.get("summary")),
            not_=_as_str(payload.get("not")),
            by=_as_str(payload.get("by")),
            suggested_on=_as_str(payload.get("suggested_on")),
        )


@dataclass(frozen=True)
class Asset:
    """자산 하나. 레지스트리의 한 줄이다."""

    asset_id: str
    scope: Scope
    locus: Locus
    kind: Kind
    rule: RuleLabels = RuleLabels()
    human: HumanLabels = HumanLabels()
    guide: GuideLabels = GuideLabels()

    @property
    def path(self) -> str:
        """`locus:path` 형태의 asset_id에서 경로 부분만."""
        _, _, tail = self.asset_id.partition(":")
        return tail

    def to_json(self) -> dict[str, Any]:
        """키 순서를 고정한다 — git diff가 재배열로 번지면 안 된다."""
        return {
            "asset_id": self.asset_id,
            "scope": self.scope.value,
            "locus": self.locus.value,
            "kind": self.kind.value,
            "rule": self.rule.to_json(),
            "human": self.human.to_json(),
            "guide": self.guide.to_json(),
        }

    @classmethod
    def from_json(cls, payload: dict[str, Any]) -> "Asset":
        asset_id = _as_str(payload.get("asset_id"))
        if not asset_id:
            raise AssetFormatError("asset_id가 비어 있습니다")
        for block in ("rule", "human", "guide"):
            if block in payload and not isinstance(payload[block], dict):
                raise AssetFormatError(f"{asset_id}: {block} 블록이 객체가 아닙니다")
        return cls(
            asset_id=asset_id,
            scope=_enum(Scope, payload.get("scope"), where=f"{asset_id}.scope"),
            locus=_enum(Locus, payload.get("locus"), where=f"{asset_id}.locus"),
            kind=_enum(Kind, payload.get("kind"), where=f"{asset_id}.kind"),
            rule=RuleLabels.from_json(payload.get("rule") or {}),
            human=HumanLabels.from_json(payload.get("human") or {}),
            guide=GuideLabels.from_json(payload.get("guide") or {}),
        )

    def with_rule(self, rule: RuleLabels) -> "Asset":
        return replace(self, rule=rule)


def affiliation_of(asset: "Asset") -> str:
    """사람이 적은 소속이 있으면 그것, 없으면 scope에서 계산한 것."""
    return asset.human.affiliation.strip() or AFFILIATION_BY_SCOPE[asset.scope]
