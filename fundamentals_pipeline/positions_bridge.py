# -*- coding: utf-8 -*-
"""포지션 다리 — 시트가 아는 「실제」를 화면에 놓는다 (2026-09-23 신설).

★ 왜 이 파일이 생겼나
  대시보드의 개요·배분 탭은 종목 수로 나눈 **동일가중 가상선**(W = 100/N)을 비중이라고 그려 왔다.
  시트는 보유수량·평가금액·비중·NAV·현금·경고를 다 알고 있는데, 그 값이 sheet_export.csv 44열에
  실리지 않아 화면으로 건너오지 못했기 때문이다. GAS v5.14의 「⑨ 보유현황 내보내기」가 그 값을
  positions_export.csv로 내보내고, 이 스크립트가 화면에 붙인다.

★ 무엇을 하고 무엇을 안 하나
  · 한다: 개요 탭에 「실제 보유」 카드 한 장, 우선순위 큐 탭에 「시트 경고」 카드 한 장.
  · 안 한다: 도넛·슬라이더(동일가중 시뮬레이터)를 바꾸지 않는다. 그건 「이렇게 담으면 어떻게 되나」를
    보는 도구고, 이 카드는 「지금 이렇게 담겨 있다」이다. 둘은 다른 질문에 답한다 — 섞으면 둘 다 죽는다.
  · 새 숫자를 만들지 않는다. 비중·평가금액·NAV·경고는 시트가 계산한 값 그대로다.
    단 하나 「동일가중 대비」는 이 화면에서 뺄셈한 값이라, 무엇에서 뺐는지 카드에 그대로 적는다.

★ 자료가 아직 없으면
  멈춘다. 빈 카드를 그리지 않는다 — 「눌렀는데 안 왔다」와 「아직 안 눌렀다」는 다른 상태이고,
  빈 카드는 그 둘을 섞는다. 대신 무엇을 눌러야 하는지 말한다.

사용:
  python3 positions_bridge.py --inject <src.html> <out.html> [--csv positions_export.csv]
  python3 positions_bridge.py --self-test        # 망·시트 없이 모양만 (가짜 자료로 주입까지)
"""
import argparse
import csv
import datetime as dt
import html
import os
import re
import sys
import tempfile

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, '..', '06_데이터·대장')
CSVP = os.path.join(DATA, 'positions_export.csv')
STALE_DAYS = 7

OK = NG = 0


def chk(name, a, b=True, note=''):
    global OK, NG
    g = (a == b)
    print(('  OK ' if g else '  NG ') + name + (f' — {note}' if note else '' if g else f'  ({a!r} vs {b!r})'))
    OK += g
    NG += (not g)


def esc(x):
    return html.escape('' if x is None else str(x))


def num(x):
    if x is None:
        return None
    s = str(x).replace(',', '').replace('%', '').strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def load(path):
    with open(path, encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    if not rows:
        # ★ 「파일이 없다」와 「파일은 왔는데 비었다」는 다른 상태다. 뒤엣것은 시트가 제 일을 한
        #   결과이고(원장에 거래가 없다), 앞엣것은 아직 안 누른 것이다 — 문구를 섞지 않는다.
        raise SystemExit(
            '✖ positions_export.csv에 종목 행이 0개다 — ⑨는 눌리셨고, 원장에 거래가 없는 것입니다.\n'
            '  「원장에 거래 기록」으로 첫 거래를 적고 「전체 순서대로 실행」을 누른 뒤 다시 부르십시오.')
    head = rows[0]
    meta = {
        'nav': num(head.get('nav')), 'cash': num(head.get('cash')),
        'cash_pct': num(head.get('cash_pct')), 'as_of': (head.get('as_of') or '').strip(),
    }
    held = [r for r in rows if (num(r.get('qty')) or 0) > 0]
    return rows, held, meta


# ────────────────────────────── 카드 ──────────────────────────────
def cards(rows, held, meta, asof):
    n = len(held)
    # ★ 동일가중은 **현금을 뺀 몫**을 나눈다. 100/n으로 잡으면 현금을 들고 있는 것만으로
    #   모든 종목이 「미달」로 찍힌다 — 현금은 종목이 아니므로 그건 비교가 아니라 착시다.
    base = 100.0 - (meta['cash_pct'] if meta['cash_pct'] is not None else 0.0)
    ew = round(base / n, 2) if n else None
    ewnote = (f'현금 제외 {base:.1f}% ÷ {n}종목' if meta['cash_pct'] is not None
              else f'100% ÷ {n}종목')
    body = sorted(held, key=lambda r: -(num(r.get('weight_pct')) or -1))

    age, agetxt = None, '기준시각 없음'
    if meta['as_of']:
        try:
            d = dt.date.fromisoformat(meta['as_of'][:10])
            age = (asof - d).days
            agetxt = f"{meta['as_of']} 기준 · {age}일 전" if age else f"{meta['as_of']} 기준 · 오늘"
        except ValueError:
            agetxt = meta['as_of'] + ' 기준'
    stale = (age is not None and age > STALE_DAYS)

    tr = []
    for r in body:
        w = num(r.get('weight_pct'))
        gap = (round(w - ew, 1) if (w is not None and ew is not None) else None)
        pnl = num(r.get('pnl_pct'))
        mv = num(r.get('market_value'))
        gcol = '--good' if (gap or 0) > 0 else ('--critical' if (gap or 0) < 0 else '--text-muted')
        pcol = '--good' if (pnl or 0) > 0 else ('--critical' if (pnl or 0) < 0 else '--text-muted')
        tr.append(
            f'<tr><td style="text-align:left"><b>{esc(r.get("ticker"))}</b></td>'
            f'<td style="font-variant-numeric:tabular-nums">{"" if w is None else f"{w:.1f}%"}</td>'
            f'<td style="font-variant-numeric:tabular-nums;color:var({gcol})">'
            f'{"" if gap is None else ("0.0%p" if abs(round(gap, 1)) == 0 else f"{gap:+.1f}%p")}</td>'
            f'<td style="font-variant-numeric:tabular-nums">{"" if mv is None else f"{mv:,.0f}"}</td>'
            f'<td style="font-variant-numeric:tabular-nums;color:var({pcol})">'
            f'{"" if pnl is None else f"{pnl:+.1f}%"}</td>'
            f'<td style="text-align:left;font-size:11px;color:var(--text-muted)">'
            f'{esc(r.get("price_src"))}</td></tr>')

    nav = meta['nav']
    cashp = meta['cash_pct']
    ov = f"""
<!-- POSITIONS_CARD:BEGIN -->
<div class="card" style="margin:14px 0 20px;padding:22px 24px">
  <div style="font-size:12px;color:var(--text-muted);font-weight:640;letter-spacing:.02em;margin-bottom:7px">실제 보유 · 시트(원장 → 보유현황 → 평가)에서 온 값 — 새로 계산하지 않았습니다</div>
  <div style="font-size:22px;font-weight:800;margin:0 0 6px">지금 무엇을 얼마나 들고 있나</div>
  <div style="font-size:12px;color:var(--text-muted);margin:0 0 14px">
    {'<b style="color:var(--warning)">⚠ ' + esc(agetxt) + '</b>' if stale else esc(agetxt)} ·
    보유 <b>{n}종목</b> · NAV <b>{'' if nav is None else f'{nav:,.0f}'}</b> ·
    현금비중 <b>{'' if cashp is None else f'{cashp:.1f}%'}</b><br>
    아래 도넛·슬라이더는 <b>종목 수로 나눈 가상선</b>(동일가중)입니다 — 「이렇게 담으면 어떻게 되나」를 보는 도구입니다.
    이 표가 <b>실제</b>입니다. 둘을 섞지 않으려고 따로 둡니다.
  </div>
  <div class="scroll"><table style="width:100%">
    <thead><tr><th style="text-align:left">티커</th><th>실제 비중</th>
      <th>동일가중({'' if ew is None else f'{ew:.2f}%'}) 대비<br><span style="font-weight:500;color:var(--text-muted);font-size:10.5px">{esc(ewnote)}</span></th>
      <th>평가금액</th><th>수익률</th><th style="text-align:left">가격 출처</th></tr></thead>
    <tbody>{''.join(tr) or '<tr><td colspan="6" style="text-align:left;color:var(--text-muted)">보유 중인 종목이 없습니다.</td></tr>'}</tbody>
  </table></div>
  <div style="font-size:11px;color:var(--text-muted);margin-top:12px">
    「동일가중 대비」만 이 화면에서 뺀 값입니다 — {esc(ewnote)} = {'' if ew is None else f'{ew:.2f}%'}와의 차이입니다. 현금은 종목이 아니므로 나누는 몫에서 뺍니다.
    나머지는 전부 시트 값 그대로입니다. 출처 <code>positions_export.csv</code> (시트 메뉴 ⑨).
  </div>
</div>
<!-- POSITIONS_CARD:END -->
"""

    warns = [r for r in rows if (r.get('warning') or '').strip()]
    wr = []
    for r in sorted(warns, key=lambda r: -(num(r.get('weight_pct')) or -1)):
        w = num(r.get('weight_pct'))
        wr.append(
            f'<tr><td style="text-align:left"><b>{esc(r.get("ticker"))}</b></td>'
            f'<td style="font-variant-numeric:tabular-nums">{"" if w is None else f"{w:.1f}%"}</td>'
            f'<td style="text-align:left">{esc(r.get("warning"))}</td></tr>')
    q = f"""
<!-- POSWARN_CARD:BEGIN -->
<div class="card" style="margin:14px 0 18px;padding:20px 22px">
  <div style="font-size:12px;color:var(--text-muted);font-weight:640;letter-spacing:.02em;margin-bottom:7px">시트 경고 · 보유현황 「경고」 열 그대로 (킬 기준 · 포지션 상한 · 추세 이탈 · 코어 게이트)</div>
  <div style="font-size:19px;font-weight:800;margin:0 0 6px">지금 열려 있는 경고 {len(warns)}건</div>
  <div style="font-size:12px;color:var(--text-muted);margin:0 0 12px">
    이 줄들은 <b>실제로 들고 있는 종목</b>에 대한 것입니다 — 아래 큐(확인 순서)와 달리 <b>행동 대기열</b>입니다.
    자동 매도는 하지 않습니다. 매도는 가격이 아니라 논지로 사람이 정합니다. {esc(agetxt)}
  </div>
  <div class="scroll"><table style="width:100%">
    <thead><tr><th style="text-align:left">티커</th><th>비중</th><th style="text-align:left">경고</th></tr></thead>
    <tbody>{''.join(wr) or '<tr><td colspan="3" style="text-align:left;color:var(--text-muted)">열려 있는 경고가 없습니다 — 마지막 평가 기준입니다.</td></tr>'}</tbody>
  </table></div>
</div>
<!-- POSWARN_CARD:END -->
"""
    return ov, q, n, len(warns), stale


# ────────────────────────────── 끼우기 ──────────────────────────────
OV_ANCHOR = '<section class="pane" id="pane-ov">'
Q_ANCHOR = 'id="pane-queue" hidden>'


def inject(src, out, csvp, asof):
    if not os.path.exists(csvp):
        raise SystemExit(
            f'✖ {os.path.basename(csvp)} 가 없다 — 빈 카드를 그리지 않는다.\n'
            '  시트 메뉴 「⑨ 보유현황 내보내기」를 누른 뒤 Drive에서 내려받아 06_데이터·대장에 두십시오.')
    rows, held, meta = load(csvp)
    ovc, qc, n, nw, stale = cards(rows, held, meta, asof)
    s = open(src, encoding='utf-8').read()
    n0 = len(s)

    if 'POSITIONS_CARD:BEGIN' in s:
        s = re.sub(r'\n?<!-- POSITIONS_CARD:BEGIN -->.*?<!-- POSITIONS_CARD:END -->\n?', ovc, s, flags=re.S)
        where = '기존 카드 교체'
    else:
        if OV_ANCHOR not in s:
            raise SystemExit('✖ 개요 탭을 못 찾았다 — 화면 구조가 바뀌었다')
        s = s.replace(OV_ANCHOR, OV_ANCHOR + ovc, 1)
        where = '새로 넣음'

    if 'POSWARN_CARD:BEGIN' in s:
        s = re.sub(r'\n?<!-- POSWARN_CARD:BEGIN -->.*?<!-- POSWARN_CARD:END -->\n?', qc, s, flags=re.S)
    else:
        if Q_ANCHOR not in s:
            raise SystemExit('✖ 우선순위 큐 탭을 못 찾았다 — 화면 구조가 바뀌었다')
        s = s.replace(Q_ANCHOR, Q_ANCHOR + qc, 1)

    open(out, 'w', encoding='utf-8').write(s)

    sys.path.insert(0, BASE)
    try:
        from dash_stamp import stamp_file
        stamp_file(out, by='positions_bridge', what='실제 보유·시트 경고 카드')
    except Exception as e:                                    # noqa: BLE001
        print(f'  NG 날짜 찍기 실패 — {e}')

    s2 = open(out, encoding='utf-8').read()
    chk('실제 보유 카드가 한 장만 있다', s2.count('<!-- POSITIONS_CARD:BEGIN -->'), 1)
    chk('경고 카드가 한 장만 있다', s2.count('<!-- POSWARN_CARD:BEGIN -->'), 1)
    chk('보유 카드가 개요 탭 안에 있다',
        s2.find(OV_ANCHOR) < s2.find('POSITIONS_CARD:BEGIN') < s2.find('id="pane-queue"'), True)
    chk('경고 카드가 우선순위 큐 탭 안에 있다',
        s2.find('id="pane-queue"') < s2.find('POSWARN_CARD:BEGIN') < s2.find('id="pane-audit"'), True)
    chk('보유 종목이 표에 다 들어갔다',
        sum(1 for r in held if f'<b>{r["ticker"]}</b>' in s2), len(held))
    chk('화면이 줄지 않았다', len(s2) > n0, True, note=f'{len(s2) - n0:+,}바이트')
    print(f'\n→ {out} ({where} · 보유 {n}종목 · 경고 {nw}건'
          + (' · ⚠ 자료가 오래됐다' if stale else '') + ')')
    print(f'  OK {OK} · NG {NG}')
    return NG


# ────────────────────────────── 자체검사 ──────────────────────────────
FIXTURE = """ticker,qty,cost,price,price_src,market_value,weight_pct,pnl_pct,score,warning,nav,cash,cash_pct,as_of
AAPL,10,1490000,150,실시간,2000000,12.5,34.2,7.5,,16000000,2000000,12.5,2026-09-23 18:00
PLTR,20,3000000,176.24,실시간,4000000,25.0,33.3,7.6,포지션 25.0% >= 상한 20%,16000000,2000000,12.5,2026-09-23 18:00
OLD,0,,,없음,,,,,,16000000,2000000,12.5,2026-09-23 18:00
"""


def self_test(src):
    print('자체검사 — 가짜 자료로 모양만 본다 (정본에는 쓰지 않는다)\n')
    d = tempfile.mkdtemp()
    p = os.path.join(d, 'positions_export.csv')
    open(p, 'w', encoding='utf-8').write(FIXTURE)
    rows, held, meta = load(p)
    chk('보유 중인 것만 센다 (전량 매도 제외)', len(held), 2)
    chk('NAV를 첫 행에서 읽는다', meta['nav'], 16000000.0)
    ovc, qc, n, nw, stale = cards(rows, held, meta, dt.date(2026, 9, 23))
    chk('동일가중은 현금을 뺀 몫을 나눈다 (87.5% ÷ 2 = 43.75%)', '43.75%' in ovc, True)
    chk('무엇을 나눈 것인지 카드에 적는다', '현금 제외 87.5% ÷ 2종목' in ovc, True)
    chk('비중이 큰 종목이 위로 온다', ovc.index('PLTR') < ovc.index('AAPL'), True)
    chk('동일가중 대비가 부호와 함께 적힌다', '-18.8%p' in ovc and '-31.2%p' in ovc, True)
    chk('경고가 있는 종목만 경고 카드에 뜬다', qc.count('<tr><td style="text-align:left"><b>'), 1)
    chk('경고 건수를 제목에 적는다', '경고 1건' in qc, True)
    chk('기준시각이 오늘이면 ⚠를 붙이지 않는다', stale, False)
    _, _, _, _, stale2 = cards(rows, held, meta, dt.date(2026, 10, 30))
    chk('오래되면 ⚠를 붙인다', stale2, True)
    chk('빈 값을 0으로 만들지 않는다 (전량 매도 종목의 비중 칸)', '0.0%' in ovc, False)

    if src and os.path.exists(src):
        out = os.path.join(d, 'shot.html')
        inject(src, out, p, dt.date(2026, 9, 23))
        print(f'\n  (시험 주입본: {out} — 가짜 숫자이므로 정본·게시본에 쓰지 마십시오)')
    else:
        print(f'\n  OK {OK} · NG {NG}')
    return NG


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--inject', action='store_true')
    ap.add_argument('--self-test', dest='selftest', action='store_true')
    ap.add_argument('src', nargs='?')
    ap.add_argument('out', nargs='?')
    ap.add_argument('--csv', default=CSVP)
    ap.add_argument('--asof', default=dt.date.today().isoformat())
    a = ap.parse_args()
    asof = dt.date.fromisoformat(a.asof)
    if a.selftest:
        return self_test(a.src)
    if a.inject:
        if not (a.src and a.out):
            raise SystemExit('사용: --inject <src.html> <out.html>')
        return inject(a.src, a.out, a.csv, asof)
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
