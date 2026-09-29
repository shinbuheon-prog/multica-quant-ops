# -*- coding: utf-8 -*-
"""IR 원문 gzip을 풀어 둔 텍스트 캐시를 만든다 — ops/ir/<T>/*.txt.gz → ops/ir_text/<T>/*.txt (2026-09-29).

★ 왜
  Read · Grep · Glob은 .txt.gz를 못 연다(「binary」). 풀어 둔 .txt가 있으면 Bash 없이도 원문을 Grep으로 찾고 Read로 읽을 수 있다.
  red-team이 「쓰기 도구 없음」을 지키면서 원문 대조를 하게 하는 길이다.

★ 규칙
  · **정본은 ops/ir(gz)이다.** ops/ir_text는 파생 캐시일 뿐이고 .gitignore에 있다 — 커밋되지 않고 원장(tag scan)에도 안 잡힌다.
  · 멱등: 이미 있고 gz보다 새것이면 건너뛴다. gz가 화요일 수집으로 교체돼 사라졌으면(collect_ir.py는 종류별 최신만 둔다)
    짝 잃은 txt도 지운다 — 옛 원문으로 대조하는 사고를 막는다.
  · 쓰는 곳은 ops/ir_text 하나뿐이다. 출력 폴더가 ops/ir 안이면 거부한다(정본을 건드릴 수 없다).
  · tools/ir_cat.py는 읽기 전용이라 캐시 없이도 돈다. 이 도구는 캐시가 필요할 때만 사람이 또는 fundamental-analyst가 부른다.

★ 쓰는 법
  python tools/ir_unpack.py            # 풀기
  python tools/ir_unpack.py --check    # 무엇이 바뀔지만 본다 (쓰지 않음)
  python tools/ir_unpack.py --self-test
"""
import argparse
import glob
import gzip
import os
import shutil
import sys

IR_DIR = 'ops/ir'
OUT_DIR = 'ops/ir_text'
OK = NG = 0


def txt_name(gz_name):
    return gz_name[:-3] if gz_name.endswith('.gz') else gz_name


def unpack(ir_dir=IR_DIR, out_dir=OUT_DIR, check=False):
    """→ {'새로': n, '갱신': n, '그대로': n, '지움': n}"""
    ir_abs, out_abs = os.path.abspath(ir_dir), os.path.abspath(out_dir)
    if out_abs == ir_abs or out_abs.startswith(ir_abs + os.sep):
        raise SystemExit(f'출력 폴더({out_dir})가 정본 폴더({ir_dir}) 안이다 — 거부한다')
    stat = {'새로': 0, '갱신': 0, '그대로': 0, '지움': 0}
    keep = set()
    for gz in sorted(glob.glob(os.path.join(ir_dir, '*', '*.txt.gz'))):
        ticker = os.path.basename(os.path.dirname(gz))
        dst = os.path.join(out_dir, ticker, txt_name(os.path.basename(gz)))
        keep.add(os.path.abspath(dst))
        if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(gz):
            stat['그대로'] += 1
            continue
        stat['갱신' if os.path.exists(dst) else '새로'] += 1
        if check:
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + '.tmp'
        with gzip.open(gz, 'rb') as src, open(tmp, 'wb') as out:
            shutil.copyfileobj(src, out)
        os.replace(tmp, dst)
    for old in glob.glob(os.path.join(out_dir, '*', '*.txt')):
        if os.path.abspath(old) not in keep:
            stat['지움'] += 1
            if not check:
                os.remove(old)
    if not check:
        for d in glob.glob(os.path.join(out_dir, '*')):
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
    return stat


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(('  OK ' if good else '  NG ') + name + ('' if good else f'  ({a!r} vs {b!r})'))
    OK += good
    NG += (not good)


def self_test():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        ir, out = os.path.join(tmp, 'ir'), os.path.join(tmp, 'ir_text')
        os.makedirs(os.path.join(ir, 'AAA'))
        for name, body in (('2025-01-01_10-K.txt.gz', '가나다 10,000'), ('2025-02-01_10-Q.txt.gz', 'second')):
            with gzip.open(os.path.join(ir, 'AAA', name), 'wt', encoding='utf-8') as f:
                f.write(body)
        chk('처음엔 둘 다 새로', unpack(ir, out), {'새로': 2, '갱신': 0, '그대로': 0, '지움': 0})
        chk('풀린 글이 같다', open(os.path.join(out, 'AAA', '2025-01-01_10-K.txt'), encoding='utf-8').read(), '가나다 10,000')
        chk('다시 돌리면 그대로(멱등)', unpack(ir, out), {'새로': 0, '갱신': 0, '그대로': 2, '지움': 0})
        os.remove(os.path.join(ir, 'AAA', '2025-02-01_10-Q.txt.gz'))
        chk('--check는 쓰지 않는다', (unpack(ir, out, check=True)['지움'], os.path.exists(os.path.join(out, 'AAA', '2025-02-01_10-Q.txt'))), (1, True))
        chk('gz가 사라지면 짝 잃은 txt를 지운다', unpack(ir, out)['지움'], 1)
        chk('지워졌다', os.path.exists(os.path.join(out, 'AAA', '2025-02-01_10-Q.txt')), False)
        try:
            unpack(ir, os.path.join(ir, 'cache'))
            refused = False
        except SystemExit:
            refused = True
        chk('정본 폴더 안으로는 못 쓴다', refused, True)
    print(f'OK {OK} · NG {NG}')
    return 1 if NG else 0


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='IR 원문 gzip → 텍스트 캐시(ops/ir_text)')
    ap.add_argument('--ir', default=IR_DIR)
    ap.add_argument('--out', default=OUT_DIR)
    ap.add_argument('--check', action='store_true', help='쓰지 않고 무엇이 바뀔지만 본다')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not os.path.isdir(a.ir):
        print(f'{a.ir}/ 가 없다 — collect-ir 수집 결과(ops/ir)가 있는 레포 루트에서 돌린다')
        return 1
    stat = unpack(a.ir, a.out, a.check)
    print(('점검 ' if a.check else '') + ' · '.join(f'{k} {v}' for k, v in stat.items()) + f'  → {a.out}/ (정본은 {a.ir}, 캐시는 커밋하지 않는다)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
