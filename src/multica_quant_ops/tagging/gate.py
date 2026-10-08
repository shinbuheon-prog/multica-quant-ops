"""AI 게이트 — 자료를 **읽거나 내보내기 전에** 원장에 물어 허용 · 주의 · 차단을 낸다 (2026-09-26).

## 왜 필요한가

라벨은 붙었는데 AI 쪽이 그 라벨을 읽지 않았다. 검사 ⑦은 회사 자료가 **원장에 들어오는 것**만
막고, 세션이 파일을 **여는 것**은 막지 않는다. 핵심 가치 「맡길 수 있다」의 실행 지점이 비어
있었던 것이다. 이 모듈이 그 지점이고, `tagging.cli check`와 CLAUDE.md 규칙이 부른다.

## 판정 — 용도가 둘이다

민감도의 뜻이 그대로 판정이 된다(`tag_vocab.json`): 비공개는 「레포 안에만 둔다」, 공개는
「밖에 나가도 된다」, 기밀은 「레포에도 안 둔다」.

| 무엇 | 읽기(`read`) | 내보내기(`share` — 발행·메일·슬랙·팀 공유) |
|---|---|---|
| 이름에 차단 낱말 · 소속 회사 · 민감도 기밀 | 차단 | 차단 |
| 원장 밖(등록 안 됨) | 주의 — 무엇인지 모른다 | 주의 |
| 소속 미정 · 민감도 빈칸 | 주의 | 주의 |
| 개인 · 비공개 | 허용 | 주의 — 밖에 내기 전 사람 확인 |
| 개인 · 공개 | 허용 | 허용 |

폴더를 주면 그 아래 자산 전부를 보고 **가장 나쁜 판정**을 낸다.

## 기기 경로 (2026-10-08)

레포 밖 경로는 전에는 무조건 「원장 밖」이었다 — 기기 자산(`desk:`)을 들여도 경로로 물으면 못 찾아서
`desk:doc_lost` 같은 id로만 물을 수 있었다. 이제 경로의 **꼬리**를 기기 목록(`scans/desk.json`의 상대 경로)과
맞춰 본다. `…/AI투자시스템/06_데이터·대장/doc_lost.json`이든 윈도 경로 `C:…06_데이터·대장…doc_lost.json`이든
꼬리 `06_데이터·대장/doc_lost.json`이 목록에 있으면 그 파일이다. 가장 긴 꼬리가 먼저 이긴다.

기기는 고른 것만 들이므로(전수 등록이 아니다) **폴더는 조심한다** — 그 아래 목록 파일 중 하나라도
원장에 없으면 주의다. 레포 폴더처럼 「등록된 것만 보고 허용」하면 안 본 파일까지 허용하게 된다.

## 하지 않는 것

- 막지 않는다 — 판정만 낸다. 멈추는 것은 부르는 쪽(세션 규칙·스킬)의 일이다
- 내용을 읽지 않는다 — 원장과 이름만 본다
- 민감도를 추측하지 않는다. 지금 비공개 대부분은 기본값이라 `share`는 거의 다 「주의」가 된다 —
  그게 맞다. 사람이 `tag confirm --sensitivity 공개`로 정한 것만 밖으로 나간다
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from multica_quant_ops.tagging.models import Asset, affiliation_of

# 이름에 이 낱말이 들면 원장에 있든 없든 고객 자료로 보고 차단한다.
# tools/drive_scan_import.py 의 BLOCKED_WORDS · ops/scan-desk.ps1 의 $BlockedWords 와 **같은 목록**이다.
# 세 벌이라 tests/test_tagging_gate.py 가 셋을 맞댄다 — 한쪽만 고치면 CI가 빨개진다.
BLOCKED_WORDS: tuple[str, ...] = (
    "견적서",
    "이용내역서",
    "請求書",
    "請求",
    "계약서",
    "契約",
    "MTG",
    "미팅",
    "によるメモ",
    # 2026-09-26 사람답 2번 — 회사 영업 자료의 이름. 09-21 내보낸 drive.json에 이 셋이 든 묶음 4개
    # (파일 6개)가 들어와 있었다. 「회사 자료는 개수만」(09-23) 결정과 맞추려고 더한다(강화).
    "CMKR",
    "컨택 리스트",
    "온보딩 프로그램",
)

ALLOW, CAUTION, BLOCK = "허용", "주의", "차단"
LEVELS = (ALLOW, CAUTION, BLOCK)
PURPOSES = ("read", "share")


@dataclass(frozen=True)
class Verdict:
    target: str
    level: str
    reason: str
    assets: int = 0


def judge_asset(asset: Asset, purpose: str) -> tuple[str, str]:
    """원장에 있는 자산 하나의 판정과 이유."""
    affiliation = affiliation_of(asset)
    sensitivity = asset.human.sensitivity.strip()
    if affiliation == "회사":
        return BLOCK, "소속 회사 — 회사 자료는 개수만 둔다(검사 ⑦)"
    if sensitivity == "기밀":
        return BLOCK, "민감도 기밀 — 레포에도 원문을 두지 않는 것"
    if affiliation == "미정":
        return CAUTION, "소속 미정 — 회사 것인지 개인 것인지 사람이 가려야 한다"
    if not sensitivity:
        return CAUTION, "민감도 빈칸 — 사람이 정해야 한다"
    if purpose == "share" and sensitivity != "공개":
        return CAUTION, f"민감도 {sensitivity} — 밖으로 내기 전에 사람 확인(공개만 허용)"
    return ALLOW, f"소속 {affiliation} · 민감도 {sensitivity}"


def blocked_word(name: str) -> str:
    return next((word for word in BLOCKED_WORDS if word in name), "")


def _relative(target: str, root: Path) -> str:
    """절대 경로면 레포 기준으로 바꾼다. 레포 밖이면 그대로 둔다."""
    path = Path(target)
    if path.is_absolute():
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return target
    return path.as_posix().removeprefix("./")


_ASSET_ID = re.compile(r"^[a-z]+:(?![\\/])")  # repo:… · desk:… — 드라이브 문자(C:\ · C:/)는 아니다
_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")  # 윈도 절대 경로


def _desk_match(target: str, desk_files: Sequence[str]) -> str | None:
    """경로 꼬리 중 기기 목록에 파일이나 폴더로 있는 가장 긴 것. 없으면 None."""
    parts = [p for p in target.replace("\\", "/").split("/") if p]
    known = set(desk_files)
    for i in range(len(parts)):
        tail = "/".join(parts[i:])
        if tail in known or any(f.startswith(tail + "/") for f in known):
            return tail
    return None


def _judge_desk(target: str, tail: str, assets: Sequence[Asset], purpose: str,
                desk_files: Sequence[str]) -> Verdict:
    files = [tail] if tail in set(desk_files) else [f for f in desk_files if f.startswith(tail + "/")]
    owner = {m: a for a in assets if a.asset_id.startswith("desk:") for m in a.rule.members}
    loose = [f for f in files if f not in owner]
    if loose:
        head = "원장 밖" if len(files) == 1 else f"기기 폴더 아래 원장 밖 파일 {len(loose)}/{len(files)}개"
        return Verdict(target, CAUTION, f"{head} — 무엇인지 모르는 자료다. 사람에게 묻는다 (기기: {tail})")
    wanted = list({owner[f].asset_id: owner[f] for f in files}.values())
    level, reason = max((judge_asset(a, purpose) for a in wanted), key=lambda r: LEVELS.index(r[0]))
    if len(wanted) > 1:
        reason = f"자산 {len(wanted)}개 {'전부' if level == ALLOW else '중 가장 나쁜 것'} — {reason}"
    return Verdict(target, level, f"{reason} (기기: {wanted[0].asset_id if len(wanted) == 1 else tail})",
                   assets=len(wanted))


def judge(target: str, assets: Sequence[Asset], purpose: str, root: Path,
          desk_files: Sequence[str] = ()) -> Verdict:
    if purpose not in PURPOSES:
        raise ValueError(f"용도는 {PURPOSES} 중 하나입니다: {purpose}")
    word = blocked_word(target)
    if word:
        return Verdict(target, BLOCK, f"이름에 「{word}」 — 고객 자료로 보인다")

    if _ASSET_ID.match(target):  # 자산 id를 그대로 준 경우 (repo:… · drive:… · desk:…)
        wanted = [a for a in assets if a.asset_id == target]
        prefix = ""
    else:
        rel = _relative(target, root).rstrip("/")
        by_path = {a.asset_id.split(":", 1)[1]: a for a in assets if a.asset_id.startswith("repo:")}
        exact = by_path.get(rel)
        wanted = [exact] if exact else [a for p, a in by_path.items() if p.startswith(rel + "/")]
        prefix = rel

    # 레포 밖 절대 경로(리눅스 /… · 윈도 C:\…)만 기기와 맞춘다. 레포 상대 경로가 원장에 없을 때 기기 뿌리의
    # 같은 이름 파일(README.md 등)로 잘못 넘어가지 않게 한다.
    outside = prefix.startswith(("/", "..")) or bool(_DRIVE.match(target))
    if not wanted and desk_files and outside:
        tail = _desk_match(target, desk_files)
        if tail:
            return _judge_desk(target, tail, assets, purpose, desk_files)

    if not wanted:
        where = f" (레포 밖: {prefix})" if prefix.startswith(("/", "..")) else ""
        return Verdict(target, CAUTION, f"원장 밖 — 무엇인지 모르는 자료다. 사람에게 묻는다{where}")

    level, reason = max((judge_asset(a, purpose) for a in wanted), key=lambda r: LEVELS.index(r[0]))
    if len(wanted) > 1:
        head = "전부" if level == ALLOW else "중 가장 나쁜 것"
        reason = f"자산 {len(wanted)}개 {head} — {reason}"
    return Verdict(target, level, reason, assets=len(wanted))


def judge_all(targets: Iterable[str], assets: Sequence[Asset], purpose: str, root: Path,
              desk_files: Sequence[str] = ()) -> list[Verdict]:
    return [judge(t, assets, purpose, root, desk_files) for t in targets]


def exit_code(verdicts: Sequence[Verdict]) -> int:
    """0 전부 허용 · 1 주의가 있다 · 2 차단이 있다 — 부르는 쪽이 종료코드만 보고 멈출 수 있게."""
    worst = max((LEVELS.index(v.level) for v in verdicts), default=0)
    return worst
