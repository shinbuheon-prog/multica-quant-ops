"""`.ps1`이 기기에서 깨지지 않는지 검사한다.

★ 왜 이 시험이 있는가 (2026-09-21)
  Windows PowerShell 5.1은 BOM이 없으면 UTF-8 파일을 ANSI(한국어 환경은 CP949)로 읽는다.
  한글이 깨지는 데서 끝나지 않는다 — 깨진 바이트가 파서까지 망가뜨려 엉뚱한 줄에서
  죽는다. `ops/tag-refresh.ps1`이 실제로 그렇게 났다.

  `ops/backup-ledgers.ps1`은 한글이 **주석이 아니라 경로**다
  (`Desktop\\AI투자시스템`, `06_데이터·대장`). 깨지면 되살릴 수 없는 파일을 지키는
  스크립트가 엉뚱한 폴더를 보고, 아무것도 담지 못한 채 조용히 끝난다.

★ 왜 고치는 것으로 끝내지 않는가
  세 파일에 BOM을 붙이고 끝내면 다음에 새로 만드는 `.ps1`에서 또 난다.
  이 레포의 방식대로 주장이 아니라 검사로 둔다 — `**/*.ps1`을 훑으므로
  앞으로 어디에 생기든 걸린다.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BOM = b"\xef\xbb\xbf"
HANGUL = re.compile("[가-힣]")


def _scripts() -> list[Path]:
    found = sorted(REPO_ROOT.rglob("*.ps1"))
    assert found, "`.ps1`을 하나도 못 찾았다 — 검사가 아무것도 안 보고 통과하고 있다"
    return found


def _rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def test_hangul_scripts_start_with_a_utf8_bom() -> None:
    """한글이 든 `.ps1`은 BOM으로 시작해야 한다."""
    missing = []
    for path in _scripts():
        raw = path.read_bytes()
        if raw.startswith(BOM):
            continue
        if HANGUL.search(raw.decode("utf-8", errors="replace")):
            missing.append(_rel(path))

    assert not missing, (
        "한글이 든 .ps1인데 UTF-8 BOM이 없습니다: "
        + ", ".join(missing)
        + " — PowerShell 5.1이 CP949로 읽어 한글과 파서가 함께 깨집니다. "
        "고치는 법: 파일 맨 앞에 EF BB BF 3바이트를 붙이십시오 "
        "(ops/tag-refresh.ps1이 그렇게 돼 있습니다)."
    )


def test_scripts_without_hangul_are_not_forced_to_carry_a_bom() -> None:
    """한글이 없으면 BOM을 요구하지 않는다.

    쓰지도 않을 변경을 13개 파일에 강요하지 않기 위해서다. 동시에, 한글 없는
    파일이 실제로 남아 있는지도 여기서 확인한다 — 하나도 없다면 위 시험의
    「한글이 있을 때만」이라는 단서가 아무 일도 안 하고 있다는 뜻이다.
    """
    bomless_and_clean = [
        _rel(p)
        for p in _scripts()
        if not (raw := p.read_bytes()).startswith(BOM)
        and not HANGUL.search(raw.decode("utf-8", errors="replace"))
    ]
    assert bomless_and_clean, "한글 없는 .ps1이 하나도 없다 — 이 면제 규칙이 비어 있다"


def test_scripts_use_lf_line_endings() -> None:
    """`.gitattributes`가 `eol=lf`라고 적어 둔 것을 값으로 확인한다."""
    crlf = [_rel(p) for p in _scripts() if b"\r\n" in p.read_bytes()]
    assert not crlf, (
        "CRLF로 저장된 .ps1이 있습니다: "
        + ", ".join(crlf)
        + " — .gitattributes가 `* text=auto eol=lf`로 못박아 둔 관례와 어긋납니다."
    )


def test_the_scripts_we_already_fixed_stay_fixed() -> None:
    """고쳐 둔 셋이 되돌아가지 않았는지 이름을 적어 확인한다.

    위 시험은 「한글이 있으면」이라는 조건을 탄다. 누군가 한글을 지워서
    조건을 비껴가면 통과해 버리므로, 기기에서 실제로 부르는 셋은 이름으로 못박는다.
    """
    for name in ("tag-refresh.ps1", "tag-show.ps1", "backup-ledgers.ps1"):
        path = REPO_ROOT / "ops" / name
        assert path.exists(), f"ops/{name}이 사라졌습니다"
        assert path.read_bytes().startswith(BOM), f"ops/{name}의 BOM이 없어졌습니다"


def test_param_block_is_the_first_statement() -> None:
    """`param()` 위에 실행문을 두면 PowerShell이 스크립트를 통째로 거부한다.

    ★ 왜 이 시험이 있는가 (2026-09-21)
      래퍼에 `function Write-RepoStamp`를 넣으면서 `param()` **위**에 뒀다.
      PowerShell에서 `param`은 스크립트의 첫 실행문이어야 하고 함수 정의도 실행문이라,
      그대로 나갔으면 기기에서 파싱 단계부터 죽었다. 이 컨테이너에는 PowerShell이 없어
      돌려 볼 수가 없으므로, 적어도 이 한 가지는 값으로 막는다.

      주석과 빈 줄은 `param()` 위에 있어도 된다 — 세 스크립트 다 머리글을 거기에 둔다.

    잡지 못하는 것: 괄호 짝, 따옴표, cmdlet 이름 같은 진짜 문법. 그건 기기에서만 안다.
    """
    offenders: list[str] = []
    for path in _scripts():
        lines = path.read_bytes().decode("utf-8-sig").splitlines()
        for number, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("<#"):  # 블록 주석은 여기서 다루지 않는다
                break
            has_param_below = any(
                later.strip().lower().startswith("param(") for later in lines[number:]
            )
            if not stripped.lower().startswith("param") and has_param_below:
                offenders.append(f"{_rel(path)}:{number} — {stripped[:60]}")
            break

    assert not offenders, (
        "param() 앞에 실행문이 있습니다: "
        + ", ".join(offenders)
        + " — PowerShell은 param을 스크립트의 첫 실행문으로만 받습니다. "
        "그 줄을 param() 블록 아래로 옮기십시오."
    )


def test_push_results는_push_뒤에만_IR_캐시를_갱신한다() -> None:
    """IR 캐시 갱신(tools\\ir_unpack.py)은 push 루프 뒤나 「커밋할 것 없음」 갈래에서만 부른다.

    push 앞에서 부르면 캐시 실패가 결과 반영을 막을 수 있다. 함수 정의 안의 호출은 정의일 뿐이라 센다.
    """
    text = (REPO_ROOT / "tools" / "push_results.ps1").read_text(encoding="utf-8-sig")
    assert "python tools\\ir_unpack.py" in text, "IR 캐시 갱신 호출이 없다"
    push_loop = text.index("git push")
    define = text.index("function Update-IrText")
    calls = [m.start() for m in re.finditer(r"Update-IrText", text) if m.start() != define + len("function ")]
    assert len(calls) == 2, f"호출은 둘이어야 한다(커밋할 것 없음 · push 뒤): {len(calls)}"
    no_change = text.index("커밋할 것 없음")
    assert any(no_change < c < push_loop for c in calls), "「커밋할 것 없음」 갈래에서 부르지 않는다"
    assert any(c > push_loop for c in calls), "push 루프 뒤에서 부르지 않는다"
    assert "try {" in text[define:push_loop], "캐시 갱신 실패가 push 결과에 번지지 않게 try로 감싸야 한다"


# ── Windows(cp949)에서 git 출력을 읽다 죽는 것을 소스에서 막는다 (2026-09-29) ─────────────────────
#   `subprocess.run(..., text=True)`는 기기 로캘 인코딩으로 읽는다. 한국어 Windows는 cp949라 UTF-8 한글 파일명이
#   든 `git ls-files` 출력에서 UnicodeDecodeError → stdout=None → AttributeError로 죽었다(PC 화면 실측).
#   CI(리눅스)에서는 안 보이는 결함이라, 소스에서 「text=True면 encoding도 준다」를 강제한다.

WINDOWS_SAFE_TOOLS = ("tools/check_*.py", "tools/backfill_label_provenance.py")


def _text_calls_without_encoding(source: str) -> list[int]:
    """subprocess 호출 중 text=True(또는 universal_newlines=True)인데 encoding이 없는 줄 번호."""
    import ast

    bad: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name not in {"run", "Popen", "check_output", "check_call"}:
            continue
        if isinstance(func, ast.Attribute) and getattr(func.value, "id", "") != "subprocess":
            continue
        kw = {k.arg: k.value for k in node.keywords if k.arg}
        is_text = any(
            isinstance(kw.get(key), ast.Constant) and kw[key].value is True for key in ("text", "universal_newlines")
        )
        if is_text and "encoding" not in kw:
            bad.append(node.lineno)
    return bad


def test_check_도구는_text_True면_encoding도_준다() -> None:
    found = {p for pattern in WINDOWS_SAFE_TOOLS for p in REPO_ROOT.glob(pattern)}
    assert found, "검사 대상 도구를 못 찾았다"
    offenders = {
        _rel(p): lines
        for p in sorted(found)
        if (lines := _text_calls_without_encoding(p.read_text(encoding="utf-8")))
    }
    assert not offenders, (
        f"text=True인데 encoding이 없다(Windows cp949에서 한글 파일명을 읽다 죽는다): {offenders} — "
        "encoding=\"utf-8\", errors=\"replace\"를 함께 준다"
    )


def test_encoding_검사가_옛_코드를_실제로_잡는다() -> None:
    """검사가 아무것도 안 보고 통과하지 않는지 — 고치기 전 모양을 넣어 빨개지는 것을 확인한다."""
    old = 'import subprocess\nout = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True)\n'
    assert _text_calls_without_encoding(old) == [2]
    fixed = old.replace("text=True,", 'text=True, encoding="utf-8",')
    assert _text_calls_without_encoding(fixed) == []
