"""레포 로커스 스캐너 — git이 추적하는 파일마다 R 블록을 계산한다.

## 분류는 `derive.classify()`가 낸다

`ops/ledgers/MANIFEST.csv`를 입력으로 쓰려던 처음 설계는 실물을 세어 보고 접었다 —
MANIFEST 91행은 전부 「되살릴 수 없는 것」이고 평범한 `재생성가능`은 한 행도 없다.
자세한 이유는 `derive.py`의 머리글에 적어 두었다. MANIFEST는 입력이 아니라
**대조 기준**으로 쓴다 (`tests/test_tagging_derive.py`).

## 홑이름 함정

`layer_graph.json`은 파일을 **홑이름(basename)으로** 적는다. 이 레포는 그 함정을 이미 한 번
밟았다 — `s1_normalize.py`가 루트와 `pipeline/` 아래 두 벌로 있었고, 「이름으로 찾는 도구가
낡은 루트본을 집는」 바람에 고친 검사가 계속 실패로 떴다
(`docs/고도화현황점검_20260918.md` ③).

그래서 자산의 키는 **경로**이고, 홑이름 하나가 추적 경로 둘 이상에 걸리면
`rule.basename_ambiguous=true`로 같이 적는다. 계보를 지우지 않고 **믿을 수 없다는 사실을
같이 적는다** — 값이 없는 것과 값을 모르는 것은 다르기 때문이다.
지금 레포에 실제로 6건 있다 (`__init__.py` 11개, `README.md` 6개 등).

## 자기참조 함정

레지스트리가 자기 지문을 적으면 **쓰는 순간 그 지문이 틀려진다.** 다시 돌려도 안 멎는다.
그래서 `SELF_REFERENTIAL`에 선언한 파일은 자산으로는 남기되 지문과 크기를 비워 둔다.
"""

import hashlib
import subprocess
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from multica_quant_ops.tagging.derive import (
    OFF_GRAPH,
    GraphVerdict,
    alive_scripts,
    classify,
    irreplaceable_class,
    load_layer_graph,
)
from multica_quant_ops.tagging.models import (
    Asset,
    GuideLabels,
    HumanLabels,
    Kind,
    Locus,
    RuleLabels,
    Scope,
)

# 스스로를 세면 멎지 않는다 — 지문과 크기를 비운다.
SELF_REFERENTIAL: frozenset[str] = frozenset({"ops/ledgers/assets.jsonl"})

_KIND_BY_SUFFIX = {
    ".csv": Kind.TABLE,
    ".tsv": Kind.TABLE,
    ".txt": Kind.TABLE,
    ".json": Kind.RECORD,
    ".jsonl": Kind.RECORD,
    ".yml": Kind.RECORD,
    ".yaml": Kind.RECORD,
    ".md": Kind.DOC,
    ".html": Kind.DOC,
    ".htm": Kind.DOC,
    ".py": Kind.CODE,
    ".gs": Kind.CODE,
    ".js": Kind.CODE,
    ".ps1": Kind.CODE,
    ".sh": Kind.CODE,
    ".toml": Kind.CODE,
}


def kind_of(relative_path: str) -> Kind:
    """확장자로 형식을 정한다. 모르는 것은 binary — 「아마 문서일 것」이라 넘겨짚지 않는다."""
    return _KIND_BY_SUFFIX.get(Path(relative_path).suffix.lower(), Kind.BINARY)


def scope_of(relative_path: str) -> Scope:
    """v1은 레포 전체가 quant 스코프다. 경로로 스코프를 가르는 규칙은 v2에서 어휘로 옮긴다."""
    del relative_path
    return Scope.QUANT


def git_tracked_files(repo_root: Path) -> list[str]:
    """git이 추적하는 파일 목록.

    `-z`가 필수다. 이 레포에는 한글 경로가 있고(`ops/ledgers/온톨로지.md`), `-z` 없이는
    git이 따옴표로 감싼 이스케이프 문자열을 준다.
    """
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=repo_root,
        check=True,
        capture_output=True,
    )
    return sorted(name for name in result.stdout.decode("utf-8").split("\0") if name)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_blob_measures(repo_root: Path) -> dict[str, tuple[int, str]]:
    """경로 → (바이트 수, sha256) — **작업트리가 아니라 git 인덱스의 blob 내용**으로 잰다.

    ★ 왜 (2026-09-29)
      작업트리 파일 바이트는 기기마다 다르다. Windows에서 autocrlf로 CRLF가 된 옛 체크아웃은 같은 커밋인데도
      바이트 수와 sha256이 리눅스와 갈려(129개 자산), 사용자 PC에서 만든 원장이 CI 「재현성」 단계를 빨갛게 했다.
      blob 내용은 어디서 재도 같다 — `git cat-file`은 필터(eol 변환)를 적용하지 않는다.
      `.gitattributes`의 `*.csv -text`(CRLF 원문 보존)도 blob이 원문 그대로라 그대로 맞다.

    `git add` 뒤에 스캔하는 CLAUDE.md 절차와 맞는다(인덱스 = 커밋될 내용).
    """
    listing = subprocess.run(
        ["git", "ls-files", "-s", "-z"], cwd=repo_root, check=True, capture_output=True
    ).stdout.decode("utf-8")
    blob_of: dict[str, str] = {}
    for record in listing.split("\0"):
        if not record:
            continue
        meta, _, path = record.partition("\t")
        _mode, blob, stage = meta.split()
        if stage == "0":  # 병합 충돌(1~3단계)은 재지 않는다
            blob_of[path] = blob
    unique = sorted(set(blob_of.values()))
    if not unique:
        return {}
    request = ("\n".join(unique) + "\n").encode("ascii")
    out = subprocess.run(
        ["git", "cat-file", "--batch"], cwd=repo_root, check=True, capture_output=True, input=request
    ).stdout
    measured: dict[str, tuple[int, str]] = {}
    position = 0
    for blob in unique:
        newline = out.index(b"\n", position)
        header = out[position:newline].decode("ascii").split()
        if len(header) != 3 or header[0] != blob or header[1] == "missing":
            position = newline + 1
            continue
        size = int(header[2])
        start = newline + 1
        measured[blob] = (size, hashlib.sha256(out[start : start + size]).hexdigest())
        position = start + size + 1
    return {path: measured[blob] for path, blob in blob_of.items() if blob in measured}


def scan_repo(
    repo_root: Path,
    *,
    layer_graph_path: Path | None = None,
    files: Sequence[str] | None = None,
    alive: frozenset[str] | None = None,
    measured_on: str | None = None,
) -> list[Asset]:
    """레포 로커스를 훑는다.

    `files`·`alive`·`measured_on`을 주면 git과 시계를 부르지 않는다 — 시험에서 작은 레포를
    흉내 내고 재현성을 재기 위한 문이다.
    """
    layer_graph_path = layer_graph_path or repo_root / "ops" / "ledgers" / "layer_graph.json"
    # UTC로 못 박는다 — 기기(KST)와 Actions(UTC)가 같은 파일을 쓰므로 지역시각이면 날짜가 갈린다.
    stamp = measured_on or datetime.now(UTC).date().isoformat()

    tracked = list(files) if files is not None else git_tracked_files(repo_root)
    # 실제 git 레포를 훑을 때만 blob으로 잰다. 시험이 files를 주면 작업트리 파일을 그대로 잰다.
    blob_measures = git_blob_measures(repo_root) if files is None else {}
    graph = load_layer_graph(layer_graph_path)
    verdicts = classify(graph, alive if alive is not None else alive_scripts(repo_root))

    paths_by_basename: dict[str, list[str]] = defaultdict(list)
    for relative in tracked:
        paths_by_basename[Path(relative).name].append(relative)

    assets: list[Asset] = []
    for relative in sorted(tracked):
        absolute = repo_root / relative
        if not absolute.is_file():
            # git은 아는데 작업 트리에 없다 (sparse checkout 등) — 세지만 재지는 않는다.
            continue
        basename = Path(relative).name
        verdict: GraphVerdict | None = verdicts.get(basename)
        self_ref = relative in SELF_REFERENTIAL
        rule = RuleLabels(
            cls=irreplaceable_class(basename, verdict) if verdict else OFF_GRAPH,
            producers=verdict.producers if verdict else (),
            consumers=verdict.reads if verdict else (),
            size=0 if self_ref else (blob_measures[relative][0] if relative in blob_measures else absolute.stat().st_size),
            sha256="" if self_ref else (blob_measures[relative][1] if relative in blob_measures else _sha256(absolute)),
            tracked=True,
            basename_ambiguous=len(paths_by_basename[basename]) > 1,
            measured_on=stamp,
        )
        assets.append(
            Asset(
                asset_id=f"{Locus.REPO.value}:{relative}",
                scope=scope_of(relative),
                locus=Locus.REPO,
                kind=kind_of(relative),
                rule=rule,
                human=HumanLabels(),
                guide=GuideLabels(),
            )
        )
    return assets
