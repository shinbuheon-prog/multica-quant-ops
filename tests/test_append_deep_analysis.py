"""`tools/append_deep_analysis.py`가 **사람 소유 append-only 파일을 망가뜨리지 않는지** 검사한다.

★ 왜 (2026-09-29)
  `deep_analysis_index.csv`는 옛 행을 지우지 않는 사람 소유 파일이다. 손으로 붙이다 BOM · 줄바꿈을 건드리면
  조용히 깨진다. 그래서 「제대로 붙인다」보다 **「원본을 안 건드린다」**를 먼저 시험한다.

  ① 미리보기는 아무것도 쓰지 않는다  ② 원본 앞부분은 한 글자도 안 바뀐다(BOM · CRLF/LF)
  ③ 끝 개행이 없어도 그 파일의 줄바꿈으로 채운다  ④ 같은 티커·날짜는 두 번 붙이지 않는다
  ⑤ 더 최신 행이 있으면 거부한다(파이프라인은 최신 행만 쓴다)  ⑥ 헤더 · 열 수 · 한 행 · 날짜 · 점수를 검사한다
  ⑦ 줄바꿈이 섞인 파일은 거부한다  ⑧ 백업은 대상 폴더 밖에 둔다
  ⑨ 레포의 실제 제안 파일이 실제 인덱스 · 보고서와 맞는다
"""

import csv
import importlib.util
import io
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location("append_deep_analysis", REPO / "tools" / "append_deep_analysis.py")
assert _spec and _spec.loader
ad = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ad)

BOM = b"\xef\xbb\xbf"
OLD = [
    ["MUFG", "2026-09-08", "7.5", "중립", "MUFG_20260908_분석.md", "메모, 쉼표 포함"],
    ["PLTR", "2026-09-21", "4.5", "중립", "PLTR_20260921_분석.md", ""],
]
NEW = ["HOOD", "2026-09-29", "5.0", "중립", "HOOD_20260929_분석.md", "새 행 · 쉼표, 있음"]


def _csv(rows: list[list[str]], newline: str = "\n", header: list[str] | None = None, trailing: bool = True) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator=newline)
    w.writerow(header or ad.HEADER)
    for r in rows:
        w.writerow(r)
    text = buf.getvalue()
    if not trailing:
        text = text[: -len(newline)]
    return text.encode("utf-8")


def _index(tmp: Path, raw: bytes) -> Path:
    path = tmp / "desk" / "deep_analysis_index.csv"
    path.parent.mkdir()
    path.write_bytes(raw)
    return path


def _proposal(tmp: Path, rows: list[list[str]] | None = None, header: list[str] | None = None) -> Path:
    p = tmp / "deep_analysis_index_proposed_20260929.csv"
    p.write_bytes(BOM + _csv(rows if rows is not None else [NEW], header=header))
    return p


def _run(index: Path, proposal: Path, tmp: Path, *, write: bool = False) -> int:
    return ad.run(index, proposal, write, backup_dir=tmp / "bak")


def test_미리보기는_아무것도_쓰지_않는다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    raw = BOM + _csv(OLD)
    idx = _index(tmp_path, raw)
    assert _run(idx, _proposal(tmp_path), tmp_path) == 0
    assert idx.read_bytes() == raw
    assert not (tmp_path / "bak").exists(), "미리보기가 백업까지 만들었다"
    assert "미리보기" in capsys.readouterr().out


def test_write는_끝에만_덧붙이고_앞부분은_바이트까지_그대로다(tmp_path: Path) -> None:
    raw = BOM + _csv(OLD)
    idx = _index(tmp_path, raw)
    assert _run(idx, _proposal(tmp_path), tmp_path, write=True) == 0
    after = idx.read_bytes()
    assert after.startswith(raw), "원본 앞부분이 바뀌었다"
    assert after.startswith(BOM) and not after.startswith(BOM + BOM)
    rows = list(csv.reader(io.StringIO(after.decode("utf-8-sig"), newline="")))
    assert rows[1:] == OLD + [NEW]      # 쉼표가 든 메모도 따옴표로 남는다
    assert b"\r\n" not in after


def test_CRLF_파일은_CRLF로_붙인다(tmp_path: Path) -> None:
    raw = BOM + _csv(OLD, newline="\r\n")
    idx = _index(tmp_path, raw)
    assert _run(idx, _proposal(tmp_path), tmp_path, write=True) == 0
    after = idx.read_bytes()
    assert after.startswith(raw)
    assert after.count(b"\r\n") == len(OLD) + 2 and after.count(b"\n") == after.count(b"\r\n"), "LF 줄이 섞였다"


def test_BOM이_없는_파일은_BOM을_만들지_않는다(tmp_path: Path) -> None:
    raw = _csv(OLD)
    idx = _index(tmp_path, raw)
    assert _run(idx, _proposal(tmp_path), tmp_path, write=True) == 0
    assert not idx.read_bytes().startswith(BOM)


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_끝_개행이_없어도_그_파일의_줄바꿈으로_채운다(tmp_path: Path, newline: str) -> None:
    raw = BOM + _csv(OLD, newline=newline, trailing=False)
    assert not raw.endswith(b"\n")
    idx = _index(tmp_path, raw)
    assert _run(idx, _proposal(tmp_path), tmp_path, write=True) == 0
    after = idx.read_bytes()
    assert after.startswith(raw)
    assert len(list(csv.reader(io.StringIO(after.decode("utf-8-sig"), newline="")))) == 1 + len(OLD) + 1


def test_두_번_붙이지_않는다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    idx = _index(tmp_path, BOM + _csv(OLD))
    prop = _proposal(tmp_path)
    assert _run(idx, prop, tmp_path, write=True) == 0
    once = idx.read_bytes()
    capsys.readouterr()
    assert _run(idx, prop, tmp_path, write=True) == 1
    assert idx.read_bytes() == once
    assert "이미 있다" in capsys.readouterr().out


def test_더_최신_행이_이미_있으면_거부한다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    newer = ["HOOD", "2026-10-06", "6.0", "중립", "HOOD_20261006_분석.md", ""]
    raw = BOM + _csv(OLD + [newer])
    idx = _index(tmp_path, raw)
    assert _run(idx, _proposal(tmp_path), tmp_path, write=True) == 1
    assert idx.read_bytes() == raw
    assert "더 최신" in capsys.readouterr().out


def test_다른_티커의_옛_날짜는_붙일_수_있다(tmp_path: Path) -> None:
    older_other = ["AAPL", "2026-08-01", "7.0", "중립", "AAPL_20260801_분석.md", ""]
    idx = _index(tmp_path, BOM + _csv([older_other] + OLD))
    assert _run(idx, _proposal(tmp_path), tmp_path, write=True) == 0


@pytest.mark.parametrize(
    "헤더",
    [["ticker", "analyzed_on", "skill_score", "skill_verdict", "file"], ["티커", *ad.HEADER[1:]]],
    ids=["열_부족", "이름_다름"],
)
def test_헤더가_다르면_거부한다(tmp_path: Path, 헤더: list[str]) -> None:
    raw = BOM + _csv(OLD)
    idx = _index(tmp_path, raw)
    bad_prop = tmp_path / "bad.csv"
    bad_prop.write_bytes(BOM + _csv([NEW[: len(헤더)]], header=헤더))
    assert _run(idx, bad_prop, tmp_path, write=True) == 1
    bad_index = _index_bad(tmp_path, BOM + _csv([OLD[0][: len(헤더)]], header=헤더))
    assert _run(bad_index, _proposal(tmp_path), tmp_path, write=True) == 1
    assert idx.read_bytes() == raw


def _index_bad(tmp: Path, raw: bytes) -> Path:
    path = tmp / "desk2" / "deep_analysis_index.csv"
    path.parent.mkdir()
    path.write_bytes(raw)
    return path


@pytest.mark.parametrize(
    "행들",
    [
        [],                                                        # 데이터 행 없음
        [NEW, ["HOOD", "2026-09-30", "5.0", "중립", "x.md", ""]],   # 두 행
        [["HOOD", "9/29", "5.0", "중립", "x.md", ""]],              # 날짜 형식
        [["HOOD", "2026-09-29", "다섯", "중립", "x.md", ""]],       # 점수가 숫자 아님
        [["HOOD", "2026-09-29", "5.0", "중립", "", ""]],            # 파일명 없음
        [["", "2026-09-29", "5.0", "중립", "x.md", ""]],            # 티커 없음
    ],
    ids=["행없음", "두행", "날짜형식", "점수", "파일명없음", "티커없음"],
)
def test_제안_파일이_한_행이_아니거나_값이_이상하면_거부한다(tmp_path: Path, 행들: list[list[str]]) -> None:
    raw = BOM + _csv(OLD)
    idx = _index(tmp_path, raw)
    assert _run(idx, _proposal(tmp_path, 행들), tmp_path, write=True) == 1
    assert idx.read_bytes() == raw


def test_줄바꿈이_섞인_원본은_거부한다(tmp_path: Path) -> None:
    raw = BOM + _csv(OLD[:1], newline="\r\n") + "PLTR,2026-09-21,4.5,중립,x.md,\n".encode("utf-8")   # 앞은 CRLF, 마지막 줄만 LF
    assert b"\r\n" in raw and raw.count(b"\n") > raw.count(b"\r\n")
    idx = _index(tmp_path, raw)
    assert _run(idx, _proposal(tmp_path), tmp_path, write=True) == 1
    assert idx.read_bytes() == raw


def test_백업은_대상_폴더_밖에_있고_원본_그대로다(tmp_path: Path) -> None:
    raw = BOM + _csv(OLD)
    idx = _index(tmp_path, raw)
    _run(idx, _proposal(tmp_path), tmp_path, write=True)
    backups = list((tmp_path / "bak").glob("deep_analysis_index.csv.bak_*"))
    assert len(backups) == 1 and backups[0].read_bytes() == raw
    assert sorted(p.name for p in idx.parent.iterdir()) == ["deep_analysis_index.csv"], "대상 폴더에 다른 파일이 생겼다"


def test_백업_폴더가_대상_폴더와_같으면_거부한다(tmp_path: Path) -> None:
    raw = BOM + _csv(OLD)
    idx = _index(tmp_path, raw)
    assert ad.run(idx, _proposal(tmp_path), True, backup_dir=idx.parent) == 1
    assert idx.read_bytes() == raw


def test_실제_제안_파일이_실제_인덱스와_보고서에_맞는다(capsys: pytest.CaptureFixture[str]) -> None:
    """레포 사본 기준: 제안 행이 (a) 아직 안 붙었다면 붙일 수 있어야 하고 (b) 이미 붙었다면 「이미 있다」여야 한다.

    보고서 파일명(file 열)은 `ops/analysis/deep/` 안에 실제로 있어야 한다 — 색인이 없는 파일을 가리키지 않게.
    """
    prop = REPO / "ops/ledgers/deep_analysis_index_proposed_20260929.csv"
    rows = list(csv.reader(io.StringIO(prop.read_bytes().decode("utf-8-sig"), newline="")))
    assert rows[0] == ad.HEADER and len(rows) == 2 and len(rows[1]) == len(ad.HEADER)
    ticker, day, score, verdict, fname, note = rows[1]
    assert ticker == "HOOD" and day == "2026-09-29" and verdict in ("매수", "중립", "매도") and note.strip()
    assert 0 <= float(score) <= 10
    assert (REPO / "ops/analysis/deep" / fname).is_file(), f"보고서 {fname}가 없다"

    code = ad.main(["--index", str(REPO / "ops/ledgers/deep_analysis_index.csv"), "--row", str(prop)])
    out = capsys.readouterr().out
    assert (code == 0 and "미리보기" in out) or (code == 1 and "이미 있다" in out), out
