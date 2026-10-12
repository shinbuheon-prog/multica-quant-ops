# -*- coding: utf-8 -*-
"""운영 루프가 실제로 돌았는가 — routines.json의 계약을 실물 파일로 대조한다 (3단계).

★ 왜 이 모양인가 (2026-09-23)
  「전원이 켜져 있는가」가 아니라 「결과가 도착했는가」를 본다(external_runs.json이 시작한 질문).
  루틴·주기·허용 경과일·증거 파일은 **이미 routines.json에 있다** — 여기서 다시 만들지 않는다.
  이 층이 더하는 것은 둘뿐이다.
    ① 증거를 실제로 읽어 상태(정상·임박·밀림·기록없음·수동확인)를 매긴다.
    ② 「밀리면 화면 어디에 뜨나」를 붙여 카드로 보여 준다 — 그게 없으면 밀림이 조용히 지나간다.

★ 밀림은 실패가 아니다
  routines.json의 원칙 그대로, 밀린 루틴이 있어도 종료코드는 0이다. 알려야 할 사실이지 버그가 아니다.
  다만 「기록 없음」은 초록이 아니다 — 확인하지 못한 것과 정상인 것을 섞지 않는다.

★ 「수동확인」은 기록없음에서 갈라낸 것이다 (2026-10-12)
  기록없음 15건 중 다수가 「사람이 시트·Cowork·Drive에서 하는 일이라 레포·Actions가 볼 자리가 없는」 루틴이었다.
  그것과 「증거를 볼 수 있어야 하는데 못 찾은 것」이 한 칸에 섞이면 기록없음 수가 아무 뜻도 못 갖는다.
  계약(routines.json)에 `확인_방식: "수동확인"`이 적힌 행만, 그리고 출처가 비어 있을 때만 이 상태가 된다 —
  출처가 있으면 증거가 이긴다. 수동확인도 초록이 아니다: 날짜를 지어내지 않고, 판정(밀림·임박)에 쓰지 않는다.

산출: 06_데이터·대장/loop_health.json
사용: python3 loop_health.py [--inject <화면.html>] [--asof YYYY-MM-DD]
"""
import argparse
import csv
import datetime as dt
import glob
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
L = f'{ROOT}/06_데이터·대장'
OUT = f'{L}/loop_health.json'
PERIOD = {'daily': 1, 'weekly': 7, 'monthly': 30, 'quarterly': 92, 'yearly': 365}
STATES = ('정상', '임박', '밀림', '기록없음', '수동확인')
MANUAL = '수동확인'
OK = NG = 0

# 밀리면 화면 어디에 뜨나 — 이 층이 더하는 유일한 정책값(표시 위치). 계산 규칙은 routines.json이 갖는다.
SURFACE = {
    'gas-daily-snapshot': '개요 탭 원장 수치가 어제에 멈춘다',
    'price-collect': '상단 「종가 기준」이 밀리고, 7일을 넘기면 일부 종목이 횡단면에서 빠진다',
    'pipeline-run': '상단 「데이터 기준」과 모든 탭의 숫자가 그대로 머문다',
    'sheet-upload': '시트를 보는 사람과 화면을 보는 사람이 다른 값을 본다',
    'weekly-review': '집중모니터링 탭의 ⚠낡음이 쌓인다',
    'deep-analysis': '종목별 상세 머리 카드의 커버리지가 멈춘다',
    'external-jobs': '루프 카드가 회색 — 예약작업 결과를 확인하지 못한 상태',
    'macro-refresh': '퀀트 기반 탭 매크로 카드에 ⚠갱신 필요',
    'ark-refresh': '시트 「ARK편입수」에 ⚠만료',
    'allocation-review': '전략 비중이 드리프트한 채로 남는다',
    'workbook-rebuild': '목표주가의 분모가 낡아 여력(%)을 믿을 수 없다',
    'score-review': '시트 판정·건전성이 낡은 채로 카드에 뜬다',
    'kill-review': '킬 기준이 지금 포지션과 어긋난 채 남는다',
    'golden-questions': '골든 질문 탭이 옛 질문만 묻는다',
    'prediction-accuracy': '예측정확도 열이 비어 있는 이유를 설명할 수 없다',
}


def chk(name, a, b=True, note=''):
    global OK, NG
    g = (a == b)
    print(('  OK ' if g else '  NG ') + name + (f' — {note}' if note else '' if g else f' ({a!r} vs {b!r})'))
    OK += int(g)
    NG += int(not g)


def _in_repo(path):
    """★ 2026-09-29 — 레포에 있는 증거를 찾는다. 환경변수 QUANT_REPO(레포 클론 경로)가 있을 때만 동작한다.

    GitHub Actions가 커밋하는 증거(ops/prices/daily_prices.csv · ops/quant/run_summary.json …)는 이 기기 폴더에
    없다. 그래서 루틴이 실제로 돌아도 「기록없음」이나 「밀림」으로 떴다(실측: 증거 없음 7건 중 3건이 이 경우).
    ① 계약의 경로 그대로(`ops/quant/run_summary.json`) ② `ops/` 아래에 **같은 이름이 하나뿐일 때만** 그 파일.
    이름이 둘 이상이면 어느 것인지 알 수 없으니 찾지 않는다 — 틀린 파일의 날짜로 「정상」이라 말하는 것이 가장 나쁘다.
    """
    repo = os.environ.get('QUANT_REPO', '').strip()
    if not repo or not os.path.isdir(repo):
        return None
    direct = os.path.join(repo, path)
    if os.path.exists(direct):
        return direct
    name = os.path.basename(path)
    hits = [os.path.join(dp, name) for dp, _dn, fn in os.walk(os.path.join(repo, 'ops')) if name in fn]
    return hits[0] if len(hits) == 1 else None


def find(path):
    """routines.json의 경로는 파이프라인 작업폴더 기준이다 — 여기서는 대장 폴더에서 같은 이름을 찾는다.

    기기 폴더가 먼저 이기고, 없을 때만 레포(QUANT_REPO)를 본다.
    """
    if not path:
        return None
    for c in (f'{ROOT}/{path}', f'{L}/{os.path.basename(path)}', f'{ROOT}/{os.path.basename(path)}'):
        if os.path.exists(c):
            return c
    return _in_repo(path)


def max_col(path, col):
    best = ''
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        v = (r.get(col) or '').strip()[:10]
        if re.fullmatch(r'\d{4}-\d\d-\d\d', v) and v > best:
            best = v
    return best or None


def evidence(src):
    """마지막 실행일을 증거 파일에서 읽는다. 못 읽으면 (None, 이유)."""
    if not src:
        return None, '출처 없음 — 기록이 남지 않는 루틴(체크리스트)'
    way = src.get('방식')
    if way == 'ark_asof':
        ds = [re.search(r'(20\d{6})', os.path.basename(p)).group(1)
              for p in glob.glob(f'{L}/ark_holdings_*.json') if re.search(r'20\d{6}', p)]
        if not ds:
            return None, 'ARK 스냅샷 파일이 없다'
        d = max(ds)
        return f'{d[:4]}-{d[4:6]}-{d[6:]}', 'ark_holdings 스냅샷 파일명'
    p = find(src.get('파일'))
    if not p:
        return None, f"증거 파일을 못 찾았다 ({src.get('파일')})"
    try:
        if way == 'max_col':
            v = max_col(p, src['열'])
            return v, f"{os.path.basename(p)}({src['열']} 최대)"
        if way == 'jsonl_max':
            # ★ 2026-09-29 — s9ae(Actions 쪽)에는 있고 이 층에는 없던 방식. 계약이 이 방식을 쓰는데(tag-refresh)
            #   이 층은 「모르는 방식」이라고 떨어져 기록없음으로 떴다. 같은 뜻으로 옮겼다: JSONL 한 줄씩
            #   점 표기 키(rule.measured_on)를 따라가 가장 늦은 날짜.
            best = None
            for line in open(p, encoding='utf-8'):
                line = line.strip()
                if not line:
                    continue
                node = json.loads(line)
                for part in src['키'].split('.'):
                    node = node.get(part) if isinstance(node, dict) else None
                v = str(node)[:10] if node else ''
                if re.fullmatch(r'\d{4}-\d\d-\d\d', v) and (best is None or v > best):
                    best = v
            return best, f"{os.path.basename(p)}({src['키']} 최대)"
        if way == 'json':
            d = json.load(open(p, encoding='utf-8'))
            return str(d.get(src['키']))[:10], f"{os.path.basename(p)}({src['키']})"
        if way == 'mtime':
            return dt.date.fromtimestamp(os.path.getmtime(p)).isoformat(), f'{os.path.basename(p)} 파일시각'
        if way == 'external_runs':
            d = json.load(open(p, encoding='utf-8'))
            it = next((x for x in d['항목'] if x['id'] == src.get('id')), None)
            if not it:
                return None, f"external_runs에 {src.get('id')} 항목이 없다"
            return it.get('마지막_보고', {}).get('날짜'), f"external_runs({src['id']} 마지막 보고 · 조회일 {d.get('조회일')})"
        if way == 'drive_sync':
            d = json.load(open(p, encoding='utf-8'))
            f = (d.get('files') or {}).get(src.get('대상'), {})
            return f.get('confirmed_on'), f"drive_sync_state({src.get('대상')} 확인일)"
        if way == 'gas_log':
            # ★ 2026-09-23 신설 — 시트가 내보낸 감사로그(gas_run_log.csv)에서 그 함수의 마지막 실행일.
            #   전에는 시트에서 한 일이 밖으로 안 나와 「기록없음」이었다. 파일이 아직 없으면
            #   「확인불가」로 떨어지는데, 그건 「안 했다」가 아니라 「아직 안 내보냈다」는 뜻이다.
            want = [x.strip() for x in str(src.get('함수', '')).split('|') if x.strip()]
            best, note = None, ''
            for r in csv.DictReader(open(p, encoding='utf-8-sig')):
                fn = (r.get('함수') or '').strip()
                if want and fn not in want:
                    continue
                v = (r.get('시각') or '').strip()[:10]
                if re.fullmatch(r'\d{4}-\d\d-\d\d', v) and (best is None or v > best):
                    best, note = v, (r.get('상세') or '').strip()[:40]
            if not best:
                return None, f"gas_run_log에 {'/'.join(want) or '그'} 실행 기록이 없다"
            return best, f"gas_run_log({'/'.join(want)} 마지막" + (f' · {note}' if note else '') + ')'
        if way == 'queue_open':
            # ★ 2026-10-12 — 잔량이 0이면 그 목록을 만든 날(generated)이 「할 일이 없다고 확인한 날」이다.
            #   9ae(s9ae_routine_calendar.last_done)와 같은 뜻이다. 잔량이 남아 있으면 날짜를 쓰지 않는다 —
            #   목록을 다시 만든 날(Actions가 매일 다시 만든다)은 사람이 맞춘 날이 아니다(mtime과 같은 함정).
            #   잔량이 남은 경우의 상태(임박)는 build()가 queue_left()로 가른다.
            d = json.load(open(p, encoding='utf-8'))
            n, g = d.get(src.get('키')), str(d.get('generated') or '')[:10]
            if n == 0:
                return (g or None), f"{os.path.basename(p)}(generated · 대기열 0건)"
            return None, f"대기열 {n}건 — 날짜가 아니라 잔량으로 보는 루틴" + (f" (generated {g})" if g else '')
    except Exception as ex:
        return None, f'증거를 읽다 멈췄다 ({ex})'
    return None, f'모르는 방식 ({way})'


def queue_left(src):
    """queue_open 루틴의 남은 건수. 대기열 방식이 아니거나 파일을 못 읽으면 None."""
    if not src or src.get('방식') != 'queue_open':
        return None
    p = find(src.get('파일'))
    if not p:
        return None
    try:
        with open(p, encoding='utf-8') as fh:
            n = json.load(fh).get(src.get('키'))
    except (OSError, ValueError, AttributeError):
        return None
    return n if isinstance(n, int) else None


def undelivered(today):
    """성공했다는데 결과가 안 온 것 — external_runs 설계의 핵심 질문."""
    p = f'{L}/external_runs.json'
    if not os.path.exists(p):
        # ★ 2026-09-29 — 세 값을 돌려준다. 예전에는 (빈 목록, None) 둘뿐이라 build()의 3개 풀기가 이 파일이
        #   없는 폴더(새 기기·시험용 작업 폴더)에서 ValueError로 죽었다.
        return [], None, []
    d = json.load(open(p, encoding='utf-8'))
    out, unsure = [], []
    for it in d.get('항목', []):
        st = (it.get('마지막_보고') or {}).get('상태')
        need = it.get('채워야_하는_것') or []
        if st != 'SUCCEEDED' or not need:
            continue
        missing = [f for f in need if not find(f)]
        if not missing:
            continue
        # 전부 안 보이면 「안 왔다」가 아니라 「여기서는 확인할 수 없다」다 —
        # 산출물이 파이프라인 작업폴더에만 있는 경우가 있다(이 폴더는 배포 사본).
        (unsure if len(missing) == len(need) else out).append(
            {'id': it['id'], '상태': st, '안_온_것': missing})
    return out, d.get('조회일'), unsure


def build(today):
    rt = json.load(open(f'{L}/routines.json', encoding='utf-8'))
    rows = []
    for r in rt['루틴']:
        src = r.get('마지막_실행_출처')
        last, how = evidence(src)
        allow = r.get('허용_경과일')
        per = PERIOD.get(r.get('주기'), 7)
        if last and re.fullmatch(r'\d{4}-\d\d-\d\d', last):
            age = (today - dt.date.fromisoformat(last)).days
            due = (dt.date.fromisoformat(last) + dt.timedelta(days=per)).isoformat()
            over = age - per
            state = '밀림' if (allow is not None and over > allow) else ('임박' if over > -3 else '정상')
        elif (queue_left(src) or 0) > 0:
            # 대기열에 남은 건이 있다 — 날짜는 모르지만 「이번에 할 일이 있다」는 증거다(9ae의 「할 일 있음」)
            age = due = over = None
            state = '임박'
        elif not src and r.get('확인_방식') == MANUAL:
            age = due = over = None
            state = MANUAL
            how = f"{MANUAL} — {r.get('기록_없는_이유') or '사람이 하는 일이라 레포·Actions가 증거를 못 본다'}"
        else:
            age = due = over = None
            state = '기록없음'
        rows.append({'id': r['id'], '이름': r['이름'], '주기': r.get('주기'), '허용_경과일': allow,
                     '마지막_실행': last if state not in ('기록없음', MANUAL) else None, '경과일': age,
                     '다음_예정': due, '상태': state, '증거': how, '밀리면': SURFACE.get(r['id'], '')})
    und, checked, unsure = undelivered(today)
    cnt = {k: sum(1 for x in rows if x['상태'] == k) for k in STATES}
    gauge_age = (today - dt.date.fromisoformat(checked)).days if checked else None
    d = {'_설명': '루틴별로 「돌기로 한 것이 실제로 돌았는가」를 증거 파일에서 확인한 결과. 계약(주기·허용일·증거)은 routines.json에 있다.',
         '_읽는_법': '밀림은 실패가 아니라 알려야 할 사실이다. 「기록없음」은 정상이 아니라 확인하지 못한 것이다. '
                     '「수동확인」은 사람이 시트·Cowork·Drive에서 하는 일이라 레포·Actions가 증거를 볼 자리가 없는 루틴이다 — '
                     '정상도 밀림도 아니고, 사람이 직접 확인한다.',
         'checked_on': today.isoformat(), '계기판_조회일': checked, '계기판_경과일': gauge_age,
         '요약': cnt, '성공인데_미도착': und, '확인불가': unsure, '루틴': rows}
    json.dump(d, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

    chk('루틴 수가 routines.json과 같다', len(rows), len(rt['루틴']))
    chk('상태가 다섯 갈래 안에 있다', all(x['상태'] in STATES for x in rows))
    chk('기록없음·수동확인 항목은 날짜를 지어내지 않았다',
        all(x['마지막_실행'] is None for x in rows if x['상태'] in ('기록없음', MANUAL)))
    chk('계기판 조회일을 읽었다', bool(checked), True, f'{checked} ({gauge_age}일 전)' if checked else '못 읽음')
    print(f"\n→ {OUT}\n  정상 {cnt['정상']} · 임박 {cnt['임박']} · 밀림 {cnt['밀림']} · 기록없음 {cnt['기록없음']}"
          f" · 수동확인 {cnt[MANUAL]}"
          f" · 성공인데 미도착 {len(und)}건 · 확인불가 {len(unsure)}건")
    for x in rows:
        print(f"    {x['상태']:<5} {x['이름'][:30]:<32} {str(x['마지막_실행'] or '—'):<12}"
              f"{'' if x['경과일'] is None else str(x['경과일']) + '일'}")
    return d


CARD_ANCHOR = '<section class="pane" id="pane-audit" hidden>\n'


def card(d):
    tone = {'정상': 'var(--text-muted)', '임박': 'var(--warning)', '밀림': 'var(--crit)', '기록없음': 'var(--text-muted)',
            MANUAL: 'var(--text-muted)'}
    tr = []
    for x in d['루틴']:
        tr.append(
            f'<tr><td style="text-align:left"><b>{x["이름"]}</b><br>'
            f'<span style="font-size:11px;color:var(--text-muted)">{x["증거"] or ""}</span></td>'
            f'<td>{x["주기"]}</td><td>{x["마지막_실행"] or "—"}</td>'
            f'<td style="font-variant-numeric:tabular-nums">{"" if x["경과일"] is None else str(x["경과일"]) + "일"}</td>'
            f'<td style="color:{tone.get(x["상태"])};font-weight:700">{x["상태"]}</td>'
            f'<td style="text-align:left;font-size:11px;color:var(--text-muted);'
            f'white-space:normal;min-width:180px;max-width:300px">{x["밀리면"]}</td></tr>')
    und = d['성공인데_미도착']
    und_html = ('<div style="font-size:12px;color:var(--crit);margin-top:10px">성공인데 결과가 안 온 것 — '
                + ' · '.join(f"{x['id']} ({', '.join(x['안_온_것'])})" for x in und) + '</div>') if und else ''
    if d.get('확인불가'):
        und_html += ('<div style="font-size:11px;color:var(--text-muted);margin-top:6px">여기서 확인할 수 없는 것 — '
                     + ' · '.join(x['id'] for x in d['확인불가'])
                     + ' (산출물이 파이프라인 작업폴더에만 있어 이 배포 사본에서는 대조하지 못한다)</div>')
    c = d['요약']
    return f"""
<!-- LOOP_CARD:BEGIN -->
<div class="card" style="margin:0 0 22px;padding:24px 26px">
  <div style="font-size:12px;color:var(--text-muted);font-weight:640;letter-spacing:.02em;margin-bottom:7px">운영 루프 상태 · 표시만 · 판정 없음</div>
  <div style="font-size:22px;font-weight:800;margin:0 0 6px;color:var(--text-primary)">돌기로 한 것이 실제로 돌았나</div>
  <div style="font-size:12px;color:var(--text-muted);margin:0 0 14px">
    확인일 <b>{d['checked_on']}</b> · 정상 <b>{c['정상']}</b> · 임박 <b>{c['임박']}</b> · 밀림 <b>{c['밀림']}</b> · 기록없음 <b>{c['기록없음']}</b> · 수동확인 <b>{c.get(MANUAL, 0)}</b>
    · 예약작업 계기판 조회일 <b>{d['계기판_조회일'] or '—'}</b>({d['계기판_경과일']}일 전).
    주기·허용 경과일·증거는 <code>routines.json</code>에 있고, 이 카드는 그 계약을 <b>실물 파일로 대조한 결과</b>입니다.
    밀림은 실패가 아니라 알려야 할 사실이고, <b>「기록없음」은 정상이 아니라 확인하지 못한 것</b>입니다.
    「수동확인」은 사람이 하는 일이라 레포·Actions가 증거를 볼 자리가 없는 루틴 — 정상도 밀림도 아니고 사람이 직접 확인합니다.
  </div>
  <div class="scroll"><table style="width:100%">
    <thead><tr><th style="text-align:left;min-width:220px">루틴 · 증거</th><th>주기</th><th>마지막</th><th>경과</th><th>상태</th><th style="text-align:left">밀리면 화면에서</th></tr></thead>
    <tbody>{''.join(tr)}</tbody>
  </table></div>{und_html}
</div>
<!-- LOOP_CARD:END -->
"""


def inject(path, d):
    s = open(path, encoding='utf-8').read()
    c = card(d)
    if '<!-- LOOP_CARD:BEGIN -->' in s:
        s = re.sub(r'\n?<!-- LOOP_CARD:BEGIN -->.*?<!-- LOOP_CARD:END -->\n?', c, s, flags=re.S)
        where = '기존 카드 교체'
    else:
        if CARD_ANCHOR not in s:
            raise SystemExit('✖ 데이터 검수 탭을 못 찾았다')
        s = s.replace(CARD_ANCHOR, CARD_ANCHOR + c, 1)
        where = '데이터 검수 탭 머리에 새로 넣음'
    # 상단 줄에 루프 요약 한 칸
    m = re.search(r'(var DASH_STATUS = )(\{.*?\})(;)', s, re.S)
    st = json.loads(m.group(2))
    c2 = d['요약']
    st['loop'] = {'ok': c2['정상'], 'total': len(d['루틴']), 'late': c2['밀림'], 'unknown': c2['기록없음'],
                  'manual': c2.get(MANUAL, 0), 'checked_on': d['checked_on']}
    s = s[:m.start()] + m.group(1) + json.dumps(st, ensure_ascii=False) + m.group(3) + s[m.end():]
    if 'S.loop' not in s:
        anchor = "      if (S.freshness.publish){ var fp = el('span');"
        add = ("      if (S.loop){ var lp = el('span'); lp.appendChild(document.createTextNode('루프 '));\n"
               "        lp.appendChild(el('b', null, S.loop.ok + '/' + S.loop.total"
               " + (S.loop.late ? ' · 밀림 ' + S.loop.late : '')"
               " + (S.loop.unknown ? ' · 기록없음 ' + S.loop.unknown : '')"
               " + (S.loop.manual ? ' · 수동확인 ' + S.loop.manual : '')));\n"
               "        lp.title = '확인일 ' + S.loop.checked_on; r.appendChild(lp); }\n") + anchor
        if anchor in s:
            s = s.replace(anchor, add, 1)
        else:
            print('  NG 상단 줄에 루프 칸을 못 넣었다 — 2단계(freshness_ledger --inject)를 먼저 돌린다')
    open(path, 'w', encoding='utf-8').write(s)

    # 화면을 바꿨으면 날짜를 찍는다 (2026-09-23 규칙 — dash_stamp)
    try:
        sys.path.insert(0, BASE)
        from dash_stamp import stamp_file
        stamp_file(path, by='loop_health', what='운영 루프 카드')
    except Exception as ex:
        print(f'  NG 날짜 찍기 실패 ({ex})')
    chk('카드가 화면에 한 장만 있다', s.count('<!-- LOOP_CARD:BEGIN -->'), 1)
    chk('데이터 검수 탭 안에 있다',
        s.find('id="pane-audit"') < s.find('<!-- LOOP_CARD:BEGIN -->') < s.find('id="pane-quant"'), True)
    chk('상단 줄이 루프 요약을 읽는다', 'S.loop' in s, True)
    print(f'  ({where})')


def today_kst():
    """★ 2026-09-29 — 「오늘」은 서울 날짜다(CLAUDE.md 「날짜는 Asia/Seoul 기준」).

    기계의 시간대에 맡기면 컨테이너(UTC)에서 돌 때 새벽 시간대에 하루 어긋난다 — 실제로 Cowork에서
    돌릴 때 TZ를 따로 지정해야 했다. tzdata가 없는 기계(Windows 일부)는 그 기계의 오늘로 물러난다.
    """
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo('Asia/Seoul')).date()
    except Exception:
        return dt.date.today()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--inject')
    ap.add_argument('--asof', default=today_kst().isoformat())
    a = ap.parse_args()
    d = build(dt.date.fromisoformat(a.asof))
    if a.inject:
        inject(a.inject, d)
    print(f'  OK {OK} · NG {NG}')
    return 0          # 밀림은 실패가 아니다 — 종료코드로 파이프라인을 세우지 않는다


if __name__ == '__main__':
    sys.exit(main())
