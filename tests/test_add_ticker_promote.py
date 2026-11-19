"""tools/add_ticker.py --from-priceonly — 가격전용 → SEC 채점 승격 (night_queue N12 · 결정함 20261013 #6 카드 02).

가짜 레포·가짜 06 폴더에서 명령줄을 실제로 돌린다(외부 호출 0 · 실제 대장 무변경).
  (a) 관심종목 대장에 행이 남아 있으면 종료코드 1 · 파일 무변경 · 지울 행과 backup-ledgers.ps1 안내 출력
  (b) 행을 지운 뒤엔 universe +1 · tickers_us_po −1 · 두 목록 중복 0 · check() 통과(종료코드 0)
  (c) 인자가 모자라면 목록을 빼기 전에 멈춘다(부분 수정 없음)
  (d) 가격전용이었던 적이 없는 종목은 거부한다
"""
import hashlib
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'tools', 'add_ticker.py')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import add_ticker as at

BOM = '﻿'
MEMBER_ROW = 'AAPL,Apple,soft,0000320193,9,2026-08-28,,,active,yes,'
WATCH_ROW = 'ARQQ,Arqit Quantum,아킷퀀텀,NASDAQ,NASDAQ:ARQQ,USD,B1,테크·소프트웨어·반도체,,,,,,,시험,,,'
HQ_ROWS = 'AAPL,SEC,AAPL,미국,세션제안,시험,2026-01-01\r\nARQQ,NASDAQ,ARQQ,미정,세션제안,시험,2026-10-08\r\n'
# CIK·회사명은 시험용 가짜 값 — 실제 편입 때는 SEC 회사 검색으로 확인한 값을 준다
PROMOTE = ['--from-priceonly', '--ticker', 'ARQQ', '--name', 'Arqit Quantum (시험)', '--cik', '0000000001',
           '--sector', 'soft', '--fye', '9', '--filer', 'no']


@pytest.fixture
def fake(tmp_path):
    repo = tmp_path / 'repo'; desk = tmp_path / 'desk'
    (repo / 'ops' / 'ledgers').mkdir(parents=True); (repo / 'ops' / 'fundamentals').mkdir()
    (repo / 'fundamentals_pipeline').mkdir(); desk.mkdir()
    for base in (desk, repo / 'ops' / 'ledgers'):
        (base / 'universe_members.csv').write_bytes((BOM + ','.join(at.MEMBER_COLS) + '\r\n' + MEMBER_ROW + '\r\n').encode('utf-8'))
        (base / 'watchlist_priceonly.csv').write_bytes((BOM + ','.join(at.WATCH_COLS) + '\r\n' + WATCH_ROW + '\r\n').encode('utf-8'))
        (base / 'unscored_reasons.json').write_text('{"종목": {}}', encoding='utf-8')
    (repo / 'ops' / 'tickers.txt').write_text('# list\nAAPL\n', encoding='utf-8')
    (repo / 'ops' / 'tickers_us_po.txt').write_text('# po\n# 2026-10-08 편입 — add_ticker.py ARQQ\nARQQ\n', encoding='utf-8')
    (repo / 'ops' / 'fundamentals' / 'universe.csv').write_text(
        'ticker,name,sector,cik,fye_month,watch_added,list_date,exit_date,status,fin_first,fin_last,fin_quarters,'
        'px_first,px_last,px_obs,px_source,periodic_filer,note\nAAPL,Apple,soft,0000320193,9,2026-08-28,,,active,,,,,,,,yes,\n', encoding='utf-8')
    (repo / 'ops' / 'ledgers' / at.HQ_FILE).write_bytes((BOM + ','.join(at.HQ_COLS) + '\r\n' + HQ_ROWS).encode('utf-8'))
    (repo / 'fundamentals_pipeline' / 'baskets_seed.csv').write_text('ticker,basket,basket_name,group,source\nAAPL,B1,테크·소프트웨어·반도체,sec,x\n', encoding='utf-8')
    return repo, desk


def run(repo, desk, *args):
    cmd = [sys.executable, TOOL, '--repo', str(repo), '--desk', str(desk), *args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', timeout=120, check=False)


def snapshot(*roots):
    out = {}
    for root in roots:
        for dp, _, fs in os.walk(root):
            for f in fs:
                p = os.path.join(dp, f)
                with open(p, 'rb') as fh:
                    out[p] = hashlib.sha256(fh.read()).hexdigest()
    return out


def po_lines(repo):
    return [l.strip() for l in (repo / 'ops' / 'tickers_us_po.txt').read_text(encoding='utf-8').splitlines()
            if l.strip() and not l.startswith('#')]


def members(path):
    return [r['ticker'] for r in at.read_csv(str(path))[0]]


def drop_watch_row(repo, desk, ticker):
    """사람이 06 원본에서 행을 지우고 backup-ledgers.ps1로 사본을 맞춘 상태를 흉내 낸다."""
    for base in (desk, repo / 'ops' / 'ledgers'):
        p = base / 'watchlist_priceonly.csv'
        raw = p.read_bytes().decode('utf-8')
        p.write_bytes('\r\n'.join(l for l in raw.split('\r\n') if not l.startswith(ticker + ',')).encode('utf-8'))


def test_fixture_is_consistent_before_anything(fake):
    repo, desk = fake
    r = run(repo, desk, '--check')
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_watchlist_row_still_there_means_exit_1_and_no_file_changes(fake):
    repo, desk = fake
    before = snapshot(repo, desk)
    r = run(repo, desk, *PROMOTE)
    assert r.returncode == 1, r.stdout + r.stderr
    assert snapshot(repo, desk) == before, '멈출 때는 파일을 하나도 바꾸지 않는다'
    assert 'ARQQ,Arqit Quantum,NASDAQ,B1' in r.stdout          # 지울 행
    assert 'backup-ledgers.ps1' in r.stdout                   # 06 → 레포 사본
    assert '--from-priceonly --ticker ARQQ' in r.stdout       # 다시 돌릴 명령
    assert 'ARQQ' in po_lines(repo) and 'ARQQ' not in members(repo / 'ops' / 'ledgers' / 'universe_members.csv')


def test_a_row_only_in_desk_copy_still_blocks(fake):
    """06 원본에 남아 있으면 backup-ledgers가 사본에 되살리므로 레포 사본만 비어도 멈춘다."""
    repo, desk = fake
    p = repo / 'ops' / 'ledgers' / 'watchlist_priceonly.csv'
    raw = p.read_bytes().decode('utf-8')
    p.write_bytes('\r\n'.join(l for l in raw.split('\r\n') if not l.startswith('ARQQ,')).encode('utf-8'))
    before = snapshot(repo, desk)
    r = run(repo, desk, *PROMOTE)
    assert r.returncode == 1 and snapshot(repo, desk) == before
    assert '06 원본' in r.stdout


def test_b_after_row_removed_promotion_moves_the_ticker_and_check_passes(fake):
    repo, desk = fake
    drop_watch_row(repo, desk, 'ARQQ')
    r = run(repo, desk, *PROMOTE)
    assert r.returncode == 0, r.stdout + r.stderr
    for base in (desk, repo / 'ops' / 'ledgers'):
        assert members(base / 'universe_members.csv') == ['AAPL', 'ARQQ'], base          # universe +1 (06·레포 둘 다)
    assert po_lines(repo) == []                                                          # tickers_us_po −1
    assert '승격 — add_ticker.py --from-priceonly ARQQ' in (repo / 'ops' / 'tickers_us_po.txt').read_text(encoding='utf-8')
    tk = [l.strip() for l in (repo / 'ops' / 'tickers.txt').read_text(encoding='utf-8').splitlines() if l.strip() and not l.startswith('#')]
    assert tk == ['AAPL', 'ARQQ']
    assert members(repo / 'ops' / 'fundamentals' / 'universe.csv') == ['AAPL', 'ARQQ']
    assert 'ARQQ' in [r['ticker'] for r in at.read_csv(str(repo / 'fundamentals_pipeline' / 'baskets_seed.csv'))[0]]
    hq = {r['ticker']: r for r in at.read_csv(str(repo / 'ops' / 'ledgers' / at.HQ_FILE))[0]}
    assert (hq['ARQQ']['hq_region'], hq['ARQQ']['status'], hq['ARQQ']['exchange']) == ('미정', '세션제안', 'NASDAQ'), '기존 행 유지 · 지어내지 않음'
    assert len(hq) == 2
    # 두 목록 중복 0 · 사후 검사 통과
    watch = [r['ticker'] for r in at.read_csv(str(repo / 'ops' / 'ledgers' / 'watchlist_priceonly.csv'))[0]]
    assert not (set(watch) & set(members(repo / 'ops' / 'ledgers' / 'universe_members.csv')))
    assert run(repo, desk, '--check').returncode == 0
    # 06 명단에 CIK가 그대로 · BOM · CRLF 유지
    rows = at.read_csv(str(desk / 'universe_members.csv'))[0]
    assert [r['cik'] for r in rows if r['ticker'] == 'ARQQ'] == ['0000000001']
    b = (desk / 'universe_members.csv').read_bytes()
    assert b.startswith(b'\xef\xbb\xbf') and b'\r\n' in b


def test_b_running_twice_changes_nothing_more(fake):
    repo, desk = fake
    drop_watch_row(repo, desk, 'ARQQ')
    assert run(repo, desk, *PROMOTE).returncode == 0
    after_first = snapshot(repo, desk)
    r = run(repo, desk, *PROMOTE)
    assert r.returncode == 0 and snapshot(repo, desk) == after_first


def test_c_missing_cik_stops_before_touching_the_list(fake):
    repo, desk = fake
    drop_watch_row(repo, desk, 'ARQQ')
    before = snapshot(repo, desk)
    r = run(repo, desk, '--from-priceonly', '--ticker', 'ARQQ', '--name', 'x', '--sector', 'soft')
    assert r.returncode != 0 and snapshot(repo, desk) == before
    assert '--cik' in (r.stdout + r.stderr)


def test_c_exchange_and_from_priceonly_do_not_mix(fake):
    repo, desk = fake
    before = snapshot(repo, desk)
    r = run(repo, desk, '--exchange', 'US', *PROMOTE)
    assert r.returncode == 2 and snapshot(repo, desk) == before


def test_d_a_ticker_that_was_never_price_only_is_refused(fake):
    repo, desk = fake
    before = snapshot(repo, desk)
    r = run(repo, desk, '--from-priceonly', '--ticker', 'MSFT', '--name', 'Microsoft', '--cik', '0000789019', '--sector', 'soft')
    assert r.returncode != 0 and snapshot(repo, desk) == before
    assert '승격 대상이 아니다' in (r.stdout + r.stderr)


def test_check_function_itself_is_unchanged_in_meaning(fake):
    """check()가 약해지지 않았다 — 유니버스·관심종목 겹침은 여전히 NG다."""
    repo, desk = fake
    for base in (desk, repo / 'ops' / 'ledgers'):
        with open(base / 'universe_members.csv', 'ab') as f:
            f.write(b'ARQQ,Arqit,soft,0000000001,9,2026-11-13,,,active,no,\r\n')
    (repo / 'ops' / 'tickers.txt').write_text('# list\nAAPL\nARQQ\n', encoding='utf-8')
    r = run(repo, desk, '--check')
    assert r.returncode == 1 and '유니버스와 관심종목이 겹치지 않는다' in r.stdout


def test_a_printed_retry_command_keeps_every_nondefault_flag(fake):
    """코드 리뷰 2026-11-13(Codex P2) 재현: --filer no 로 불렀을 때 되돌이 명령이 --filer 를 빼면
    사람이 그대로 쳤을 때 periodic_filer=yes 가 박힌다. 출력된 명령을 실제로 쳐서 no 가 유지되는지 본다."""
    import shlex
    repo, desk = fake
    r = run(repo, desk, *PROMOTE)                       # PROMOTE 끝에 --filer no 가 있다
    assert r.returncode == 1
    line = next(l for l in r.stdout.splitlines() if '3) 다시:' in l)
    cmd = shlex.split(line.split('다시:', 1)[1].strip())
    assert cmd[:2] == ['python3', 'tools/add_ticker.py']
    assert '--filer' in cmd and cmd[cmd.index('--filer') + 1] == 'no'
    assert cmd[cmd.index('--repo') + 1] == str(repo) and cmd[cmd.index('--desk') + 1] == str(desk)
    drop_watch_row(repo, desk, 'ARQQ')
    r2 = subprocess.run([sys.executable, TOOL, *cmd[2:]], capture_output=True, text=True, encoding='utf-8', timeout=120, check=False)
    assert r2.returncode == 0, r2.stdout + r2.stderr
    for base in (desk, repo / 'ops' / 'ledgers'):
        rows = {x['ticker']: x for x in at.read_csv(str(base / 'universe_members.csv'))[0]}
        assert rows['ARQQ']['periodic_filer'] == 'no', base
        assert rows['ARQQ']['cik'] == '0000000001' and rows['ARQQ']['fye_month'] == '9'


def test_retry_command_reconstructs_optional_flags_too():
    import argparse
    a = argparse.Namespace(ticker='X', name='Two Words', cik='0000000002', sector='semi', fye='1', filer='no',
                           basket='B1', note='', hq='미국', issuer=None, hq_status='대표확정', hq_basis='대표 지시', repo=None, desk=None, no_desk=True)
    cmd = at.retry_command(a)
    assert cmd == ('python3 tools/add_ticker.py --from-priceonly --ticker X --name "Two Words" --cik 0000000002 --sector semi '
                   '--fye 1 --filer no --basket B1 --hq 미국 --hq-basis "대표 지시" --hq-status 대표확정 --no-desk')
    a.filer = 'yes'; a.hq_status = '세션제안'
    assert '--filer' not in at.retry_command(a) and '--hq-status' not in at.retry_command(a)
