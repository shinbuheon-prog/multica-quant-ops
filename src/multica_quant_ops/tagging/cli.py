"""자산 라벨 명령줄.

`ledger_backup.py`의 자세를 따른다 — **기본은 점검이고, 쓰는 것은 명시할 때만이다.**
`scan`은 `--write` 없이는 파일을 건드리지 않고, 무엇이 달라지는지만 센다.
"""

import argparse
import fnmatch
import sys
from collections.abc import Sequence
from pathlib import Path

from multica_quant_ops.tagging.models import Asset
from multica_quant_ops.tagging.registry import (
    carry_forward,
    dumps_registry,
    load_registry,
    merge,
    save_registry,
)
from multica_quant_ops.tagging.scanners.base import ScannerNotReady
from multica_quant_ops.tagging.scanners.repo import git_tracked_files, scan_repo
from multica_quant_ops.tagging.verify import Floor, verify
from multica_quant_ops.tagging.vocab import Vocab, VocabError, load_vocab

REGISTRY = Path("ops/ledgers/assets.jsonl")
VOCAB = Path("ops/ledgers/tag_vocab.json")
FLOOR = Path("ops/tag_floor.json")

_STUB_LOCI = {
    "desk": "기기 스캐너는 v2입니다 (scanners/desk.py의 머리글에 입력 형태가 적혀 있습니다).",
    "stream": "유입 스트림 스캐너는 v3입니다 (scanners/stream.py 참고).",
    "biz": "영업 데이터 스캐너는 v3입니다 (scanners/biz.py 참고).",
}


def _load_vocab(root: Path, path: Path) -> Vocab:
    return load_vocab(root / path)


def _scan(root: Path, locus: str, measured_on: str | None) -> list[Asset]:
    if locus in _STUB_LOCI:
        raise ScannerNotReady(_STUB_LOCI[locus])
    return scan_repo(root, measured_on=measured_on)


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

    before = dumps_registry(existing)
    after = dumps_registry(merged)
    added = len({a.asset_id for a in merged} - {a.asset_id for a in existing})
    gone = sum(1 for a in merged if not a.rule.tracked)
    print(f"자산 {len(merged)}개 · 새로 {added} · 지금 없음 {gone}")

    if not args.write:
        verb = "같습니다" if before == after else "달라집니다"
        print(f"쓰지 않았습니다 — 레지스트리는 {verb}. 반영하려면 --write")
        return 0

    save_registry(registry_path, merged)
    print(f"{registry_path}에 썼습니다. ※ 커밋은 사람이 합니다")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    root: Path = args.root
    try:
        vocab = _load_vocab(root, args.vocab)
    except VocabError as exc:
        print(f"어휘 사전 결함: {exc}", file=sys.stderr)
        return 1

    assets = load_registry(root / args.registry)
    floor_path = root / args.floor
    floor = Floor.load(floor_path) if floor_path.exists() else None

    tracked: list[str] | None = None
    scanned: list[Asset] | None = None
    if args.locus == "repo":
        try:
            tracked = git_tracked_files(root)
            scanned = scan_repo(root, files=tracked, measured_on=args.measured_on)
        except Exception as exc:  # noqa: BLE001 - git이 없는 환경에서도 검사는 돌아야 한다
            print(f"참고: 레포를 다시 훑지 못해 검사 ④⑤를 건너뜁니다 ({exc})", file=sys.stderr)

    report = verify(assets, vocab, tracked=tracked, scanned=scanned, floor=floor)
    print(report.render())
    return 0 if report.passed else 1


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
        if asset.guide.summary:
            print(f"   [G] 제안 {asset.guide.summary} (판정 근거로 쓰지 마십시오)")
    if len(matched) > args.limit:
        print(f"… 외 {len(matched) - args.limit}개")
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
    scan.set_defaults(func=cmd_scan)

    check = sub.add_parser("verify", help="여섯 검사를 돌립니다")
    check.add_argument("--locus", default="repo")
    check.add_argument("--floor", type=Path, default=FLOOR)
    check.add_argument("--measured-on", default=None)
    check.set_defaults(func=cmd_verify)

    show = sub.add_parser("show", help="자산의 세 블록을 사람이 읽게 출력합니다")
    show.add_argument("pattern", help="자산 id 또는 glob (예: 'repo:ops/fundamentals/*')")
    show.add_argument("--limit", type=int, default=20)
    show.set_defaults(func=cmd_show)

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
