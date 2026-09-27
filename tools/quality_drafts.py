# -*- coding: utf-8 -*-
"""사업질 초안 대장 — 초안(JSON)을 검사하고, 시트가 읽을 표(quality_drafts.csv)를 만들고, 승인을 승격한다 (2026-09-26 A9 신설).

★ 흐름 (결정: 초안은 세션 배치 · 승인은 시트 체크 → push_results 한 번)
  ① 세션이 ops/ir/ 원문을 읽어 ops/analysis/quality/<T>.json 초안을 쓴다 (사람이 아니라 세션 — 그래서 status=draft).
  ② 이 도구 --build: 초안을 검사(6축·수치근거·출처)하고 ops/quant/quality_drafts.csv 한 장으로 만든다 → 목요일 Actions가 커밋,
     시트 v5.19가 「채점초안」 탭으로 받는다. 사람은 탭에서 축 점수를 고치거나 두고 「승인」 체크.
  ③ 시트가 승인 표를 Drive(quality_approvals.csv)로 내보내면, 세션이 그 파일을 06에 받아 이 도구 --promote 로
     ops/ledgers/quality_approved.csv(사람 승인값 · append-only)에 적는다 → push_results → rubric_score.py가 사업질로 읽는다.
  ④ 목요일 Actions가 rubric_score.py --approved-only 로 승인 종목의 다섯 항목 총점을 제안한다
     (ops/quant/judgment_scores_proposed_a9.csv). 사업질 = 승인값 · 건전성 = v1 없으면 v2 · 나머지 셋 = 순위 백분위.
  ⑤ 세션이 --compose: 승인(판정 포함) + ④ 제안 + health_generated → judgment_scores.csv에 **없는 종목의 행만** append.
     judgment_scores.csv는 사람 소유 파일이지만, 시트 승인 체크 = 사용자가 위임한 편입 행 추가다(CLAUDE.md 절대 규칙).
     이미 행이 있는 종목은 절대 건드리지 않는다(재채점은 사람이 한다).
     판정: 시트에서 사람이 골랐으면 그것 · 비어 있으면 ops/ledgers/verdict_rules.json 의 점수 구간(기존 66종목 59/66 재현,
     불일치 7건은 경계 ±0.2)이 정한다. 경계선이면 출력에 「경계」로 표시한다 — 2026-09-27 사용자 요청(예전처럼 판정도 따라붙게).

★ 원칙
  · 초안은 점수가 아니다. 승인된 것만 quality_approved.csv에 들어가고, 그것만 투자점수에 쓰인다.
  · 수치근거가 없는 축은 점수를 낼 수 없다 — 검사에서 NG. 「전망이 밝다」는 근거가 아니다(온톨로지 ㉝).
  · judgment_scores.csv(사람이 직접 매긴 사업질)가 있으면 그것이 이긴다. 승인값은 그 다음.
  · 초안은 원문 파일(ops/ir)의 문서·접수일을 출처로 적는다. 없는 문서를 인용하면 NG.

★ 쓰는 법
  python3 tools/quality_drafts.py --build                          # 초안 검사 + quality_drafts.csv
  python3 tools/quality_drafts.py --promote 06/quality_approvals.csv   # 시트 승인 → quality_approved.csv
  python3 tools/quality_drafts.py --compose --judgment 06/judgment_scores.csv \
          --proposed ops/quant/judgment_scores_proposed_a9.csv --health ops/quant/health_generated.csv
  python3 tools/quality_drafts.py --self-test
"""
import argparse, csv, datetime as dt, glob, json, os, re, sys

AXES = ['해자', '매출질', '성장동인', '자본배분', '거버넌스', '유닛이코노믹스']
DRAFT_DIR = 'ops/analysis/quality'
DRAFTS_CSV = 'ops/quant/quality_drafts.csv'
APPROVED = 'ops/ledgers/quality_approved.csv'
IR_INDEX = 'ops/ir/ir_index.csv'
DRAFT_COLS = (['ticker', 'drafted_on', 'status', 'total', '위치', 'n_axes'] + [f'축_{a}' for a in AXES]
              + ['근거수', '출처', '요약', '검사'] + [f'근거_{a}' for a in AXES])
RUBRIC = 'ops/ledgers/quality_rubric.json'
JUDGMENT_FOR_DIST = 'ops/ledgers/judgment_scores.csv'     # 「위치」의 모집단 — 사람이 매긴 사업질 값들
APPROVED_COLS = ['ticker', 'quality', 'approved_on', 'drafted_on', 'total_at_draft', 'axes', 'verdict', 'note']
PROPOSED_A9 = 'ops/quant/judgment_scores_proposed_a9.csv'
HEALTH_GEN = 'ops/quant/health_generated.csv'
VERDICT_RULES = 'ops/ledgers/verdict_rules.json'
BOUNDARY = 0.2
JUDGMENT_COLS = ['ticker', 'judgment_score', 'verdict', 'health_grade', 'health_points', 'key_multiple', 'scored_on', 'score_basis',
                 'analyst_upside_pct', 'rubric_매출성장', 'rubric_수익성', 'rubric_재무건전성', 'rubric_사업질', 'rubric_밸류에이션', 'rubric_n', 'recovered_from']
OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def has_number(s):
    return bool(re.search(r'\d', s or ''))


def validate(d, ir_docs=None):
    """초안 하나 → (문제 목록, 총점|None). ir_docs = {(ticker, doc_type)} 있으면 출처 대조."""
    probs = []
    for k in ('ticker', 'drafted_on', 'status', 'sources', 'axes'):
        if k not in d:
            probs.append(f'{k} 없음')
    if probs:
        return probs, None
    if d['status'] not in ('draft', 'approved', 'rejected'):
        probs.append(f"status {d['status']}")
    if not d['sources']:
        probs.append('출처 없음')
    for s in d['sources']:
        if ir_docs is not None and (d['ticker'], s.get('doc_type')) not in ir_docs:
            probs.append(f"출처 {s.get('doc_type')}이 ops/ir 색인에 없음")
    scored = []
    for a in AXES:
        ax = d['axes'].get(a)
        if ax is None:
            probs.append(f'축 {a} 없음'); continue
        if ax.get('applicable') is False:
            if not ax.get('why_not'):
                probs.append(f'축 {a} 비적용인데 이유 없음')
            continue
        sc = ax.get('score')
        if sc is None:
            probs.append(f'축 {a} 점수 없음'); continue
        if not (0 <= float(sc) <= 2):
            probs.append(f'축 {a} 점수 범위 밖 {sc}')
        ev = ax.get('numeric_evidence') or []
        if not ev or not all(has_number(str(e.get('value', ''))) and e.get('source') for e in ev):
            probs.append(f'축 {a} 수치근거 없음/불완전 (값에 숫자·출처 필수)')
        scored.append(float(sc))
    total = round(sum(scored) / len(scored), 2) if scored else None
    if total is None:
        probs.append('점수 난 축이 없음')
    return probs, total


def load_rubric(path=RUBRIC):
    """[(min, label)] 내림차순. 없으면 [] (등급 표기 생략)."""
    if not path or not os.path.exists(path):
        return []
    b = json.load(open(path, encoding='utf-8')).get('bands', [])
    return sorted(((float(x['min']), x['label']) for x in b), reverse=True)


def band_of(score, bands):
    if score is None:
        return ''
    for lo, lab in bands:
        if score >= lo:
            return lab
    return bands[-1][1] if bands else ''


def load_quality_dist(path=JUDGMENT_FOR_DIST):
    """기존 judgment_scores.csv의 사업질 값들 — 「위치」(상위 n%) 모집단. 없으면 []."""
    if not path or not os.path.exists(path):
        return []
    out = []
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        v = (r.get('rubric_사업질') or '').strip()
        if v:
            try: out.append(float(v))
            except ValueError: pass
    return out


def position(total, dist, bands):
    """'상 · 상위 20% (기존 41종목)' 꼴. 모집단이 없으면 등급만."""
    if total is None:
        return ''
    lab = band_of(total, bands)
    if not dist:
        return lab
    above = sum(1 for x in dist if x > total)
    return f"{lab} · 상위 {round(above / len(dist) * 100)}% (기존 {len(dist)}종목)".strip(' ·')


def axis_note(ax, bands, limit=420):
    """셀 메모용: [등급 · 확신도] narrative — 근거 2개."""
    if ax.get('applicable') is False:
        return '비적용 — ' + (ax.get('why_not') or '')
    sc = ax.get('score')
    head = f"[{band_of(float(sc), bands) if sc is not None else '—'} · 확신 {ax.get('confidence', '?')}] "
    ev = ax.get('numeric_evidence') or []
    tail = ' ‖ '.join(e.get('value', '') for e in ev[:2])
    # 줄바꿈 금지 — Apps Script Utilities.parseCsv 는 따옴표 안 줄바꿈에서 행을 끊는다(2026-09-27 실측: 6행 중 1행만 남음).
    txt = head + (ax.get('narrative') or '') + ((' ‖ 근거: ' + tail) if tail else '')
    return txt.replace('\r', ' ').replace('\n', ' ')[:limit]


def load_ir_docs(path=IR_INDEX):
    if not os.path.exists(path):
        return None
    return {(r['ticker'], r['doc_type']) for r in csv.DictReader(open(path, encoding='utf-8-sig')) if r['status'] == 'ok'}


def build(draft_dir=DRAFT_DIR, out=DRAFTS_CSV, ir_index=IR_INDEX, rubric=RUBRIC, judgment=JUDGMENT_FOR_DIST):
    ir_docs = load_ir_docs(ir_index)
    bands = load_rubric(rubric)
    dist = load_quality_dist(judgment)
    rows = []
    for p in sorted(glob.glob(os.path.join(draft_dir, '*.json'))):
        d = json.load(open(p, encoding='utf-8'))
        probs, total = validate(d, ir_docs)
        axes = d.get('axes', {})
        row = {'ticker': d.get('ticker', os.path.basename(p)[:-5]), 'drafted_on': d.get('drafted_on', ''), 'status': d.get('status', ''),
               'total': '' if total is None else f'{total:.2f}', '위치': position(total, dist, bands),
               'n_axes': sum(1 for a in AXES if axes.get(a, {}).get('score') is not None)}
        for a in AXES:
            ax = axes.get(a) or {}
            row[f'축_{a}'] = ('비적용' if ax.get('applicable') is False else ('' if ax.get('score') is None else f"{float(ax['score']):.1f}"))
            row[f'근거_{a}'] = axis_note(ax, bands) if ax else ''
        row['근거수'] = sum(len((axes.get(a) or {}).get('numeric_evidence') or []) for a in AXES)
        row['출처'] = ' · '.join(f"{s.get('doc_type')} {s.get('filed', '')}" for s in d.get('sources', []))
        row['요약'] = (d.get('summary') or '')[:200]
        row['검사'] = 'OK' if not probs else 'NG: ' + ' / '.join(probs)[:200]
        rows.append(row)
    os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
    with open(out, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=DRAFT_COLS, lineterminator='\n'); w.writeheader(); w.writerows(rows)
    return rows


def promote(approvals_path, approved_path=APPROVED, draft_dir=DRAFT_DIR, today=None):
    """시트 승인 표(ticker, 승인, 축 점수…) → quality_approved.csv append. 이미 있는 (ticker, approved_on)은 건너뜀."""
    today = today or dt.date.today().isoformat()
    ap = list(csv.DictReader(open(approvals_path, encoding='utf-8-sig')))
    old = list(csv.DictReader(open(approved_path, encoding='utf-8-sig'))) if os.path.exists(approved_path) else []
    have = {(r['ticker'], r['approved_on']) for r in old}
    added = []
    for r in ap:
        if str(r.get('승인', '')).strip().upper() not in ('TRUE', '1', 'Y', '예', '승인'):
            continue
        t = r['ticker'].strip()
        # 시트에서 사람이 고친 축 점수를 우선, 없으면 초안 점수
        scores = []
        for a in AXES:
            v = (r.get(f'축_{a}') or '').strip()
            if v and v != '비적용':
                try: scores.append(float(v))
                except ValueError: pass
        if not scores:
            continue
        q = round(sum(scores) / len(scores), 2)
        key = (t, today)
        if key in have:
            continue
        p = os.path.join(draft_dir, f'{t}.json')
        drafted = (r.get('drafted_on') or '').strip()     # 시트가 내보낸 초안 날짜 — JSON이 있으면 그것이 이긴다
        if os.path.exists(p):
            d = json.load(open(p, encoding='utf-8')); drafted = d.get('drafted_on', '')
            d['status'] = 'approved'; d['approved_on'] = today; d['approved_quality'] = q
            json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        added.append({'ticker': t, 'quality': f'{q:.2f}', 'approved_on': today, 'drafted_on': drafted,
                      'total_at_draft': (r.get('total') or ''), 'axes': ' '.join(f'{a}={r.get(f"축_{a}", "")}' for a in AXES),
                      'verdict': (r.get('판정') or '').strip(),
                      'note': '시트 「채점초안」 승인 체크 → quality_drafts.py --promote' + ((' · 메모: ' + r['메모'].strip()) if (r.get('메모') or '').strip() else '')})
    if added:
        new = not os.path.exists(approved_path)
        os.makedirs(os.path.dirname(approved_path) or '.', exist_ok=True)
        with open(approved_path, 'a', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=APPROVED_COLS, lineterminator='\n')
            if new: w.writeheader()
            w.writerows(added)
    return added


def latest_approved(approved_path=APPROVED, full=False):
    """{ticker: quality} — 티커별 가장 최근 승인값 (rubric_score.py가 쓴다). full=True면 행 전체."""
    if not os.path.exists(approved_path):
        return {}
    out = {}
    for r in csv.DictReader(open(approved_path, encoding='utf-8-sig')):
        t = r['ticker']
        if t not in out or r['approved_on'] >= out[t]['approved_on']:
            out[t] = r
    return out if full else {t: float(r['quality']) for t, r in out.items()}


def drop_unscored(paths, tickers):
    """채점 행이 생긴 종목을 unscored_reasons.json '종목'에서 뺀다 (9k층: 채점됐는데 사유가 남아 있으면 NG). 들여쓰기 1 유지."""
    done = []
    for p in paths or []:
        if not os.path.exists(p):
            continue
        d = json.load(open(p, encoding='utf-8'))
        hit = [t for t in tickers if t in d.get('종목', {})]
        for t in hit:
            del d['종목'][t]
        if hit:
            json.dump(d, open(p, 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, indent=1)
            done.append((p, hit))
    return done


def load_verdict_rules(path=VERDICT_RULES):
    """[(min_score, verdict)] 내림차순. 파일이 없으면 [] → 규칙 판정 없음(사람 판정만)."""
    if not path or not os.path.exists(path):
        return []
    bands = json.load(open(path, encoding='utf-8')).get('bands', [])
    return sorted(((float(b['min_score']), b['verdict']) for b in bands), reverse=True)


def rule_verdict(score, rules):
    """→ (판정, 경계여부). 점수 없음/규칙 없음이면 (None, False)."""
    if score is None or not rules:
        return None, False
    for i, (lo, v) in enumerate(rules):
        if score >= lo:
            edges = [lo] + ([rules[i - 1][0]] if i > 0 else [])
            return v, any(abs(score - e) <= BOUNDARY for e in edges if e > 0)
    return rules[-1][1], False


def compose(judgment_path, approved_path=APPROVED, proposed_path=PROPOSED_A9, health_path=HEALTH_GEN, today=None, unscored_paths=None, rules_path=VERDICT_RULES):
    """승인(판정 포함) + A9 제안 + 건전성 v2 → judgment_scores.csv에 없는 종목의 채점 행을 append.
    → (added_rows, skipped[(ticker, 이유)]). 기존 행은 절대 바꾸지 않는다."""
    today = today or dt.date.today().isoformat()
    if not os.path.exists(judgment_path):
        raise SystemExit(f'  ✗ {judgment_path} 가 없다 — 사람 소유 대장이다. 06 경로를 주십시오.')
    raw = open(judgment_path, 'rb').read()
    bom = raw.startswith(b'\xef\xbb\xbf'); crlf = b'\r\n' in raw
    J = list(csv.DictReader(open(judgment_path, encoding='utf-8-sig')))
    have = {r['ticker']: r for r in J}
    P = {r['ticker']: r for r in csv.DictReader(open(proposed_path, encoding='utf-8-sig'))} if os.path.exists(proposed_path) else {}
    H = {r['ticker']: r for r in csv.DictReader(open(health_path, encoding='utf-8-sig'))} if os.path.exists(health_path) else {}
    rules = load_verdict_rules(rules_path)
    added, skipped = [], []
    for t, a in sorted(latest_approved(approved_path, full=True).items()):
        if t in have and (have[t].get('judgment_score') or '').strip():
            skipped.append((t, '이미 채점 행이 있다 — 재채점은 사람이 한다')); continue
        if t in have:
            skipped.append((t, '행은 있는데 총점이 비어 있다 — 사람이 그 행을 보고 정한다(자동으로 덮지 않는다)')); continue
        p = P.get(t)
        if not p or not (p.get('judgment_score') or '').strip():
            skipped.append((t, f'A9 제안(judgment_scores_proposed_a9.csv)에 총점이 없다 — 목요일 파이프라인 후 다시' + (f" (사유: {p.get('note','')[:80]})" if p else ''))); continue
        verdict = (a.get('verdict') or '').strip(); verdict_src = '사람(시트)'
        if not verdict:
            verdict, edge = rule_verdict(float(p['judgment_score']), rules)
            if not verdict:
                skipped.append((t, '판정이 비어 있고 verdict_rules.json 도 없다 — 시트에서 판정을 고르거나 규칙 파일을 두어야 한다')); continue
            verdict_src = '규칙(verdict_rules.json 점수 구간)' + (' · 경계 ±0.2 — 사람이 한 번 더 볼 것' if edge else '')
        h = H.get(t, {})
        row = {c: '' for c in JUDGMENT_COLS}
        row.update({'ticker': t, 'judgment_score': p['judgment_score'], 'verdict': verdict,
                    'health_grade': h.get('grade_v2', ''), 'health_points': h.get('health_v2', ''),
                    'key_multiple': '', 'scored_on': today,
                    'score_basis': f"A9: 사업질 6축 승인 {a['quality']}(초안 {a.get('drafted_on','')} · 승인 {a['approved_on']}) · 건전성 v2 {h.get('health_v2','—')}({h.get('n_items','')}) · 순위항목 제안 {os.path.basename(proposed_path)} · 판정 {verdict_src}",
                    'rubric_n': p.get('rubric_n', ''), 'recovered_from': 'A9 quality_approved+proposed_a9'})
        for k in ('rubric_매출성장', 'rubric_수익성', 'rubric_재무건전성', 'rubric_사업질', 'rubric_밸류에이션'):
            row[k] = p.get(k, '')
        added.append(row)
    if added:
        cols = list(J[0].keys()) if J else JUDGMENT_COLS
        with open(judgment_path, 'a', encoding='utf-8', newline='') as f:
            if not raw.endswith(b'\n'):
                f.write('\r\n' if crlf else '\n')
            w = csv.DictWriter(f, fieldnames=cols, lineterminator=('\r\n' if crlf else '\n'), extrasaction='ignore')
            w.writerows(added)
        for p, hit in drop_unscored(unscored_paths, [r['ticker'] for r in added]):
            print(f"   unscored_reasons에서 뺌: {', '.join(hit)} ({p})")
    return added, skipped


def self_test():
    import tempfile
    print('■ 자체검사')
    good = {'ticker': 'AAA', 'drafted_on': '2026-09-26', 'status': 'draft', 'summary': 's',
            'sources': [{'doc_type': '10-K', 'filed': '2026-02-01'}],
            'axes': {a: {'score': 1.5, 'numeric_evidence': [{'value': '상위 2개 고객 43%', 'period': 'FY25', 'source': '10-K p.12'}], 'narrative': 'x'} for a in AXES}}
    good['axes']['유닛이코노믹스'] = {'applicable': False, 'why_not': '제조업 — 구독형 아님'}
    probs, total = validate(good, {('AAA', '10-K')})
    chk('바른 초안은 문제 0 · 총점 = 점수 난 축 평균', (probs, total), ([], 1.5))
    bad = json.loads(json.dumps(good)); bad['axes']['해자']['numeric_evidence'] = [{'value': '전망이 밝다', 'source': '10-K'}]
    chk('숫자 없는 근거는 NG', any('수치근거' in p for p in validate(bad, {('AAA', '10-K')})[0]), True)
    bad2 = json.loads(json.dumps(good)); bad2['sources'] = [{'doc_type': '10-Q', 'filed': 'x'}]
    chk('색인에 없는 출처는 NG', any('색인에 없음' in p for p in validate(bad2, {('AAA', '10-K')})[0]), True)
    with tempfile.TemporaryDirectory() as td:
        dd = os.path.join(td, 'q'); os.makedirs(dd)
        json.dump(good, open(os.path.join(dd, 'AAA.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        rb = os.path.join(td, 'rubric.json'); json.dump({'bands': [{'min': 1.6, 'label': '상'}, {'min': 1.4, 'label': '중상'}, {'min': 1.2, 'label': '중'}, {'min': 1.0, 'label': '중하'}, {'min': 0, 'label': '하'}]}, open(rb, 'w'))
        jd = os.path.join(td, 'j.csv'); open(jd, 'w', encoding='utf-8').write('ticker,rubric_사업질\nA,1.9\nB,1.7\nC,1.3\nD,1.0\nE,\n')
        rows = build(dd, os.path.join(td, 'drafts.csv'), ir_index=os.path.join(td, 'none.csv'), rubric=rb, judgment=jd)
        chk('drafts.csv 한 줄 · 비적용 축은 「비적용」', (len(rows), rows[0]['축_유닛이코노믹스'], rows[0]['검사']), (1, '비적용', 'OK'))
        chk('위치 = 등급 + 기존 분포 상위 % (1.5 → 중상, 1.9·1.7 위 → 상위 50%, 빈 값 제외 4종목)', rows[0]['위치'], '중상 · 상위 50% (기존 4종목)')
        chk('축 근거 메모 = [등급·확신] 서술 + 근거 · 비적용은 이유', (rows[0]['근거_해자'].startswith('[중상 · 확신 ?] x'), '상위 2개 고객 43%' in rows[0]['근거_해자'], rows[0]['근거_유닛이코노믹스']), (True, True, '비적용 — 제조업 — 구독형 아님'))
        chk('CSV 칸에 줄바꿈이 없다(시트 파서가 행을 끊는다)', any('\n' in str(v) for r in rows for v in r.values()), False)
        chk('등급·모집단 파일이 없으면 위치는 빈칸(지어내지 않음)', build(dd, os.path.join(td, 'd2.csv'), ir_index=os.path.join(td, 'none.csv'), rubric=os.path.join(td, 'no.json'), judgment=os.path.join(td, 'no.csv'))[0]['위치'], '')
        ap = os.path.join(td, 'approvals.csv')
        with open(ap, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=['ticker', '승인', 'total'] + [f'축_{a}' for a in AXES], lineterminator='\n'); w.writeheader()
            w.writerow({'ticker': 'AAA', '승인': 'TRUE', 'total': '1.50', '축_해자': '1.8', '축_매출질': '1.5', '축_성장동인': '1.5', '축_자본배분': '1.5', '축_거버넌스': '1.5', '축_유닛이코노믹스': '비적용'})
            w.writerow({'ticker': 'BBB', '승인': 'FALSE', 'total': '1.0', '축_해자': '1.0'})
        apf = os.path.join(td, 'approved.csv')
        added = promote(ap, apf, dd, today='2026-09-27')
        chk('승인 체크된 종목만, 사람이 고친 축 점수 평균으로 승격 ((1.8+1.5×4)/5=1.56)', [(a['ticker'], a['quality']) for a in added], [('AAA', '1.56')])
        chk('초안 JSON이 approved로 바뀐다', json.load(open(os.path.join(dd, 'AAA.json'), encoding='utf-8'))['status'], 'approved')
        chk('같은 날 두 번 승격해도 한 줄', len(promote(ap, apf, dd, today='2026-09-27')), 0)
        chk('최근 승인값 조회', latest_approved(apf), {'AAA': 1.56})
        chk('판정이 승인 파일에 같이 남는다', latest_approved(apf, full=True)['AAA']['verdict'], '')
        # compose
        ap2 = os.path.join(td, 'approvals2.csv')
        with open(ap2, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=['ticker', '승인', '판정', 'total', '축_해자'], lineterminator='\n'); w.writeheader()
            w.writerow({'ticker': 'AAA', '승인': 'TRUE', '판정': '중립 상단', 'total': '1.5', '축_해자': '1.5'})
            w.writerow({'ticker': 'OLD', '승인': 'TRUE', '판정': '중립', 'total': '1.0', '축_해자': '1.0'})
            w.writerow({'ticker': 'NOV', '승인': 'TRUE', '판정': '', 'total': '1.0', '축_해자': '1.0'})
        promote(ap2, apf, dd, today='2026-09-28')
        jp = os.path.join(td, 'judgment.csv')
        open(jp, 'wb').write(('\ufeff' + ','.join(JUDGMENT_COLS) + '\r\nOLD,5.0,중립,B,70,,2026-09-01,,,1,1,1.4,1.0,0.6,5,\r\n').encode('utf-8'))
        pp = os.path.join(td, 'proposed.csv')
        open(pp, 'w', encoding='utf-8').write('ticker,rubric_매출성장,rubric_수익성,rubric_재무건전성,rubric_사업질,rubric_밸류에이션,judgment_score,rubric_n,note\nAAA,1.2,1.4,2.00,1.50,0.9,7.00,5,x\n')
        hp = os.path.join(td, 'health.csv')
        open(hp, 'w', encoding='utf-8').write('ticker,asof,health_v2,grade_v2,n_items\nAAA,2026-06-30,100,A,4/5\n')
        up = os.path.join(td, 'unscored.json')
        json.dump({'_설명': 'x', '종목': {'AAA': {'보류사유': '신규'}, 'ZZZ': {'보류사유': 'y'}}}, open(up, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        added, skipped = compose(jp, apf, pp, hp, today='2026-09-28', unscored_paths=[up])
        chk('채점 행이 생긴 종목은 unscored_reasons에서 빠지고 남은 건 그대로', sorted(json.load(open(up, encoding='utf-8'))['종목']), ['ZZZ'])
        chk('compose: 없는 종목만 행 생성 · 판정·총점·건전성 v2가 들어간다',
            [(r['ticker'], r['judgment_score'], r['verdict'], r['health_grade'], r['health_points'], r['rubric_사업질']) for r in added],
            [('AAA', '7.00', '중립 상단', 'A', '100', '1.50')])
        chk('기존 행은 건너뛰고 · 판정 없는 종목은 규칙 파일이 없으면 만들지 않는다', sorted(t for t, _ in skipped), ['NOV', 'OLD'])
        # 규칙 판정
        vr = os.path.join(td, 'vr.json')
        json.dump({'bands': [{'verdict': '중립 상단', 'min_score': 7.0}, {'verdict': '중립', 'min_score': 6.0}, {'verdict': '중립 하단', 'min_score': 5.3}, {'verdict': '고위험 투기', 'min_score': 4.0}, {'verdict': '투기적', 'min_score': 0.0}]}, open(vr, 'w'))
        R = load_verdict_rules(vr)
        chk('규칙 판정: 7.56→중립 상단 · 6.0→중립(경계) · 5.0→고위험 투기 · 3.6→투기적',
            [rule_verdict(x, R) for x in (7.56, 6.0, 5.0, 3.6)], [('중립 상단', False), ('중립', True), ('고위험 투기', False), ('투기적', False)])
        open(pp, 'a', encoding='utf-8').write('NOV,1.0,1.0,1.0,1.0,1.0,5.00,5,x\n')
        added2, _ = compose(jp, apf, pp, hp, today='2026-09-28', rules_path=vr)
        chk('판정이 빈 승인은 규칙이 정하고 근거에 「규칙」이라 남긴다', [(r['ticker'], r['verdict'], '규칙' in r['score_basis']) for r in added2], [('NOV', '고위험 투기', True)])
        chk('사람이 고른 판정은 규칙보다 이긴다(AAA 7.00인데 중립 상단 대신 사람 값)', added[0]['verdict'], '중립 상단')
        rawj = open(jp, 'rb').read()
        chk('사람 파일의 BOM·CRLF를 지키고 옛 행은 그대로(머리글+OLD+AAA+NOV = CRLF 4)', (rawj.startswith(b'\xef\xbb\xbf'), rawj.count(b'\r\n'), b'OLD,5.0' in rawj), (True, 4, True))
        chk('두 번 돌려도 다시 붙지 않는다', len(compose(jp, apf, pp, hp, today='2026-09-28')[0]), 0)
    print(f'  OK {OK} · NG {NG}')
    return NG == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', action='store_true')
    ap.add_argument('--promote', metavar='APPROVALS_CSV')
    ap.add_argument('--compose', action='store_true', help='승인+A9 제안 → judgment_scores.csv에 없는 종목 행 append')
    ap.add_argument('--judgment', help='(compose) 사람 소유 judgment_scores.csv 경로 — 06 원본')
    ap.add_argument('--approved', default=APPROVED)
    ap.add_argument('--proposed', default=PROPOSED_A9)
    ap.add_argument('--health', default=HEALTH_GEN)
    ap.add_argument('--draft-dir', default=DRAFT_DIR, help='초안 JSON 폴더')
    ap.add_argument('--rubric', default=RUBRIC, help='(build) 등급 구간 quality_rubric.json')
    ap.add_argument('--dist', default=JUDGMENT_FOR_DIST, help='(build) 「위치」 모집단 judgment_scores.csv')
    ap.add_argument('--verdict-rules', default=VERDICT_RULES)
    ap.add_argument('--unscored', nargs='*', default=['ops/ledgers/unscored_reasons.json'], help='(compose) 채점된 종목을 뺄 unscored_reasons.json 들 (06 원본 + 레포 사본)')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)
    if a.build:
        rows = build(a.draft_dir, rubric=a.rubric, judgment=a.dist)
        ok = sum(1 for r in rows if r['검사'] == 'OK')
        print(f"■ 사업질 초안 {len(rows)}건 · 검사 OK {ok} · NG {len(rows) - ok} → {DRAFTS_CSV}")
        for r in rows:
            print(f"   {r['ticker']:6s} {r['status']:8s} 총점 {r['total'] or '—':5s} {r['위치']:24s} 축 {r['n_axes']} 근거 {r['근거수']:>2} {r['검사'][:80]}")
    if a.promote:
        added = promote(a.promote, a.approved, a.draft_dir)
        print(f"■ 승격 {len(added)}건 → {a.approved}: " + ' · '.join(f"{x['ticker']} {x['quality']}{' ' + x['verdict'] if x['verdict'] else ' (판정 없음)'}" for x in added))
    if a.compose:
        if not a.judgment:
            ap.error('--compose 에는 --judgment <06/judgment_scores.csv> 가 필요하다')
        added, skipped = compose(a.judgment, a.approved, a.proposed, a.health, unscored_paths=a.unscored, rules_path=a.verdict_rules)
        print(f"■ 채점 행 추가 {len(added)}건 → {a.judgment}: " + ' · '.join(f"{r['ticker']} {r['judgment_score']} {r['verdict']}" for r in added))
        for r in added:
            print(f"   {r['ticker']}: {r['score_basis'].split(' · 판정 ')[-1]}")
        for t, why in skipped:
            print(f"   건너뜀 {t}: {why}")


if __name__ == '__main__':
    main()
