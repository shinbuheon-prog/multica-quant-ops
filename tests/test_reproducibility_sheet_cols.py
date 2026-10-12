"""재현성 시험이 끝난 뒤 시트 산출물(sheet_export.csv)의 열 목록이 시험 전과 같은지 본다 (2026-10-12).

★ 왜
  fundamentals_pipeline/reproducibility_test.py는 「상태를 안 쌓는 층」을 두 번씩 다시 돌린다.
  9층 시트(s9_sheet_export.py)를 거기 넣어 두었더니, 파이프라인 안에서는 뒤 층이 덧붙인 열
  (킬상태 · 관심신호 등)이 빠진 판으로 시트가 덮였다(2026-10-12 실측). 다른 층의 종료코드 1이
  매번 원본 복원을 불러 가려졌을 뿐이다. 그 층을 대상에서 뺐고, 이 시험이 같은 일이 다시 생기지 않게 지킨다.

★ 어떻게
  진짜 층은 /home/claude 작업 공간이 있어야 돈다. 그래서 임시 폴더에 재현성 시험 파일을 그대로 복사하고,
  대상 · 제외 층 이름마다 결정론적인 대역 스크립트를 둔다. 9층 대역은 진짜처럼 시트를 **기본 열만으로 다시 쓴다.**
  시트에는 뒤 층이 붙인 열을 미리 넣어 둔다. 재현성 시험을 돌린 뒤 시트 머리글이 그대로면 통과다.
  누가 9층을 대상 목록에 되돌려 넣으면 대역이 돌아 열이 빠지고 여기서 깨진다.
"""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REPRO = REPO / "fundamentals_pipeline" / "reproducibility_test.py"
SHEET = "sheet_export.csv"
BASE_COLS = ["티커", "종목명", "총점"]
APPENDED = ["킬상태", "관심신호"]          # 뒤 층이 덧붙이는 열(실측에서 빠진 것)


def _lists() -> tuple[list[str], dict[str, str]]:
    tree = ast.parse(REPRO.read_text(encoding="utf-8"))
    got: dict[str, object] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id in ("STATELESS", "EXCLUDED"):
            got[node.targets[0].id] = ast.literal_eval(node.value)
    return got["STATELESS"], got["EXCLUDED"]  # type: ignore[return-value]


def _sandbox(tmp: Path, stateless: list[str], excluded: dict[str, str]) -> Path:
    base = tmp / "ws"
    out = base / "pipeline" / "out"
    out.mkdir(parents=True)
    shutil.copy2(REPRO, base / REPRO.name)
    graph = {}
    for s in [*stateless, *excluded]:
        target = f"{Path(s).stem}_out.json"
        body = f"open({target!r}, 'w').write('{{\"layer\": \"{s}\"}}')\n"
        if s == "s9_sheet_export.py":
            target = SHEET
            body = ("import csv\nw = csv.writer(open(" + repr(SHEET) + ", 'w', newline='', encoding='utf-8'))\n"
                    f"w.writerow({BASE_COLS!r})\nw.writerow(['AAA', 'a', '7'])\n")
        (base / s).write_text(body + "print('OK 1 · NG 0')\n", encoding="utf-8")
        graph[s] = {"writes": [target]}
    (out / "layer_graph.json").write_text(json.dumps({"그래프": graph}), encoding="utf-8")
    for s in stateless:   # 시험 전 산출물이 있어야 대조 대상이 생긴다
        subprocess.run([sys.executable, s], cwd=base, check=True, capture_output=True)
    (base / SHEET).write_text(",".join(BASE_COLS + APPENDED) + "\nAAA,a,7,정상,없음\n", encoding="utf-8")
    return base


def _header(p: Path) -> list[str]:
    return p.read_text(encoding="utf-8").splitlines()[0].split(",")


def test_시트_층은_재현성_시험_대상이_아니고_제외_사유가_있다() -> None:
    stateless, excluded = _lists()
    assert "s9_sheet_export.py" not in stateless
    assert excluded.get("s9_sheet_export.py", "").strip()


def test_재현성_시험_뒤_시트_열_목록이_시험_전과_같다(tmp_path: Path) -> None:
    stateless, excluded = _lists()
    base = _sandbox(tmp_path, stateless, excluded)
    before = _header(base / SHEET)
    r = subprocess.run(["python3", REPRO.name], cwd=base, capture_output=True, text=True,
                       encoding="utf-8", timeout=120, check=False)
    assert "OK" in r.stdout, r.stdout + r.stderr       # 시험이 끝까지 돌았다
    assert _header(base / SHEET) == before == BASE_COLS + APPENDED, r.stdout


def test_시트_층을_대상에_되돌리면_이_시험이_잡는다(tmp_path: Path) -> None:
    """자체 시험 — 대역이 진짜처럼 열을 지우는지(이 시험이 헛돌지 않는지) 확인한다."""
    stateless, excluded = _lists()
    excluded = {k: v for k, v in excluded.items() if k != "s9_sheet_export.py"}
    base = _sandbox(tmp_path, [*stateless, "s9_sheet_export.py"], excluded)
    (base / SHEET).write_text(",".join(BASE_COLS + APPENDED) + "\nAAA,a,7,정상,없음\n", encoding="utf-8")
    src = (base / REPRO.name).read_text(encoding="utf-8")
    src = src.replace("STATELESS = [\n", "STATELESS = [\n    's9_sheet_export.py',\n", 1)
    src = src.replace("    's9_sheet_export.py': '", "    '_s9_sheet_export_off': '", 1)
    (base / REPRO.name).write_text(src, encoding="utf-8")
    subprocess.run(["python3", REPRO.name], cwd=base, capture_output=True, text=True,
                   encoding="utf-8", timeout=120, check=False)
    assert _header(base / SHEET) == BASE_COLS, "대역 9층이 돌면 덧붙인 열이 빠져야 한다"
