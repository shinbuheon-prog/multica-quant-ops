"""검사 — 라벨이 조용히 낡거나 섞이는 것을 막는다.

여섯 가지를 본다. ④가 이 설계의 핵심이다.

| 검사 | 무엇을 막나 |
|---|---|
| ① 어휘 미선언 | `tag_vocab.json`에 없는 값이 라벨에 들어오는 것 |
| ② 헷갈리는 짝 한쪽만 선언 | 반대쪽에서 볼 때 안 보이는 충돌 (terms.json 규칙 ②) |
| ③ 「무엇이 아닌가」 누락 | 정의가 반쪽인 어휘 (terms.json 규칙 ④) |
| ④ G→H 오염 | 가이드가 사람 판단을 갈아 끼우는 것 |
| ⑤ 레지스트리 누락 | git이 추적하는데 라벨이 없는 파일 |
| ⑥ 기준선 하회 | 어제보다 나빠졌는데 아무도 모르는 것 |

기준선(⑥)은 `ops/verify_floor.json`과 같은 방식이다 — 「0이어야 한다」를 요구하지 않는다.
참이 될 때까지 기다리면 그 사이의 되돌아감을 아무도 못 잡기 때문이다.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from multica_quant_ops.tagging.models import UNCLASSIFIED, Asset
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


def verify(
    assets: Sequence[Asset],
    vocab: Vocab,
    *,
    tracked: Sequence[str] | None = None,
    scanned: Sequence[Asset] | None = None,
    floor: Floor | None = None,
) -> VerifyReport:
    """여섯 검사를 한 번에 돌린다. 하나라도 걸리면 NG가 쌓인다."""
    meaningful = sum(1 for asset in assets if asset.human.meaning.strip())
    total = len(assets)

    findings: list[Finding] = []
    findings.extend(_check_vocabulary(assets, vocab))
    findings.extend(_check_confusable(vocab))
    findings.extend(_check_negative(vocab))
    if scanned is not None:
        findings.extend(human_boundary(assets, scanned))
    findings.extend(_check_coverage(assets, tracked))
    findings.extend(_check_floor(total, total - meaningful, floor))

    return VerifyReport(total=total, meaningful=meaningful, findings=tuple(findings))
