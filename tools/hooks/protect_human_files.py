"""사람 소유 파일 보호 훅 — Claude Code PreToolUse (2026-09-29 P0 작업 1 · 같은 날 오탐·우회 보강).

★ 왜
  CLAUDE.md 절대 규칙 「사람 소유 파일은 덮어쓰지 않는다」는 지금까지 문장뿐이었다. 2026-09-28에는 레포만 고친
  candidate_rules.json이 06 구버전으로 조용히 되돌아갔고, 09-26에는 세션 커밋이 panel_merged.csv를 직접 고쳤다.
  에이전트가 늘면(P0 서브에이전트 3개) 문장으로 막는 자리는 더 새므로, 도구 호출 직전에 훅이 막는다.

★ 무엇을 막나
  · Write · Edit · MultiEdit(file_path) · NotebookEdit(notebook_path) — 끝 파일명이 목록과 같으면 deny
  · Bash — 명령을 **셸처럼 읽어**(따옴표·heredoc·연산자를 구분) 실제로 쓰는 자리에 보호 파일명이 있을 때만 deny (2026-09-29 「좁게」)
    쓰기로 보는 것: 리디렉션(`>` `>>` `>|` `&>`, 대상이 따옴표여도) · tee · sed/perl/awk 제자리 편집(-i, -pi, -ri, -i inplace) ·
    cp/mv/install/rsync/ln의 목적지(폴더면 원본 이름) · `git mv`(원본·목적지) · `git rm` · `git checkout|restore <파일>` ·
    dd of= · rm/del/truncate · PowerShell Set-Content/Add-Content/Out-File/Clear-Content/Remove-Item/Copy-Item/Move-Item ·
    `bash -c`·`sh -c`·`powershell -Command` 안의 명령(재귀) ·
    인라인 파이썬(`python -c`, `python - <<EOF`)에서 보호 파일명 근처(±200자)의 쓰기 호출(open 'w'/'a'/'x', write_text, to_csv,
    shutil, os.replace/rename/remove …)
  · 목록은 ops/ledgers/protected_files.json 한 곳. 이 파일은 목록만 읽는다.

★ 이전 판에서 고친 것 (2026-09-29 실측)
  · 오탐: 따옴표 안 글자(`echo "a > core_watch.csv"`, 커밋 메시지의 `-> 파일명`)와 heredoc 본문(`git commit -F - <<'EOF' …`)을 쓰기로 읽었다.
    이제 따옴표 밖 연산자만 보고, heredoc 본문은 건너뛴다(인라인 파이썬 본문만 따로 본다)
  · 우회: `git mv` · `dd of=` · `rsync` 목적지 · `python -c "open(…,'w')"`를 통과시켰다

★ 막지 않는 것 (한계 — docs/P0_멀티에이전트_기반_착수.md 「구현 메모」)
  · 정해진 도구(add_ticker.py · quality_drafts.py --promote/--compose) — 파일명을 쓰기 인자로 받지 않는다. 그게 정식 경로다
  · 읽기 인자(`--judgment 06/judgment_scores.csv`)·cat·grep 같은 읽기
  · 파일명을 변수로 조립하거나(`open(path,'w')`, 파일명 쪼개 이어 붙이기) 스크립트 **파일** 안에서 쓰는 것 — 문자열로 읽는 한계.
    이것은 사고 방지이지 보안 경계가 아니다
  · 보호 파일을 **읽고** 근처에서 다른 파일에 쓰는 인라인 파이썬은 막힐 수 있다(오탐) — 스크립트 파일로 만들어 돌린다

★ 목록을 못 읽으면 막는다(fail-closed) — Write·Edit는 전부, Bash는 쓰기가 보이는 명령만. 보호가 조용히 꺼지면 안 된다.
  파서가 예외를 내면 보호 파일명이 명령에 들어 있을 때만 막는다(파서 버그로 모든 Bash가 잠기는 것을 피한다).

★ 쓰는 법
  .claude/settings.json hooks.PreToolUse 가 부른다 (stdin = 훅 입력 JSON, 막을 때 stdout = 판정 JSON)
  python tools/hooks/protect_human_files.py --self-test
"""
import json
import os
import re
import sys
from pathlib import Path

LIST_REL = Path("ops/ledgers/protected_files.json")
FILE_TOOLS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
REMOVE_CMDS = {"rm", "del", "erase", "truncate", "remove-item", "ri", "clear-content", "clc"}
CONTENT_CMDS = {"set-content", "sc", "add-content", "ac", "out-file", "tee-object"}
COPY_CMDS = {"cp", "mv", "install", "copy", "move", "copy-item", "cpi", "move-item", "mi", "rsync", "ln"}
INPLACE_CMDS = {"sed", "perl", "awk", "gawk"}
PYTHON_CMDS = {"python", "python3", "py", "python.exe"}
SHELL_CMDS = {"bash", "sh", "zsh", "dash", "ksh", "pwsh", "powershell"}
GIT_PATH_CMDS = {"checkout", "restore", "rm", "mv"}
PY_WRITE = re.compile(
    r"""open\([^)]*['"][wax][bt+]*['"]|\.write_text\(|\.write_bytes\(|\.to_csv\(|\.to_json\(|\.to_excel\(|"""
    r"""shutil\.(?:copy|copyfile|move|copy2)\(|os\.(?:replace|rename|remove|unlink)\(|\.unlink\(|\.truncate\(|json\.dump\(|\.writelines?\(""")
PY_WINDOW = 200
MAX_DEPTH = 3


def repo_root():
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[2]


def load_protected(path=None):
    """보호 목록(소문자 파일명 집합). 못 읽으면 None — 호출자가 막는다."""
    path = path or repo_root() / LIST_REL
    try:
        names = json.loads(Path(path).read_text(encoding="utf-8"))["files"]
        return {str(n).strip().lower() for n in names if str(n).strip()}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def base(path):
    """경로 끝 파일명(소문자). 역슬래시·따옴표를 정리한다."""
    p = str(path).strip().strip("\"'").replace("\\", "/").rstrip("/")
    return p.rsplit("/", 1)[-1].lower()


# ── 셸처럼 읽기 ──────────────────────────────────────────────────────────────

def _new_seg():
    return {"tokens": [], "redirects": [], "heredoc": ""}


def scan(command):
    """명령 문자열 → 세그먼트 목록. 세그먼트 = {tokens, redirects, heredoc}.

    따옴표 안의 연산자는 글자로 본다. `; && || | & ( ) 백틱 개행`은 세그먼트를 가른다.
    `> >> >| &>`의 대상은 redirects에, `<` 입력 대상은 버린다. `<<TAG` heredoc 본문은 세그먼트에 붙여 두되 tokens에는 안 넣는다.
    """
    segs = [_new_seg()]
    n = len(command)
    i = 0
    buf = []
    has_tok = False
    quoted_only = True  # 토큰 전체가 따옴표로만 이뤄졌나(빈 문자열 토큰 구분용은 아니고, 숫자 fd 판정용)
    mode = None  # 다음 토큰의 용도: 'out'(쓰기 대상) · 'in'(입력, 버림)
    pending = []  # (tag, strip_tabs, seg) — 줄 끝에서 본문을 읽는다

    def cur():
        return segs[-1]

    def end_tok():
        nonlocal buf, has_tok, quoted_only, mode
        if not has_tok:
            return
        tok = "".join(buf)
        if mode == "out":
            cur()["redirects"].append(tok)
        elif mode == "in":
            pass
        else:
            cur()["tokens"].append(tok)
        buf, has_tok, quoted_only, mode = [], False, True, None

    def end_seg():
        end_tok()
        if segs[-1]["tokens"] or segs[-1]["redirects"] or segs[-1]["heredoc"]:
            segs.append(_new_seg())

    while i < n:
        ch = command[i]
        if ch == "'":
            j = command.find("'", i + 1)
            j = n if j < 0 else j
            buf.append(command[i + 1:j])
            has_tok = True
            i = j + 1
            continue
        if ch == '"':
            j = i + 1
            part = []
            while j < n and command[j] != '"':
                if command[j] == "\\" and j + 1 < n and command[j + 1] in '"\\$`':
                    part.append(command[j + 1])
                    j += 2
                    continue
                part.append(command[j])
                j += 1
            buf.append("".join(part))
            has_tok = True
            i = j + 1
            continue
        if ch in " \t":
            end_tok()
            i += 1
            continue
        if ch == "\n":
            end_seg()
            i += 1
            while pending:  # heredoc 본문: 태그 줄까지 건너뛰며 세그먼트에 모아 둔다
                tag, strip_tabs, seg = pending.pop(0)
                body = []
                while i < n:
                    eol = command.find("\n", i)
                    eol = n if eol < 0 else eol
                    line = command[i:eol]
                    i = eol + 1
                    if (line.lstrip("\t") if strip_tabs else line).rstrip("\r") == tag:
                        break
                    body.append(line)
                seg["heredoc"] += "\n".join(body) + "\n"
            continue
        if ch == "#" and not has_tok:
            eol = command.find("\n", i)
            i = n if eol < 0 else eol
            continue
        if ch in ";()`{}":
            end_seg()
            i += 1
            continue
        if ch == "|":
            if command[i:i + 2] == "||":
                end_seg()
                i += 2
            else:
                end_seg()
                i += 1
            continue
        if ch == "&":
            nxt = command[i + 1:i + 2]
            if nxt == ">":  # &> · &>>
                end_tok()
                i += 3 if command[i + 2:i + 3] == ">" else 2
                mode = "out"
                continue
            end_seg()
            i += 2 if nxt == "&" else 1
            continue
        if ch == ">":
            fd_only = has_tok and "".join(buf).isdigit()
            if fd_only:
                buf, has_tok = [], False  # `2>`의 2는 fd
            else:
                end_tok()
            i += 1
            if command[i:i + 1] == ">":
                i += 1
            if command[i:i + 1] == "&":  # >&2 · >&- : fd 복제
                j = i + 1
                while j < n and (command[j].isdigit() or command[j] == "-"):
                    j += 1
                i = j
                continue
            if command[i:i + 1] == "|":
                i += 1
            mode = "out"
            continue
        if ch == "<":
            if command[i:i + 2] == "<<" and command[i:i + 3] != "<<<":
                i += 2
                strip_tabs = command[i:i + 1] == "-"
                if strip_tabs:
                    i += 1
                while i < n and command[i] in " \t":
                    i += 1
                tag = []
                if i < n and command[i] in "'\"":
                    q = command[i]
                    j = command.find(q, i + 1)
                    j = n if j < 0 else j
                    tag.append(command[i + 1:j])
                    i = j + 1
                else:
                    while i < n and command[i] not in " \t\n;|&<>()":
                        tag.append(command[i])
                        i += 1
                end_tok()
                pending.append(("".join(tag), strip_tabs, cur()))
                continue
            end_tok()
            i += 3 if command[i:i + 3] == "<<<" else 1
            mode = "in"
            continue
        buf.append(ch)
        has_tok = True
        i += 1
    end_seg()
    return [s for s in segs if s["tokens"] or s["redirects"] or s["heredoc"]]


def _positional(args):
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if a.startswith("-"):
            # PowerShell의 값 받는 옵션은 다음 칸을 먹는다
            if a.lower() in ("-path", "-literalpath", "-filepath", "-destination", "-t", "--target-directory",
                             "-encoding", "-value", "-inputobject", "-e", "--source"):
                skip = True
            continue
        out.append(a)
    return out


def _option_value(args, names):
    for i, a in enumerate(args):
        low = a.lower()
        for n in names:
            if low == n and i + 1 < len(args):
                return args[i + 1]
            if low.startswith((n + "=", n + ":")):
                return a[len(n) + 1:]
    return None


def _is_inplace(cmd, args):
    if cmd in ("awk", "gawk"):
        return any(a == "-i" for a in args) and "inplace" in [a.lower() for a in args]
    for a in args:
        if a.startswith("--in-place") or re.match(r"^-[A-Za-z]*i", a) and not a.startswith("--"):
            return True
    return False


def python_hits(code, protected):
    """인라인 파이썬 코드 → 보호 파일명 근처에서 쓰는 호출이 있으면 그 파일명들."""
    if not code:
        return []
    if protected is None:
        return ["?"] if PY_WRITE.search(code) else []
    low = code.lower()
    hits = []
    for name in protected:
        start = 0
        while True:
            pos = low.find(name, start)
            if pos < 0:
                break
            window = code[max(0, pos - PY_WINDOW):pos + len(name) + PY_WINDOW]
            if PY_WRITE.search(window):
                hits.append(name)
                break
            start = pos + len(name)
    return hits


def bash_hits(command, protected, depth=0):
    """쓰기 대상이 된 보호 파일명 목록. protected=None이면 쓰기가 보이는 것만 표시(fail-closed용)."""
    hits = []

    def check(target):
        name = base(target)
        if protected is None:
            hits.append(name or "?")
        elif name in protected:
            hits.append(name)

    for seg in scan(command):
        for target in seg["redirects"]:
            check(target)
        toks = list(seg["tokens"])
        while toks and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0]):   # FOO=bar cmd
            toks = toks[1:]
        if not toks:
            continue
        cmd, args = base(toks[0]).removesuffix(".exe"), toks[1:]
        while cmd in ("sudo", "command", "env", "nohup", "time", "exec") and args:
            cmd, args = base(args[0]).removesuffix(".exe"), args[1:]
        if cmd in ("tee", "tee-object"):
            for a in _positional(args):
                check(a)
        elif cmd in REMOVE_CMDS:
            val = _option_value(args, ["-path", "-literalpath"])
            for a in ([val] if val else []) + _positional(args):
                check(a)
        elif cmd in CONTENT_CMDS:
            val = _option_value(args, ["-path", "-literalpath", "-filepath"])
            pos = _positional(args)
            for a in ([val] if val else pos[:1]):
                check(a)
        elif cmd in INPLACE_CMDS and _is_inplace(cmd, args):
            for a in _positional(args):
                check(a)
        elif cmd in COPY_CMDS:
            dest = _option_value(args, ["-destination", "-t", "--target-directory"])
            pos = _positional(args)
            if dest is None and len(pos) >= 2:
                dest, sources = pos[-1], pos[:-1]
            else:
                sources = pos
            if dest is None:
                continue
            if dest.endswith(("/", "\\")) or dest in (".", "./") or "." not in base(dest):
                for s in sources:      # 폴더로 복사 — 원본 이름 그대로 떨어진다
                    check(s)
            else:
                check(dest)
            if cmd in ("mv", "move", "move-item", "mi"):
                for s in sources:      # 옮기면 원본이 사라진다
                    check(s)
        elif cmd == "dd":
            for a in args:
                if a.startswith("of="):
                    check(a[3:])
        elif cmd == "git" and args:
            sub = next((a for a in args if not a.startswith("-")), "")
            if sub in GIT_PATH_CMDS:
                rest = args[args.index(sub) + 1:]
                for a in _positional(rest):
                    check(a)
        elif cmd in PYTHON_CMDS:
            code = ""
            if "-c" in args and args.index("-c") + 1 < len(args):
                code = args[args.index("-c") + 1]
            elif "-" in args or (not _positional(args) and seg["heredoc"]):
                code = seg["heredoc"]
            hits.extend(python_hits(code, protected))
        elif cmd in SHELL_CMDS and depth < MAX_DEPTH:
            nested = _option_value(args, ["-c", "-command", "-encodedcommand"])
            if nested is None and len(args) >= 2 and args[0].lower() in ("-c", "-command", "/c"):
                nested = args[1]
            if nested:
                hits.extend(bash_hits(nested, protected, depth + 1))
    return sorted(set(hits))


# ── 판정 ────────────────────────────────────────────────────────────────────

def decide(payload, protected):
    """(막을까, 이유). payload = 훅 입력 JSON."""
    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input") or {}
    if tool in FILE_TOOLS:
        target = tool_input.get(FILE_TOOLS[tool], "")
        if protected is None:
            return True, f"보호 목록({LIST_REL})을 읽지 못했다 — 목록이 돌아올 때까지 파일 쓰기를 막는다"
        name = base(target)
        if name in protected:
            return True, reason(name)
        return False, ""
    if tool == "Bash":
        command = tool_input.get("command", "")
        try:
            hits = bash_hits(command, protected)
        except Exception:  # noqa: BLE001 — 파서 버그로 모든 Bash가 잠기지 않게, 보호 파일명이 들어 있을 때만 막는다
            low = str(command).lower()
            hits = sorted(n for n in (protected or set()) if n in low)
            if protected is None:
                hits = []
        if not hits:
            return False, ""
        if protected is None:
            return True, f"보호 목록({LIST_REL})을 읽지 못했다 — 목록이 돌아올 때까지 쓰기 명령을 막는다"
        return True, reason(", ".join(hits))
    return False, ""


def reason(name):
    return (f"사람 소유 파일({name}) — 직접 고치지 않는다. 제안은 <이름>_proposed_<날짜>.<확장자>로 옆에 쓰고, "
            "정본 반영은 사람이 하거나 정해진 도구(tools/add_ticker.py · tools/quality_drafts.py --promote/--compose)로 한다. "
            "목록: ops/ledgers/protected_files.json")


def output(deny, why):
    if not deny:
        return ""
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": why}}, ensure_ascii=False)


def self_test():
    ok = ng = 0
    P = {"judgment_scores.csv", "core_watch.csv", "candidate_rules.json", "orchestration.json", "quality_approved.csv"}

    def chk(label, payload, want, protected=P):
        nonlocal ok, ng
        got, _ = decide(payload, protected)
        good = got == want
        print(("  OK " if good else "  NG ") + label + ("" if good else f"  (막음={got}, 기대={want})"))
        ok += good
        ng += not good

    def w(p):
        return {"tool_name": "Write", "tool_input": {"file_path": p}}

    def b(c):
        return {"tool_name": "Bash", "tool_input": {"command": c}}

    # 파일 도구
    chk("Write 레포 사본", w("ops/ledgers/judgment_scores.csv"), True)
    chk("Edit 06 원본(역슬래시)", {"tool_name": "Edit", "tool_input": {"file_path": r"C:\Users\x\Desktop\AI투자시스템\06_데이터·대장\core_watch.csv"}}, True)
    chk("MultiEdit 대소문자", {"tool_name": "MultiEdit", "tool_input": {"file_path": "ops/ledgers/Candidate_Rules.JSON"}}, True)
    chk("NotebookEdit", {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": "x/orchestration.json"}}, True)
    chk("비대상 파일", w("ops/ledgers/verdict_rules.json"), False)
    chk("제안 파일 이름", w("ops/ledgers/judgment_scores_proposed_20260929.csv"), False)
    chk("비슷한 이름", w("ops/ledgers/judgment_scores.csv.bak"), False)
    chk("Read는 상관없음", {"tool_name": "Read", "tool_input": {"file_path": "ops/ledgers/judgment_scores.csv"}}, False)
    # 쓰기 — 막아야
    chk("리디렉션", b("echo x > ops/ledgers/core_watch.csv"), True)
    chk("덧붙이기(따옴표 대상)", b("printf 'a' >> 'ops/ledgers/judgment_scores.csv'"), True)
    chk("리디렉션 대상이 따옴표", b('echo x > "ops/ledgers/core_watch.csv"'), True)
    chk("&> 리디렉션", b("cmd &> ops/ledgers/core_watch.csv"), True)
    chk(">| 리디렉션", b("cmd >| ops/ledgers/core_watch.csv"), True)
    chk("tee", b("python x.py | tee -a ops/ledgers/core_watch.csv"), True)
    chk("sed -i", b("sed -i 's/a/b/' ops/ledgers/judgment_scores.csv"), True)
    chk("sed -ri", b("sed -ri 's/a/b/' ops/ledgers/judgment_scores.csv"), True)
    chk("perl -pi", b("perl -pi -e 's/a/b/' ops/ledgers/judgment_scores.csv"), True)
    chk("awk -i inplace", b("awk -i inplace '{print}' ops/ledgers/core_watch.csv"), True)
    chk("cp 목적지", b("cp /tmp/x.csv ops/ledgers/judgment_scores.csv"), True)
    chk("cp 폴더로", b("cp /tmp/judgment_scores.csv ops/ledgers/"), True)
    chk("mv 원본(옮겨 가면 사라짐)", b("mv ops/ledgers/core_watch.csv /tmp/gone.csv"), True)
    chk("git mv 목적지", b("git mv ops/ledgers/x.csv ops/ledgers/core_watch.csv"), True)
    chk("git mv 원본", b("git mv ops/ledgers/core_watch.csv ops/ledgers/old.csv"), True)
    chk("git rm", b("git rm ops/ledgers/core_watch.csv"), True)
    chk("git checkout --", b("git checkout -- ops/ledgers/core_watch.csv"), True)
    chk("git restore --source", b("git restore --source=HEAD~3 ops/ledgers/judgment_scores.csv"), True)
    chk("dd of=", b("dd if=/tmp/a of=ops/ledgers/core_watch.csv"), True)
    chk("rsync 목적지", b("rsync -a /tmp/x.csv ops/ledgers/core_watch.csv"), True)
    chk("ln -sf 목적지", b("ln -sf /tmp/x ops/ledgers/core_watch.csv"), True)
    chk("rm", b("rm -f ops/ledgers/core_watch.csv"), True)
    chk("PowerShell Copy-Item -Destination", b(r"Copy-Item C:\a\x.csv -Destination ops\ledgers\core_watch.csv -Force"), True)
    chk("PowerShell Set-Content", b("Set-Content -Path ops/ledgers/candidate_rules.json -Value '{}'"), True)
    chk("PowerShell Out-File", b("'x' | Out-File ops/ledgers/core_watch.csv"), True)
    chk("cat > heredoc", b("cat > ops/ledgers/judgment_scores.csv <<'EOF'\nx\nEOF"), True)
    chk("서브셸 안의 cp", b("(cd /tmp && cp a ops/ledgers/core_watch.csv)"), True)
    chk("&& 뒤의 rm", b("echo hi && rm ops/ledgers/core_watch.csv"), True)
    chk("bash -c 안의 리디렉션", b("bash -c 'echo x > ops/ledgers/core_watch.csv'"), True)
    chk("powershell -Command 안의 Set-Content", b('powershell -Command "Set-Content ops/ledgers/core_watch.csv x"'), True)
    chk("python -c open('w')", b("python3 -c \"open('ops/ledgers/core_watch.csv','w').write('x')\""), True)
    chk("python -c write_text", b("python -c \"from pathlib import Path; Path('ops/ledgers/judgment_scores.csv').write_text('x')\""), True)
    chk("python heredoc 쓰기", b("python3 - <<'EOF'\nimport shutil\nshutil.copy('/tmp/a','ops/ledgers/core_watch.csv')\nEOF"), True)
    # 읽기 · 정식 경로 · 오탐 — 통과해야
    chk("읽기 인자", b("python3 tools/quality_drafts.py --compose --judgment 06/judgment_scores.csv"), False)
    chk("정해진 도구", b("python3 tools/add_ticker.py --exchange US --ticker ISRG --cik 0001035267"), False)
    chk("cat·grep 뒤 다른 곳 리디렉션", b("cat ops/ledgers/judgment_scores.csv | grep AAPL > /tmp/aapl.csv"), False)
    chk("2>&1 은 쓰기 아님", b("pytest -q 2>&1 | tail -3"), False)
    chk("2>/dev/null 은 쓰기 아님", b("cat ops/ledgers/core_watch.csv 2>/dev/null"), False)
    chk("cp 원본에서 읽기", b("cp ops/ledgers/judgment_scores.csv /tmp/j.csv"), False)
    chk("git diff·log·add 는 읽기", b("git diff -- ops/ledgers/core_watch.csv && git log -3 -- ops/ledgers/judgment_scores.csv && git add ops/ledgers/core_watch.csv"), False)
    chk("오탐 수정: 따옴표 안 > 설명", b('echo "result > ops/ledgers/core_watch.csv 는 금지"'), False)
    chk("오탐 수정: 커밋 메시지의 -> 파일명", b('git commit -m "승인 -> quality_approved.csv 갱신"'), False)
    chk("오탐 수정: 따옴표 안 세미콜론 뒤 cp", b('git commit -m "a; cp x ops/ledgers/core_watch.csv"'), False)
    chk("오탐 수정: heredoc 본문 언급", b("git commit -F - <<'EOF'\nquality_approved.csv 를 tee 로 쓰지 않는다 > core_watch.csv\nEOF"), False)
    chk("오탐 수정: heredoc 뒤 이어진 명령은 여전히 본다", b("git commit -F - <<'EOF'\nx\nEOF\nrm ops/ledgers/core_watch.csv"), True)
    chk("heredoc 본문의 파이썬 읽기만", b("python3 - <<'EOF'\nprint(open('ops/ledgers/core_watch.csv').read())\nEOF"), False)
    chk("주석 안 언급", b("echo ok  # rm ops/ledgers/core_watch.csv"), False)
    # 목록 없음(fail-closed)
    chk("목록 없음 — Write 막음", w("docs/x.md"), True, protected=None)
    chk("목록 없음 — 쓰기 없는 Bash 통과", b("pytest -q"), False, protected=None)
    chk("목록 없음 — 쓰기 Bash 막음", b("echo x > a.txt"), True, protected=None)
    real = load_protected()
    chk("실물 목록을 읽는다", w("ops/ledgers/quality_approved.csv"), True, protected=real)
    print(f"OK {ok} · NG {ng}")
    return 1 if ng else 0


def main(argv):
    if "--self-test" in argv:
        return self_test()
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0   # 훅 입력이 깨졌으면 판정하지 않는다(Claude Code 쪽 문제) — 막으면 모든 도구가 멈춘다
    deny, why = decide(payload, load_protected())
    text = output(deny, why)
    if text:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
