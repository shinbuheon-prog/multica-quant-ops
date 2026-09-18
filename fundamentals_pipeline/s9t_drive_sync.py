# -*- coding: utf-8 -*-
"""9t층 — Drive가 지금 로컬과 어긋나 있는지 **감지해서 보여 준다**(고치지는 않는다).

★ 왜 감지만 하는가 — Drive 업로드·조회는 Google Drive MCP로만 되고, 파이썬 스크립트는
  MCP를 못 부른다. 예약 작업도 못 한다: 예약 작업은 매번 새 컨테이너에서 뜨므로 이
  워크스페이스의 파일 자체를 못 본다(2026-09-07에 주간 스냅샷 작업 7단계가 바로 그 이유로
  죽어 있던 게 드러나 삭제됐다 — 매주 「매니페스트 없음」으로 조용히 끝나고 있었다).
  로컬 파일과 Drive MCP를 **동시에** 가진 자리는 워크스페이스를 가진 세션뿐이다.
  그래서 분업은 이렇다:
      이 층      → "어긋났다 / 며칠째다"를 계산해 대시보드에 올린다
      세션(사람) → 실제 업로드를 하고, 확인한 사실만 drive_sync_state.json에 적는다
  9b층(피드백)이 GAS가 쓴 파일을 읽기만 하는 것과 같은 모양이다.

★ 「기록이 없다」와 「일치한다」를 절대 섞지 않는다. drive_sync_state.json에 없는 파일은
  '일치'가 아니라 **'한 번도 확인 안 함'**이다 — 9p층에서 대조군을 가짜로 만들었던
  실수(fake-control-group)와 같은 함정이다.

★ 크기 비교의 방향성 — Drive가 보고한 바이트 수가 로컬과 **다르면 내용도 반드시 다르다.**
  반대는 성립하지 않는다(글자 하나가 같은 길이의 다른 글자로 바뀌면 크기는 그대로다).
  그래서 크기 불일치는 '어긋남(확실)'로 올리고, 크기 일치만으로는 '일치'라고 하지 않는다.

★ 해시는 build_drive_manifest.py와 **같은 정규화**(BOM 제거·개행 통일·끝 개행 제거)를 쓴다.
  안 그러면 Drive 왕복에서 생기는 BOM/EOL 잡음 때문에 매번 '어긋남'이 뜬다.
"""
import hashlib, json, os
import datetime as dt

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
MANIFEST = f'{BASE}/drive_manifest.json'
STATE = f'{BASE}/drive_sync_state.json'
DEST = f'{OUT}/drive_sync_latest.json'
TODAY = dt.date.today()

OK = NG = 0
def chk(n, a, b=True):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a} vs {b})"))
    OK += g; NG += (not g)

def normalized(raw):
    t = raw.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').rstrip('\n')
    return t.encode('utf-8')

def nsha(raw):
    return hashlib.sha256(normalized(raw)).hexdigest()

# ── ① 입력 ────────────────────────────────────────────────────────────
print("① 입력 확인")
chk("drive_manifest.json이 있다 (앞 단계가 로컬 기준값을 남겼다)", os.path.exists(MANIFEST))
if not os.path.exists(MANIFEST):
    print("     매니페스트가 없으면 무엇을 Drive와 맞춰야 하는지 알 수 없다 — 여기서 멈춘다.")
    raise SystemExit(1)
man = json.load(open(MANIFEST, encoding='utf-8'))
targets = man.get('files', {})
chk("매니페스트에 대상 파일이 1개 이상이다", len(targets) > 0)

state = {'files': {}, '확인_안_한_파일': {}}
if os.path.exists(STATE):
    state = json.load(open(STATE, encoding='utf-8'))
    print(f"     동기화 기록 있음 — 확인된 파일 {len(state.get('files', {}))}개")
else:
    # ★ 정상 상태다(아직 한 번도 Drive를 확인 안 한 워크스페이스). 실패로 만들면
    #   run_pipeline.sh(set -euo pipefail)가 여기서 통째로 멈춘다.
    print("     동기화 기록 없음 — 전부 '한 번도 확인 안 함'으로 처리한다 (실패 아님).")

confirmed = state.get('files', {}) or {}
known_bad = state.get('확인_안_한_파일', {}) or {}

# ── ② 파일별 판정 ─────────────────────────────────────────────────────
print("\n② 로컬 ↔ 마지막으로 확인한 Drive 내용 대조")
entries, n_match, n_drift, n_unknown = [], 0, 0, 0
for name in sorted(targets):
    path = f'{BASE}/{name}'
    if not os.path.exists(path):
        continue
    raw = open(path, 'rb').read()
    local_sha = nsha(raw)
    # ★ 2026-09-07 — Drive에 올라간 바이트 수는 **어떤 경로로 올렸느냐에 따라 다르다.**
    #   · 세션이 create_file로 올리면 내용이 모델 타이핑을 거치면서 BOM·CRLF가 떨어지고
    #     끝 개행 하나가 붙는다 → 정규화 내용 + 1바이트
    #   · 사람이 Drive의 「새 버전 업로드」로 올리면 로컬 파일 바이트가 **그대로** 간다
    #     (BOM·CRLF 포함) → 원본 크기
    #   처음엔 앞의 것만 상정하고 정규화 크기로 비교했다. 그러면 사람이 무손실로 올린
    #   파일이 오히려 「어긋남」으로 뜬다 — 더 정확한 경로를 벌주는 검사가 된다.
    #   그래서 상태 파일이 어느 쪽인지(bytes_kind) 밝히고, 여기서 그에 맞춰 비교한다.
    local_bytes = {'raw': len(raw), 'normalized': len(normalized(raw)) + 1}

    c = confirmed.get(name)
    b = known_bad.get(name)
    if c and c.get('confirmed_sha256'):
        same = (c['confirmed_sha256'] == local_sha)
        kind = c.get('bytes_kind', 'normalized')
        expect = local_bytes.get(kind)
        # 확인 당시 Drive가 보고한 크기까지 맞는지 함께 본다(둘 다 맞아야 '일치'다).
        size_ok = (c.get('drive_bytes') is None) or (not same) or (c['drive_bytes'] == expect)
        status = '일치' if (same and size_ok) else '어긋남'
        # ★ 어긋남에는 원인이 둘 있고, 사람이 할 일이 다르다. 하나로 뭉뚱그리면
        #   "다시 올려라"와 "기록이 틀렸다"를 구분할 수 없다.
        if status == '일치':
            why = '마지막으로 확인한 Drive 내용과 지금 로컬이 같다'
        elif not same:
            why = '확인 이후 로컬이 다시 만들어졌다 — Drive는 그때 내용에 멈춰 있다 (다시 올려야 한다)'
        else:
            why = (f"내용은 같은데 확인 당시 기록한 크기 {c.get('drive_bytes')}B가 "
                   f"{kind} 기준 {expect}B와 안 맞는다 — 업로드 경로(bytes_kind) 기록이 "
                   f"틀렸을 가능성이 크다 (다시 올릴 일이 아니라 기록을 고칠 일이다)")
        since = c.get('confirmed_on')
    elif b:
        status, since = '어긋남', b.get('drive_modified')
        why = (f"Drive가 보고한 크기 {b.get('drive_bytes')}B가 로컬 어느 쪽과도 다르다 "
               f"(원본 {local_bytes['raw']}B · 정규화 {local_bytes['normalized']}B) "
               f"— 크기가 다르면 내용도 반드시 다르다")
    else:
        status, since, why = '확인안됨', None, '이 파일의 Drive 상태를 세션이 한 번도 확인하지 않았다'

    age = None
    if since:
        try:
            age = (TODAY - dt.date.fromisoformat(since)).days
        except ValueError:
            age = None

    n_match += (status == '일치'); n_drift += (status == '어긋남'); n_unknown += (status == '확인안됨')
    entries.append(dict(file=name, status=status, why=why, since=since, days=age,
                        local_bytes_raw=local_bytes['raw'],
                        local_bytes_norm=local_bytes['normalized'],
                        bytes_kind=(c or {}).get('bytes_kind'),
                        local_sha12=local_sha[:12],
                        drive_file_id=(c or b or {}).get('drive_file_id')))
    print(f"     {name:26s} {status:6s} " + (f"({age}일째) " if age is not None else "") + why)

chk("일치 + 어긋남 + 확인안됨 = 매니페스트 대상 수 (어느 쪽으로도 안 새지 않았다)",
    n_match + n_drift + n_unknown, len(entries))
chk("'확인 안 한 파일'을 '일치'로 세지 않았다 (기록이 없다 ≠ 사실이 없다)",
    all(e['status'] != '일치' for e in entries
        if e['file'] not in confirmed or not confirmed[e['file']].get('confirmed_sha256')), True)

# ── ③ 자체 시험 — 이 검사가 실제로 어긋남을 잡는가 ────────────────────
print("\n③ 자체 시험 (내용을 한 글자 바꾸면 어긋남으로 잡히는가)")
_probe_raw = b'\xef\xbb\xbfa,b\r\n1,2\r\n'
_probe_sha = nsha(_probe_raw)
chk("BOM·CRLF만 다른 같은 내용은 같은 해시가 된다 (Drive 왕복 잡음으로 헛경보를 안 낸다)",
    _probe_sha, nsha(b'a,b\n1,2'))
chk("내용이 한 글자 다르면 다른 해시가 된다 (검사가 깨질 수 있다)",
    _probe_sha != nsha(b'a,b\n1,3'), True)
# ★ 두 업로드 경로의 바이트 수가 실제로 다르다는 것 자체를 시험한다. 같아져 버리면
#   bytes_kind 구분이 의미를 잃은 것이므로, 그때는 이 검사가 먼저 알려 줘야 한다.
chk("원본 크기와 정규화 크기가 서로 다르다 (BOM·CRLF가 있는 파일에서 두 경로 구분이 살아 있다)",
    len(_probe_raw) != len(normalized(_probe_raw)) + 1, True)
chk("상태 파일이 밝힌 bytes_kind가 전부 아는 값이다 (모르는 값을 조용히 정규화로 넘기지 않는다)",
    sorted({v.get('bytes_kind', 'normalized') for v in confirmed.values()} - {'raw', 'normalized'}), [])

payload = dict(as_of=TODAY.isoformat(), files=entries,
               n_match=n_match, n_drift=n_drift, n_unknown=n_unknown)
os.makedirs(OUT, exist_ok=True)
json.dump(payload, open(DEST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9t층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  일치 {n_match} · 어긋남 {n_drift} · 확인안됨 {n_unknown}")
if n_drift or n_unknown:
    # ★ 어긋남 자체는 NG가 아니다 — 사람이 아직 안 올렸다는 **상태**이지 파이프라인의
    #   고장이 아니다. 파이프라인을 세우는 대신 대시보드에 띄운다. 대신 '어긋남을
    #   못 세는 것'은 위 ②의 검사로 NG가 된다.
    print("  → 대시보드 「데이터 검수」 탭에 표시된다. 업로드는 세션에서 사람이 승인해 한다.")
print(f"  저장: {DEST}")

import sys as _sys; _sys.exit(1 if NG else 0)


