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
from datetime import date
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
    rows = [GOOD + ["승인", "2026-10-08", ""], GOOD + ["", "", ""], GOOD + ["몰라", "2026-10-08", ""],
            GOOD + ["보류", "2026-10-08", "다음 주"]]
    p = _write_inbox(root, di.INBOX_HEADER_V1, rows)
    s = di.summarize(p)
    assert s == {"행": 4, "대기": 1, "건너뜀": 1, "승인": 1, "기각": 0, "보류": 1}


def _write_inbox(root: Path, header: list[str], rows: list[list[str]]) -> Path:
    p = root / "ops" / "ledgers" / di.INBOX_FILE
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    p.write_text("\ufeff" + b.getvalue(), encoding="utf-8")
    return p


def test_옛_9열_사본도_계속_읽는다(tmp_path: Path) -> None:
    root = _root(tmp_path)
    assert di.INBOX_HEADER_V1 == di.INBOX_HEADER[:9] and di.INBOX_HEADER[9:] == ["confidence", "expected"]
    p = _write_inbox(root, di.INBOX_HEADER_V1, [GOOD + ["승인", "2026-10-08", ""], GOOD + ["", "", ""]])
    assert di.summarize(p) == {"행": 2, "대기": 1, "건너뜀": 0, "승인": 1, "기각": 0, "보류": 0}
    # 관문 · 웹도 옛 9열을 읽는다
    assert rg.inbox_week(p, date(2026, 10, 8))["처리"] == 1


def test_v2_사본은_저널_열을_개수만_센다(tmp_path: Path) -> None:
    root = _root(tmp_path)
    p = _write_inbox(root, di.INBOX_HEADER, [
        GOOD + ["승인", "2026-10-08", "", "4", "다음 분기 마진 개선"],
        GOOD + ["기각", "2026-10-08", "", "", ""],                 # 빈칸 허용
        GOOD + ["보류", "2026-10-08", "", "6", ""],                # 범위 밖
        GOOD + ["", "", "", "", "a" * 121]])                       # 120자 초과
    s = di.summarize(p)
    assert s == {"행": 4, "대기": 1, "건너뜀": 0, "승인": 1, "기각": 1, "보류": 1,
                 "확신도기록": 1, "예상기록": 1, "저널오류": 2}
    assert rg.inbox_week(p, date(2026, 10, 8))["처리"] == 3


def test_저널_열_검증_규칙() -> None:
    ok = ["", "1", "5", " 3 "]
    assert all(di.journal_problem({"confidence": c}) == "" for c in ok)
    for bad in ("0", "6", "3.5", "-1", "abc", "٣"):
        assert di.journal_problem({"confidence": bad}), bad
    assert di.journal_problem({"expected": "가" * 120}) == ""
    assert di.journal_problem({"expected": "가" * 121})
    assert di.journal_problem({"expected": "두\n줄"})
    assert di.journal_problem({}) == ""


def test_관문_도구와_머리글_어휘가_같다() -> None:
    assert di.INBOX_HEADER == rg.INBOX_HEADER and di.INBOX_HEADER_V1 == rg.INBOX_HEADER_V1
    assert tuple(di.DECISIONS) == tuple(rg.INBOX_DECISIONS)
    assert di.INBOX_FILE == rg.INBOX_LOG


# B-2 · R-4(2026-10-09): 시트가 실제로 쓰는 어휘는 v5.21 원판 + v5.21.1 + v5.23(맨 끝에 붙인 판들)을 이어 붙인 것이다.
# v5.23이 source 'signal'과 사람 열 confidence · expected를 더했다 — 레포 어휘 전부가 시트에 있어야 한다.
GAS_INBOX_FILES = ("Code_v5.21_붙여넣기용.gs.txt", "Code_v5.21.1_붙여넣기용.gs.txt", "Code_v5.23_붙여넣기용.gs.txt")


def test_GAS_패치와_머리글_어휘가_같다() -> None:
    gs = "\n".join((REPO / "gas" / n).read_text(encoding="utf-8") for n in GAS_INBOX_FILES)
    for word in di.PROPOSED_HEADER + di.HUMAN_COLS + list(di.SOURCES) + list(di.KINDS) + list(di.DECISIONS):
        assert f"'{word}'" in gs, word
    assert f"'{di.INBOX_FILE}'" in gs


def test_GAS_v523이_사람_열과_출처를_파이썬과_같은_순서로_다시_정한다() -> None:
    import re

    gs = (REPO / "gas" / "Code_v5.23_붙여넣기용.gs.txt").read_text(encoding="utf-8")
    m = re.search(r"DECISION_INBOX\.HUMAN = \[([^\]]+)\]", gs)
    assert m and re.findall(r"'([^']+)'", m.group(1)) == di.HUMAN_COLS
    m = re.search(r"DECISION_INBOX\.SOURCES = \[([^\]]+)\]", gs)
    assert m and tuple(re.findall(r"'([^']+)'", m.group(1))) == di.SOURCES
    assert f"EXPECTED_MAX: {di.EXPECTED_MAX}" in gs
    lo, hi = di.CONFIDENCE_RANGE
    assert f"CONFIDENCE: {[str(i) for i in range(lo, hi + 1)]}" in gs   # ['1', '2', '3', '4', '5']


def test_GAS_v523_순수_함수를_node로_돌린다() -> None:
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    files = di.proposed_files()
    r = subprocess.run([node, str(REPO / "tests" / "gas_decision_journal_check.js"),
                        *(str(REPO / "gas" / n) for n in GAS_INBOX_FILES), str(files[0]), ",".join(di.INBOX_HEADER)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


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


# ── AI 저널 의견(2026-10-09 · v5.24) — 사람 열은 그대로 사람 몫, AI 의견은 따로 둔 파일 · 탭 옆 열 ──

AI_GOOD = ["2026-10-08", "session", "확인요청", "이름이 맞는지 확인", "4", "맞다 — 수정 없음", "근거 ops/ledgers/x.csv"]


def test_AI_의견_파일_검사(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _w(root, [GOOD])
    name = "decision_journal_ai_20261009.csv"
    assert di.check_ai_file(_w(root, [AI_GOOD], name=name, header=di.AI_HEADER), root) == []
    bad = {
        "제안에 없는 행": AI_GOOD[:3] + ["없는 제안"] + AI_GOOD[4:],
        "확신도 6": AI_GOOD[:4] + ["6"] + AI_GOOD[5:],
        "확신도 빈칸": AI_GOOD[:4] + [""] + AI_GOOD[5:],
        "예상 두 줄": AI_GOOD[:5] + ["두\n줄"] + AI_GOOD[6:],
        "근거 빈칸": AI_GOOD[:6] + [""],
    }
    for why, row in bad.items():
        assert di.check_ai_file(_w(root, [row], name=name, header=di.AI_HEADER), root), why
    assert di.check_ai_file(_w(root, [AI_GOOD, AI_GOOD], name=name, header=di.AI_HEADER), root)
    # 사람 열 이름을 쓰면 머리글에서 막는다
    human = di.AI_HEADER[:4] + ["confidence", "expected", "ai_basis"]
    probs = di.check_ai_file(_w(root, [AI_GOOD], name=name, header=human), root)
    assert probs and "사람 열" in probs[0]
    assert di.check_ai_file(_w(root, [AI_GOOD], name="journal_ai.csv", header=di.AI_HEADER), root)


def test_AI_열은_사람_열_내보내기_머리글과_겹치지_않는다() -> None:
    assert not set(di.AI_HEADER[4:]) & set(di.INBOX_HEADER)
    assert di.AI_HEADER[:4] == ["proposed_on", "source", "kind", "proposal"]   # = row_key 열


def test_레포의_AI_의견_파일이_모두_통과한다() -> None:
    files = di.ai_files()
    assert files, "ops/ledgers/decision_journal_ai_*.csv 가 하나는 있다"
    for f in files:
        assert di.check_ai_file(f) == [], f.name


def test_GAS_v524_순수_함수를_node로_돌린다() -> None:
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    gs = [str(REPO / "gas" / n) for n in (*GAS_INBOX_FILES, "Code_v5.24_붙여넣기용.gs.txt")]
    props = ";".join(str(p) for p in di.proposed_files())
    r = subprocess.run([node, str(REPO / "tests" / "gas_decision_journal_ai_check.js"), *gs, props,
                        str(di.ai_files()[-1])],
                       capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


def test_GAS_v524_runAll은_v522_단계를_그대로_두고_한_줄만_더한다() -> None:
    def steps(path: Path) -> list[str]:
        t = path.read_text(encoding="utf-8")
        body = t[t.rindex("function runAll()"):]
        return [ln.strip() for ln in body.splitlines()[1:] if ln.strip() and ln.strip() != "}"]
    old = steps(REPO / "gas" / "Code_v5.22_붙여넣기용.gs.txt")
    new = steps(REPO / "gas" / "Code_v5.24_붙여넣기용.gs.txt")
    assert [s for s in new if "refreshDecisionJournalAi_" not in s] == old
    i = next(n for n, s in enumerate(new) if "refreshDecisionJournalAi_" in s)
    assert "refreshDecisionInbox_" in new[i - 1]


# ── B-4 프리모템 (2026-10-09) ───────────────────────────────────────────────────
RULE_GOOD = ["2026-10-08", "session", "AAA", "규칙", "문턱을 정한다", "ops/ledgers/x.csv"]
PM_GOOD = ["2026-10-08", "session", "규칙", "문턱을 정한다",
           "근거가 하나뿐이다 — ops/ledgers/x.csv", "표본이 짧다 — ops/ledgers/x.csv", "정의가 갈린다 — docs/ARCHITECTURE.md",
           "2026-11-05"]
PM_NAME = "decision_premortem_20261009.csv"


def _pm(root: Path, rows: list[list[str]], **kw) -> Path:
    return _w(root, rows, name=PM_NAME, header=kw.pop("header", di.PREMORTEM_HEADER), **kw)


def test_프리모템_바른_파일은_통과한다(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _w(root, [RULE_GOOD])
    assert di.check_premortem_file(_pm(root, [PM_GOOD]), root) == []


def test_프리모템_나쁜_행을_막는다(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _w(root, [RULE_GOOD, GOOD])
    long = "가" * 110 + " — ops/ledgers/x.csv"          # 120자 초과
    exact = "가" * (di.PREMORTEM_REASON_MAX - len(" ops/x.csv")) + " ops/x.csv"
    assert len(exact) == di.PREMORTEM_REASON_MAX
    assert di.check_premortem_file(_pm(root, [PM_GOOD[:4] + [exact] + PM_GOOD[5:]]), root) == []   # 120자는 통과
    bad = {
        "제안에 없는 행": PM_GOOD[:3] + ["없는 제안"] + PM_GOOD[4:],
        "이유 빈칸": PM_GOOD[:4] + [""] + PM_GOOD[5:],
        "120자 초과": PM_GOOD[:4] + [long] + PM_GOOD[5:],
        "근거 경로 없음": PM_GOOD[:4] + ["경로 없는 문장이다"] + PM_GOOD[5:],
        "이유 두 줄": PM_GOOD[:4] + ["두\n줄 ops/x.csv"] + PM_GOOD[5:],
        "이유 중복": PM_GOOD[:4] + [PM_GOOD[5]] + PM_GOOD[5:],
        "확인일 형식": PM_GOOD[:7] + ["11/05"],
        "확인일이 제안일보다 앞": PM_GOOD[:7] + ["2026-10-01"],
        "확인요청은 대상 아님": ["2026-10-08", "session", "확인요청", "이름이 맞는지 확인"] + PM_GOOD[4:],
    }
    for why, row in bad.items():
        assert di.check_premortem_file(_pm(root, [row]), root), why
    assert di.check_premortem_file(_pm(root, [PM_GOOD, PM_GOOD]), root)          # 같은 행 두 번
    assert di.check_premortem_file(_pm(root, [PM_GOOD], header=di.PREMORTEM_HEADER[:7]), root)   # 머리글 다름
    assert di.check_premortem_file(_pm(root, [PM_GOOD], bom=False), root)
    assert di.check_premortem_file(_pm(root, [PM_GOOD], nl="\r\n"), root)
    assert di.check_premortem_file(_w(root, [PM_GOOD], name="premortem.csv", header=di.PREMORTEM_HEADER), root)


def test_프리모템_열쇠_열은_제안_파일과_같다() -> None:
    assert di.PREMORTEM_HEADER[:4] == ["proposed_on", "source", "kind", "proposal"]
    assert di.PREMORTEM_KINDS == ("편입", "규칙")


def test_레포의_프리모템_파일이_모두_통과한다() -> None:
    files = di.premortem_files()
    assert files, "ops/ledgers/decision_premortem_*.csv 가 하나는 있다"
    for f in files:
        assert di.check_premortem_file(f) == [], f.name


def test_레포의_편입_규칙_행은_모두_프리모템이_있다() -> None:
    # 기준일 없음 — 이후에 들어오는 제안도 프리모템 없이는 이 시험과 --check-premortem을 못 지난다
    assert di.missing_premortem() == []


def test_프리모템_없는_새_규칙_제안을_막는다(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _w(root, [RULE_GOOD, GOOD])                      # 규칙 1행 + 확인요청 1행
    assert len(di.missing_premortem(root)) == 1      # 확인요청은 대상 아님
    _pm(root, [PM_GOOD])
    assert di.missing_premortem(root) == []
    later = RULE_GOOD[:1] + ["session", "AAA", "편입", "다른 날 편입 제안", "ops/ledgers/x.csv"]
    later[0] = "2026-10-10"
    _w(root, [later], name="decision_inbox_proposed_20261010.csv")      # 기준일 이후 제안
    assert len(di.missing_premortem(root)) == 1


def test_깨진_프리모템_파일이_있어도_역방향_검사는_죽지_않는다(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    _w(root, [RULE_GOOD])
    broken = root / "ops" / "ledgers" / PM_NAME
    broken.write_bytes(b"\xef\xbb\xbf\xff\xfe broken")          # UTF-8이 아니다
    assert len(di.missing_premortem(root)) == 1                     # 크래시 없이 「프리모템 없음」으로 센다
    monkeypatch.setattr(di, "REPO", root)
    assert di.main(["--check-premortem", str(broken)]) == 1         # 통제된 NG


def test_CLI_check_premortem_종료코드(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    _w(root, [RULE_GOOD])
    ok = _pm(root, [PM_GOOD])
    monkeypatch.setattr(di, "REPO", root)
    assert di.main(["--check-premortem", str(ok)]) == 0
    bad = _pm(root, [PM_GOOD[:4] + [""] + PM_GOOD[5:]])
    assert di.main(["--check-premortem", str(bad)]) == 1
    # 프리모템이 없는 새 규칙 제안이 있으면 파일 인자가 있어도 종료코드 1
    later = ["2026-10-10", "session", "AAA", "규칙", "프리모템 없는 규칙", "ops/ledgers/x.csv"]
    _w(root, [later], name="decision_inbox_proposed_20261010.csv")
    assert di.main(["--check-premortem", str(ok)]) == 1


# ── 프리모템 옆 열(2026-10-09 · GAS v5.25 · B-4) ──

def test_GAS_v525_순수_함수를_node로_돌린다() -> None:
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    gs = [str(REPO / "gas" / n) for n in (*GAS_INBOX_FILES, "Code_v5.24_붙여넣기용.gs.txt", "Code_v5.25_붙여넣기용.gs.txt")]
    props = ";".join(str(p) for p in di.proposed_files())
    r = subprocess.run([node, str(REPO / "tests" / "gas_decision_premortem_check.js"), *gs, props,
                        str(di.ai_files()[-1]), str(di.premortem_files()[-1])],
                       capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


def test_GAS_v525_runAll은_v524_단계를_그대로_두고_한_줄만_더한다() -> None:
    def steps(path: Path) -> list[str]:
        t = path.read_text(encoding="utf-8")
        body = t[t.rindex("function runAll()"):]
        return [ln.strip() for ln in body.splitlines()[1:] if ln.strip() and ln.strip() != "}"]
    old = steps(REPO / "gas" / "Code_v5.24_붙여넣기용.gs.txt")
    new = steps(REPO / "gas" / "Code_v5.25_붙여넣기용.gs.txt")
    assert [s for s in new if "refreshDecisionPremortem_" not in s] == old
    i = next(n for n, s in enumerate(new) if "refreshDecisionPremortem_" in s)
    assert "refreshDecisionJournalAi_" in new[i - 1]


def test_GAS_v525_어휘와_열이_파이썬과_같다() -> None:
    import re

    gs = (REPO / "gas" / "Code_v5.25_붙여넣기용.gs.txt").read_text(encoding="utf-8")
    m = re.search(r"KINDS: \[([^\]]+)\]", gs)
    assert m and tuple(re.findall(r"'([^']+)'", m.group(1))) == tuple(di.PREMORTEM_KINDS)
    for col in di.PREMORTEM_HEADER[4:]:
        assert col in gs, col
