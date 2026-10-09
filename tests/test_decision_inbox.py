"""결정함(W2-2) 제안 파일 검사 도구(`tools/decision_inbox.py`)를 시험한다.

★ 무엇을 지키는가 (2026-10-08)
  ① 근거 없는 제안은 받지 않는다 — evidence_path가 비었거나 레포에 없으면 NG.
  ② 세션은 사람 열(decision · decided_on · note)을 쓰지 않는다 — 제안 파일에 그 열이 있으면 NG.
  ③ 어휘(source · kind)와 파일 날짜를 지킨다 — 시트가 같은 열쇠로 「이미 있는 행」을 가린다.
  ④ 레포에 커밋된 제안 파일은 전부 통과한다.
  ⑤ 관문 도구와 머리글 · 결정 어휘가 같다.
"""

import csv
import importlib.util
import io
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


di = _load("decision_inbox", "tools/decision_inbox.py")
rg = _load("roadmap_gate_for_inbox", "tools/roadmap_gate.py")

GOOD = ["2026-10-08", "session", "AAA", "확인요청", "이름이 맞는지 확인", "ops/ledgers/x.csv"]


def _root(tmp: Path) -> Path:
    (tmp / "ops" / "ledgers").mkdir(parents=True)
    (tmp / "ops" / "ledgers" / "x.csv").write_text("a\n", encoding="utf-8")
    return tmp


def _w(tmp: Path, rows: list[list[str]], *, name: str = "decision_inbox_proposed_20261008.csv",
       header: list[str] | None = None, bom: bool = True, nl: str = "\n") -> Path:
    b = io.StringIO()
    w = csv.writer(b, lineterminator=nl)
    w.writerow(header or di.PROPOSED_HEADER)
    w.writerows(rows)
    p = tmp / "ops" / "ledgers" / name
    p.write_bytes((b"\xef\xbb\xbf" if bom else b"") + b.getvalue().encode("utf-8"))
    return p


def test_바른_제안은_통과한다(tmp_path: Path) -> None:
    root = _root(tmp_path)
    assert di.check_file(_w(root, [GOOD]), root) == []
    # repo: 접두어도 받는다 · ticker는 비어도 된다(시스템 전체 제안)
    row = GOOD[:2] + ["", "규칙", "규칙 하나", "repo:ops/ledgers/x.csv"]
    assert di.check_file(_w(root, [row]), root) == []


def test_근거가_없거나_레포에_없거나_밖을_가리키면_NG(tmp_path: Path) -> None:
    root = _root(tmp_path)
    for ev, word in [("", "빈칸"), ("ops/ledgers/없다.csv", "레포에 없다"),
                     ("C:/Users/x.csv", "ops/"), ("repo:../밖.csv", "레포 밖"), ("repo:", "레포 밖")]:
        probs = di.check_file(_w(root, [GOOD[:5] + [ev]]), root)
        assert probs and word in probs[0], (ev, probs)


def test_사람_열이_있으면_NG(tmp_path: Path) -> None:
    root = _root(tmp_path)
    p = _w(root, [GOOD + ["승인", "2026-10-08", ""]], header=di.INBOX_HEADER)
    probs = di.check_file(p, root)
    assert probs and "사람 열은 세션이 쓰지 않는다" in probs[-1]


def test_어휘_날짜_중복_형식을_본다(tmp_path: Path) -> None:
    root = _root(tmp_path)
    bad = [["2026-10-07"] + GOOD[1:],                          # 파일 날짜와 다름
           GOOD[:1] + ["robot"] + GOOD[2:],                     # source 어휘 밖
           GOOD[:3] + ["잡담"] + GOOD[4:],                      # kind 어휘 밖
           GOOD[:4] + ["x" * 301, GOOD[5]],                     # 너무 긺
           GOOD, GOOD]                                          # 같은 제안 두 번
    text = " / ".join(di.check_file(_w(root, bad), root))
    for word in ["파일 날짜", "source 어휘 밖", "kind 어휘 밖", "300자", "두 번"]:
        assert word in text, word
    assert "BOM" in " ".join(di.check_file(_w(root, [GOOD], bom=False), root))
    assert "CRLF" in " ".join(di.check_file(_w(root, [GOOD], nl="\r\n"), root))
    assert "파일 이름" in di.check_file(_w(root, [GOOD], name="decision_inbox_proposed_x.csv"), root)[0]


def test_레포에_커밋된_제안_파일은_모두_통과한다() -> None:
    files = di.proposed_files()
    assert files, "제안 파일이 하나도 없다 — 결정함 첫 회차 파일이 있어야 한다"
    for f in files:
        assert di.check_file(f) == [], f.name


def test_내보낸_사본_현황을_센다(tmp_path: Path) -> None:
    root = _root(tmp_path)
    assert di.summarize(root / "없음.csv") is None
    p = root / "ops" / "ledgers" / di.INBOX_FILE
    rows = [GOOD + ["승인", "2026-10-08", ""], GOOD + ["", "", ""], GOOD + ["몰라", "2026-10-08", ""],
            GOOD + ["보류", "2026-10-08", "다음 주"]]
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\n")
    w.writerow(di.INBOX_HEADER)
    w.writerows(rows)
    p.write_text("\ufeff" + b.getvalue(), encoding="utf-8")
    s = di.summarize(p)
    assert s == {"행": 4, "대기": 1, "건너뜀": 1, "승인": 1, "기각": 0, "보류": 1}


def test_관문_도구와_머리글_어휘가_같다() -> None:
    assert di.INBOX_HEADER == rg.INBOX_HEADER
    assert tuple(di.DECISIONS) == tuple(rg.INBOX_DECISIONS)
    assert di.INBOX_FILE == rg.INBOX_LOG


# B-2(2026-10-09): source 어휘 'signal'을 레포 도구가 먼저 받는다. 시트(GAS v5.21 DECISION_INBOX.SOURCES)는
# Cowork가 패치할 때까지 이 어휘의 행을 「source 어휘 밖」으로 건너뛴다.
GAS_PATCH_PENDING = {"signal"}


def test_GAS_패치와_머리글_어휘가_같다() -> None:
    gs = (REPO / "gas" / "Code_v5.21_붙여넣기용.gs.txt").read_text(encoding="utf-8")
    for word in di.PROPOSED_HEADER + di.HUMAN_COLS + list(di.SOURCES) + list(di.KINDS) + list(di.DECISIONS):
        if word in GAS_PATCH_PENDING:
            continue
        assert f"'{word}'" in gs, word
    # 대기 목록은 실제로 GAS에 아직 없는 낱말만 — GAS가 패치되면 이 목록에서 지워야 시험이 계속 의미를 가진다
    for word in GAS_PATCH_PENDING:
        assert f"'{word}'" not in gs, f"{word}가 GAS에 들어갔다 — GAS_PATCH_PENDING에서 지운다"
    assert f"'{di.INBOX_FILE}'" in gs


def test_GAS_순수_함수를_node로_실제_제안_파일에_돌린다() -> None:
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    files = di.proposed_files()
    r = subprocess.run([node, str(REPO / "tests" / "gas_decision_inbox_check.js"),
                        str(REPO / "gas" / "Code_v5.21_붙여넣기용.gs.txt"), str(files[0])],
                       capture_output=True, text=True, timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


def test_GAS_패치의_같은_행_열쇠가_파이썬과_같다() -> None:
    """v5.21(원판)과 v5.21.1(붙여 넣은 시트용 한 줄) 둘 다 tools/decision_inbox.py row_key와 같은 열을 쓴다."""
    import re

    want = ["proposed_on", "source", "kind", "proposal"]
    assert di.row_key(dict(zip(want, "abcd", strict=True)) | {"ticker": "X"}) == "a|b|c|d"
    for name, pat in [("Code_v5.21_붙여넣기용.gs.txt", r"KEY: \[([^\]]+)\]"),
                      ("Code_v5.21.1_붙여넣기용.gs.txt", r"DECISION_INBOX\.KEY = \[([^\]]+)\]")]:
        m = re.search(pat, (REPO / "gas" / name).read_text(encoding="utf-8"))
        assert m, name
        assert re.findall(r"'([^']+)'", m.group(1)) == want, name
