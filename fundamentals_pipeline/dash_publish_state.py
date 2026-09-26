# -*- coding: utf-8 -*-
"""게시본과 정본이 같은가 — 링크로 보는 화면과 내 폴더의 화면이 갈라졌는지 파일로 답한다.

★ 왜 이 모양인가 (2026-09-23)
  03_대시보드에 화면 사본이 여럿이고 게시본(Artifact)은 그 중 하나다. 어느 것이 게시본과 같은지
  「기억」말고는 답할 방법이 없었다 — 2026-09-23에 카드를 넣은 09-23판은 로컬에만 있고
  게시본은 09-21판이었다.

★ 왜 바이트 해시로 게시본을 대조하지 않나 (실제로 해 보고 안 것)
  게시 플랫폼이 페이지를 감싸고 머리를 줄여서 내보낸다 — 게시본 index.html은 원본과 바이트가 다르다
  (933,600 vs 933,211 · 첫 차이가 2번째 글자). 그래서 **해시는 원본 쪽에서만** 쓴다:
  「이 파일로 게시했다」를 적어 두고, 지금 정본이 그 파일과 같은지 본다.
  게시본 쪽은 내려받은 사본에서 DASH_STATUS를 꺼내 **날짜로** 대조한다(--probe).

사용:
  python3 dash_publish_state.py --record 03_대시보드/portfolio-dashboard_20260921.html --url https://...
  python3 dash_publish_state.py --check                # 정본(가장 최신 파일)과 기록 대조
  python3 dash_publish_state.py --probe <내려받은 게시본.html>
"""
import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
DASH_DIR = f'{ROOT}/03_대시보드'
STATE = f'{ROOT}/06_데이터·대장/published_state.json'
PAT = re.compile(r'var DASH_STATUS = (\{.*?\})\s*;', re.S)
OK = NG = 0


def chk(name, good, note=''):
    global OK, NG
    print(('  OK ' if good else '  NG ') + name + (f'  — {note}' if note else ''))
    OK += good
    NG += (not good)


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def status_of(path_or_text, is_text=False):
    s = path_or_text if is_text else open(path_or_text, encoding='utf-8').read()
    m = PAT.search(s)
    return json.loads(m.group(1)) if m else {}


def load():
    return json.load(open(STATE, encoding='utf-8')) if os.path.exists(STATE) else {}


def save(d):
    d['_설명'] = ('게시본(Artifact)이 어느 파일에서 나왔는지 적는다. 게시본 자체는 플랫폼이 감싸 바이트가 달라지므로 '
                '해시는 원본 쪽에서만 쓰고, 게시본은 내려받아 DASH_STATUS 날짜로 대조한다(--probe).')
    json.dump(d, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


def newest_source():
    c = sorted(glob.glob(f'{DASH_DIR}/portfolio-dashboard_*.html'))
    return c[-1] if c else f'{DASH_DIR}/portfolio-dashboard.html'


def record(src, url, on):
    st = status_of(src)
    d = load()
    d.update({'url': url, 'published_on': on or dt.date.today().isoformat(),
              'source_file': os.path.relpath(src, ROOT).replace('\\', '/'),
              'sha256': sha(src), 'bytes': os.path.getsize(src),
              'dash_status': {k: st.get(k) for k in ('built_on', 'measured_on', 'baked_on', 'built')},
              'recorded_on': dt.date.today().isoformat()})
    save(d)
    print(f"기록: {d['source_file']} · {d['published_on']} 게시 · sha {d['sha256'][:12]}…")
    return 0


def check(src):
    d = load()
    if not d:
        print('published_state.json이 없다 — --record로 먼저 적는다')
        return 1
    src = src or newest_source()
    same = sha(src) == d.get('sha256')
    rel = os.path.relpath(src, ROOT).replace('\\', '/')
    days = (dt.date.today() - dt.date.fromisoformat(d['published_on'])).days
    print(f"게시본: {d['source_file']} ({d['published_on']} · {days}일 전)\n정본  : {rel}")
    chk('정본이 게시본과 같은 파일이다', same,
        '' if same else f'다르다 — 게시 대기 {days}일 · 링크로 보는 사람은 {d["published_on"]}판을 본다')
    st = status_of(src)
    chk('정본에 built_on이 찍혀 있다', bool(st.get('built_on')),
        st.get('built_on', '없음 — 카드 주입 뒤 dash_stamp.py를 돌린다'))
    if st.get('injections'):
        print('  최근 주입: ' + ' · '.join(f"{x['at']} {x['what']}" for x in st['injections'][-3:]))
    print(f'  OK {OK} · NG {NG}')
    return 0


def probe(pub):
    d = load()
    ps = status_of(pub)
    if not ps:
        print('✖ 내려받은 게시본에서 DASH_STATUS를 못 찾았다')
        return 1
    rec = d.get('dash_status', {})
    same_built = ps.get('built_on', ps.get('built')) == (rec.get('built_on') or rec.get('built'))
    chk('게시본의 화면 날짜가 기록과 같다', same_built,
        f"게시본 {ps.get('built_on', ps.get('built'))} · 기록 {rec.get('built_on') or rec.get('built')}")
    chk('게시본에 리서치 카드가 있다', 'RESEARCH_CARD' in open(pub, encoding='utf-8').read(),
        '없으면 그 카드는 로컬에만 있다')
    d['last_probe'] = {'on': dt.date.today().isoformat(),
                       'published_built': ps.get('built_on', ps.get('built')),
                       'measured_on': ps.get('measured_on'),
                       'research_card': 'RESEARCH_CARD' in open(pub, encoding='utf-8').read()}
    save(d)
    print(f'  OK {OK} · NG {NG}')
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--record')
    ap.add_argument('--url', default='')
    ap.add_argument('--on', default=None)
    ap.add_argument('--check', nargs='?', const='', default=None)
    ap.add_argument('--probe')
    a = ap.parse_args()
    if a.record:
        return record(a.record, a.url, a.on)
    if a.probe:
        return probe(a.probe)
    return check(a.check or None)


if __name__ == '__main__':
    sys.exit(main())
