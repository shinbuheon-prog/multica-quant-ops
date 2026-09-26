#!/usr/bin/env python3
"""세션이 MCP로 읽은 Drive 목록을 `ops/ledgers/scans/drive.json`으로 만든다.

## 왜 세션이 내보내고 여기서 받는가

파이썬은 MCP 커넥터를 부를 수 없다 (`s9t_drive_sync.py`가 같은 제약을 적어 두었다).
그래서 **세션이 읽어서 내보내고, 레포가 받는다** — `scanners/desk.py` 머리글이 기기에 대해
적어 둔 것과 같은 계약이고, `stream`·`biz`도 같은 모양이 된다.

## 제외는 약속이 아니라 코드다

CLAUDE.md: 「고객사 이름·주소·메일은 레지스트리 레코드에 들어가지 않는다」.
그래서 고객 자료 폴더는 **여기서 떨군다.** 문서에 「넣지 말 것」이라고 적어 두는 것으로는
부족하다 — 다음에 돌리는 사람이 읽지 않는다.

두 겹으로 막는다:
- 폴더 id 차단 (`BLOCKED_PARENTS`) — 아는 폴더는 통째로
- 이름 차단 (`BLOCKED_WORDS`) — 폴더를 모르고 뿌리에 떨어진 것까지

`biz` 민감도 검사(v3 검사 ⑦)가 서기 전까지 이 두 겹을 유지한다.

## 입력

TSV 7열, 탭 구분, 머리행 없음:
    id · title · kind · bytes · created · modified · parent

    python3 tools/drive_scan_import.py < rows.tsv
"""

import json
import sys
from pathlib import Path

OUT = Path("ops/ledgers/scans/drive.json")

# 고객 자료가 있는 폴더. `Claude_Enterprise_자료실` 하위 전체 + 청구서 + 견적서.
BLOCKED_PARENTS: frozenset[str] = frozenset(
    {
        "1qz9oE8hcWHJHXz2TmIfIWRLKpL3G-qQg",  # Claude_Enterprise_자료실
        "1oE3nd2VJYdfAMP7m-atGdZ789oGiKJZz",  # └ 00_공통_세일즈덱
        "1DrFdQU02sILrts8dcZU1ptbW7zkGMQvJ",  # 　└ [T0+T1] 첫 접촉
        "1Hdy3e3pNFItbrQAa90DLS762dTo10SxJ",  # 　└ [T2] 구체 검토
        "1XWOivtRbsT6BhiYlq5itmqvu32lQiXPe",  # 　└ [T3] 결정·계약
        "1DemD4Mg91KsMmcdHcofjVgw_USc5OtzF",  # 　└ [T4] 운영·확산
        "1HzI6NTYYh-OHCXKe4mexv3WQAeBqicDn",  # └ 01_고객답변_레퍼런스
        "1lzX0WIbLPwV4MX08ekPmPYaZpgxBUc4U",  # 　└ 00_공통FAQ
        "1GJHCbxFvqfC3_tjPy-iSSD5Ffj8XeHFI",  # 　└ 01_기업별_QA
        "1B8UqAeZzfhCnPizTl19plfIRz94ZwD0m",
        "14Xw1p_EsuZrFDJjK5NR8SlXCLjtHs0GB",
        "1vvqRo5OIBtwRK4SUE82xbBjbP4-dWVDw",
        "1CSDuQeE0shutN971r_uvUDbpcey2jITM",
        "1BH1HRRTRYItb7b0Jtq4Cmwnh4Uh2gwuB",
        "11BRh-QsFJ21ijpaQhbkOS_4hVjrbXw58",  # └ 02_기업별_참고자료
        "1Uqlk_2onxLMpOeQFzJuvLRgWsfU0z63_",
        "1lheR3CDGi4fOK8sMLm7Tr48SIPUC5TxC",
        "1nWysIYvMEhMJEp-Fxgs7B55wfD3oWGu6",
        "1N4Kir40Mg4Z0kkAVVHkJlYvE5xvlHPtb",  # └ 03_가격_계약_청구
        "1x8crrpPTF1XUqbKAz2UTyc5xX5Lu4K3v",  # └ 04_경쟁사_비교자료
        "1vAM5rlRvGsaE44w_0PE0pvKLI7Ex8NxK",  # └ 05_시장리서치_기타
        "1Nub8ph_4-GQ__-8n2MaemkLNKaBFIZl5",  # └ 99_보관_Archive
        "12JNeSAV2NsNYepXpMWQD_ZB2agsfppd0",
        "1UPSNEYKtuQynMyBWCu0oLu7DfS5QotCG",
        "1nMRJKUoOCzTvMBtGA5zPQ7XMcyyJy0M2",  # 請求書
        "1VyOoElML5OAxc_VLqeX-CUMc6IKmO-qr",  # 이용내역서 사본 더미
        "1P0mA0uS1H0xfBipA2F5cPC0HKUdl3JYY",  # 견적서
        # 미팅 폴더 — 폴더 이름과 그 안의 「… によるメモ」 바로가기 **제목 자체가**
        # 고객사·담당자 이름이다 (2026-09-21에 실제로 3건을 담을 뻔하고 잡았다).
        "1vGIS4xsmwMyA0GoXwA7VSi4Z2etW19OZ",  # Google Meet
        "1ISC3NyQ0sJ5oz2QGfhUTzj7CEEMruRq3",
        "1eCil8yG6Ub2djfvVdoPwK8MtWiGs7WWY",
        "1FQyCbME4IisyJgxW_L6JYJJVuB38DmFR",
        "1qUG7sK9cYmH1at60ruro1_KatHQKjd86",
        "13OQe9d8nThvMSsoRYgWf-6LIqQWsRSRE",
        "1TAnWwTE0ofwjZ4yLNaX0KZLHwrUnqBnV",
        "1OlA7bkzTutHmIQD8jPdtVGWlfbEtZGE0",
        "1Rbq7QabqY_oQV73AEkwxTTJjpI5UARZl",  # Meet Recordings
        "1t2jRX-TaI_Ef9erGJ1MfYbSsZpiA6hiG",  # MeetingBrief AI
    }
)

# 폴더를 몰라도 이름만으로 떨군다. 고객사 자료는 이름에 이 말들이 거의 반드시 든다.
# 폴더를 새로 만들면 id 차단이 늦는다. 이름으로 한 겹 더 막는다 — 미팅 자료는 제목에
# 고객사·담당자가 그대로 들어간다(「… 차장님 MTG」·「MTG with …」).
# ★ 같은 목록이 ops/scan-desk.ps1 의 $BlockedWords 에도 있다 — 기기 스캔도 같은 말로 떨군다.
#   tests/test_scan_desk_script.py 가 둘을 맞대니, 한쪽만 고치면 CI가 빨개진다.
BLOCKED_WORDS: tuple[str, ...] = (
    "견적서",
    "이용내역서",
    "請求書",
    "請求",
    "계약서",
    "契約",
    "MTG",
    "미팅",
    "によるメモ",
    # 2026-09-26 사람답 2번 — 회사 영업 자료의 이름. 09-21 내보낸 drive.json에 이 셋이 든 묶음 4개
    # (파일 6개)가 들어와 있었다. 「회사 자료는 개수만」(09-23) 결정과 맞추려고 더한다(강화).
    "CMKR",
    "컨택 리스트",
    "온보딩 프로그램",
)


def blocked(row: dict[str, object]) -> str:
    """떨굴 이유. 통과하면 빈 문자열."""
    if str(row["parent"]) in BLOCKED_PARENTS:
        return "고객자료폴더"
    title = str(row["title"])
    for word in BLOCKED_WORDS:
        if word in title:
            return f"이름에 「{word}」"
    return ""


def parse(lines: list[str]) -> tuple[list[dict[str, object]], list[tuple[str, str]]]:
    kept: list[dict[str, object]] = []
    dropped: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw in lines:
        line = raw.rstrip("\n")
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) != 7:
            raise SystemExit(f"열이 7개가 아닙니다 ({len(parts)}개): {line[:80]}")
        fid, title, kind, size, created, modified, parent = (p.strip() for p in parts)
        if fid in seen:  # 페이지 경계에서 같은 행이 두 번 올 수 있다
            continue
        seen.add(fid)
        row: dict[str, object] = {
            "id": fid,
            "title": title,
            "kind": kind,
            "bytes": int(size or 0),
            "created": created,
            "modified": modified,
            "parent": parent,
        }
        why = blocked(row)
        if why:
            dropped.append((fid, why))  # **이름은 남기지 않는다**
        else:
            kept.append(row)
    return kept, dropped


def main() -> int:
    kept, dropped = parse(sys.stdin.readlines())
    kept.sort(key=lambda r: r["id"])  # 재현성 — 들어온 순서에 기대지 않는다
    payload = {
        "_설명": "세션이 MCP로 읽어 내보낸 Drive 파일 메타데이터. 내용은 담지 않는다.",
        "_만든법": "tools/drive_scan_import.py < (세션이 낸 TSV)",
        "_질의": "owner = 'me' and not mimeType = folder and modifiedTime > '2026-08-21T00:00:00Z'",
        "_제외": "고객자료 폴더 id 차단 + 이름 차단 두 겹 (CLAUDE.md 고객정보 규칙)",
        "_주의": "이 파일은 손으로 고치지 않는다. 다시 내보내 통째로 갈아 끼운다.",
        "files": kept,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"담음 {len(kept)}  ·  떨굼 {len(dropped)}  →  {OUT}")
    reasons: dict[str, int] = {}
    for _, why in dropped:
        reasons[why] = reasons.get(why, 0) + 1
    for why, n in sorted(reasons.items()):
        print(f"  떨굼 사유  {why}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
