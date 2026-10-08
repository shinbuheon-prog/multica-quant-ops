"""자산 라벨 명령줄.

`ledger_backup.py`의 자세를 따른다 — **기본은 점검이고, 쓰는 것은 명시할 때만이다.**
`scan`은 `--write` 없이는 파일을 건드리지 않고, 무엇이 달라지는지만 센다.
"""

import argparse
import json
import fnmatch
import sys
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from multica_quant_ops.tagging import admission, gate, share_page, stats
from multica_quant_ops.tagging.models import Asset, GuideLabels, Locus, Scope
from multica_quant_ops.tagging.registry import (
    carry_forward,
    load_registry,
    merge,
    save_registry,
)
from multica_quant_ops.tagging.scanners.base import ScannerNotReady
from multica_quant_ops.tagging.scanners.imported import assets_from_scan, group, load_scan
from multica_quant_ops.tagging.scanners.manifest import scan_manifest
from multica_quant_ops.tagging.scanners.repo import git_tracked_files, scan_repo
from multica_quant_ops.tagging.verify import Floor, VerifyReport, verify
from multica_quant_ops.tagging.vocab import Vocab, VocabError, load_vocab

LOCAL_TZ = ZoneInfo("Asia/Seoul")

REGISTRY = Path("ops/ledgers/assets.jsonl")
VOCAB = Path("ops/ledgers/tag_vocab.json")
FLOOR = Path("ops/tag_floor.json")

# 바깥 로커스는 `scan`이 **통째로 쓰지 않는다.** 전수 등록은 함정이라서다 —
# Gmail 스레드 3,047개를 그대로 넣으면 원장이 제2의 받은편지함이 되고, 매 실행 diff가 난다.
# 대조는 전수로 하되 등록은 고른 것만 한다. 그 자리가 `outside`다.
_STUB_LOCI = {
    "desk": "기기 자산은 `outside --source desk`로 봅니다 (scan은 레포만 씁니다).",
    "stream": "Drive 자산은 `outside --source drive`로 봅니다 (scan은 레포만 씁니다).",
    "biz": "영업 자산은 `outside --source biz`로 봅니다 (scan은 레포만 씁니다).",
}

# 바깥 입력원 → (내보낸 파일, 자산 id 앞가지, 로커스, 스코프).
_SOURCES = {
    "drive": ("ops/ledgers/scans/drive.json", "drive", "EXTERNAL", "UNKNOWN"),
    "desk": ("ops/ledgers/scans/desk.json", "desk", "DESK", "DESK"),
    "biz": ("ops/ledgers/scans/biz.json", "biz", "EXTERNAL", "BIZ"),
}


def _load_vocab(root: Path, path: Path) -> Vocab:
    return load_vocab(root / path)


def _scan(root: Path, locus: str, measured_on: str | None) -> list[Asset]:
    """레포 로커스는 입력원이 둘이다 — 추적 파일과, 이미 사라진 MANIFEST 이름.

    둘을 한 스캔으로 묶는 이유: 따로 돌리면 한쪽만 쓴 원장이 나오고, 그러면 병합기가
    반대쪽 자산을 「지금 없음」으로 표시해 버린다.
    """
    if locus in _STUB_LOCI:
        raise ScannerNotReady(_STUB_LOCI[locus])
    tracked = scan_repo(root, measured_on=measured_on)
    lost = scan_manifest(
        root,
        known_basenames=[Path(asset.path).name for asset in tracked],
        measured_on=measured_on,
    )
    return tracked + lost


def _changed_assets(existing: Sequence[Asset], merged: Sequence[Asset]) -> list[tuple[str, str]]:
    """무엇이 왜 달라지는지 한 줄로. 「달라집니다」만으로는 점검이 안 된다."""
    old = {asset.asset_id: asset for asset in existing}
    out: list[tuple[str, str]] = []
    for asset in merged:
        was = old.get(asset.asset_id)
        if was is None:
            out.append((asset.asset_id, "새 자산"))
            continue
        if was == asset:
            continue
        reasons: list[str] = []
        if was.rule.sha256 != asset.rule.sha256:
            reasons.append(f"지문 {was.rule.sha256[:8] or '(없음)'} → {asset.rule.sha256[:8] or '(없음)'}")
        if was.rule.size != asset.rule.size:
            reasons.append(f"크기 {was.rule.size} → {asset.rule.size}")
        if was.rule.cls != asset.rule.cls:
            reasons.append(f"분류 {was.rule.cls} → {asset.rule.cls}")
        if was.rule.tracked != asset.rule.tracked:
            reasons.append("추적됨 → 없음" if was.rule.tracked else "없음 → 추적됨")
        if was.rule.producers != asset.rule.producers:
            reasons.append("만드는 층이 바뀜")
        if was.rule.consumers != asset.rule.consumers:
            reasons.append("읽는 층이 바뀜")
        if not reasons and was.rule.measured_on != asset.rule.measured_on:
            reasons.append(f"잰날 {was.rule.measured_on} → {asset.rule.measured_on}")
        out.append((asset.asset_id, " · ".join(reasons) or "내용이 달라짐"))
    for asset_id in sorted(set(old) - {a.asset_id for a in merged}):
        out.append((asset_id, "레지스트리에만 있음"))
    return out


def cmd_scan(args: argparse.Namespace) -> int:
    root: Path = args.root
    registry_path = root / args.registry
    try:
        scanned = _scan(root, args.locus, args.measured_on)
    except ScannerNotReady as exc:
        print(f"아직 없습니다: {exc}", file=sys.stderr)
        return 2

    existing = load_registry(registry_path)
    scanned = carry_forward(scanned, existing)
    merged = merge(existing, scanned, with_guide=args.with_guide)

    added = len({a.asset_id for a in merged} - {a.asset_id for a in existing})
    gone = sum(1 for a in merged if not a.rule.tracked)
    print(f"자산 {len(merged)}개 · 새로 {added} · 지금 없음 {gone}")

    if not args.write:
        changed = _changed_assets(existing, merged)
        if not changed:
            print("쓰지 않았습니다 — 레지스트리는 같습니다.")
            return 0
        # 「달라집니다」만 말하고 끝내면 사람이 다음에 물을 것은 「무엇이?」다.
        # 그걸 못 답하면 --write를 믿고 눌러야 하는데, 그건 점검이 아니다.
        print(f"쓰지 않았습니다 — 레지스트리와 다른 자산 {len(changed)}개:")
        for asset_id, why in changed[: args.limit]:
            print(f"   {asset_id}\n     {why}")
        if len(changed) > args.limit:
            print(f"   … 외 {len(changed) - args.limit}개 (--limit 로 더 봅니다)")
        print("반영하려면 --write")
        return 0

    save_registry(registry_path, merged)
    print(f"{registry_path}에 썼습니다. ※ 커밋은 사람이 합니다")
    return 0


def _run_verify(root: Path, registry: Path, vocab_path: Path, floor_rel: Path,
                locus: str = "repo", measured_on: str | None = None) -> VerifyReport:
    vocab = _load_vocab(root, vocab_path)
    assets = load_registry(root / registry)
    floor_path = root / floor_rel
    floor = Floor.load(floor_path) if floor_path.exists() else None

    tracked: list[str] | None = None
    scanned: list[Asset] | None = None
    if locus == "repo":
        try:
            tracked = git_tracked_files(root)
            scanned = _scan(root, locus, measured_on)
        except Exception as exc:  # noqa: BLE001 - git이 없는 환경에서도 검사는 돌아야 한다
            print(f"참고: 레포를 다시 훑지 못해 검사 ④⑤를 건너뜁니다 ({exc})", file=sys.stderr)
    return verify(assets, vocab, tracked=tracked, scanned=scanned, floor=floor)


def cmd_verify(args: argparse.Namespace) -> int:
    try:
        report = _run_verify(args.root, args.registry, args.vocab, args.floor, args.locus, args.measured_on)
    except VocabError as exc:
        print(f"어휘 사전 결함: {exc}", file=sys.stderr)
        return 1
    print(report.render())
    return 0 if report.passed else 1


def cmd_stats(args: argparse.Namespace) -> int:
    """원장을 개수와 분포로만 센다 — 페이지·디스코드·가이드의 숫자가 여기서 나온다."""
    assets = load_registry(args.root / args.registry)
    result = stats.compute(args.root, assets, measured_on=args.measured_on)
    if args.digest:
        verify_ng: int | None = None
        if args.with_verify:
            try:
                verify_ng = len(_run_verify(args.root, args.registry, args.vocab, FLOOR).findings)
            except VocabError:
                verify_ng = 1
        page_stale = page_ng = None
        if args.page:
            ng, stale, _count = share_page.check((args.root / args.page).read_text(encoding="utf-8"),
                                                 stats.flatten(result))
            page_stale, page_ng = len(stale), len(ng)
        print(stats.digest(result, verify_ng=verify_ng, page_stale=page_stale, page_ng=page_ng))
    elif args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(stats.render(result))
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    assets = load_registry(args.root / args.registry)
    matched = [a for a in assets if fnmatch.fnmatch(a.asset_id, args.pattern)]
    if not matched:
        print(f"맞는 자산이 없습니다: {args.pattern}", file=sys.stderr)
        return 1
    for asset in matched[: args.limit]:
        print(f"── {asset.asset_id}")
        print(f"   스코프 {asset.scope.value} · 자리 {asset.locus.value} · 형식 {asset.kind.value}")
        rule = asset.rule
        print(f"   [R] 분류 {rule.cls} · 만드는 층 {len(rule.producers)} · 읽는 층 {len(rule.consumers)}")
        if rule.basename_ambiguous:
            print("   [R] ⚠ 홑이름이 여러 경로에 걸립니다 — 계보를 그대로 믿지 마십시오")
        if not rule.tracked:
            print("   [R] ⚠ 지금 레포에 없습니다")
        human = asset.human
        print(f"   [H] 의미 {human.meaning or '(아직 없음)'}")
        if human.not_:
            print(f"   [H] 아닌 것 {human.not_}")
        if human.evidence:
            # 근거를 같이 내지 않으면 「이 의미가 맞나」를 확인할 길이 없다.
            print(f"   [H] 근거 {human.evidence}")
        if human.meaning:
            who = {"세션": "세션이 옮겨 적음 — 사람 확인 전", "사람": "사람"}.get(
                human.authored_by, "(적은이 없음 — 검사 ④가 잡는다)"
            )
            print(f"   [H] 적은이 {who} · 적은 날 {human.authored_on or '—'}"
                  f" · 소유자 {human.owner or '—'} · 민감도 {human.sensitivity or '—'}")
        guide = asset.guide
        if NO_DESCRIPTION in guide.topics:
            print(f"   [G] 설명없음 — {guide.summary}")
            if guide.not_:
                print(f"   [G] 조사한 것 {guide.not_}")
        elif guide.summary:
            print(f"   [G] 제안 {guide.summary} (판정 근거로 쓰지 마십시오)")
            if guide.not_:
                print(f"   [G] 제안한 아닌것 {guide.not_}")
    if len(matched) > args.limit:
        print(f"… 외 {len(matched) - args.limit}개")
    return 0


def cmd_pending(args: argparse.Namespace) -> int:
    """지금 사람이 답해야 할 것만 추린다.

    기기에서 가장 자주 묻는 질문이 「내가 답해야 할 게 뭐냐」다. 두 부류를 가른다 —
    올릴 수 있는 제안(G)과, 레포가 답하지 못해 사람만 아는 것(설명없음).
    섞어 내면 「promote 하면 되는 것」과 「기억을 꺼내야 하는 것」이 한 덩어리로 보인다.
    """
    assets = load_registry(args.root / args.registry)
    proposals = [a for a in assets if _is_proposal(a) and not a.human.meaning.strip()]
    surveyed = [
        a
        for a in assets
        if NO_DESCRIPTION in a.guide.topics and not a.human.meaning.strip()
    ]

    if not proposals and not surveyed:
        print("검토 대기 없음.")
        return 0

    if proposals:
        print(f"── 올릴 수 있는 제안 {len(proposals)}건 — 맞으면 promote 하십시오")
        for asset in proposals:
            print(f"   {asset.asset_id}")
            print(f"     → {asset.guide.summary}")
        print("\n   올리기:  multica-quant-ops-tag promote --all --yes")
        if surveyed:
            print()

    if surveyed:
        print(f"── 레포가 답하지 못하는 것 {len(surveyed)}건 — 원문을 아는 사람만 적을 수 있습니다")
        for asset in surveyed:
            print(f"   {asset.asset_id}")
            if asset.guide.not_:
                print(f"     조사한 것: {asset.guide.not_}")
        # 질문지는 답이 끝나면 지운다(낡은 포인터가 되므로). 2026-09-26 마지막 셋을 닫고 지웠다 — 새로 생기면 다시 만든다.
        print("\n   단서와 질문:  docs/TAG_QUESTIONS.md (없으면 새로 만들어 단서·추정·질문을 적는다)")

    return 0


def cmd_outside(args: argparse.Namespace) -> int:
    """바깥에 쌓인 것과 원장 사이의 **차를 낸다.**

    레포에는 커밋이라는 길목이 있어 「새 파일을 만들고 라벨을 안 붙이면 CI가 잡는」다.
    Drive·기기·메일에는 그 길목이 없다 — 복사본은 누구의 승인도 받지 않는다. 그래서
    길목 대신 **정기 대조**를 놓고, 그 차를 일감으로 삼는다.

    기본은 세기만 한다. 등록은 `--admit`으로 고른 것만 — **선별 후 등록**이다.
    """
    scan_rel, prefix, locus_name, scope_name = _SOURCES[args.source]
    path = args.root / scan_rel
    try:
        files = load_scan(path)
    except ScannerNotReady as exc:
        print(f"아직 없습니다: {exc}")
        return 0

    measured_on = args.measured_on or datetime.now(UTC).strftime("%Y-%m-%d")
    candidates = assets_from_scan(
        files,
        prefix=prefix,
        measured_on=measured_on,
        locus=Locus[locus_name],
        scope=Scope[scope_name],
    )
    buckets = group(files)
    registry = load_registry(args.root / args.registry)
    known = {asset.asset_id for asset in registry}

    multi = [a for a in candidates if len(a.rule.members) > 1]
    swallowed = sum(len(a.rule.members) for a in multi)
    machine_made = sum(
        1 for r in files if r.get("modified") and r.get("modified") == r.get("created")
    )
    at_root = sum(1 for r in files if str(r.get("parent", "")) == "root")
    admitted = [a for a in candidates if a.asset_id in known]

    print(f"── {args.source}  ·  잰날 {measured_on}")
    print(f"   파일 {len(files)}  →  묶음 {len(candidates)}")
    print(f"   여러 벌인 묶음 {len(multi)}  (파일 {swallowed}개를 삼켰습니다)")
    print(f"   기계가 만든 사본 {machine_made}  ·  뿌리에 그대로 {at_root}")
    print(f"   원장에 등록됨 {len(admitted)}  ·  아직 아님 {len(candidates) - len(admitted)}")

    todo = [a for a in candidates if a.asset_id not in known]
    todo.sort(key=lambda a: (-len(a.rule.members), a.asset_id))

    if args.propose:
        out = args.root / args.propose
        carry: dict[str, dict[str, object]] = {}
        if out.exists():
            carry = {str(r["id"]): r for r in admission.load(out)}
        payload = admission.bake(todo, buckets, carry=carry)
        admission.save(out, payload)
        answered = sum(1 for r in payload["묶음"] if r["들인다"] is not None)
        print(f"\n── 제안을 구웠습니다: {args.propose}  ·  묶음 {len(payload['묶음'])}")
        print(f"   이미 답한 줄 {answered}  ·  아직 {len(payload['묶음']) - answered}")
        print("   `들인다`를 true/false로 바꾸고 `왜`를 적은 뒤:")
        print(f"     multica-quant-ops-tag outside --source {args.source} "
              f"--admit-from {args.propose} --write")
        return 0

    if args.admit_from:
        try:
            rows = admission.load(args.root / args.admit_from)
            want = admission.chosen(rows)
        except admission.ProposalFormatError as exc:
            print(f"제안 파일 결함: {exc}", file=sys.stderr)
            return 1
        except admission.AdmissionPending as exc:
            print(f"\n거부합니다 — {exc}", file=sys.stderr)
            print("   반쯤 고른 채로 들이면 「안 고른 것」과 「안 들이기로 한 것」이"
                  " 한 덩어리가 됩니다.", file=sys.stderr)
            print(f"   남은 줄을 채우십시오:  {args.admit_from}", file=sys.stderr)
            return 1
        picked = [a for a in todo if a.asset_id in want]
        stale = sorted(want - {a.asset_id for a in picked})
        if stale:
            print(f"\n   ※ 이미 원장에 있거나 스캔에 없어 건너뛴 것 {len(stale)}")
            for asset_id in stale[:5]:
                print(f"      {asset_id}")
    elif args.admit:
        picked = [a for a in todo if fnmatch.fnmatch(a.asset_id, args.admit)]
    elif args.admit_top:
        picked = todo[: args.admit_top]
    else:
        picked = []

    if not picked:
        shown = todo[: args.limit]
        if shown:
            print(f"\n── 아직 이름 안 붙은 것 (많은 벌 순, {len(shown)}/{len(todo)})")
            for asset in shown:
                rows = buckets[asset.asset_id.split(":", 1)[1]]
                newest = rows[0]
                mark = " ★폴더가 갈림" if asset.rule.basename_ambiguous else ""
                print(f"   {len(asset.rule.members):3d}벌  {asset.asset_id}{mark}")
                print(f"         최신 {str(newest.get('modified'))[:16]} · {newest.get('bytes')}바이트")
        print("\n   고르기:  multica-quant-ops-tag outside --source "
              f"{args.source} --propose ops/ledgers/scans/{args.source}.등록제안.json")
        print("   (기계의 기준으로 바로 들이려면 --admit-top 5 --write — "
              "무엇을 들일지 아는 사람만 쓰십시오)")
        return 0

    merged = merge(registry, picked)
    print(f"\n── 들일 것 {len(picked)}건")
    for asset in picked:
        print(f"   {asset.asset_id}  ({len(asset.rule.members)}벌)")
    if not args.write:
        print("\n   (--write 를 주면 실제로 씁니다. 지금은 아무것도 쓰지 않았습니다)")
        return 0
    save_registry(args.root / args.registry, merged)
    print(f"\n   {args.registry} 에 썼습니다 — 자산 {len(merged)}개")
    # 들인 자산은 의미가 비어 있으니 무명이 그만큼 는다. 기준선은 **사람이** 올린다 —
    # ops/tag_floor.json이 「올린 이유를 분명히 남긴다」를 스스로 관례로 적어 두었다.
    # 여기서 조용히 올리면 그 관례가 죽는다. 얼마나 드는지만 말하고 손은 대지 않는다.
    print(
        f"\n   ※ 무명이 {len(picked)} 늘었습니다. `verify`가 기준선에서 걸리면 "
        "ops/tag_floor.json의 max_unmeaning을 사람이 올리고 이유를 적으십시오"
    )
    print(f"   의미를 먼저 적으면 올릴 필요가 없습니다:  …tag show '{prefix}:*'")
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    try:
        vocab = _load_vocab(args.root, args.vocab)
    except VocabError as exc:
        print(f"어휘 사전 결함: {exc}", file=sys.stderr)
        return 1
    term = vocab.get(args.term)
    if term is None:
        near = sorted(name for name in vocab.terms if args.term in name)
        print(f"사전에 없습니다: {args.term}", file=sys.stderr)
        if near:
            print(f"혹시 이것입니까: {', '.join(near)}", file=sys.stderr)
        return 1
    print(f"── {term.name}  ({term.category})")
    print(f"   무엇인가   {term.definition}")
    print(f"   무엇이 아닌가 {term.negative}")
    print(f"   소유자     {term.owner}")
    print(f"   출처       {args.vocab}")
    if term.where:
        print(f"   어디       {', '.join(term.where)}")
    if term.confusable:
        print(f"   헷갈리는 짝 {', '.join(term.confusable)}")
    return 0


# 「설명없음」은 제안이 아니라 조사 결과다 — 승격 대상에서 뺀다.
NO_DESCRIPTION = "설명없음"


def _is_proposal(asset: Asset) -> bool:
    """올릴 만한 제안인가. 「설명없음」 표시는 제안이 아니다.

    「레포 어디에도 설명이 없다」를 `human.meaning`으로 올리면, 의미를 적은 것처럼
    보이면서 실제로는 아무것도 안 적은 자산이 118개 속에 섞인다. 진도 숫자가 거짓말을 한다.
    """
    return bool(asset.guide.summary.strip()) and NO_DESCRIPTION not in asset.guide.topics


def cmd_promote(args: argparse.Namespace) -> int:
    """G 제안을 사람이 확인해 H로 올린다.

    기계는 제안까지만 만든다. 이 명령은 **사람이 부를 때만** 돌고, 그 호출이 곧 승인이다 —
    그래서 승격된 H의 `evidence`에 「가이드에서 승격」과 날짜를 박아, 나중에 이 값이
    어디서 왔는지 원장만 보고도 알 수 있게 한다.
    """
    root: Path = args.root
    registry_path = root / args.registry
    assets = load_registry(registry_path)

    if args.all:
        targets = [
            a
            for a in assets
            if _is_proposal(a) and not a.human.meaning.strip()
        ]
    else:
        targets = [a for a in assets if a.asset_id == args.asset_id]
        if not targets:
            print(f"그런 자산이 없습니다: {args.asset_id}", file=sys.stderr)
            return 1
        if NO_DESCRIPTION in targets[0].guide.topics:
            print(
                f"{args.asset_id}: 「{NO_DESCRIPTION}」 표시는 올릴 제안이 아닙니다.\n"
                "  레포에 설명이 없다는 조사 결과일 뿐이라, 원문을 아는 사람이 의미를 직접 적어야 합니다.",
                file=sys.stderr,
            )
            return 1
        if not targets[0].guide.summary.strip():
            print(f"{args.asset_id}: 올릴 제안이 없습니다", file=sys.stderr)
            return 1
        if targets[0].human.meaning.strip() and not args.force:
            print(f"{args.asset_id}: 사람이 이미 의미를 적었습니다. 덮으려면 --force",
                  file=sys.stderr)
            return 1

    if not targets:
        print("올릴 제안이 없습니다.")
        return 0

    for asset in targets:
        print(f"  {asset.asset_id}\n    → {asset.guide.summary}")
    if not args.yes:
        print(f"\n{len(targets)}건입니다. 올리려면 --yes를 붙이십시오.")
        return 0

    stamp = args.on or _today_local()
    chosen = {a.asset_id for a in targets}
    promoted: list[Asset] = []
    for asset in assets:
        if asset.asset_id not in chosen:
            promoted.append(asset)
            continue
        promoted.append(
            replace(
                asset,
                human=replace(
                    asset.human,
                    meaning=asset.guide.summary,
                    not_=asset.guide.not_ or asset.human.not_,
                    owner=args.owner or asset.human.owner,
                    sensitivity=args.sensitivity or asset.human.sensitivity,
                    evidence=f"가이드에서 승격 (검토 {stamp}, 제안자 {asset.guide.by or '불명'})",
                    authored_on=stamp,
                    authored_by="사람",  # 이 명령은 사람이 부를 때만 돈다 — 호출이 곧 확인이다
                ),
                # 승격한 제안은 비운다 — 남겨 두면 다음에도 검토 대상으로 보인다.
                guide=GuideLabels(),
            )
        )
    save_registry(registry_path, promoted)
    print(f"\n{len(targets)}건을 H로 올렸습니다. ※ 커밋은 사람이 합니다")
    return 0


def _today_local() -> str:
    """오늘 — 서울 기준. 9ae 루틴 캘린더·출처 되채우기와 같은 시간대다(2026-09-24 날짜 경계 사고)."""
    return datetime.now(LOCAL_TZ).date().isoformat()


def cmd_confirm(args: argparse.Namespace) -> int:
    """세션이 옮겨 적은 H를 사람이 읽고 **맞다고 확인**한다 — 적은이를 「사람」으로 (2026-09-26).

    H 블록 대부분은 세션이 근거를 달아 옮겨 적은 것이다(적은이 「세션」). 사람이 그 문장을 읽고
    맞다고 하면 적은이가 「사람」이 되고, 그때부터 사람 판단으로 믿는다.

    ★ 세션은 이 명령을 부르지 않는다(CLAUDE.md). 부르는 것 자체가 「사람이 읽었다」는 뜻이라,
      세션이 부르면 기계가 사람 판단을 자칭하게 된다 — 검사 ④가 막으려는 바로 그것이다.
      그래서 `--yes` 없이는 목록만 보이고 아무것도 쓰지 않는다.
    """
    root: Path = args.root
    registry_path = root / args.registry
    assets = load_registry(registry_path)
    targets = [
        a for a in assets
        if fnmatch.fnmatch(a.asset_id, args.pattern) and a.human.meaning.strip()
        and a.human.authored_by != "사람"
    ]
    if not targets:
        print(f"확인할 것이 없습니다: {args.pattern} (의미가 없거나 이미 사람이 확인했습니다)")
        return 0
    for asset in targets[: args.limit]:
        print(f"  {asset.asset_id}\n    의미   {asset.human.meaning}\n    아닌것 {asset.human.not_ or '—'}"
              f"\n    근거   {asset.human.evidence or '—'}")
    if len(targets) > args.limit:
        print(f"  … 외 {len(targets) - args.limit}건")
    if not args.yes:
        print(f"\n{len(targets)}건입니다. **읽어 보고** 맞으면 --yes를 붙이십시오. 틀린 것은 씨앗을 고칩니다.")
        return 0
    if args.sensitivity and args.sensitivity not in ("공개", "비공개", "기밀"):
        print(f"민감도는 공개·비공개·기밀 중 하나입니다: {args.sensitivity}", file=sys.stderr)
        return 1
    stamp = args.on or _today_local()
    chosen = {a.asset_id for a in targets}
    confirmed = [
        replace(
            a,
            human=replace(
                a.human,
                authored_by="사람",
                authored_on=stamp,
                sensitivity=args.sensitivity or a.human.sensitivity,
                evidence=(a.human.evidence + f" · 사람 확인 {stamp}").strip(" ·"),
            ),
        )
        if a.asset_id in chosen else a
        for a in assets
    ]
    save_registry(registry_path, confirmed)
    print(f"\n{len(targets)}건을 사람이 확인한 것으로 적었습니다. ※ 커밋은 사람이 합니다")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    """AI 게이트 — 읽거나 내보내기 전에 원장에 묻는다. 종료코드 0 허용 · 1 주의 · 2 차단."""
    assets = load_registry(args.root / args.registry)
    try:  # 기기 경로를 꼬리로 맞추려면 기기 목록이 있어야 한다 — 없으면 예전처럼 레포만 본다
        desk_files = [str(r["id"]) for r in load_scan(args.root / "ops/ledgers/scans/desk.json")]
    except ScannerNotReady:
        desk_files = []
    verdicts = gate.judge_all(args.targets, assets, args.purpose, args.root, desk_files)
    if args.json:
        print(json.dumps([v.__dict__ for v in verdicts], ensure_ascii=False, indent=1))
    else:
        label = {"read": "읽기", "share": "내보내기"}[args.purpose]
        for v in verdicts:
            print(f"  {v.level}  {v.target} — {v.reason}")
        counts = {level: sum(1 for v in verdicts if v.level == level) for level in gate.LEVELS}
        print(f"{label}: " + " · ".join(f"{k} {n}" for k, n in counts.items()))
        if counts[gate.BLOCK]:
            print("  → 차단된 것은 읽지도 내보내지도 않는다.")
        elif counts[gate.CAUTION]:
            print("  → 주의인 것은 사람에게 묻고 나서 한다.")
    return gate.exit_code(verdicts)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="multica-quant-ops-tag",
        description="자산에 의미를 붙이고 구분하는 원장을 다룹니다.",
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="레포 뿌리 (기본: 현재 폴더)")
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--vocab", type=Path, default=VOCAB)
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="훑어서 R 블록을 다시 계산합니다 (기본은 쓰지 않습니다)")
    scan.add_argument("--locus", default="repo", choices=["repo", "desk", "stream", "biz"])
    scan.add_argument("--write", action="store_true", help="레지스트리에 실제로 씁니다")
    scan.add_argument("--with-guide", action="store_true", help="가이드 블록도 갱신합니다")
    scan.add_argument("--measured-on", default=None, help="날짜를 고정합니다 (재현성 시험용)")
    scan.add_argument("--limit", type=int, default=15, help="달라진 자산을 몇 개까지 보일지")
    scan.set_defaults(func=cmd_scan)

    check = sub.add_parser("verify", help="일곱 검사를 돌립니다")
    check.add_argument("--locus", default="repo")
    check.add_argument("--floor", type=Path, default=FLOOR)
    check.add_argument("--measured-on", default=None)
    check.set_defaults(func=cmd_verify)

    counted = sub.add_parser("stats", help="원장을 개수와 분포로만 셉니다 (이름은 내지 않습니다)")
    counted.add_argument("--json", action="store_true", help="JSON으로 냅니다")
    counted.add_argument("--measured-on", default=None, help="날짜를 고정합니다 (재현성 시험용)")
    counted.add_argument("--digest", action="store_true", help="아침 알림용 한 줄로 냅니다")
    counted.add_argument("--with-verify", action="store_true", help="--digest에 일곱 검사 NG 수를 싣습니다")
    counted.add_argument("--page", type=Path, default=None,
                         help="--digest에 공유 페이지 숫자 낡음을 싣습니다 (페이지 경로)")
    counted.set_defaults(func=cmd_stats)

    show = sub.add_parser("show", help="자산의 세 블록을 사람이 읽게 출력합니다")
    show.add_argument("pattern", help="자산 id 또는 glob (예: 'repo:ops/fundamentals/*')")
    show.add_argument("--limit", type=int, default=20)
    show.set_defaults(func=cmd_show)

    promote = sub.add_parser("promote", help="가이드 제안(G)을 사람 라벨(H)로 올립니다")
    promote.add_argument("asset_id", nargs="?", default="", help="자산 id (--all이면 생략)")
    promote.add_argument("--all", action="store_true", help="의미가 비어 있는 제안 전부")
    promote.add_argument("--yes", action="store_true", help="목록을 확인했고 올리겠다")
    promote.add_argument("--force", action="store_true", help="이미 적힌 H도 덮는다")
    promote.add_argument("--owner", default="", help="사람 라벨의 소유자")
    promote.add_argument("--sensitivity", default="", help="민감도")
    promote.add_argument("--on", default=None, help="검토일을 고정합니다 (시험용)")
    promote.set_defaults(func=cmd_promote)

    check = sub.add_parser("check", help="AI 게이트 — 읽거나 내보내기 전에 허용·주의·차단을 냅니다")
    check.add_argument("targets", nargs="+", help="경로(파일·폴더) 또는 자산 id")
    check.add_argument("--for", dest="purpose", default="read", choices=list(gate.PURPOSES),
                       help="read(읽기, 기본) · share(발행·메일·슬랙 등 밖으로 내보내기)")
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=cmd_check)

    confirm = sub.add_parser("confirm", help="세션이 옮겨 적은 의미를 사람이 확인합니다 (세션은 부르지 않는다)")
    confirm.add_argument("pattern", help="자산 id 또는 glob (예: 'repo:docs/*')")
    confirm.add_argument("--yes", action="store_true", help="읽어 봤고 맞다")
    confirm.add_argument("--sensitivity", default="", help="확인하면서 민감도도 정한다 — 공개·비공개·기밀")
    confirm.add_argument("--limit", type=int, default=20, help="몇 건까지 펼쳐 보일지")
    confirm.add_argument("--on", default=None, help="확인일을 고정합니다 (시험용)")
    confirm.set_defaults(func=cmd_confirm)

    pending = sub.add_parser("pending", help="지금 사람이 답해야 할 것만 봅니다")
    pending.set_defaults(func=cmd_pending)

    outside = sub.add_parser("outside", help="바깥(Drive·기기·영업)과 원장의 차를 냅니다")
    outside.add_argument("--source", default="drive", choices=sorted(_SOURCES))
    outside.add_argument("--limit", type=int, default=12, help="이름 안 붙은 것을 몇 개까지 보일지")
    outside.add_argument("--admit", default="", help="들일 자산 id 또는 glob")
    outside.add_argument("--admit-top", type=int, default=0, help="많은 벌 순으로 n개를 들입니다")
    outside.add_argument(
        "--propose", default="", help="등록 안 된 묶음으로 제안 파일을 굽습니다 (사람이 고릅니다)"
    )
    outside.add_argument(
        "--admit-from", default="", help="제안 파일에서 `들인다: true`인 것만 들입니다"
    )
    outside.add_argument("--write", action="store_true", help="레지스트리에 실제로 씁니다")
    outside.add_argument("--measured-on", default=None, help="날짜를 고정합니다 (재현성 시험용)")
    outside.set_defaults(func=cmd_outside)

    explain = sub.add_parser("explain", help="어휘 하나의 정의와 헷갈리는 짝을 봅니다")
    explain.add_argument("term")
    explain.set_defaults(func=cmd_explain)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = args.func(args)
    return int(result)


if __name__ == "__main__":
    raise SystemExit(main())
