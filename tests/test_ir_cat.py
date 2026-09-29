"""IR 원문 도구(tools/ir_cat.py · tools/ir_unpack.py)가 약속을 지키는지.

- ir_cat은 **읽기 전용**이다(폴더에 파일이 안 생기고 원본 수정시각이 안 바뀐다) — red-team이 Bash를 받는 근거가 이 가정이다
- verify는 증거만 낸다: 인용 불일치는 NG(1), 단위 표기·파생값은 NG가 아니다
- ir_unpack은 멱등이고 정본(ops/ir) 안에는 못 쓰며, 사라진 원문의 짝 잃은 캐시를 지운다
"""

import gzip
import importlib.util
import json
import os
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _load(name: str, rel: str):  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ir_cat = _load("ir_cat_tool", "tools/ir_cat.py")
ir_unpack = _load("ir_unpack_tool", "tools/ir_unpack.py")

TEN_K = "Total  net sales | $ | 416,161 | 6 | %\nServices | 109,158 | 14 | % 96,169 | 13 | %\n1,234,567,000 shares issued"
TEN_Q = "Operating income | 122,432 | 100,623 | Total net sales | 364,357"


def _make_ir(tmp_path: Path) -> Path:
    for name, body in (("2025-10-31_10-K.txt.gz", TEN_K), ("2026-07-31_10-Q.txt.gz", TEN_Q)):
        target = tmp_path / "ops" / "ir" / "ZZZ" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(target, "wt", encoding="utf-8") as handle:
            handle.write(body)
    return tmp_path


def _draft(tmp_path: Path, evidence: list[dict], name: str = "draft.json") -> str:
    draft = {
        "ticker": "ZZZ",
        "sources": [
            {"doc_type": "10-K", "file": "ops/ir/ZZZ/2025-10-31_10-K.txt.gz"},
            {"doc_type": "10-Q", "file": "ops/ir/ZZZ/2026-07-31_10-Q.txt.gz"},
        ],
        "axes": {"해자": {"numeric_evidence": evidence}},
    }
    (tmp_path / name).write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    return name


def test_자체검사들이_통과한다() -> None:
    assert ir_cat.self_test() == 0
    assert ir_unpack.self_test() == 0


@pytest.mark.parametrize(
    ("text", "token", "expected"),
    [
        ("shares 1,234,567,000", "1,234", False),
        ("shares 1,234,567,000", "1,234,567,000", True),
        ("| 11,234 |", "1,234", False),
        ("| 1,234 | 5", "1,234", True),
        ("rate 75.4 %", "75.4", True),
        ("rate 175.45 %", "75.4", False),
    ],
)
def test_숫자는_온전한_수로만_찾는다(text: str, token: str, expected: bool) -> None:
    assert ir_cat.has_token(text, token) is expected


def test_연도와_짧은_수는_대조하지_않는다() -> None:
    assert ir_cat.number_tokens("FY2025 매출 $416,161M +6% (2024) 12") == ["416,161"]


def test_인용이_원문에_있으면_통과하고_없으면_NG다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_ir(tmp_path)
    ok = _draft(tmp_path, [{"value": "매출 $416,161M", "quote": "Total net sales | $ | 416,161", "source": "10-K"}])
    assert ir_cat.main(["--root", str(tmp_path), "verify", ok]) == 0
    assert "원문일치" in capsys.readouterr().out
    bad = _draft(tmp_path, [{"value": "매출 $416,161M", "quote": "Total net sales | $ | 999,999", "source": "10-K"}], "bad.json")
    assert ir_cat.main(["--root", str(tmp_path), "verify", bad]) == 1
    assert "인용불일치" in capsys.readouterr().out


def test_계산값은_피연산자만_보고_NG가_아니다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_ir(tmp_path)
    name = _draft(tmp_path, [{"value": "서비스 109,158 / 총매출 416,161 = 26.2% — 계산", "source": "10-K"}])
    assert ir_cat.main(["--root", str(tmp_path), "verify", name]) == 0
    out = capsys.readouterr().out
    assert "파생" in out and "26.2" in out  # 결과값이 원문에 없다고 알려 주되 NG는 아니다


def test_없음은_기본은_통과_strict면_NG다(tmp_path: Path) -> None:
    _make_ir(tmp_path)
    name = _draft(tmp_path, [{"value": "매출 999,999", "source": "10-K"}])
    assert ir_cat.main(["--root", str(tmp_path), "verify", name]) == 0
    assert ir_cat.main(["--root", str(tmp_path), "verify", name, "--strict"]) == 1


def test_근거의_출처_글이_가리키는_문서만_본다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """10-Q에만 있는 숫자를 10-K 근거로 적으면 「없음」이다."""
    _make_ir(tmp_path)
    name = _draft(tmp_path, [{"value": "영업이익 122,432", "source": "10-K 손익계산서"}])
    ir_cat.main(["--root", str(tmp_path), "verify", name])
    assert "[없음]" in capsys.readouterr().out
    name2 = _draft(tmp_path, [{"value": "영업이익 122,432", "source": "10-Q 손익계산서"}], "q.json")
    ir_cat.main(["--root", str(tmp_path), "verify", name2])
    assert "[원문일치]" in capsys.readouterr().out


def test_list_grep_show가_원문을_보여_준다(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_ir(tmp_path)
    assert ir_cat.main(["--root", str(tmp_path), "list", "ZZZ"]) == 0
    out = capsys.readouterr().out
    assert "10-K" in out and "10-Q" in out
    assert ir_cat.main(["--root", str(tmp_path), "grep", "ZZZ", r"109,158", "--doc", "10-K"]) == 0
    assert "109,158" in capsys.readouterr().out
    assert ir_cat.main(["--root", str(tmp_path), "grep", "ZZZ", "없는문구"]) == 0
    assert "일치 없음" in capsys.readouterr().out
    assert ir_cat.main(["--root", str(tmp_path), "show", "ZZZ", "--doc", "10-Q", "--len", "20"]) == 0
    assert capsys.readouterr().out.startswith("Operating income")
    assert ir_cat.main(["--root", str(tmp_path), "list", "NOPE"]) == 1


def test_ir_cat은_읽기만_한다(tmp_path: Path) -> None:
    _make_ir(tmp_path)
    name = _draft(tmp_path, [{"value": "416,161", "source": "10-K"}])
    watched = [p for p in tmp_path.rglob("*") if p.is_file()]
    before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in watched}
    names_before = sorted(str(p) for p in tmp_path.rglob("*"))
    for argv in (["list", "ZZZ"], ["grep", "ZZZ", "net"], ["show", "ZZZ", "--doc", "10-K"], ["verify", name]):
        ir_cat.main(["--root", str(tmp_path), *argv])
    assert sorted(str(p) for p in tmp_path.rglob("*")) == names_before, "새 파일이 생겼다"
    assert {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in watched} == before, "기존 파일이 바뀌었다"


def test_ir_cat_소스에_쓰기_호출이_없다() -> None:
    """red-team에 Bash를 주는 근거 — 도구 본체(자체검사 제외)에 쓰기 호출이 없다는 것을 코드에서도 확인한다."""
    import ast

    tree = ast.parse((REPO / "tools" / "ir_cat.py").read_text(encoding="utf-8"))
    banned_attrs = {"write", "writelines", "remove", "unlink", "rename", "replace", "makedirs", "mkdir", "rmdir", "rmtree",
                    "copyfileobj", "copy", "move", "touch", "write_text", "write_bytes"}
    found: list[str] = []
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name not in ("self_test", "chk")]:
        for call in [n for n in ast.walk(fn) if isinstance(n, ast.Call)]:
            func = call.func
            if isinstance(func, ast.Attribute) and func.attr in banned_attrs:
                found.append(f"{fn.name}: .{func.attr}()")
            if (isinstance(func, ast.Name) and func.id == "open") or (isinstance(func, ast.Attribute) and func.attr == "open"):
                mode = None
                if len(call.args) > 1 and isinstance(call.args[1], ast.Constant):
                    mode = call.args[1].value
                for kw in call.keywords:
                    if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
                        mode = kw.value.value
                if isinstance(mode, str) and set(mode) & set("wax+"):
                    found.append(f"{fn.name}: open(mode={mode!r})")
    assert not found, f"쓰기 호출이 있다: {found}"


def test_ir_unpack이_풀고_멱등이고_짝_잃은_캐시를_지운다(tmp_path: Path) -> None:
    _make_ir(tmp_path)
    ir, out = str(tmp_path / "ops" / "ir"), str(tmp_path / "ops" / "ir_text")
    assert ir_unpack.unpack(ir, out) == {"새로": 2, "갱신": 0, "그대로": 0, "지움": 0}
    assert (tmp_path / "ops" / "ir_text" / "ZZZ" / "2025-10-31_10-K.txt").read_text(encoding="utf-8") == TEN_K
    assert ir_unpack.unpack(ir, out) == {"새로": 0, "갱신": 0, "그대로": 2, "지움": 0}
    os.remove(tmp_path / "ops" / "ir" / "ZZZ" / "2026-07-31_10-Q.txt.gz")  # 화요일 수집이 교체한 것처럼
    assert ir_unpack.unpack(ir, out, check=True)["지움"] == 1
    assert (tmp_path / "ops" / "ir_text" / "ZZZ" / "2026-07-31_10-Q.txt").exists(), "--check가 썼다"
    assert ir_unpack.unpack(ir, out)["지움"] == 1
    assert not (tmp_path / "ops" / "ir_text" / "ZZZ" / "2026-07-31_10-Q.txt").exists()


def test_ir_unpack은_정본_폴더_안에_못_쓴다(tmp_path: Path) -> None:
    _make_ir(tmp_path)
    with pytest.raises(SystemExit):
        ir_unpack.unpack(str(tmp_path / "ops" / "ir"), str(tmp_path / "ops" / "ir" / "cache"))


def test_캐시_폴더는_커밋되지_않는다() -> None:
    gitignore = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "ops/ir_text/" in gitignore
