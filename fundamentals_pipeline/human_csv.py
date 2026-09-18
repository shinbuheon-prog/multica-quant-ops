# -*- coding: utf-8 -*-
"""사람이 쓰는 CSV(core_watch.csv · deep_analysis_index.csv · feedback_log.csv …)를 읽는 한 벌.

★ 왜 (2026-09-08 새벽)
  사용자가 core_watch.csv를 Excel에서 저장했더니 **CP949**로 저장됐고 날짜는 2026/09/07,
  「—」는 「?」가 됐다. utf-8-sig로만 읽던 층은 그 자리에서 죽거나(UnicodeDecodeError) 깨진
  글자를 그대로 시트에 올렸을 것이다. 사람 파일은 사람의 도구가 저장한 모양 그대로 온다 —
  파이프라인이 그 파일을 고쳐 쓰지는 않지만(사람 소유), **읽는 쪽이 받아 줘야** 한다.

규칙
  · utf-8-sig → 실패하면 cp949. 어느 쪽으로 읽었는지 돌려준다(9z가 경고로 띄운다).
  · 날짜 칸(since·analyzed_on)의 2026/09/07 · 2026.09.07 → 2026-09-07. 값을 바꾸는 게 아니라 표기만 맞춘다.
  · 그 밖의 값은 손대지 않는다.
"""
import csv
import os
import re

DATE_COLS = ('since', 'analyzed_on', 'date')
_DATE_RE = re.compile(r'^(\d{4})[./](\d{1,2})[./](\d{1,2})$')


def _norm_date(v):
    m = _DATE_RE.match((v or '').strip())
    return f'{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}' if m else (v or '').strip()


def read_rows(path):
    """→ (rows: list[dict], encoding: 'utf-8-sig' | 'cp949' | None). 파일 없으면 ([], None)."""
    if not os.path.exists(path):
        return [], None
    raw = open(path, 'rb').read()
    for enc in ('utf-8-sig', 'cp949'):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise UnicodeDecodeError('human_csv', raw, 0, 1, f'{path}: utf-8도 cp949도 아니다')
    rows = list(csv.DictReader(text.splitlines()))
    for r in rows:
        for c in DATE_COLS:
            if c in r:
                r[c] = _norm_date(r[c])
    return rows, enc


def read_by_ticker(path, key='ticker'):
    rows, enc = read_rows(path)
    return {(r.get(key) or '').strip().upper(): r for r in rows if (r.get(key) or '').strip()}, enc
