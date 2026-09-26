# -*- coding: utf-8 -*-
"""4층 — 화면 주입. 아래 층들이 만든 값을 **한 종목 한 줄**로 모아 화면이 읽을 모양으로 낸다.

★ 2026-09-18 복원본 — 절반만 복원했다. ① 데이터(view_data.json)만 되고 ② 주입은 못 했다.
★ 2026-09-21 **나머지 절반도 복원했다. 그리고 09-18에 적은 진단이 틀렸다.**

  09-18에 이렇게 적었다 — 「템플릿 `portfolio-dashboard_v1_backup.html`이 사라졌다.
  **코드가 아니라 파일이 없는 것**이라 역산할 방법이 없다.」
  템플릿이 사라진 것은 사실이다(Drive·기기·레포·git 이력 전부 확인, 아무 데도 없다).
  틀린 것은 **결론**이다. 두 가지를 못 봤다.

    ① 템플릿을 찾았어도 소용없었다 — 주입 **코드** 자체도 이 파일에 없었다.
       `TEMPLATE` 상수와 `--template` 인자만 선언돼 있고 넣는 코드가 없다.
       「파일이 없어서 못 한다」가 아니라 파일도 코드도 둘 다 없었다.

    ② 그런데 **살아남은 화면이 정답지다.** 바탕화면 `03_대시보드/portfolio-dashboard.html`
       (09-11판)에 `var ST=[…]`가 그대로 남아 있다 — 주입의 결과물이니 주입의 명세다.
       빈 템플릿을 찾을 게 아니라 찍힌 결과에서 규칙을 되읽으면 됐다.

  그래서 이 층의 ②는 **빈 템플릿을 채우는 일이 아니라, 살아 있는 화면의 `var ST=[…]`
  구간을 제자리에서 갈아 끼우는 일**로 복원했다. 화면의 나머지 구조·스타일·섹션은
  한 글자도 건드리지 않는다.

★ 직렬화 규칙은 지어내지 않고 정답지에서 쟀다 (아래 FMT)
  69행 × 28칸을 전부 파싱해 칸마다 소수 자릿수를 세어 규칙을 뽑았다. 그 규칙으로 다시
  직렬화했더니 원본 26,733자와 **글자 하나까지 같았다.** 왕복이 맞을 때만 옳은 규칙이다.
  (`--self-test`가 같은 왕복을 붙박이 표본 3행으로 매번 다시 한다.)

★ 섹션 조각 7개에 대하여 — 그건 이 층의 선행 조건이 아니다
  `build_ops_dash.py`는 섹션을 `<div class="disc">` 자리에 **덧붙이는** 코드다. 09-11 화면은
  그 코드의 **산출물**이라 섹션이 이미 찍혀 있다. 거기에 대고 다시 돌리면 같은 섹션이
  두 벌로 늘어난다. 화면이 낡은 것은 섹션이 없어서가 아니라 **데이터 구간이 09-11에 멈춰서**다.
  갈아 끼울 구간은 다섯이다 — DETAIL·OPS·ALL45·UNI·ST (합 265,478자, 파일의 34%).
  이 파일은 그중 ST를 맡는다.

★ 한 줄에 무엇이 들어가는가 (살아남은 화면의 배열이 그대로 알려 줬다)
      {t n s sc g gp mo up fs fv fq fg fm fl mc ke kd lag qs v m r f age pb hz hw at}
  AAPL 한 줄로 검산했다 — ke 2026-06-27 · kd 2026-07-31 · lag 34. 실제로 34일이다.

★ 되찾지 못한 네 칸 (빈칸으로 둔다)
  up   애널리스트 여력 — judgment_scores.csv에만 있던 열이고 시트로 안 나갔다.
       ★ 시트의 「현재가여력」을 여기 넣으면 안 된다. 그건 밸류에이션 워크북(9f층)이
         소유하는 다른 값이고, 한 번 잘못 이어 붙였다가 매력도가 45종목 어긋났다.
  r    리스크 문장 · f 연결 파일 · age · pb(예비 채점 표시) — 같은 이유로 없다.

★ 매력도를 여기서 다시 계산하는 것에 대하여
  등급 규칙이 `s9_sheet_export.py`에도 있다. 임계값을 두 곳에 적으면 반드시 어긋난다는 게
  이 프로젝트의 지론이라, 여기서는 **같은 규칙을 따로 구현하고 sheet_export.csv가 있으면
  전 종목을 맞대 본다.** 어긋나면 NG로 뜬다 — 베끼는 대신 검사로 묶어 둔다.
"""
import argparse, csv, json, os, re, sys, tempfile
import datetime as dt

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
# ★ 2026-09-21 — 빈 템플릿이 아니라 **살아 있는 화면**을 받는다. 위 머리말 참고.
#   옛 이름(portfolio-dashboard_v1_backup.html)은 유실됐고 되살릴 필요도 없다.
TEMPLATE = f'{BASE}/portfolio-dashboard.html'

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)

def num(v):
    # ★ 2026-09-26 — judgment_scores.csv에 행 자체가 없는 종목(편입 직후·미채점)은 None으로 온다.
#   str(None)='None'이라 float에서 TypeError로 층이 통째로 죽었다. 없는 값은 None이다.
    if v is None:
        return None
    try:
        return float(v) if str(v).strip() else None
    except ValueError:
        return None


# ═════════════════════════════ 매력도 — s9층과 같은 규칙, 따로 구현해 맞대 본다
_TIERS = ['D', 'C', 'B', 'A', 'S']
def _step(tier, d):
    return _TIERS[max(0, min(len(_TIERS) - 1, _TIERS.index(tier) + d))]

def attractiveness_of(score, verdict, grade, confidence, upside):
    if score is None or score == '':
        return '평가불가'
    sc = float(score)
    tier = 'S' if sc >= 8.5 else 'A' if sc >= 7.0 else 'B' if sc >= 6.0 else 'C' if sc >= 5.0 else 'D'
    if verdict == '고위험 투기' and _TIERS.index(tier) > _TIERS.index('C'):
        tier = 'C'
    conf = float(confidence) if confidence not in (None, '') else None
    if conf is not None and conf < 0.5:
        tier = _step(tier, -1)
    if grade in ('D', 'F'):
        tier = _step(tier, -1)
    up = float(upside) if upside not in (None, '') else None
    if up is not None:
        if up <= -20:
            tier = _step(tier, -1)
        elif up >= 30 and (conf is None or conf >= 0.5) and verdict != '고위험 투기':
            tier = _step(tier, +1)
    return tier


# ═════════════════════════════ 주입 — 화면의 var ST=[…] 구간을 제자리에서 간다
#   ★ 아래 두 상수는 **정답지(09-11 화면)에서 실측한 것**이지 정한 것이 아니다.
#     바꾸려면 먼저 정답지 왕복(--self-test)을 통과시켜라.
MARK = 'var ST='
KEYS = ('t', 'n', 's', 'sc', 'g', 'gp', 'mo', 'up', 'fs', 'fv', 'fq', 'fg', 'fm', 'fl',
        'mc', 'ke', 'kd', 'lag', 'qs', 'v', 'm', 'r', 'f', 'age', 'pb', 'hz', 'hw', 'at')
STR_KEYS = frozenset({'t', 'n', 's', 'g', 'ke', 'kd', 'v', 'm', 'r', 'f', 'hz', 'hw', 'at'})
# 칸별 표기 — 'i' 정수 · 'f1' 소수 한 자리 · 'f3' 소수 세 자리 · 'sc' 점수(0은 0)
FMT = {'sc': 'sc', 'gp': 'i', 'mo': 'f1', 'up': 'f1', 'fs': 'f3', 'fv': 'f3', 'fq': 'f3',
       'fg': 'f3', 'fm': 'f3', 'fl': 'f3', 'mc': 'i', 'lag': 'i', 'qs': 'i',
       'age': 'i', 'pb': 'i'}


def _esc(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "\\'") + "'"


def _num(key, v):
    if v is None:
        return 'null'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    f = float(v)
    k = FMT.get(key, 'sc')
    if k == 'i':
        return str(int(round(f)))
    if k == 'f1':
        return f'{f:.1f}'
    if k == 'f3':
        return f'{f:.3f}'
    return '0' if f == 0 else f'{f:.1f}'      # 미채점 행은 정답지에서 0 (0.0이 아니다)


def _sc_js(r):
    """점수 칸 — 화면 계약을 따른다.

    ★ 2026-09-21 실측: 화면 스크립트가 `s.sc.toFixed(1)`을 부른다. null이면 개요 탭 전체가
      멈춘다(주입 뒤 헤드리스로 띄워서 잡았다 — 바이트 대조로는 못 잡는다).
      정답지(09-11 화면)는 미채점 3종목(SOFI·CCJ·RVMD)을 전부 `sc:0` + `v:'미채점'`으로
      적었다. 뜻은 v가 들고 있고 0은 화면이 숫자를 요구해서 둔 자리다.
      그래서 **판정이 '미채점'일 때만** 0으로 적는다. 채점된 종목의 점수가 빠졌으면
      0으로 메우지 않고 죽는다 — 그건 미채점이 아니라 잃어버린 값이다.
    """
    v = r.get('sc')
    if v is None:
        if r.get('v') == '미채점':
            return '0'
        raise SystemExit(f"{r.get('t')}: 점수가 비었는데 판정이 '미채점'이 아니다 "
                         f"({r.get('v')!r}) — 0으로 메우지 않는다")
    return _num('sc', v)


def row_js(r):
    return '{' + ', '.join(
        f'{k}:' + (_esc(r.get(k) or '') if k in STR_KEYS
                   else _sc_js(r) if k == 'sc' else _num(k, r.get(k)))
        for k in KEYS) + '}'


def array_js(rows):
    """정답지와 같은 모양 — 4칸 들여쓰기, 닫기는 2칸."""
    return '[\n' + ',\n'.join('    ' + row_js(r) for r in rows) + '\n  ]'


def find_span(html):
    """화면에서 var ST=[…]의 [시작, 끝) 을 찾는다. 하나가 아니면 죽는다."""
    n = html.count(MARK)
    if n != 1:
        raise SystemExit(f'주입 자리 {MARK!r}가 {n}개다 — 1개여야 한다. 화면이 그 화면이 맞는가?')
    i = html.index(MARK) + len(MARK)
    if html[i] != '[':
        raise SystemExit(f'{MARK!r} 뒤가 배열이 아니다 — {html[i:i+20]!r}')
    d = 0
    for k in range(i, len(html)):
        if html[k] == '[':
            d += 1
        elif html[k] == ']':
            d -= 1
            if d == 0:
                return i, k + 1
    raise SystemExit('배열이 닫히지 않았다 — 화면이 잘렸을 수 있다')


def parse_rows(arr):
    """정답지를 되읽는다. 왕복 검산에만 쓴다 — 운영 경로는 쓰지 않는다."""
    rows, i = [], 1
    while i < len(arr):
        if arr[i] in ' \n\r\t,':
            i += 1
            continue
        if arr[i] == ']':
            break
        obj, i = {}, i + 1
        while True:
            while arr[i] in ' \n\r\t,':
                i += 1
            if arr[i] == '}':
                i += 1
                break
            m = re.match(r'([A-Za-z_][A-Za-z0-9_]*)\s*:\s*', arr[i:])
            key = m.group(1)
            i += m.end()
            if arr[i] == "'":
                j, buf = i + 1, []
                while arr[j] != "'":
                    if arr[j] == '\\':
                        buf.append(arr[j + 1])
                        j += 2
                    else:
                        buf.append(arr[j])
                        j += 1
                obj[key] = ''.join(buf)
                i = j + 1
            else:
                m2 = re.match(r'(null|true|false|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)', arr[i:])
                tok = m2.group(1)
                i += m2.end()
                obj[key] = (None if tok == 'null' else True if tok == 'true'
                            else False if tok == 'false'
                            else float(tok) if re.search(r'[.eE]', tok) else int(tok))
        rows.append(obj)
    return rows


def inject(src, out, rows, allow_shrink=False):
    """화면 한 장을 받아 ST 구간만 갈고 새 파일로 낸다. 원본은 건드리지 않는다."""
    html = open(src, encoding='utf-8').read()
    a, b = find_span(html)
    old_n = len(parse_rows(html[a:b]))

    # ① 빈 주입은 주입이 아니다
    if not rows:
        raise SystemExit('넣을 행이 0개다 — 화면을 비우느니 그대로 두는 게 낫다')
    # ② 화면은 줄 수 없다 (종목이 조용히 빠지면 그 종목의 신호가 전부 사라진다)
    if len(rows) < old_n and not allow_shrink:
        raise SystemExit(f'종목이 줄었다 {old_n} → {len(rows)} — 뜻한 것이면 --allow-shrink')

    new = html[:a] + array_js(rows) + html[b:]
    # ③ 데이터 말고는 한 글자도 바뀌지 않았다
    if new[:a] != html[:a] or new[len(new) - (len(html) - b):] != html[b:]:
        raise SystemExit('ST 바깥이 바뀌었다 — 주입을 버린다')
    # ④ 원자적 교체 — 쓰다 만 화면을 남기지 않는다
    d = os.path.dirname(os.path.abspath(out)) or '.'
    fd, tmp = tempfile.mkstemp(dir=d, suffix='.part')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(new)
    os.replace(tmp, out)
    return old_n, len(rows), len(html), len(new)


# ── 붙박이 표본 — 정답지 09-11 화면에서 그대로 떼 온 3행 (손대지 말 것) ──────
FIXTURE = (
    "[\n"
    "    {t:'ALAB', n:'Astera Labs, Inc.', s:'semi', sc:8.9, g:'A', gp:100, mo:97.0, up:null,"
    " fs:0.197, fv:-1.811, fq:0.370, fg:3.179, fm:0.143, fl:-0.896, mc:56655054545,"
    " ke:'2026-06-30', kd:'', lag:38, qs:10, v:'중립 상단',"
    " m:'PER 미산출(일회성 오염) · 건전성 A(3/5) 100점',"
    " r:'고객 집중도 완화 여부', f:'', age:6, pb:0, hz:'중립',"
    " hw:'모멘텀+0.14·저변동-0.90 — 두 조건 다 해당 없음', at:'S'},\n"
    "    {t:'HOOD', n:'Robinhood Markets', s:'fin', sc:7.0, g:'B', gp:72, mo:54.1, up:9.4,"
    " fs:0.300, fv:0.121, fq:0.413, fg:0.683, fm:-0.324, fl:1.291, mc:null,"
    " ke:'2026-06-30', kd:'2026-08-06', lag:37, qs:8, v:'중립', m:'',"
    " r:'', f:'', age:4, pb:0, hz:'중립', hw:'', at:'B'},\n"
    "    {t:'SOFI', n:'SOFI', s:'fin', sc:0, g:'', gp:null, mo:0.0, up:null, fs:null,"
    " fv:null, fq:null, fg:null, fm:null, fl:null, mc:null, ke:'2026-06-30',"
    " kd:'2026-08-06', lag:37, qs:8, v:'미채점', m:'신규 편입 — 아직 분석하지 않았다',"
    " r:'', f:'', age:-1, pb:0, hz:'판단보류',"
    " hw:'모멘텀·저변동 팩터 중 하나 이상 결측', at:'D'}\n"
    "  ]"
)


def self_test():
    """정답지 왕복 — 되읽었다가 다시 찍어서 글자 하나까지 같은가."""
    back = array_js(parse_rows(FIXTURE))
    chk('정답지 3행 왕복이 글자 하나까지 같다', back, FIXTURE)
    rows = parse_rows(FIXTURE)
    chk('28칸 전부 읽혔다', sorted(rows[0]), sorted(KEYS))
    chk('미채점 점수는 0이지 0.0이 아니다', _num('sc', 0.0), '0')
    chk('팩터는 소수 세 자리', _num('fq', 0.37), '0.370')
    chk('모멘텀은 소수 한 자리', _num('mo', 97), '97.0')
    chk('건전성 점수는 정수', _num('gp', 100.0), '100')
    chk('빈 값은 null이지 0이 아니다', _num('mc', None), 'null')
    chk("미채점 종목의 빈 점수는 화면 계약대로 0", _sc_js({'t': 'X', 'sc': None, 'v': '미채점'}), '0')
    try:
        _sc_js({'t': 'X', 'sc': None, 'v': '중립'})
        chk('채점 종목의 빈 점수는 0으로 메우지 않고 죽는다', '안 죽었다', '죽어야 한다')
    except SystemExit as e:
        chk('채점 종목의 빈 점수는 0으로 메우지 않고 죽는다', "'미채점'이 아니다" in str(e), True)
    chk("따옴표 든 문자열이 깨지지 않는다", _esc("a'b"), "'a\\'b'")

    html = "<p>앞</p>\n  " + MARK + FIXTURE + ";\n<p>뒤</p>"
    p = os.path.join(tempfile.mkdtemp(), 'x.html')
    open(p, 'w', encoding='utf-8').write(html)
    a, b = find_span(html)
    chk('주입 자리를 정확히 집는다', html[a:b], FIXTURE)
    q = p + '.out'
    old, new, la, lb = inject(p, q, parse_rows(FIXTURE))
    chk('행 수가 그대로면 파일 길이도 그대로', (old, new, la), (3, 3, lb))
    got = open(q, encoding='utf-8').read()
    chk('주입 결과가 원본과 같다 (같은 값을 넣었으니)', got, html)
    chk('ST 바깥은 손대지 않는다', got.startswith('<p>앞</p>') and got.endswith('<p>뒤</p>'), True)

    try:
        inject(p, q, [])
        chk('빈 주입을 막는다', '안 죽었다', '죽어야 한다')
    except SystemExit as e:
        chk('빈 주입을 막는다', '넣을 행이 0개' in str(e), True)
    try:
        inject(p, q, parse_rows(FIXTURE)[:1])
        chk('줄어드는 주입을 막는다', '안 죽었다', '죽어야 한다')
    except SystemExit as e:
        chk('줄어드는 주입을 막는다', '종목이 줄었다' in str(e), True)
    chk('뜻한 축소는 허용한다',
        inject(p, q, parse_rows(FIXTURE)[:1], allow_shrink=True)[1], 1)
    try:
        find_span('<p>표식이 없다</p>')
        chk('주입 자리가 없으면 죽는다', '안 죽었다', '죽어야 한다')
    except SystemExit as e:
        chk('주입 자리가 없으면 죽는다', '0개다' in str(e), True)

    print('\n' + '=' * 64)
    print(f'  OK {OK} · NG {NG}')
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--template', default=TEMPLATE,
                    help='갈아 끼울 화면 한 장 (빈 템플릿이 아니라 살아 있는 화면)')
    ap.add_argument('--out-dir', default=OUT)
    ap.add_argument('--inject-out', default=None,
                    help='주입 결과를 쓸 경로. 없으면 --template 옆에 .new로 쓴다')
    ap.add_argument('--allow-shrink', action='store_true',
                    help='종목이 줄어드는 주입을 뜻하고 한다')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    U = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig'))}
    UM = json.load(open(f'{OUT}/universe_meta.json', encoding='utf-8'))
    S = json.load(open(f'{OUT}/signals.json', encoding='utf-8'))
    HZ = json.load(open(f'{OUT}/horizon.json', encoding='utf-8'))['horizon']
    FAC = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/factors.csv', encoding='utf-8-sig'))}
    JP = f'{BASE}/judgment_scores.csv'
    J = ({r['ticker']: r for r in csv.DictReader(open(JP, encoding='utf-8-sig'))}
         if os.path.exists(JP) else {})
    # ★ 2026-09-26 — 편입 직후 종목은 judgment_scores.csv(사람 소유)에 행 자체가 없다. 그 종목이
    #   unscored_reasons.json에 사유로 적혀 있으면 「미채점」이 사실이므로 그렇게 적는다(CCJ·SOFI가
    #   자리표시 행으로 가진 것과 같은 값). 사유도 없이 행이 없으면 아래에서 그대로 죽는다 — 그건
    #   미채점이 아니라 잃어버린 행이다. 사람 파일은 여기서 고치지 않는다.
    _UR = f'{BASE}/unscored_reasons.json'
    _HOLD = set(json.load(open(_UR, encoding='utf-8'))['종목']) if os.path.exists(_UR) else set()
    for _t in U:
        if _t not in J and _t in _HOLD:
            J[_t] = {'ticker': _t, 'verdict': '미채점', 'key_multiple': '신규 편입 — 아직 분석하지 않았다'}
    DEV = {q['t']: q['dev'] for q in S['queue']}

    print(f"① 적재 — 유니버스 {len(U)} · 시그널 {len(S['signals'])} · 성향 {len(HZ)} · 채점 {len(J)}")
    chk('시그널·성향이 유니버스를 덮는다',
        sorted(set(U) - set(S['signals']) - set()) + sorted(set(U) - set(HZ)), [])
    if not J:
        print(f"     ⚠ {JP} 없음 — 점수·판정·건전성이 전부 빈칸이 된다.")

    G = {'밸류': 'fv', '퀄리티': 'fq', '성장': 'fg', '모멘텀': 'fm', '저변동': 'fl'}
    rows = []
    for t in sorted(U):
        sg, u, j = S['signals'][t], U[t], J.get(t, {})
        # ★ ke·kd·lag는 **같은 행에서** 가져온다. 최신 재무 행과 「가장 늦은 공시일」이
        #   다른 행일 수 있어서, 둘을 섞어 빼면 뜻 없는 수가 나온다(AAPL 34일 → 125일).
        ke = sg['status'].get('last_period_end') or ''
        kd = sg['status'].get('last_period_known') or ''
        lag = sg['status'].get('last_lag_days')
        conf = sg['conf'].get('overall')          # 지금은 공란이다 (3층 참고)
        r = dict(t=t, n=u['name'], s=u['sector'],
                 sc=num(j.get('judgment_score')), g=(j.get('health_grade') or ''),
                 gp=num(j.get('health_points')),
                 mo=(round(DEV[t], 1) if t in DEV else None),
                 up=num(j.get('analyst_upside_pct')),      # 미복원 → null
                 fs=(round(sg['comp_overall'], 3) if sg['comp_overall'] is not None else None),
                 mc=num(FAC.get(t, {}).get('mcap')),
                 ke=ke, kd=kd, lag=lag, qs=num(u.get('fin_quarters')),
                 v=(j.get('verdict') or ''), m=(j.get('key_multiple') or ''),
                 r='', f='', age=None, pb=0,               # 미복원 → 빈칸
                 hz=HZ[t]['label'], hw=HZ[t]['why'],
                 at=attractiveness_of(j.get('judgment_score'), j.get('verdict'),
                                      j.get('health_grade'), conf,
                                      j.get('analyst_upside_pct')))
        for ko, short in G.items():
            v = sg['comp'].get(ko)
            r[short] = (round(v, 3) if v is not None else None)
        rows.append(r)

    print(f"\n② 한 줄씩 — {len(rows)}종목")
    chk('전 종목에 성향 라벨이 있다', sorted(r['t'] for r in rows if not r['hz']), [])
    chk('종합이 그룹 합성의 평균과 어긋나지 않는다',
        sorted(r['t'] for r in rows
               if r['fs'] is not None and abs(
                   r['fs'] - round(sum(v for v in (r['fv'], r['fq'], r['fg'], r['fm'], r['fl'])
                                       if v is not None)
                                   / max(1, sum(1 for v in (r['fv'], r['fq'], r['fg'], r['fm'],
                                                            r['fl']) if v is not None)), 3)) > 0.002),
        [])
    _lag = [r for r in rows if r['lag'] is not None]
    chk('공시 지연이 음수인 종목이 없다 (공시일이 결산일보다 앞설 수 없다)',
        sorted(r['t'] for r in _lag if r['lag'] < 0), [])
    print(f"     공시 지연 중앙값 {sorted(r['lag'] for r in _lag)[len(_lag)//2]}일 · 산출 {len(_lag)}종목")
    chk('되찾지 못한 네 칸이 비어 있다 (지어내지 않았다)',
        sorted({(r['up'], r['r'], r['f'], r['pb']) for r in rows}), [(None, '', '', 0)])

    # ③ 매력도 교차검증 — 같은 규칙을 두 곳에서 따로 계산한 결과가 같은가
    SP = f'{BASE}/sheet_export.csv'
    if os.path.exists(SP):
        sheet = {x['티커']: x['매력도'] for x in csv.DictReader(open(SP, encoding='utf-8-sig'))}
        bad = [(r['t'], r['at'], sheet[r['t']]) for r in rows
               if r['t'] in sheet and r['at'] != sheet[r['t']]]
        print(f"\n③ 매력도 교차검증 — 9층 시트와 {len(sheet)}종목 대조")
        chk('두 구현의 매력도가 같다 (규칙을 두 곳에 적어 두고 어긋나지 않았다)', bad, [])
    else:
        print("\n③ 매력도 교차검증 — sheet_export.csv가 아직 없어 건너뜀 (9층이 뒤에 돈다)")

    json.dump(dict(generated=UM['generated'], n=len(rows),
                   missing_fields=dict(
                       up='애널리스트 여력 — judgment_scores.csv에만 있던 열, 시트로 안 나갔다',
                       r='리스크 문장', f='연결 파일', age='경과', pb='예비 채점 표시'),
                   rows=rows),
              open(os.path.join(a.out_dir, 'view_data.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

    print(f"\n④ 화면 주입")
    injected = None
    if not os.path.exists(a.template):
        print(f"     화면 없음 — {a.template}")
        print("     갈아 끼울 화면이 있어야 주입한다. 데이터(view_data.json)는 위에서 이미 냈으니")
        print("     이건 실패가 아니라 「할 수 없는 일을 안 한 것」이다. 화면 한 장을 --template로 준다.")
    else:
        out_path = a.inject_out or (a.template + '.new')
        old_n, new_n, la, lb = inject(a.template, out_path, rows, a.allow_shrink)
        injected = out_path
        print(f"     {os.path.basename(a.template)} {la:,}자 → {os.path.basename(out_path)} {lb:,}자")
        print(f"     종목 {old_n} → {new_n} · ST 구간만 갈았고 나머지는 한 글자도 안 바뀌었다")
        chk('주입 후에도 화면에 ST가 하나다', open(out_path, encoding='utf-8').read().count(MARK), 1)
        chk('주입한 행 수가 데이터 행 수와 같다',
            len(parse_rows(open(out_path, encoding='utf-8').read()[
                slice(*find_span(open(out_path, encoding='utf-8').read()))])), len(rows))

    print("\n" + "=" * 64)
    print(f"  OK {OK} · NG {NG}")
    print("  ✅ 4층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
    print(f"  저장: {a.out_dir}/view_data.json")
    if injected:
        print(f"        {injected}")
    return 1 if NG else 0


if __name__ == '__main__':
    sys.exit(main())
