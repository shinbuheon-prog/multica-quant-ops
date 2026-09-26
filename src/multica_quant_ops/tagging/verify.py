"""검사 — 라벨이 조용히 낡거나 섞이는 것을 막는다.

일곱 가지를 본다. ④가 이 설계의 핵심이다.

| 검사 | 무엇을 막나 |
|---|---|
| ① 어휘 미선언 | `tag_vocab.json`에 없는 값이 라벨에 들어오는 것 |
| ② 헷갈리는 짝 한쪽만 선언 | 반대쪽에서 볼 때 안 보이는 충돌 (terms.json 규칙 ②) |
| ③ 「무엇이 아닌가」 누락 | 정의가 반쪽인 어휘 (terms.json 규칙 ④) |
| ④ G→H 오염 | 가이드가 사람 판단을 갈아 끼우는 것 · 사람 라벨에 적은이(사람·세션)가 빠지는 것 |
| ⑤ 레지스트리 누락 | git이 추적하는데 라벨이 없는 파일 |
| ⑥ 기준선 하회 | 어제보다 나빠졌는데 아무도 모르는 것 |
| ⑦ 회사 자료 · 기밀 | 회사 것이나 「기밀」이 원장에 들어오는 것, 주인을 모르는 바깥 자료가 민감도 없이 들어오는 것 |

⑦은 2026-09-23에 세웠다. 이 레포는 개인 계정 소유라 회사 통제가 닿지 않는다 — 회사 자료는
**원장에 들이지 않고 개수만** 둔다(사람의 결정). 그 결정이 약속이 아니라 코드가 되게 하는 자리다.
걸린 자산의 이름은 **출력하지 않는다.** 이름 자체가 고객사일 수 있고, 이 출력은 CI 로그로 간다.

기준선(⑥)은 `ops/verify_floor.json`과 같은 방식이다 — 「0이어야 한다」를 요구하지 않는다.
참이 될 때까지 기다리면 그 사이의 되돌아감을 아무도 못 잡기 때문이다.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from multica_quant_ops.tagging.models import (
    AFFILIATIONS,
    AUTHORS,
    UNCLASSIFIED,
    Asset,
    Locus,
    affiliation_of,
)
from multica_quant_ops.tagging.registry import human_blocks, merge
from multica_quant_ops.tagging.vocab import Vocab


@dataclass(frozen=True)
class Finding:
    check: str
    subject: str
    detail: str

    def render(self) -> str:
        return f"[{self.check}] {self.subject} — {self.detail}"


@dataclass(frozen=True)
class Floor:
    """기준선. 없으면 검사 ⑥을 건너뛴다 — 처음 재는 날에는 기준선이 없다.

    `min_assets`는 **무음 실패 가드**다. 스캐너가 아무것도 못 찾고 성공하면 검사는 전부
    통과하고 NG는 0이 된다 — 가장 나쁜 실패 모양이다. `unused_outputs.json`이 적어 둔
    「층은 통과했고 타일도 떠 있었다 — 아무 검사도 그래서 이게 화면에 닿았는가를 묻지
    않았다」와 같은 함정이라, 여기서는 먼저 센다.
    """

    min_assets: int = 0
    max_unmeaning: int | None = None

    @classmethod
    def from_json(cls, payload: Mapping[str, Any]) -> "Floor":
        raw_max = payload.get("max_unmeaning")
        return cls(
            min_assets=int(payload.get("min_assets") or 0),
            max_unmeaning=None if raw_max is None else int(raw_max),
        )

    @classmethod
    def load(cls, path: Path) -> "Floor":
        return cls.from_json(json.loads(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class VerifyReport:
    """`meaningful`은 사람이 `human.meaning`을 적어 준 자산 수다.

    분류(`rule.class`)로 세지 않는 이유: 분류는 스캔이 전부 채우므로 언제나 100%가 되어
    진도를 못 잰다. 라벨링의 진도는 **사람이 의미를 적었는가**이고, 그것만 사람이 움직인다.
    """

    total: int
    meaningful: int
    findings: tuple[Finding, ...] = field(default=())

    @property
    def unmeaning(self) -> int:
        return self.total - self.meaningful

    @property
    def ng(self) -> int:
        return len(self.findings)

    @property
    def passed(self) -> bool:
        return self.ng == 0

    def render(self) -> str:
        head = (
            f"자산 {self.total}개 · 의미 적힘 {self.meaningful} · "
            f"아직 {self.unmeaning} · NG {self.ng}"
        )
        if not self.findings:
            return head + "\nOK"
        body = "\n".join(finding.render() for finding in self.findings)
        return head + "\n" + body


def _check_vocabulary(assets: Iterable[Asset], vocab: Vocab) -> list[Finding]:
    findings: list[Finding] = []
    for name in vocab.missing_categories():
        findings.append(Finding("①어휘", name, "어휘 사전에 이 갈래가 비어 있습니다"))
    for asset in assets:
        for category, value in (
            ("scope", asset.scope.value),
            ("locus", asset.locus.value),
            ("kind", asset.kind.value),
        ):
            if vocab.unknown_value(category, value):
                findings.append(
                    Finding("①어휘", asset.asset_id, f"{category}={value} 가 사전에 없습니다")
                )
        if asset.rule.cls != UNCLASSIFIED and vocab.unknown_value("class", asset.rule.cls):
            findings.append(
                Finding("①어휘", asset.asset_id, f"class={asset.rule.cls} 가 사전에 없습니다")
            )
        sensitivity = asset.human.sensitivity
        if sensitivity and vocab.unknown_value("sensitivity", sensitivity):
            findings.append(
                Finding("①어휘", asset.asset_id, f"sensitivity={sensitivity} 가 사전에 없습니다")
            )
        chosen = asset.human.affiliation.strip()
        if chosen and (chosen not in AFFILIATIONS or vocab.unknown_value("소속", f"소속_{chosen}")):
            findings.append(Finding("①어휘", asset.asset_id, f"소속={chosen} 가 사전에 없습니다"))
        author = asset.human.authored_by.strip()
        if author and (author not in AUTHORS or vocab.unknown_value("적은이", f"적은이_{author}")):
            findings.append(Finding("①어휘", asset.asset_id, f"적은이={author} 가 사전에 없습니다"))
    return findings


def _check_confusable(vocab: Vocab) -> list[Finding]:
    return [
        Finding("②짝", name, f"{other!r}를 짝으로 적었는데 반대쪽에는 없습니다")
        for name, other in vocab.one_sided_pairs()
    ]


def _check_negative(vocab: Vocab) -> list[Finding]:
    return [
        Finding("③정의", name, "「무엇이 아닌가」가 비어 있습니다")
        for name in vocab.missing_negative()
    ]


def human_boundary(existing: Sequence[Asset], scanned: Sequence[Asset]) -> list[Finding]:
    """④ 기계가 사람 라벨을 만들지도, 바꾸지도 않는지.

    `s9k_decision_boundary.py`가 가이드 입력을 전부 비우고 시트를 다시 만들어 H·R 열이 한
    글자도 안 바뀌는지 대조하는 것과 같은 자리다. 두 가지를 본다:

    ④-a **스캔 결과에 사람 라벨이 실려 있는가.** 스캐너는 R만 만들어야 한다. 여기가 실제로
         잡는 쪽이다 — 스캐너에 `human=`을 채우는 줄이 하나 들어오면 바로 걸린다.
    ④-b **겹친 뒤 사람 라벨이 그대로인가.** 지금 `merge()`는 언제나 기존 `human`을 가져오므로
         이 대조는 통과하게 돼 있다. 그래도 남겨 두는 이유는 **병합기가 바뀌는 날을 위한
         것**이다 — 오늘 참인 것을 내일도 참이게 붙잡아 두는 것이 이 검사의 일이다.

    ④-b가 스스로는 아무것도 발견하지 못한다는 사실을 여기 적어 둔다. 검사가 무엇을 잡고
    무엇을 못 잡는지 적지 않으면, 통과했다는 사실이 실제보다 많은 것을 뜻하게 된다.
    """
    findings: list[Finding] = []
    for asset in scanned:
        if not asset.human.is_empty():
            findings.append(
                Finding("④경계", asset.asset_id, "스캔이 사람 라벨을 실어 왔습니다 (R만 만들어야 합니다)")
            )
    before = human_blocks(existing)
    after = human_blocks(merge(existing, scanned, with_guide=True))
    for asset_id, value in sorted(before.items()):
        if after.get(asset_id) != value:
            findings.append(Finding("④경계", asset_id, "겹친 뒤 사람 라벨이 바뀌었습니다"))
    return findings


def _check_provenance(assets: Iterable[Asset]) -> list[Finding]:
    """④-c 사람 라벨에 **누가 적었나**가 붙어 있는가 (2026-09-26).

    H 블록 대부분은 세션이 근거를 달아 옮겨 적은 것이다. 적은이가 비면 「사람 판단」과
    「옮겨 적기」가 한 칸에 섞여, 원칙 ①이 이름만 남는다. 의미가 있는데 적은이가 빈 줄을 잡는다.
    값이 사전에 있는지는 ①이 본다.

    이 검사가 **못 잡는 것**도 적어 둔다 — 세션이 적은이를 「사람」이라고 **거짓으로** 적는 것.
    그 통로는 두 곳을 막아 좁혔다: 씨앗 도구는 「세션」만 쓰고(`seed_asset_meanings.py`),
    「사람」은 `tag confirm`만 쓴다. `tag confirm`을 세션이 부르지 않는 것은 CLAUDE.md 규칙이다.
    """
    return [
        Finding("④출처", asset.asset_id, "의미는 있는데 누가 적었는지(적은이)가 비어 있습니다")
        for asset in assets
        if asset.human.meaning.strip() and not asset.human.authored_by.strip()
    ]


def _check_coverage(assets: Sequence[Asset], tracked: Sequence[str] | None) -> list[Finding]:
    if tracked is None:
        return []
    known = {asset.path for asset in assets if asset.locus.value == "repo"}
    return [
        Finding("⑤누락", f"repo:{relative}", "git이 추적하는데 레지스트리에 없습니다")
        for relative in sorted(set(tracked) - known)
    ]


def _check_floor(total: int, unmeaning: int, floor: Floor | None) -> list[Finding]:
    if floor is None:
        return []
    findings: list[Finding] = []
    if total < floor.min_assets:
        findings.append(
            Finding("⑥기준선", "min_assets", f"{total} < {floor.min_assets} — 스캐너가 덜 찾았습니다")
        )
    if floor.max_unmeaning is not None and unmeaning > floor.max_unmeaning:
        findings.append(
            Finding("⑥기준선", "max_unmeaning", f"{unmeaning} > {floor.max_unmeaning} — 늘었습니다")
        )
    return findings


# 주인을 모르는 자료가 들어올 수 있는 자리 — 레포 밖에서 온 것들
_OUTSIDE = (Locus.EXTERNAL, Locus.DESK)


def _check_company(assets: Iterable[Asset]) -> list[Finding]:
    """⑦ 회사 것과 「기밀」은 원장에 없어야 하고, 주인 모를 바깥 자료는 민감도를 달고 와야 한다.

    이름을 찍지 않고 **개수만** 낸다 — 걸린 자산의 id가 곧 고객사 이름일 수 있다.
    """
    company = secret = unlabelled = 0
    for asset in assets:
        owner = affiliation_of(asset)
        if owner == "회사":
            company += 1
        if asset.human.sensitivity.strip() == "기밀":
            secret += 1
        if owner == "미정" and asset.locus in _OUTSIDE and not asset.human.sensitivity.strip():
            unlabelled += 1
    findings: list[Finding] = []
    if company:
        findings.append(Finding("⑦회사", "원장", f"회사 소속 자산이 {company}건 들어와 있습니다 — "
                                "회사 자료는 원장에 들이지 않고 ops/ledgers/scans/biz_counts.json에 개수만 둡니다"))
    if secret:
        findings.append(Finding("⑦회사", "원장", f"민감도 「기밀」 자산이 {secret}건 있습니다 — "
                                "기밀은 정의상 레포에 두지 않습니다"))
    if unlabelled:
        findings.append(Finding("⑦회사", "원장", f"주인을 모르는 바깥 자산 {unlabelled}건에 민감도가 없습니다 — "
                                "들일 때 사람이 민감도를 적습니다(promote --sensitivity)"))
    return findings


def verify(
    assets: Sequence[Asset],
    vocab: Vocab,
    *,
    tracked: Sequence[str] | None = None,
    scanned: Sequence[Asset] | None = None,
    floor: Floor | None = None,
) -> VerifyReport:
    """일곱 검사를 한 번에 돌린다. 하나라도 걸리면 NG가 쌓인다."""
    meaningful = sum(1 for asset in assets if asset.human.meaning.strip())
    total = len(assets)

    findings: list[Finding] = []
    findings.extend(_check_vocabulary(assets, vocab))
    findings.extend(_check_confusable(vocab))
    findings.extend(_check_negative(vocab))
    if scanned is not None:
        findings.extend(human_boundary(assets, scanned))
    findings.extend(_check_provenance(assets))
    findings.extend(_check_coverage(assets, tracked))
    findings.extend(_check_floor(total, total - meaningful, floor))
    findings.extend(_check_company(assets))

    return VerifyReport(total=total, meaningful=meaningful, findings=tuple(findings))
