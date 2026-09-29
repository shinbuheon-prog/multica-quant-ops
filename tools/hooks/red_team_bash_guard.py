# -*- coding: utf-8 -*-
"""red-team 전용 Bash 가드 — 서브에이전트 프런트매터의 PreToolUse 훅 (2026-09-29).

★ 왜
  red-team은 「파일을 쓰지 않는다」가 약속이다. 원문 대조를 하려면 gzip을 풀어 읽는 도구(tools/ir_cat.py)가 필요해 Bash를 주지만,
  프런트매터 `tools:`는 명령을 제한하지 못한다(`Bash(prefix)` 불가). 그래서 이 훅이 **명령 전체가 `python tools/ir_cat.py …` 하나**일 때만
  통과시키고 나머지는 전부 거부한다. Write·Edit 류는 프런트매터 `disallowedTools`가 막는다.

★ 통과 조건 (모두 만족)
  · 명령이 `python|python3|py [./]tools/ir_cat.py` 로 시작한다 (경로 구분자 / 또는 \\)
  · 따옴표 밖에 `; & | < > ( )` 가 없다 — 명령을 이어 붙이거나 리디렉션할 수 없다
  · 어디에도 백틱 · `$` · 개행이 없다 — 명령 치환(`$(…)`)과 변수 전개를 막는다(따옴표 안이어도 셸이 푼다)
  · 따옴표 밖의 `\\` 바로 뒤에 따옴표나 연산자가 오지 않는다 — 이스케이프로 따옴표 상태를 속이는 길을 막는다
  · 따옴표가 짝이 맞는다
  못 파싱하면 거부한다(fail-closed).

★ 한계
  · tools/ir_cat.py가 읽기 전용인 것에 기댄다(시험이 도구가 파일을 안 쓰는 것을 확인한다). 도구를 고칠 때는 이 가정을 지킨다
  · 이 훅은 사고 방지이지 보안 경계가 아니다

★ 쓰는 법
  .claude/agents/red-team.md 의 hooks.PreToolUse (matcher: Bash) 가 부른다. stdin = 훅 입력 JSON, 막을 때 stdout = 판정 JSON
  python tools/hooks/red_team_bash_guard.py --self-test
"""
import json
import re
import sys

HEAD = re.compile(r'^\s*(?:python3?|py)\s+(?:\.[/\\])?tools[/\\]ir_cat\.py(?=\s|$)')
OPERATORS = ';&|<>()'
DANGEROUS_ANYWHERE = '`$\n\r'
AFTER_BACKSLASH_BAD = '\'";&|<>()`$'


def judge(command):
    """(허용?, 이유)"""
    if not isinstance(command, str) or not command.strip():
        return False, '빈 명령'
    if any(c in command for c in DANGEROUS_ANYWHERE):
        return False, '명령 치환·변수 전개·개행은 쓸 수 없다'
    m = HEAD.match(command)
    if not m:
        return False, 'red-team의 Bash는 `python tools/ir_cat.py …` 하나만 허용된다'
    rest = command[m.end():]
    quote = None
    i = 0
    while i < len(rest):
        ch = rest[i]
        if quote:
            if ch == quote:
                quote = None
        elif ch in '\'"':
            quote = ch
        elif ch in OPERATORS:
            return False, f'따옴표 밖 `{ch}` — 명령을 잇거나 리디렉션할 수 없다'
        elif ch == '\\' and i + 1 < len(rest) and rest[i + 1] in AFTER_BACKSLASH_BAD:
            return False, '따옴표 밖 역슬래시 이스케이프는 쓸 수 없다'
        i += 1
    if quote:
        return False, '따옴표가 짝이 안 맞는다'
    return True, ''


def decide(payload):
    if payload.get('tool_name') != 'Bash':
        return True, ''
    return judge((payload.get('tool_input') or {}).get('command'))


REASON = ('red-team은 파일을 쓰지 않는다 — Bash는 `python tools/ir_cat.py list|grep|show|verify …` 하나만 쓸 수 있다'
          '(이어 붙이기·리디렉션·명령 치환 불가). 원문은 ops/ir_text/ 캐시를 Grep·Read로 볼 수도 있다. 사유: ')


def output(allowed, why):
    if allowed:
        return ''
    return json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                              'permissionDecisionReason': REASON + why}}, ensure_ascii=False)


def self_test():
    ok = ng = 0
    cases = [
        ('허용: list', 'python tools/ir_cat.py list AAPL', True),
        ('허용: python3', 'python3 tools/ir_cat.py grep AAPL "Total net sales" --doc 10-K', True),
        ('허용: 역슬래시 경로', r'python tools\ir_cat.py verify ops\analysis\quality\AAPL.json', True),
        ('허용: 따옴표 안 파이프(정규식)', "python tools/ir_cat.py grep AAPL '109,158|416,161' -i", True),
        ('허용: ./ 접두', 'python ./tools/ir_cat.py show AAPL --doc 10-Q --len 500', True),
        ('거부: 다른 명령', 'ls', False),
        ('거부: 다른 스크립트', 'python tools/ir_unpack.py', False),
        ('거부: python -c', 'python -c "open(\'x\',\'w\')"', False),
        ('거부: 세미콜론 이어붙이기', 'python tools/ir_cat.py list AAPL; rm -rf x', False),
        ('거부: &&', 'python tools/ir_cat.py list AAPL && echo x', False),
        ('거부: 파이프', 'python tools/ir_cat.py list AAPL | tee out.txt', False),
        ('거부: 리디렉션', 'python tools/ir_cat.py list AAPL > out.txt', False),
        ('거부: 덧붙이기', 'python tools/ir_cat.py list AAPL >> out.txt', False),
        ('거부: 명령 치환 $()', 'python tools/ir_cat.py grep AAPL "$(rm x)"', False),
        ('거부: 백틱', 'python tools/ir_cat.py grep AAPL `id`', False),
        ('거부: 변수 전개', 'python tools/ir_cat.py grep AAPL "$HOME"', False),
        ('거부: 개행으로 두 번째 명령', 'python tools/ir_cat.py list AAPL\nrm x', False),
        ('거부: 이스케이프로 따옴표 속이기', r'python tools/ir_cat.py list AAPL \"; rm x \"', False),
        ('거부: 따옴표 불균형', 'python tools/ir_cat.py grep AAPL "abc', False),
        ('거부: 스크립트 이름만 비슷', 'python tools/ir_cat.py.bak list AAPL', False),
        ('거부: 빈 명령', '   ', False),
    ]
    for label, cmd, want in cases:
        got, _ = judge(cmd)
        good = got == want
        print(('  OK ' if good else '  NG ') + label + ('' if good else f'  (허용={got}, 기대={want})'))
        ok += good
        ng += not good
    got, _ = decide({'tool_name': 'Read', 'tool_input': {'file_path': 'x'}})
    print(('  OK ' if got else '  NG ') + 'Bash 아닌 도구는 판정하지 않는다')
    ok += got
    ng += not got
    print(f'OK {ok} · NG {ng}')
    return 1 if ng else 0


def main(argv):
    if '--self-test' in argv:
        return self_test()
    try:
        payload = json.loads(sys.stdin.read() or '{}')
    except ValueError:
        # 훅 입력이 깨졌다 = 무엇이 실행될지 모른다. 이 에이전트의 Bash는 fail-closed.
        allowed, why = False, '훅 입력을 읽지 못했다'
    else:
        allowed, why = decide(payload)
    text = output(allowed, why)
    if text:
        sys.stdout.reconfigure(encoding='utf-8')
        print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
