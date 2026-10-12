"""기기 `routines.json`을 고치는 도구(`tools/patch_routine.py`)가 **남의 것을 안 건드리는지** 검사한다.

★ 왜 이 도구에 시험이 이렇게 많은가 (2026-09-29)
  이 도구가 고치는 것은 기기 **원본**이다. 레포 사본은 백업이 다시 만들 수 있지만 원본은 되살릴 방법이 없다.
  그래서 「제대로 고친다」보다 **「잘못 고치지 않는다」**를 먼저 시험한다.

  ① 미리보기는 아무것도 쓰지 않는다  ② `--write`는 그 행의 그 키만 바꾼다(다른 행은 바이트까지 같다)
  ③ 두 번 돌려도 같다  ④ 그사이 다른 사람이 고친 값은 덮지 않는다  ⑤ 오타로 새 키가 생기지 않는다
  ⑥ 다시 쓰면 다른 줄이 바뀔 파일(CRLF · BOM · 다른 들여쓰기)은 거부한다
  ⑦ 백업은 대상 폴더 **밖**에 둔다(06 폴더의 `.bak`은 다음 백업이 레포로 끌고 간다)
  ⑧ Windows에서도 줄바꿈이 LF로 남는다(바이트로 쓴다)
"""

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location("patch_routine", REPO / "tools" / "patch_routine.py")
assert _spec and _spec.loader
pr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pr)

ROWS = [
    {"id": "alpha", "이름": "알파", "누가": "세션", "출처": {"파일": "a.json", "키": "d"}, "시간_분": 30},
    {"id": "beta", "이름": "베타", "누가": "사람", "출처": {"파일": "b.csv", "열": "x"}, "시간_분": 10},
]
PATCH = {
    "id": "alpha",
    "이전": {"누가": "세션", "출처": {"파일": "a.json", "키": "d"}},
    "이후": {"누가": "GitHub", "출처": {"파일": "c.json", "키": "measured_on"}},
}


def _파일(tmp: Path, rows: list[dict] | None = None) -> Path:
    path = tmp / "desk" / "routines.json"
    path.parent.mkdir()
    path.write_bytes(pr.dumps({"루틴": rows if rows is not None else ROWS}).encode("utf-8"))
    return path


def _패치(tmp: Path, patch: dict) -> Path:
    p = tmp / "patch.json"
    p.write_text(json.dumps(patch, ensure_ascii=False), encoding="utf-8")
    return p


def _run(path: Path, patch: dict, tmp: Path, *, write: bool = False) -> int:
    return pr.run(path, patch, write, backup_dir=tmp / "bak")


def test_미리보기는_아무것도_쓰지_않는다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _파일(tmp_path)
    before = path.read_bytes()
    assert _run(path, PATCH, tmp_path) == 0
    assert path.read_bytes() == before
    assert not (tmp_path / "bak").exists(), "미리보기가 백업까지 만들었다"
    assert "미리보기" in capsys.readouterr().out


def test_write는_그_행의_그_키만_바꾼다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    assert _run(path, PATCH, tmp_path, write=True) == 0
    expected = json.loads(json.dumps(ROWS))
    expected[0]["누가"] = "GitHub"
    expected[0]["출처"] = {"파일": "c.json", "키": "measured_on"}
    # 바이트까지 같아야 한다 — 다른 행 · 다른 키 · 들여쓰기가 한 글자도 안 바뀐다
    assert path.read_bytes() == pr.dumps({"루틴": expected}).encode("utf-8")
    assert json.loads(path.read_bytes())["루틴"][1] == ROWS[1]


def test_두_번_돌려도_같다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _파일(tmp_path)
    _run(path, PATCH, tmp_path, write=True)
    once = path.read_bytes()
    capsys.readouterr()
    assert _run(path, PATCH, tmp_path, write=True) == 0
    assert path.read_bytes() == once
    assert "이미 반영됨" in capsys.readouterr().out


def test_그사이_다른_값으로_고쳐졌으면_덮지_않는다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = json.loads(json.dumps(ROWS))
    rows[0]["누가"] = "사람+세션"    # 패치가 기대한 「세션」이 아니다
    path = _파일(tmp_path, rows)
    before = path.read_bytes()
    assert _run(path, PATCH, tmp_path, write=True) == 1
    assert path.read_bytes() == before
    assert "덮지 않았다" in capsys.readouterr().out


def test_없는_id와_없는_키는_거부한다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    before = path.read_bytes()
    assert _run(path, {**PATCH, "id": "nope"}, tmp_path, write=True) == 1
    typo = {"id": "alpha", "이전": {"누구": "세션"}, "이후": {"누구": "GitHub"}}   # 「누가」 오타
    assert _run(path, typo, tmp_path, write=True) == 1
    assert path.read_bytes() == before
    assert "누구" not in path.read_text(encoding="utf-8")


def test_이전과_이후의_키가_다르면_거부한다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    bad = {"id": "alpha", "이전": {"누가": "세션"}, "이후": {"누가": "GitHub", "시간_분": 0}}
    assert _run(path, bad, tmp_path, write=True) == 1


@pytest.mark.parametrize(
    "만들기",
    [
        lambda d: (json.dumps(d, ensure_ascii=False, indent=1) + "\n").replace("\n", "\r\n").encode("utf-8"),
        lambda d: b"\xef\xbb\xbf" + (json.dumps(d, ensure_ascii=False, indent=1) + "\n").encode("utf-8"),
        lambda d: (json.dumps(d, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        lambda d: json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8"),   # 끝 개행 없음
    ],
    ids=["CRLF", "BOM", "들여쓰기2", "끝개행없음"],
)
def test_다시_쓰면_다른_줄이_바뀌는_파일은_거부한다(tmp_path: Path, 만들기) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "routines.json"
    path.write_bytes(만들기({"루틴": ROWS}))
    before = path.read_bytes()
    assert _run(path, PATCH, tmp_path, write=True) == 1
    assert path.read_bytes() == before


def test_백업은_대상_폴더_밖에_있고_원본_그대로다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    before = path.read_bytes()
    _run(path, PATCH, tmp_path, write=True)
    backups = list((tmp_path / "bak").glob("routines.json.bak_*"))
    assert len(backups) == 1 and backups[0].read_bytes() == before
    assert sorted(p.name for p in path.parent.iterdir()) == ["routines.json"], "대상 폴더에 다른 파일이 생겼다"


def test_백업_폴더가_대상_폴더와_같으면_거부한다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    before = path.read_bytes()
    assert pr.run(path, PATCH, True, backup_dir=path.parent) == 1
    assert path.read_bytes() == before


def test_줄바꿈은_LF로_남는다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    _run(path, PATCH, tmp_path, write=True)
    assert b"\r\n" not in path.read_bytes()


def test_실제_패치_파일이_실제_routines에_아직_맞는다(capsys: pytest.CaptureFixture[str]) -> None:
    """레포 사본 기준: 패치의 「이전」이 지금 값과 같거나(미리보기) 이미 반영돼 있어야 한다.

    누가 pipeline-run 행을 다르게 고쳤다면 여기서 빨개진다 — 패치 파일이 낡았다는 신호다.
    """
    code = pr.main([
        "--file", str(REPO / "ops/ledgers/routines.json"),
        "--patch", str(REPO / "ops/ledgers/routines.pipeline-run증거제안_20260929.json"),
    ])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "미리보기" in out or "이미 반영됨" in out


# ── 새 키 더하기 · 여러 행 (2026-09-29 관문 「사유 미기재」 5건) ──────────────────────────────

def _사유(rid: str, text: str = "설계상 비어 있다") -> dict:
    return {"id": rid, "이전": {"기록_없는_이유": None}, "이후": {"기록_없는_이유": text}}


def test_허용된_새_키는_행에_없어도_더한다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    assert _run(path, _사유("alpha"), tmp_path, write=True) == 0
    expected = json.loads(json.dumps(ROWS))
    expected[0]["기록_없는_이유"] = "설계상 비어 있다"
    # 새 키는 그 행의 맨 끝에 붙고, 다른 행은 바이트까지 그대로다
    assert path.read_bytes() == pr.dumps({"루틴": expected}).encode("utf-8")
    assert "기록_없는_이유" not in json.loads(path.read_bytes())["루틴"][1]


def test_허용_목록_밖의_새_키는_여전히_거부한다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    before = path.read_bytes()
    patch = {"id": "alpha", "이전": {"비고": None}, "이후": {"비고": "메모"}}
    assert _run(path, patch, tmp_path, write=True) == 1
    assert path.read_bytes() == before


def test_새_키의_이전이_null이_아니면_거부한다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    before = path.read_bytes()
    patch = {"id": "alpha", "이전": {"기록_없는_이유": "누가 적었다"}, "이후": {"기록_없는_이유": "다른 말"}}
    assert _run(path, patch, tmp_path, write=True) == 1
    assert path.read_bytes() == before


@pytest.mark.parametrize("빈값", ["", "   ", None])
def test_새_키의_이후가_비어_있으면_거부한다(tmp_path: Path, 빈값: object) -> None:
    path = _파일(tmp_path)
    before = path.read_bytes()
    assert _run(path, _사유("alpha", 빈값), tmp_path, write=True) == 1  # type: ignore[arg-type]
    assert path.read_bytes() == before


def test_이미_적힌_이유는_덮지_않는다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = json.loads(json.dumps(ROWS))
    rows[0]["기록_없는_이유"] = "사람이 적은 이유"
    path = _파일(tmp_path, rows)
    before = path.read_bytes()
    assert _run(path, _사유("alpha"), tmp_path, write=True) == 1
    assert path.read_bytes() == before
    assert "덮지 않았다" in capsys.readouterr().out


def test_여러_행을_한_번에_고치고_두_번째는_이미_반영됨이다(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _파일(tmp_path)
    patch = {"_설명": "메모", "행들": [_사유("alpha", "가"), _사유("beta", "나")]}
    assert _run(path, patch, tmp_path, write=True) == 0
    rows = json.loads(path.read_bytes())["루틴"]
    assert [r["기록_없는_이유"] for r in rows] == ["가", "나"]
    once = path.read_bytes()
    capsys.readouterr()
    assert _run(path, patch, tmp_path, write=True) == 0
    assert path.read_bytes() == once
    assert "이미 반영됨" in capsys.readouterr().out


def test_일부만_반영된_파일은_남은_행만_고친다(tmp_path: Path) -> None:
    rows = json.loads(json.dumps(ROWS))
    rows[0]["기록_없는_이유"] = "가"
    path = _파일(tmp_path, rows)
    patch = {"행들": [_사유("alpha", "가"), _사유("beta", "나")]}
    assert _run(path, patch, tmp_path, write=True) == 0
    assert [r["기록_없는_이유"] for r in json.loads(path.read_bytes())["루틴"]] == ["가", "나"]


def test_한_행이라도_거부되면_아무것도_쓰지_않는다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    before = path.read_bytes()
    patch = {"행들": [_사유("alpha"), _사유("없는행")]}    # 두 번째가 거부된다
    assert _run(path, patch, tmp_path, write=True) == 1
    assert path.read_bytes() == before, "앞 행만 반영됐다 — 원자적이어야 한다"
    assert not (tmp_path / "bak").exists(), "거부됐는데 백업이 만들어졌다"


def test_행들이_비었거나_id가_겹치면_거부한다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    before = path.read_bytes()
    assert _run(path, {"행들": []}, tmp_path, write=True) == 1
    assert _run(path, {"행들": [_사유("alpha"), _사유("alpha", "다른")]}, tmp_path, write=True) == 1
    assert path.read_bytes() == before


def test_실제_사유_패치는_실제_routines에서_다섯_행에만_이유를_더한다(tmp_path: Path) -> None:
    """레포 사본 기준: 패치가 다섯 행에만 기록_없는_이유를 더하고 나머지는 바이트까지 그대로여야 한다.

    이미 반영된 뒤(백업이 레포 사본을 갱신한 뒤)에도 같은 결론이어야 하므로 「이미 반영됨」도 통과다.
    """
    patch_path = REPO / "ops/ledgers/routines.기록없는이유제안_20260929.json"
    patch = json.loads(patch_path.read_text(encoding="utf-8"))
    ids = [r["id"] for r in patch["행들"]]
    assert ids == ["sheet-upload", "macro-refresh", "workbook-rebuild", "golden-questions", "constraints-refresh"]

    copy = tmp_path / "desk" / "routines.json"
    copy.parent.mkdir()
    copy.write_bytes((REPO / "ops/ledgers/routines.json").read_bytes())
    original = json.loads(copy.read_bytes())["루틴"]

    assert pr.run(copy, patch, True, backup_dir=tmp_path / "bak") == 0
    patched = json.loads(copy.read_bytes())["루틴"]
    by_id = {r["id"]: r for r in patched}
    for rid in ids:
        assert by_id[rid]["기록_없는_이유"].strip(), rid
    others_before = [r for r in original if r["id"] not in ids]
    others_after = [r for r in patched if r["id"] not in ids]
    assert others_before == others_after
    # 다섯 행도 이유 하나만 다르다 — 증거 · 주기 · 시간은 그대로
    for row in original:
        if row["id"] in ids:
            after = {k: v for k, v in by_id[row["id"]].items() if k != "기록_없는_이유"}
            before = {k: v for k, v in row.items() if k != "기록_없는_이유"}
            assert after == before, row["id"]


# ── 확인_방식 · 기록없음 분류 (2026-10-12) ────────────────────────────────────────────

def test_확인_방식은_정해진_값으로만_더한다(tmp_path: Path) -> None:
    path = _파일(tmp_path)
    ok = {"id": "beta", "이전": {"확인_방식": None}, "이후": {"확인_방식": "수동확인"}}
    typo = {"id": "alpha", "이전": {"확인_방식": None}, "이후": {"확인_방식": "수동 확인"}}
    assert _run(path, typo, tmp_path, write=True) == 1
    assert "확인_방식" not in json.loads(path.read_bytes())["루틴"][0]
    assert _run(path, ok, tmp_path, write=True) == 0
    assert json.loads(path.read_bytes())["루틴"][1]["확인_방식"] == "수동확인"


def test_실제_기록없음_분류_패치는_13행만_바꾸고_나머지는_그대로다(tmp_path: Path) -> None:
    """레포 사본 기준. 이미 반영된 뒤(백업이 사본을 갱신한 뒤)에도 같은 결론이어야 하므로 「이미 반영됨」도 통과다."""
    patch = json.loads((REPO / "ops/ledgers/routines.기록없음제안_20261012.json").read_text(encoding="utf-8"))
    ids = [r["id"] for r in patch["행들"]]
    listed = ids + [r["id"] for r in patch["코드로_해결"] + patch["비활성_후보"]]
    assert len(listed) == len(set(listed)) == 15, "분류는 기록없음 15건을 한 번씩만 덮어야 한다"

    copy = tmp_path / "desk" / "routines.json"
    copy.parent.mkdir()
    copy.write_bytes((REPO / "ops/ledgers/routines.json").read_bytes())
    original = json.loads(copy.read_bytes())["루틴"]
    assert pr.run(copy, patch, True, backup_dir=tmp_path / "bak") == 0
    patched = json.loads(copy.read_bytes())["루틴"]
    assert [r for r in original if r["id"] not in ids] == [r for r in patched if r["id"] not in ids]
    by_id = {r["id"]: r for r in patched}
    manual = [r["id"] for r in patch["행들"] if r["이후"].get("확인_방식") == "수동확인"]
    assert len(manual) == 11
    for rid in manual:
        assert by_id[rid]["마지막_실행_출처"] is None and by_id[rid]["기록_없는_이유"].strip(), rid
