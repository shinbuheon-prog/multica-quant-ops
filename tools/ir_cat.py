# -*- coding: utf-8 -*-
"""IR 원문(ops/ir/<T>/*.txt.gz) 읽기 전용 도구 — 에이전트·사람이 gzip을 못 열어도 원문을 보고 대조하게 한다 (2026-09-29).

★ 왜
  red-team이 초안의 수치근거를 원문과 대조해야 하는데, Read 도구가 .txt.gz를 「binary」로 거부해 6/6이 「확인 못 함」이었다.
  이 도구가 gzip을 풀어 **읽기만** 한다 — 파일을 쓰지 않는다(시험이 막는다). 판정(받아들임·기각)은 에이전트의 몫이고,
  이 도구는 **증거만** 낸다.

★ 명령
  python tools/ir_cat.py list <T>                              문서 목록·글자 수
  python tools/ir_cat.py grep <T> <정규식> [--doc 10-K] [--context 60] [--max 20] [-i]
  python tools/ir_cat.py show <T> --doc 10-K [--start 0] [--len 2000]
  python tools/ir_cat.py verify <초안.json> [--strict]
      근거(numeric_evidence)마다 —
        · `quote`가 있으면 공백을 정리한 뒤 원문에 **그대로** 있는지 (없으면 「인용불일치」 = NG, 종료코드 1)
        · `value`의 숫자 토큰(숫자 3자리 이상, 연도 제외)이 인용한 출처 문서에 있는지
        · 값에 「계산」이 붙어 있으면 파생값이라 결과가 원문에 없는 것이 정상 — 피연산자만 본다(「파생」)
      상태: 원문일치 · 일부일치 · 파생 · 없음 · 숫자없음 · 인용불일치
      --strict 이면 「없음」도 종료코드 1

★ 하지 않는 것
  · 파일을 쓰지 않는다(gzip을 메모리에서만 푼다). 캐시가 필요하면 tools/ir_unpack.py — 그건 다른 도구다
  · 초안을 고치지 않는다 · 받아들임/기각을 판정하지 않는다
"""
import argparse
import glob
import gzip
import json
import os
import re
import sys

IR_ROOT = 'ops/ir'
WS = re.compile(r'\s+')
NUM = re.compile(r'\d[\d,]*(?:\.\d+)?')
YEAR = re.compile(r'^(?:19|20)\d\d$')
OK = NG = 0


def norm(text):
    return WS.sub(' ', text).strip()


def doc_type_of(path):
    """'2025-10-31_10-K.txt.gz' → ('2025-10-31', '10-K')."""
    name = os.path.basename(path)
    if name.endswith('.txt.gz'):
        name = name[:-7]
    filed, _, kind = name.partition('_')
    return filed, kind


def read_gz(path):
    with gzip.open(path, 'rt', encoding='utf-8', errors='replace') as f:
        return f.read()


class Docs:
    """정리한 원문을 한 번만 푼다."""

    def __init__(self, root='.'):
        self.root = root
        self._cache = {}

    def path(self, rel):
        return rel if os.path.isabs(rel) else os.path.join(self.root, rel)

    def text(self, rel):
        p = self.path(rel)
        if p not in self._cache:
            self._cache[p] = norm(read_gz(p)) if os.path.exists(p) else None
        return self._cache[p]

    def files_of(self, ticker):
        return sorted(glob.glob(os.path.join(self.root, IR_ROOT, ticker, '*.txt.gz')))


def number_tokens(value):
    """값 문자열에서 대조할 숫자 토큰. 3자리 미만·연도는 뺀다(우연히 어디에나 있다)."""
    out = []
    for tok in NUM.findall(value or ''):
        tok = tok.rstrip(',.')
        digits = re.sub(r'\D', '', tok)
        if len(digits) < 3 or YEAR.match(tok):
            continue
        if tok not in out:
            out.append(tok)
    return out


def has_token(text, tok):
    """토큰이 **온전한 수**로 있는가 — 1,234가 1,234,567의 앞부분이나 11,234의 뒷부분으로 잡히면 안 된다."""
    pat = r'(?<!\d)(?<!\d,)(?<!\d\.)' + re.escape(tok) + r'(?!\d)(?!,\d)(?!\.\d)'
    return re.search(pat, text) is not None


def pick_sources(draft, evidence):
    """근거가 가리키는 출처 문서(파일 경로). 근거의 source 글에 문서 종류가 있으면 그것만, 없으면 초안의 출처 전부."""
    srcs = [s for s in draft.get('sources', []) if s.get('file')]
    said = (evidence.get('source') or '').lower()
    narrowed = []
    for s in srcs:
        kind = (s.get('doc_type') or '').lower()
        if kind and (kind in said or (kind.startswith('8-k') and '8-k' in said)):
            narrowed.append(s)
    return [s['file'] for s in (narrowed or srcs)]


def check_evidence(ev, files, docs):
    """근거 하나 → (상태, 자세히)."""
    texts = [(f, docs.text(f)) for f in files]
    readable = [(f, t) for f, t in texts if t]
    if not readable:
        return '없음', '출처 원문을 못 열었다: ' + ', '.join(files or ['(출처 없음)'])
    joined = ' '.join(t for _, t in readable)
    quote = norm(ev.get('quote') or '')
    if quote and quote not in joined:
        return '인용불일치', '인용이 원문에 없다: ' + quote[:80]
    value = ev.get('value') or ''
    toks = number_tokens(value)
    if not toks:
        return '숫자없음', '숫자 토큰이 없다(정성 근거)' + (' · 인용 일치' if quote else '')
    found = [t for t in toks if has_token(joined, t)]
    missing = [t for t in toks if t not in found]
    tail = ' · 인용 일치' if quote else ''
    detail = f'찾음 {len(found)}/{len(toks)}' + (f' · 못 찾음 {", ".join(missing)}' if missing else '') + tail
    if '계산' in value:
        return ('파생' if found else '없음'), '피연산자 ' + detail + ' (계산 결과값은 원문에 없는 것이 정상)'
    if not found:
        return '없음', detail
    return ('원문일치' if not missing else '일부일치'), detail


def verify_draft(path, docs, out=print):
    draft = json.load(open(docs.path(path), encoding='utf-8'))
    counts = {}
    rows = []
    for axis, ax in (draft.get('axes') or {}).items():
        for i, ev in enumerate((ax or {}).get('numeric_evidence') or [], 1):
            status, detail = check_evidence(ev, pick_sources(draft, ev), docs)
            counts[status] = counts.get(status, 0) + 1
            rows.append((axis, i, status, detail))
    for axis, i, status, detail in rows:
        out(f'  {axis}#{i} [{status}] {detail}')
    order = ['원문일치', '일부일치', '파생', '숫자없음', '없음', '인용불일치']
    out(f"{draft.get('ticker', '?')} — " + ' · '.join(f'{k} {counts[k]}' for k in order if k in counts) + f' (근거 {len(rows)})')
    return counts


def cmd_list(a, docs):
    files = docs.files_of(a.ticker)
    if not files:
        print(f'{IR_ROOT}/{a.ticker}/ 에 원문이 없다')
        return 1
    for f in files:
        filed, kind = doc_type_of(f)
        print(f'{kind}\t{filed}\t{len(docs.text(f) or "")}자\t{os.path.relpath(f, docs.root)}')
    return 0


def select(a, docs):
    files = docs.files_of(a.ticker)
    if a.doc:
        files = [f for f in files if doc_type_of(f)[1].lower() == a.doc.lower()]
    return files


def cmd_grep(a, docs):
    files = select(a, docs)
    if not files:
        print('맞는 원문이 없다')
        return 1
    flags = re.I if a.i else 0
    rx = re.compile(a.pattern, flags)
    shown = 0
    for f in files:
        text = docs.text(f) or ''
        for m in rx.finditer(text):
            lo, hi = max(0, m.start() - a.context), m.end() + a.context
            print(f'[{doc_type_of(f)[1]}] …{text[lo:hi]}…')
            shown += 1
            if shown >= a.max:
                print(f'(최대 {a.max}개에서 멈춤)')
                return 0
    if not shown:
        print('일치 없음')
    return 0


def cmd_show(a, docs):
    files = select(a, docs)
    if not files:
        print('맞는 원문이 없다')
        return 1
    text = docs.text(files[0]) or ''
    print(text[a.start:a.start + a.len])
    return 0


def cmd_verify(a, docs):
    counts = verify_draft(a.draft, docs)
    if counts.get('인용불일치'):
        return 1
    if a.strict and counts.get('없음'):
        return 1
    return 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(('  OK ' if good else '  NG ') + name + ('' if good else f'  ({a!r} vs {b!r})'))
    OK += good
    NG += (not good)


def self_test():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        d = os.path.join(tmp, IR_ROOT, 'ZZZ')
        os.makedirs(d)
        body = 'Total  net sales | $ | 416,161 |\n| 6 | % Services 109,158 | 14 | % 1,234,567,000 shares'
        with gzip.open(os.path.join(d, '2025-10-31_10-K.txt.gz'), 'wt', encoding='utf-8') as f:
            f.write(body)
        docs = Docs(tmp)
        srcs = [{'doc_type': '10-K', 'file': f'{IR_ROOT}/ZZZ/2025-10-31_10-K.txt.gz'}]
        draft = {'sources': srcs}
        chk('숫자 토큰: 연도·짧은 수 제외', number_tokens('FY2025 매출 $416,161M +6% (2024) 12'), ['416,161'])
        chk('일치', check_evidence({'value': '매출 $416,161M', 'source': '10-K'}, pick_sources(draft, {'source': '10-K'}), docs)[0], '원문일치')
        chk('일부일치', check_evidence({'value': '416,161 · 999,999'}, [srcs[0]['file']], docs)[0], '일부일치')
        chk('없음', check_evidence({'value': '999,999'}, [srcs[0]['file']], docs)[0], '없음')
        chk('파생: 피연산자 있으면 파생', check_evidence({'value': '109,158 / 416,161 = 26.2% — 계산'}, [srcs[0]['file']], docs)[0], '파생')
        chk('정성: 숫자 없음', check_evidence({'value': '차등의결권 없음'}, [srcs[0]['file']], docs)[0], '숫자없음')
        chk('인용 공백 정리 후 일치', check_evidence({'value': '416,161', 'quote': 'Total net sales | $ | 416,161'}, [srcs[0]['file']], docs)[0], '원문일치')
        chk('인용 불일치는 NG 상태', check_evidence({'value': '416,161', 'quote': 'Total net sales | $ | 999'}, [srcs[0]['file']], docs)[0], '인용불일치')
        chk('부분 숫자 오탐 없음(1,234 ≠ 1,234,567)', has_token(norm(body), '1,234'), False)
        chk('원문 못 열면 없음', check_evidence({'value': '416,161'}, ['ops/ir/ZZZ/없는파일.txt.gz'], docs)[0], '없음')
        before = sorted(os.listdir(d))
        cmd_list(argparse.Namespace(ticker='ZZZ'), docs)
        chk('읽기만 한다 — 폴더에 파일이 안 생긴다', sorted(os.listdir(d)), before)
    print(f'OK {OK} · NG {NG}')
    return 1 if NG else 0


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='IR 원문 읽기 전용 도구')
    ap.add_argument('--root', default='.', help='레포 루트(시험용)')
    ap.add_argument('--self-test', action='store_true')
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('list')
    p.add_argument('ticker')
    p = sub.add_parser('grep')
    p.add_argument('ticker')
    p.add_argument('pattern')
    p.add_argument('--doc')
    p.add_argument('--context', type=int, default=60)
    p.add_argument('--max', type=int, default=20)
    p.add_argument('-i', action='store_true')
    p = sub.add_parser('show')
    p.add_argument('ticker')
    p.add_argument('--doc', required=True)
    p.add_argument('--start', type=int, default=0)
    p.add_argument('--len', type=int, default=2000)
    p = sub.add_parser('verify')
    p.add_argument('draft')
    p.add_argument('--strict', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.cmd:
        ap.error('명령이 필요하다: list · grep · show · verify')
    docs = Docs(a.root)
    return {'list': cmd_list, 'grep': cmd_grep, 'show': cmd_show, 'verify': cmd_verify}[a.cmd](a, docs)


if __name__ == '__main__':
    raise SystemExit(main())
