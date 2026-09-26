# -*- coding: utf-8 -*-
"""9ae층 — 운영 캘린더: routines.json(사람이 정한 루틴)과 실물 파일의 날짜를 합쳐 「다음 예정·상태」를 계산한다.

★ 왜 만들었나 (2026-09-08 밤)
  사용자: 「앞으로 언제 어떤 행동을 해야 할지, 루틴 업무 주기와 시기를 명시한 타임테이블을 알기 쉽게 준비해 두면 좋겠다.」
  표를 문서에 적어 두면 「마지막으로 한 날」이 그 순간부터 낡는다(인덱스 탭 예약작업 표가 그랬다). 그래서 정책(무엇·언제·
  누가)은 routines.json 한 곳에 두고, 「마지막으로 한 날」은 각 루틴이 남긴 **실물 파일**에서 매 실행 읽어 다음 예정일과
  상태를 계산한다 — 답이 아니라 자리를 고정한다(골든 질문·인덱스 탭과 같은 원칙).

★ 하는 일 / 하지 않는 일
  · 한다: 루틴별 마지막 실행일(출처에서) → 다음 예정일 → 상태(정상·임박·지금·밀림·할 일 있음·기록 없음) → 이번 주 요일별 표 · 이달 표.
  · 하지 않는다: 루틴을 대신 실행하지 않는다. 밀림을 검사 실패로 세지 않는다(「낡음은 실패가 아니라 알려야 할 사실」).
    사람 행동 중 기록이 안 남는 것은 「기록 없음」으로 두고 지어내지 않는다.
"""
import csv
import datetime as dt
import glob
import json
import os
import sys
from zoneinfo import ZoneInfo

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/pipeline/out'
DST = f'{OUT}/routine_calendar.json'
PERIOD_DAYS = {'daily': 1, 'weekly': 7, 'monthly': 30, 'quarterly': 91, 'yearly': 365}
WEEKDAY_KO = ['월', '화', '수', '목', '금', '토', '일']
# 루틴의 요일·날짜는 **사람이 사는 시간대**로 센다 — 「목요일이면 한 바퀴가 돈다」는 서울의 목요일이다.
#
# ★ 2026-09-24 — 목요일 수집이 매주 「안 했다」로 보였다
#   시세 수집은 서울 목요일 아침(08:54)에 돌고 `updated_at`을 UTC로 적는다(2026-09-23T23:54Z).
#   그 문자열을 앞 10자로 자르면 **수요일**이 되고, 러너의 `date.today()`도 UTC다. 그래서
#   그날 아침 알림이 수집을 「임박」(아직 안 함)으로 냈다. 09-22의 date·updated_at 혼동과 같은
#   날짜 경계 자리다. 시간대가 붙은 값만 서울 날짜로 바꾸고, 날짜만 있는 값은 그대로 둔다.
LOCAL_TZ = ZoneInfo('Asia/Seoul')

OK = NG = 0


def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a!r} vs {b!r})"))
    OK += g
    NG += (not g)


def _iso(d):
    return None if d is None else d.isoformat()


def _local_today():
    """오늘 — 러너의 시간대(UTC)가 아니라 LOCAL_TZ 기준."""
    return dt.datetime.now(LOCAL_TZ).date()


def _parse(s):
    s = str(s or '').strip()
    if 'T' in s and (s.endswith('Z') or '+' in s[10:] or '-' in s[10:]):
        try:  # 시간대가 붙은 타임스탬프 → 서울 날짜 (위 LOCAL_TZ 주석)
            return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(LOCAL_TZ).date()
        except ValueError:
            pass
    s = s[:10]
    if not s:
        return None
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%m/%d/%Y'):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def last_done(src):
    """루틴의 마지막 실행일과 짧은 근거 문구. 출처가 없거나 파일이 없으면 (None, 이유)."""
    if not src:
        return None, '출처 없음'
    kind = src['방식']
    if kind == 'ark_asof':
        files = sorted(glob.glob(f'{BASE}/ark_holdings_*.json'))
        if not files:
            return None, 'ark_holdings_*.json 없음'
        d = json.load(open(files[-1], encoding='utf-8'))
        dates = [_parse(v.get('asOf')) for v in d.values() if isinstance(v, dict)]
        dates = [x for x in dates if x]
        return (max(dates) if dates else None), os.path.basename(files[-1])
    p = f"{BASE}/{src['파일']}"
    if not os.path.exists(p):
        return None, f"{src['파일']} 없음"
    if kind == 'json':
        v = json.load(open(p, encoding='utf-8')).get(src['키'])
        return _parse(v), f"{src['파일']}:{src['키']}"
    if kind == 'max_col':
        rows = list(csv.DictReader(open(p, encoding='utf-8-sig')))
        vals = [_parse(r.get(src['열'])) for r in rows]
        vals = [x for x in vals if x]
        return (max(vals) if vals else None), f"{src['파일']} {src['열']} 최대" + ('' if vals else ' (행 없음)')
    if kind == 'jsonl_max':
        # JSONL 한 줄씩, 점 표기 키(rule.measured_on)를 따라가 최대 날짜.
        # csv의 max_col과 같은 뜻인데 담긴 그릇이 다를 뿐이다.
        vals = []
        for line in open(p, encoding='utf-8'):
            line = line.strip()
            if not line:
                continue
            node = json.loads(line)
            for part in src['키'].split('.'):
                node = (node or {}).get(part) if isinstance(node, dict) else None
            d = _parse(node)
            if d:
                vals.append(d)
        return (max(vals) if vals else None), f"{src['파일']} {src['키']} 최대" + ('' if vals else ' (행 없음)')
    # ★ 2026-09-23 — 'mtime' 방식을 없앴다. 쓰지 말 것.
    #   파일 수정일은 「사람이 그 일을 한 날」이 아니라 「이 기계가 파일을 받은 날」이다.
    #   GitHub Actions는 매번 새로 체크아웃하므로 mtime이 **늘 오늘**이 되고, 그 루틴은
    #   사람이 1년을 안 해도 영원히 「정상」으로 뜬다. 실측(run #26 로그):
    #       정상  전략 E열 재검토 …  마지막 2026-09-23  (strategy_allocation_applied.csv 수정일)
    #   같은 계산이 개발 컨테이너에서는 09-18을 냈다 — 기계마다 답이 다르다.
    #   안 오는 알림보다 **틀린 초록**이 나쁘다. 진짜 날짜가 파일 안에 없으면 출처를 비우고
    #   「기록 없음」으로 둔다(allocation-review가 그 길을 갔다).
    if kind == 'drive_sync':
        d = json.load(open(p, encoding='utf-8'))
        for f in d.get('files', []):
            if f.get('file') == src['대상']:
                if f.get('status') == '일치':
                    return _parse(d.get('as_of')), 'Drive와 일치'
                return _parse(f.get('since')), f"Drive 어긋남 {f.get('days')}일째 — 올려야 한다"
        return None, 'drive_sync에 대상 없음'
    if kind == 'external_runs':
        d = json.load(open(p, encoding='utf-8'))
        for it in d.get('항목', []):
            if it['id'] == src['id']:
                rep = it.get('마지막_보고') or {}
                return _parse(rep.get('날짜')), f"{src['id']} {rep.get('상태', '')}"
        return None, f"external_runs에 {src['id']} 없음"
    if kind == 'queue_open':
        d = json.load(open(p, encoding='utf-8'))
        n = d.get(src['키'], 0)
        # 대기열은 「마지막 실행일」이 아니라 「지금 열린 건수」다 — 0이면 할 일 없음, 있으면 지금이 할 때.
        return (_parse(d.get('generated')) if n == 0 else None), (f"열린 건 {n}" if n else "열린 건 0")
    return None, f"알 수 없는 방식 {kind}"


def next_due(r, last, today):
    """다음 예정일. 마지막 실행이 있으면 + 주기일, 없으면 주기 규칙(요일·일자·월)에서 가장 가까운 앞날."""
    per = r['주기']
    if per == 'weekly' and '요일' in r:
        wd = r['요일']
        base = last if last else today
        d = base + dt.timedelta(days=(wd - base.weekday()) % 7 or (7 if last else 0))
        return d
    if per == 'monthly' and '일자' in r:
        lo, hi = r['일자']
        # ★ 2026-09-09 코덱스 재감사 warning 수정 (원칙 3, 옛 112~118행) — 바로 아래
        #   quarterly/yearly에 이미 적용한 것과 같은 버그가 monthly에는 남아 있었다.
        #   예전엔 today 기준 "이번 달 or 다음 달"만 계산해서, last가 여러 달 전이어도
        #   (예: 마지막 실행 5월, 오늘 9월 — 6·7·8월분을 놓침) 놓친 달들이 통째로
        #   사라지고 이번 달(9월)이 그냥 "정상"으로 떴다. last 이후 첫 예정월을 기준으로
        #   삼아야 status_of()가 그 지난 기한으로 「밀림」을 올바르게 계산한다.
        if last:
            y, m = last.year, last.month + 1
            if m > 12:
                y, m = y + 1, 1
        else:
            y, m = today.year, today.month
        return dt.date(y, m, min(lo, 28))
    if per in ('quarterly', 'yearly') and '월' in r:
        # ★ 2026-09-09 코덱스 코드감사 warning 수정 — 옛 코드는 먼저 "오늘이 속한 달 이후"로
        #   후보를 자른 다음에야 last로 걸렀다. 그러면 last 이후 첫 미처리 기한이 이미 지난
        #   달에 있어도(예: 마지막 실행 1/15, 오늘 9/9, 4월·7월을 놓침) 그 기한들이 통째로
        #   잘려 나가고 다음 미래 기한(10/15)이 "정상"으로 뜬다(재현됨:
        #   test_quarterly_missed_due_is_skipped) — 밀림이 스스로 사라졌다. last가 있으면
        #   "오늘"이 아니라 "last 이후 첫 기한"이 기준이어야 한다 — 그게 이미 지났으면
        #   status_of()가 그것으로 「밀림」을 올바르게 계산한다.
        months = r['월']
        cands = sorted(dt.date(yy, mm, 15)
                        for yy in (today.year - 1, today.year, today.year + 1)
                        for mm in months)
        if last:
            future = [c for c in cands if c > last]
        else:
            future = [c for c in cands if c >= today.replace(day=1)]
        return min(future) if future else None
    if last:
        return last + dt.timedelta(days=PERIOD_DAYS[per])
    return today


def status_of(r, last, due, why, today):
    if r['마지막_실행_출처'] is None:
        return '기록 없음'
    if r['마지막_실행_출처'].get('방식') == 'queue_open':
        # ★ 2026-09-23 — 「없어서 모른다」와 「열린 건이 있다」는 둘 다 last=None이었다.
        #   그래서 출처 파일이 아예 없는데도 「할 일 있음」이라고 단언했다(run #26:
        #   할 일 있음 … (pipeline/out/rebuild_queue_latest.json 없음)). 알림은
        #   「대기열에 열린 건이 있습니다 1」이라고 말했지만 실제로는 아무것도 몰랐다.
        #   drive_sync가 바로 아래에서 why를 읽는 것과 같은 방식으로 가른다.
        if '없음' in why:
            return '기록 없음'
        return '할 일 있음' if last is None else '정상'
    if r['마지막_실행_출처'].get('방식') == 'drive_sync' and '어긋남' in why:
        return '밀림'
    if last is None:
        return '기록 없음'
    if due is None:
        return '정상'
    if today > due + dt.timedelta(days=r['허용_경과일']):
        return '밀림'
    if today > due:
        return '지금'                       # 예정일은 지났지만 허용 안 — 이번에 하면 된다
    if today >= due - dt.timedelta(days=3):
        return '임박'
    return '정상'


def main():
    today = _local_today()
    R = json.load(open(f'{BASE}/routines.json', encoding='utf-8'))
    out = {'생성일': today.isoformat(), '요일': WEEKDAY_KO[today.weekday()], '루틴': [], '이번주': {}, '집계': {}}
    print(f"① 루틴 {len(R['루틴'])}개 — 마지막 실행은 실물 파일에서, 예정은 규칙에서")
    for r in R['루틴']:
        last, why = last_done(r['마지막_실행_출처'])
        due = next_due(r, last, today)
        st = status_of(r, last, due, why, today)
        rec = {k: r[k] for k in ('id', '이름', '주기', '언제', '누가', '시간_분', '무엇', '허용_경과일', '근거')}
        # 자리·스킬은 알림이 「어디서 · 무엇으로 시작하나」를 말하는 데 쓴다.
        # 원장에는 처음부터 있었는데 여기서 버려서, 알림이 밀린 것만 알려 주고
        # 이어서 하는 법은 말하지 못했다 (2026-09-23).
        rec.update({'자리': r.get('자리'), '스킬': r.get('스킬') or [],
                    '요일': r.get('요일'), '일자': r.get('일자'), '월': r.get('월'),
                    '마지막_실행': _iso(last), '근거_문구': why, '다음_예정': _iso(due), '상태': st,
                    '기록_없는_이유': r.get('기록_없는_이유')})
        out['루틴'].append(rec)
        print(f"     {st:<6} {r['이름'][:34]:<36} 마지막 {_iso(last) or '—':<10} 다음 {_iso(due) or '—':<10}  ({why})")

    # 이번 주 요일별 표 (월~일) — 주간 루틴은 요일로, 월간·분기는 다음_예정이 이번 주 안이면 그 날에
    monday = today - dt.timedelta(days=today.weekday())
    week = {WEEKDAY_KO[i]: [] for i in range(7)}
    for rec in out['루틴']:
        if rec['주기'] == 'weekly' and rec['요일'] is not None:
            week[WEEKDAY_KO[rec['요일']]].append(rec['id'])
        elif rec['주기'] == 'daily':
            continue                                  # 매일 자동은 표를 어지럽힌다 — 7절 표에만 둔다
        elif rec['다음_예정']:
            d = dt.date.fromisoformat(rec['다음_예정'])
            if monday <= d <= monday + dt.timedelta(days=6):
                week[WEEKDAY_KO[d.weekday()]].append(rec['id'])
    out['이번주'] = {'월요일': monday.isoformat(), '표': week}
    cnt = {}
    for rec in out['루틴']:
        cnt[rec['상태']] = cnt.get(rec['상태'], 0) + 1
    out['집계'] = cnt
    out['주간_예산_분'] = sum(r['시간_분'] for r in R['루틴'] if r['주기'] == 'weekly')
    out['월간_예산_분'] = sum(r['시간_분'] for r in R['루틴'] if r['주기'] == 'monthly')
    out['분기_예산_분'] = sum(r['시간_분'] for r in R['루틴'] if r['주기'] == 'quarterly')

    print("\n② 자기 검사")
    chk("루틴 id가 겹치지 않는다", len({r['id'] for r in R['루틴']}), len(R['루틴']))
    chk("출처가 있는 루틴은 전부 마지막 실행일이나 「없음」 이유를 갖는다 (빈 칸이 조용히 정상으로 보이지 않는다)",
        all(rec['마지막_실행'] or rec['근거_문구'] for rec in out['루틴'] if rec['근거_문구'] != '출처 없음'), True)
    chk("출처 없는 루틴은 전부 「기록 없음」이고 이유가 적혀 있다 (지어내지 않는다)",
        all(rec['상태'] == '기록 없음' and rec['기록_없는_이유'] for rec in out['루틴'] if rec['근거_문구'] == '출처 없음'), True)
    chk("주기별 예정일 규칙이 전부 채워졌다 (weekly→요일, monthly→일자, quarterly/yearly→월)",
        [r['id'] for r in R['루틴'] if (r['주기'] == 'weekly' and '요일' not in r) or (r['주기'] == 'monthly' and '일자' not in r)
         or (r['주기'] in ('quarterly', 'yearly') and '월' not in r)], [])
    chk("이번 주 표의 루틴 id가 전부 실재한다", all(i in {r['id'] for r in R['루틴']} for v in week.values() for i in v), True)
    chk("허용_경과일이 sla.json과 어긋나지 않는다 (매크로 15≤45 · ARK 30 · 채점 100)",
        [r['id'] for r in R['루틴'] if r['id'] in ('macro-refresh', 'ark-refresh', 'score-review')
         and r['허용_경과일'] > {'macro-refresh': 45, 'ark-refresh': 30, 'score-review': 100}[r['id']]], [])
    # 상태 계산이 실제로 「밀림」을 낼 수 있는가 — 대조군: 마지막 실행을 1년 전으로 심어 본다
    fake = dict(R['루틴'][2]); fake['마지막_실행_출처'] = {'방식': 'json'}
    chk("대조군: 마지막 실행이 1년 전이면 「밀림」이 난다 (검사가 늘 정상만 내지 않는다)",
        status_of(fake, today - dt.timedelta(days=365), today - dt.timedelta(days=358), '', today), '밀림')
    # ★ 2026-09-09/10 추가 — 위 대조군은 status_of()에 완성된 due를 직접 심어서 시험한다.
    #   그런데 monthly critical·quarterly/yearly warning 둘 다 실제로는 next_due() 자체가
    #   today 기준으로 미끄러지는 버그였다 — status_of() 시험만으로는 절대 안 걸린다
    #   (원칙 7: 한 번도 안 돌아간 코드는 검증된 코드가 아니다). next_due()를 인공 입력으로
    #   직접 부른다: 마지막 실행을 다섯 달 전으로 두면, "이번 달/이번 분기"로 건너뛰지 않고
    #   놓친 첫 달·첫 분기를 예정일로 내야 status_of()가 그걸로 「밀림」을 계산할 수 있다.
    _probe_last = today - dt.timedelta(days=150)
    _due_m = next_due({'주기': 'monthly', '일자': [15, 20]}, _probe_last, today)
    chk("월간 루틴 next_due — 몇 달 전 실행이면 '이번 달'로 건너뛰지 않고 놓친 첫 달을 예정일로 낸다",
        _due_m is not None and _probe_last < _due_m < dt.date(today.year, today.month, 1), True)
    _due_q = next_due({'주기': 'quarterly', '월': [1, 4, 7, 10]}, _probe_last, today)
    chk("분기 루틴 next_due — 놓친 분기가 있으면 미래 분기로 건너뛰지 않고 그 분기를 예정일로 낸다",
        _due_q is not None and _due_q < dt.date(today.year, today.month, 1), True)
    json.dump(out, open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"\n→ {DST}  집계 {cnt} · 주간 예산 {out['주간_예산_분']}분")
    print(f"  OK {OK} · NG {NG}")
    return NG


if __name__ == '__main__':
    sys.exit(1 if main() else 0)


