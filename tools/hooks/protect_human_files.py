# -*- coding: utf-8 -*-
"""사람 소유 파일 보호 훅 — Claude Code PreToolUse (2026-09-29 P0 작업 1).

★ 왜
  CLAUDE.md 절대 규칙 「사람 소유 파일은 덮어쓰지 않는다」는 지금까지 문장뿐이었다. 2026-09-28에는 레포만 고친
  candidate_rules.json이 06 구버전으로 조용히 되돌아갔고, 09-26에는 세션 커밋이 panel_merged.csv를 직접 고쳤다.
  에이전트가 늘면(P0 서브에이전트 3개) 문장으로 막는 자리는 더 새므로, 도구 호출 직전에 훅이 막는다.

★ 무엇을 막나
  · Write · Edit · MultiEdit(file_path) · NotebookEdit(notebook_path) — 끝 파일명이 목록과 같으면 deny
  · Bash — 명령 조각 안에 **대상 파일명과 쓰기가 같이** 있을 때만 deny (2026-09-29 사용자 결정 「좁게」)
    쓰기로 보는 것: `>`·`>>` 리디렉션 · tee · sed/perl -i · cp/mv/install의 목적지 · rm/del · truncate ·
    git checkout/restore · PowerShell Set-Content/Add-Content/Out-File/Clear-Content/Remove-Item ·
    Copy-Item/Move-Item의 목적지
  · 목록은 ops/ledgers/protected_files.json 한 곳. 이 파일은 목록만 읽는다.

★ 막지 않는 것 (한계 — docs/P0_멀티에이전트_기반_착수.md 「구현 메모」)
  · 정해진 도구(add_ticker.py · quality_drafts.py --promote/--compose) — 파일명을 쓰기 인자로 받지 않는다. 그게 정식 경로다
  · 읽기 인자(`--judgment 06/judgment_scores.csv`)·cat·grep 같은 읽기
  · 파이썬 한 줄 안의 open(..., 'w') 같은 우회 — Bash 판정은 문자열이다. 이것은 사고 방지이지 보안 경계가 아니다

★ 목록을 못 읽으면 막는다(fail-closed) — Write·Edit는 전부, Bash는 쓰기가 보이는 명령만. 보호가 조용히 꺼지면 안 된다.

★ 쓰는 법
  .claude/settings.json hooks.PreToolUse 가 부른다 (stdin = 훅 입력 JSON, 막을 때 stdout = 판정 JSON)
  python tools/hooks/protect_human_files.py --self-test
"""
import json
import os
import re
import shlex
import sys
from pathlib import Path

LIST_REL = Path("ops/ledgers/protected_files.json")
FILE_TOOLS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
SEGMENT_SPLIT = re.compile(r"&&|\|\||;|\||\n")
REDIRECT = re.compile(r"(?<![0-9<])>{1,2}\s*(\"[^\"]*\"|'[^']*'|[^\s;|&<>]+)")
REMOVE_CMDS = {"rm", "del", "erase", "truncate", "remove-item", "ri", "clear-content", "clc"}
CONTENT_CMDS = {"set-content", "sc", "add-content", "ac", "out-file", "tee-object"}
COPY_CMDS = {"cp", "mv", "install", "copy", "move", "copy-item", "cpi", "move-item", "mi"}
INPLACE_CMDS = {"sed", "perl"}
GIT_RESTORE = {"checkout", "restore"}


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


def _tokens(segment):
    text = segment.replace("\\", "/")
    try:
        return shlex.split(text, posix=True)
    except ValueError:
        return text.split()


def _positional(args):
    out, skip = [], False
    for i, a in enumerate(args):
        if skip:
            skip = False
            continue
        if a.startswith("-"):
            # PowerShell의 값 받는 옵션은 다음 칸을 먹는다
            if a.lower() in ("-path", "-literalpath", "-filepath", "-destination", "-t", "--target-directory",
                             "-encoding", "-value", "-inputobject"):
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
            if low.startswith(n + "=") or low.startswith(n + ":"):
                return a.split("=", 1)[-1].split(":", 1)[-1]
    return None


def bash_hits(command, protected):
    """쓰기 대상이 된 보호 파일명 목록. protected=None이면 쓰기가 보이는 것만 표시(fail-closed용)."""
    hits = []

    def check(target):
        name = base(target)
        if protected is None:
            hits.append(name or "?")
        elif name in protected:
            hits.append(name)

    for m in REDIRECT.finditer(command):
        check(m.group(1))
    for segment in SEGMENT_SPLIT.split(command):
        toks = _tokens(segment)
        while toks and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0]):   # FOO=bar cmd
            toks = toks[1:]
        if not toks:
            continue
        cmd, args = base(toks[0]).removesuffix(".exe"), toks[1:]
        if cmd in ("sudo", "command", "env") and args:
            cmd, args = base(args[0]), args[1:]
        if cmd == "tee" or cmd == "tee-object":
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
        elif cmd in INPLACE_CMDS and any(a == "-i" or a.startswith("-i") or a.startswith("--in-place") for a in args):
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
            if dest.endswith("/") or dest.endswith("\\") or dest in (".", "./") or "." not in base(dest):
                # 폴더로 복사 — 원본 이름 그대로 떨어진다
                for s in sources:
                    check(s)
            else:
                check(dest)
        elif cmd == "git" and args and args[0] in GIT_RESTORE:
            for a in _positional(args[1:]):
                check(a)
    return sorted(set(hits))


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
        hits = bash_hits(command, protected)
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
    P = {"judgment_scores.csv", "core_watch.csv", "candidate_rules.json", "orchestration.json"}

    def chk(label, payload, want, protected=P):
        nonlocal ok, ng
        got, _ = decide(payload, protected)
        good = got == want
        print(("  OK " if good else "  NG ") + label + ("" if good else f"  (막음={got}, 기대={want})"))
        ok += good
        ng += not good

    w = lambda p: {"tool_name": "Write", "tool_input": {"file_path": p}}  # noqa: E731
    b = lambda c: {"tool_name": "Bash", "tool_input": {"command": c}}  # noqa: E731
    chk("Write 레포 사본", w("ops/ledgers/judgment_scores.csv"), True)
    chk("Edit 06 원본(역슬래시)", {"tool_name": "Edit", "tool_input": {"file_path": r"C:\Users\x\Desktop\AI투자시스템\06_데이터·대장\core_watch.csv"}}, True)
    chk("MultiEdit 대소문자", {"tool_name": "MultiEdit", "tool_input": {"file_path": "ops/ledgers/Candidate_Rules.JSON"}}, True)
    chk("NotebookEdit", {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": "x/orchestration.json"}}, True)
    chk("비대상 파일", w("ops/ledgers/verdict_rules.json"), False)
    chk("제안 파일 이름", w("ops/ledgers/judgment_scores_proposed_20260929.csv"), False)
    chk("비슷한 이름", w("ops/ledgers/judgment_scores.csv.bak"), False)
    chk("Read는 상관없음", {"tool_name": "Read", "tool_input": {"file_path": "ops/ledgers/judgment_scores.csv"}}, False)
    chk("Bash 리디렉션", b("echo x > ops/ledgers/core_watch.csv"), True)
    chk("Bash 덧붙이기", b("printf 'a' >> 'ops/ledgers/judgment_scores.csv'"), True)
    chk("Bash tee", b("python x.py | tee -a ops/ledgers/core_watch.csv"), True)
    chk("Bash sed -i", b("sed -i 's/a/b/' ops/ledgers/judgment_scores.csv"), True)
    chk("Bash cp 목적지", b("cp /tmp/x.csv ops/ledgers/judgment_scores.csv"), True)
    chk("Bash cp 폴더로", b("cp /tmp/judgment_scores.csv ops/ledgers/"), True)
    chk("Bash cp 원본에서 읽기", b("cp ops/ledgers/judgment_scores.csv /tmp/j.csv"), False)
    chk("Bash rm", b("rm -f ops/ledgers/core_watch.csv"), True)
    chk("Bash git checkout --", b("git checkout -- ops/ledgers/core_watch.csv"), True)
    chk("PowerShell Copy-Item -Destination", b(r"Copy-Item C:\a\x.csv -Destination ops\ledgers\core_watch.csv -Force"), True)
    chk("PowerShell Set-Content", b("Set-Content -Path ops/ledgers/candidate_rules.json -Value '{}'"), True)
    chk("PowerShell Out-File", b("'x' | Out-File ops/ledgers/core_watch.csv"), True)
    chk("Bash 읽기 인자", b("python3 tools/quality_drafts.py --compose --judgment 06/judgment_scores.csv"), False)
    chk("Bash 정해진 도구", b("python3 tools/add_ticker.py --exchange US --ticker ISRG --cik 0001035267"), False)
    chk("Bash cat·grep", b("cat ops/ledgers/judgment_scores.csv | grep AAPL > /tmp/aapl.csv"), False)
    chk("Bash 2>&1 은 쓰기 아님", b("pytest -q 2>&1 | tail -3"), False)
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
