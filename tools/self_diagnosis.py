#!/usr/bin/env python3
"""주간 자기진단 보고 — 이미 있는 도구가 낸 숫자를 한 장에 모은다 (A-1 · 2026-10-08 신설).

## 왜 (운영 마스터플랜 §5 파도 1 A-1 · 로드맵 1단계 P1-b)

관문 1→2 「자기진단 보고 연속 도착 ≥ 4주」는 `ops/analysis/self_diagnosis_<YYYYMMDD>.md`가
매주 쌓이는지로 잰다(`tools/roadmap_gate.py`). 그 파일을 만드는 것이 이 도구다. 목요일 Run pipeline이
끝나면 `.github/workflows/self-diagnosis.yml`이 부르고 봇이 커밋한다.

## 원칙

- **해석하지 않는다.** 숫자와 규칙 문장만 적는다. 해석 · 「이번 주 결정 3개」는 Cowork 예약
  「주간 통합 점검」 v2 몫이다(`docs/cowork/주간점검_프롬프트_v2_초안_20261008.md`).
- **두 벌 계산 금지.** 숫자는 전부 기존 도구를 불러 얻는다:
  관문 = `roadmap_gate.measure/judge` · 결정함 처리 = `roadmap_gate.inbox_week` ·
  입력 신선도 · 경고 = `build_web_dash.build(out=None)`의 build.json 내용과 `STALE_DAYS` ·
  제안 파일 규격 = `decision_inbox.check_file` · 열쇠 = `decision_inbox.row_key`.
  여기서 새로 읽는 것은 루틴 행(loop_health.json) · 집계(run_summary.json) · 기준선(verify_floor.json)과
  시트가 받는 두 파일의 **마지막 커밋일**(git log) — 시트 「연결상태」가 GitHub API로 보는 것과 같은 값이다.
- **없는 것은 「미측정」.** 입력 파일이 없거나 못 읽으면 그 절에 「미측정 — 이유」를 적고 계속한다.
  종료코드는 결정함 제안 파일이 규격을 어겼을 때만 1이다.

## 결정함 연결

②(밀린 루틴) · ④(낡은 입력) 중 **사람이 결정해야 하는 것만** `ops/ledgers/decision_inbox_proposed_<YYYYMMDD>.csv`
행으로 낸다(source=self-diagnosis · kind=확인요청 · evidence_path는 레포에 실재하는 경로).
- 루틴은 상태 「밀림」만 — 「임박」은 아직 늦지 않았으니 보고에만 적는다.
- 입력은 「낡음」(기준일이 STALE_DAYS일 이상 전)인 **기계 산출물**만 — 사람 파일(웹의 선택 입력)은 보고에만 적는다.
같은 날 파일이 이미 있으면 덮지 않고 **없는 행만 덧붙인다**(열쇠 = proposed_on · source · kind · proposal).
낼 행이 없으면 파일을 만들지 않는다(빈 제안 파일은 --check가 NG다).

## 쓰는 법

    python3 tools/self_diagnosis.py                          # 오늘(Asia/Seoul) 보고 + 제안 행
    python3 tools/self_diagnosis.py --today 2026-10-09 --pipeline-conclusion failure
    python3 tools/self_diagnosis.py --root <임시 폴더> --dry-run   # 쓰지 않고 보고만 출력
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"

REPORT_DIR = "ops/analysis"
REPORT_NAME = "self_diagnosis_{ymd}.md"
SOURCE = "self-diagnosis"
KIND = "확인요청"
UNMEASURED = "미측정"

# 시트 「연결상태」가 감시하는 GitHub 파일 — gas/Code_v5.17_붙여넣기용.gs.txt의 GITHUB_SYNC_CONFIG.FILES 경로.
# 시트는 그 파일의 마지막 커밋일을 GitHub API로 읽는다. 여기서는 같은 값을 git log로 읽는다.
SHEET_FILES = (
    ("지표", "ops/quant/sheet_export_generated.csv"),
    ("관심종목", "ops/quant/watchlist_priceonly_export_generated.csv"),
)


def _load(name: str) -> ModuleType:
    """tools/의 기존 도구를 모듈로 읽는다 — 계산을 옮겨 적지 않으려는 것이다."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


gate = _load("roadmap_gate")
web = _load("build_web_dash")
inbox = _load("decision_inbox")
STALE_DAYS: int = web.STALE_DAYS


def _json(path: Path) -> tuple[dict | None, str]:
    if not path.is_file():
        return None, f"{path.name} 없음"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"{path.name} 못 읽음 ({type(e).__name__})"
    return (data, "") if isinstance(data, dict) else (None, f"{path.name}이 객체가 아님")


def _cell(v) -> str:
    return "—" if v is None or v == "" else str(v).replace("|", "\\|").replace("\n", " ")


def _table(head: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return out


# ── ① 관문 ──────────────────────────────────────────────────────────────────
def section_gates(root: Path, today: date) -> dict:
    m = gate.measure(root, today)
    gates = gate.judge(m)
    return {"기준일": m.get("기준일"), "관문": gates}


# ── ② 밀림 · 임박 루틴 ──────────────────────────────────────────────────────
def section_routines(root: Path) -> dict:
    data, why = _json(root / "ops/ledgers/loop_health.json")
    if data is None:
        return {"미측정": why}
    items = [r for r in data.get("루틴", []) if r.get("상태") in ("밀림", "임박")]
    return {"checked_on": data.get("checked_on"), "요약": data.get("요약", {}), "루틴": items}


# ── ③ NG 층 · 터진 층과 기준선 ───────────────────────────────────────────────
def section_layers(root: Path) -> dict:
    run, why = _json(root / "ops/quant/run_summary.json")
    if run is None:
        return {"미측정": why}
    floor, fwhy = _json(root / "ops/verify_floor.json")
    checks = []
    if floor is not None:
        for label, key, fkey, ok in (("OK", "ok", "min_ok", lambda v, f: v >= f),
                                     ("NG", "ng", "max_ng", lambda v, f: v <= f),
                                     ("터진 층", "died", "max_died", lambda v, f: v <= f)):
            v, f = run.get(key), floor.get(fkey)
            inside = None if v is None or f is None else ok(v, f)
            checks.append({"항목": label, "값": v, "기준선": f"{'≥' if fkey == 'min_ok' else '≤'} {f}",
                           "판정": UNMEASURED if inside is None else ("안" if inside else "밖")})
    return {"measured_on": run.get("measured_on"), "기준선": checks, "기준선_없음": fwhy if floor is None else "",
            "ng_layers": run.get("ng_layers") or {}, "died_layers": run.get("died_layers") or []}


# ── ④ 낡은 입력 ─────────────────────────────────────────────────────────────
def _commit_day(root: Path, rel: str) -> tuple[date | None, str]:
    try:
        out = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%cs", "--", rel],
                             capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"git 실행 실패 ({type(e).__name__})"
    if out.returncode != 0:
        return None, "git 저장소가 아님"
    s = out.stdout.strip()
    if not s:
        return None, "커밋 기록 없음"
    return date.fromisoformat(s), ""


def section_inputs(root: Path, today: date) -> dict:
    out: dict = {"stale_days": STALE_DAYS}
    try:
        meta = web.build(root, None, today)
    except Exception as e:  # noqa: BLE001 — 렌더러가 멈추는 입력이면 재지 못한 것 — 통과로 치지 않는다
        out["웹_미측정"] = f"{type(e).__name__}: {e}"
        meta = None
    if meta is not None:
        rows = []
        for group in ("inputs", "optional_inputs", "price_inputs"):  # 사람 파일은 optional_inputs뿐
            for key, i in meta[group].items():
                if group != "inputs" and not i.get("present"):
                    rows.append({"key": key, "path": i["path"], "asof": None, "age": None, "stale": None,
                                 "note": f"없음 ({i.get('why')})", "human": group == "optional_inputs"})
                    continue
                rows.append({"key": key, "path": i["path"], "asof": i.get("asof"), "age": i.get("age_days"),
                             "stale": i.get("stale"), "note": i.get("asof_from", ""),
                             "human": group == "optional_inputs"})
        out["웹"] = rows
        out["경고"] = list(meta.get("warnings", []))
    sheet = []
    for name, rel in SHEET_FILES:
        d, why = _commit_day(root, rel) if (root / rel).is_file() else (None, "파일 없음")
        age = None if d is None else (today - d).days
        sheet.append({"name": name, "path": rel, "commit": d.isoformat() if d else None, "age": age,
                      "stale": None if age is None else age >= STALE_DAYS, "note": why})
    out["연결상태"] = sheet
    return out


# ── ⑤ 결정함 ────────────────────────────────────────────────────────────────
def section_inbox(root: Path, today: date) -> dict:
    path = root / "ops/ledgers" / gate.INBOX_LOG
    week = gate.inbox_week(path, today)
    out: dict = {"주간": week}
    seen: set[str] = set()
    if path.is_file():
        try:
            seen = {inbox.row_key(r) for r in inbox._read(path)[1]}
        except (OSError, UnicodeDecodeError, csv.Error):
            seen = set()
    pending = 0
    files = inbox.proposed_files(root)
    for f in files:
        try:
            pending += sum(1 for r in inbox._read(f)[1] if inbox.row_key(r) not in seen)
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
    out["시트_미반영"] = pending if (files and week is not None) else None
    out["제안_파일"] = len(files)
    return out


# ── ⑦ 테마 「시대의 주식」 (tools/era_theme.py 산출물 그대로) ─────────────────
THEME_JSON = "ops/quant/era_theme.json"
THEME_HEAD = "「시대의 주식」"      # tools/era_theme.py PROPOSAL_HEAD와 같다(시험이 대조) — 출처는 SOURCE 그대로, 문장 머리로 가른다


def section_theme(root: Path) -> dict:
    """era_theme.json을 그대로 옮긴다 — 다시 대조하지 않는다. 없으면 미측정."""
    doc, why = _json(root / THEME_JSON)
    if doc is None or "요약" not in doc:
        return {"미측정": why or f"{THEME_JSON}에 요약이 없다"}
    return doc


def theme_proposals(root: Path, today: date, theme: dict) -> list[dict]:
    """테마 도구가 낸 제안 문장 중 **어느 날의 제안 파일에도 아직 없는 것**만 오늘 행으로 만든다.

    묶음 구성 · 불일치가 그대로면 문장도 그대로라 다시 붙지 않는다(매주 같은 것을 되묻지 않는다).
    사람이 편입을 승인해 명단이 바뀌면 문장이 달라져 새 행이 된다 — 그것이 다음 바퀴다.
    """
    if "미측정" in theme:
        return []
    asked: set[str] = set()
    for f in inbox.proposed_files(root):
        try:
            asked |= {(r.get("proposal") or "").strip() for r in inbox._read(f)[1] if (r.get("proposal") or "").startswith(THEME_HEAD)}
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
    day = today.isoformat()
    return [{"proposed_on": day, "source": SOURCE, "ticker": p.get("ticker", ""), "kind": KIND,
             "proposal": p["proposal"][: inbox.PROPOSAL_MAX], "evidence_path": p["evidence_path"]}
            for p in theme.get("제안", []) if p["proposal"][: inbox.PROPOSAL_MAX].strip() not in asked]


# ── 결정함 제안 행 ─────────────────────────────────────────────────────────
def proposals(today: date, routines: dict, inputs: dict) -> list[dict]:
    day = today.isoformat()
    rows: list[dict] = []

    def add(text: str, evidence: str) -> None:
        rows.append({"proposed_on": day, "source": SOURCE, "ticker": "", "kind": KIND,
                     "proposal": text[: inbox.PROPOSAL_MAX], "evidence_path": evidence})

    for r in routines.get("루틴", []):
        if r.get("상태") != "밀림":
            continue
        add(f"루틴 「{r.get('이름')}」({r.get('id')})이 밀림 — 마지막 실행 {r.get('마지막_실행') or '기록 없음'}"
            f" · 허용 {r.get('허용_경과일')}일. 승인이면 이번 주 손으로 돌리거나 원인을 note에, 기각이면 주기·허용일을 다시 본다",
            "ops/ledgers/loop_health.json")
    for i in inputs.get("웹", []):
        if i["stale"] and not i["human"]:  # 사람 파일의 기준일은 「수집이 멈췄다」는 뜻이 아니다 — 보고에만 적는다
            add(f"입력 {i['path']}의 기준일 {i['asof']}({i['note']})가 {i['age']}일 전 — 낡음 기준 {STALE_DAYS}일."
                " 상류 수집·파이프라인이 멈췄는지 확인. 승인이면 다음 세션이 원인을 조사한다", i["path"])
    for s in inputs.get("연결상태", []):
        if s["stale"]:
            add(f"시트가 받는 {s['name']} 파일 {s['path']}의 마지막 커밋이 {s['commit']}({s['age']}일 전) — "
                f"낡음 기준 {STALE_DAYS}일. Run pipeline 커밋이 막혔는지 확인. 승인이면 다음 세션이 원인을 조사한다", s["path"])
    return rows


def merge_proposals(path: Path, rows: list[dict]) -> int:
    """같은 날 파일이 있으면 없는 행만 덧붙인다. 덧붙인 행 수를 돌려준다. 기존 행은 순서·바이트를 건드리지 않는다."""
    return inbox.merge_proposed(path, rows)


# ── ⑥ 사람이 할 일 (규칙 문장) ─────────────────────────────────────────────
def todo(g: dict, routines: dict, layers: dict, inputs: dict, box: dict, ours: int, prop_rel: str,
         theme: dict | None = None) -> list[str]:
    out: list[str] = []
    for x in g["관문"]:
        if x.verdict in gate.BLOCKING:
            out.append(f"관문 {x.stage - 1}→{x.stage} 「{x.label}」 {x.verdict} ({x.value}, 문턱 {x.threshold})"
                       + (f" — {x.note}" if x.note else ""))
    if "미측정" in routines:
        out.append(f"② 루틴 상태 미측정 — {routines['미측정']}")
    for r in routines.get("루틴", []):
        out.append(f"루틴 「{r.get('이름')}」 {r.get('상태')} — 다음 예정 {r.get('다음_예정') or '—'}"
                   + (f" · 밀리면: {r['밀리면']}" if r.get("밀리면") else ""))
    if "미측정" in layers:
        out.append(f"③ 파이프라인 집계 미측정 — {layers['미측정']}")
    for c in layers.get("기준선", []):
        if c["판정"] == "밖":
            out.append(f"파이프라인 {c['항목']} {c['값']}이 기준선({c['기준선']}) 밖 — ops/verify_floor.json · run_summary.json의 층별 값을 본다")
    if "웹_미측정" in inputs:
        out.append(f"④ 웹 입력 신선도 미측정 — {inputs['웹_미측정']}")
    for i in inputs.get("웹", []):
        if i["stale"] and i["human"]:
            out.append(f"사람 파일 {i['path']} 기준일 {i['asof']} ({i['age']}일 전) — 갱신이 필요한지 사람이 본다")
        elif i["stale"]:
            out.append(f"입력 {i['path']} 기준일 {i['asof']} ({i['age']}일 전, 낡음 기준 {STALE_DAYS}일) — 상류 확인")
    for s in inputs.get("연결상태", []):
        if s["stale"] is None:
            out.append(f"시트 연결 {s['name']} 커밋일 미측정 — {s['note']}")
        elif s["stale"]:
            out.append(f"시트 연결 {s['name']} {s['path']} 마지막 커밋 {s['commit']} ({s['age']}일 전) — 지연")
    if inputs.get("경고"):
        out.append(f"웹 빌드 경고 {len(inputs['경고'])}건 — ④절 목록을 본다")
    wk = box.get("주간")
    if wk is None:
        out.append("⑤ 결정함 처리 현황 미측정 — 시트 「결정함」 탭을 Drive로 내보내고 backup-ledgers로 가져온다")
    elif wk["대기"]:
        out.append(f"결정함 대기 {wk['대기']}행 — 시트 「결정함」 탭에서 승인 · 기각 · 보류를 고른다")
    if box.get("시트_미반영"):
        out.append(f"시트에 아직 안 들어간 제안 {box['시트_미반영']}행 — 시트 「결정함」 탭을 새로고침한다")
    if ours:
        out.append(f"이 보고의 결정함 제안 {ours}행 — {prop_rel} (시트 「결정함」 탭에서 처리)")
    if theme is not None:
        if "미측정" in theme:
            out.append(f"⑦ 테마 「시대의 주식」 미측정 — {theme['미측정']}")
        out += list(theme.get("할일", []))
    return out


def render(today: date, conclusion: str, g: dict, routines: dict, layers: dict, inputs: dict, box: dict,
           todos: list[str], ours: int, prop_rel: str, theme: dict | None = None) -> str:
    L = [f"# 주간 자기진단 보고 {today.isoformat()}", "",
         ("> `tools/self_diagnosis.py`가 기존 도구의 숫자를 모은 결정론 보고다. **해석하지 않는다** — "
          "해석과 「이번 주 결정」은 주간 통합 점검(Cowork 예약) 몫이다. 「미측정」은 통과가 아니다."), "",
         f"- 보고일(Asia/Seoul): {today.isoformat()}",
         f"- Run pipeline 결론: {conclusion or '미상(수동 실행)'}",
         f"- 낡음 기준: {STALE_DAYS}일 (`tools/build_web_dash.py` STALE_DAYS)", ""]

    L += ["## ① 관문 (`tools/roadmap_gate.py` judge 그대로)", "",
          f"loop_health 기준일 {g['기준일'] or '알 수 없음'} · 관문 「자기진단 보고」는 이 보고를 포함해 센다.", ""]
    L += _table(["단계", "관문", "값", "문턱", "판정", "메모"],
                [[f"{x.stage - 1}→{x.stage}", x.label, x.value, x.threshold, x.verdict, x.note] for x in g["관문"]])

    L += ["", "## ② 밀림 · 임박 루틴 (`ops/ledgers/loop_health.json`)", ""]
    if "미측정" in routines:
        L.append(f"{UNMEASURED} — {routines['미측정']}")
    else:
        s = routines["요약"]
        L.append(f"checked_on {routines['checked_on'] or '—'} · " + " · ".join(f"{k} {v}" for k, v in s.items()))
        L.append("")
        if routines["루틴"]:
            L += _table(["id", "이름", "상태", "마지막 실행", "경과일", "허용", "다음 예정"],
                        [[r.get("id"), r.get("이름"), r.get("상태"), r.get("마지막_실행"), r.get("경과일"),
                          r.get("허용_경과일"), r.get("다음_예정")] for r in routines["루틴"]])
        else:
            L.append("밀림 · 임박 0")

    L += ["", "## ③ NG 층 · 터진 층 (`ops/quant/run_summary.json` · 기준선 `ops/verify_floor.json`)", ""]
    if "미측정" in layers:
        L.append(f"{UNMEASURED} — {layers['미측정']}")
    else:
        L.append(f"measured_on {layers['measured_on'] or '—'}")
        L.append("")
        if layers["기준선"]:
            L += _table(["항목", "값", "기준선", "판정"],
                        [[c["항목"], c["값"], c["기준선"], c["판정"]] for c in layers["기준선"]])
        else:
            L.append(f"기준선 {UNMEASURED} — {layers['기준선_없음']}")
        ng = layers["ng_layers"]
        L += ["", f"NG 층 {len(ng)}개 · NG {sum(ng.values())}건: "
              + (", ".join(f"{k} {v}" for k, v in sorted(ng.items())) or "없음")]
        died = layers["died_layers"]
        L.append(f"터진 층 {len(died)}개: " + (", ".join(sorted(died)) or "없음"))

    L += ["", f"## ④ 낡은 입력 (기준일이 {STALE_DAYS}일 이상 전)", "", "### 웹 대시보드 입력 (build.json과 같은 계산)", ""]
    if "웹_미측정" in inputs:
        L.append(f"{UNMEASURED} — {inputs['웹_미측정']}")
    else:
        L += _table(["입력", "경로", "기준일", "경과일", "낡음", "기준일 출처"],
                    [[i["key"] + (" (사람 파일)" if i["human"] else ""), i["path"], i["asof"], i["age"],
                      UNMEASURED if i["stale"] is None else ("낡음" if i["stale"] else "—"), i["note"]]
                     for i in inputs["웹"]])
        L += ["", f"빌드 경고 {len(inputs['경고'])}건" + (":" if inputs["경고"] else "")]
        L += [f"- {w}" for w in inputs["경고"]]
    L += ["", "### 시트 연결상태 (시트가 받는 파일의 마지막 커밋일 · git log)", ""]
    L += _table(["이름", "경로", "마지막 커밋", "경과일", "판정"],
                [[s["name"], s["path"], s["commit"], s["age"],
                  f"{UNMEASURED} ({s['note']})" if s["stale"] is None else ("지연" if s["stale"] else "정상")]
                 for s in inputs["연결상태"]])

    L += ["", "## ⑤ 결정함 (`ops/ledgers/decision_inbox.csv` · 제안 파일)", ""]
    wk = box["주간"]
    if wk is None:
        L.append(f"처리 현황 {UNMEASURED} — decision_inbox.csv가 없거나 머리글이 다르거나 행이 없다")
    else:
        L.append(f"- 대기(사람 결정 전) {wk['대기']}행")
        L.append(f"- 지난 7일({wk['구간']}) 처리 {wk['이번주']}행 · 누적 처리 {wk['처리']}"
                 + (f" · 마지막 처리 {wk['최근처리']}" if wk["최근처리"] else "")
                 + (f" · 못 읽은 행 {wk['건너뜀']}" if wk["건너뜀"] else ""))
    L.append(f"- 제안 파일 {box['제안_파일']}개 · 시트에 아직 안 들어간 제안 "
             + (UNMEASURED if box["시트_미반영"] is None else f"{box['시트_미반영']}행"))
    L.append(f"- 이 보고의 제안(source={SOURCE}) {ours}행" + (f" → `{prop_rel}`" if ours else ""))

    L += ["", "## ⑥ 사람이 할 일 (규칙 문장 — 위 표에서 기계적으로 뽑았다)", ""]
    L += [f"{n}. {t}" for n, t in enumerate(todos, 1)] or ["없음"]
    if theme is not None:
        L += ["", f"## ⑦ 테마 「시대의 주식」 (`{THEME_JSON}` · tools/era_theme.py 그대로)", ""]
        if "미측정" in theme:
            L.append(f"{UNMEASURED} — {theme['미측정']}")
        else:
            s, b = theme["요약"], theme["요약"]["상태별"]
            L.append(f"측정일 {theme.get('measured_on') or '—'} · 장표 등재 {s['등재']} · 시스템 등록 {s['시스템등록']}"
                     f"({' · '.join(f'{k} {v}' for k, v in b.items() if k != '미등록')}) · 미등록 {b.get('미등록', 0)}")
            L.append(f"이익 대조 {s['이익일치']}/{s['이익측정']} (불일치 {s['이익불일치']}) · 환원 대조 {s['환원일치']}/{s['환원측정']}"
                     f" (불일치 {s['환원불일치']}) · 티커 미확인 {s['티커미확인']} — 재지 못한 칸은 통과가 아니다")
            L.append("")
            L += _table(["장표", "묶음", "등재", "시스템 등록", "코어", "미등록"],
                        [[x["장표"], x["묶음"], x["등재"], x["시스템등록"], x["코어"], len(x["미등록"])] for x in theme.get("묶음", [])])
            hd = theme.get("사람결정") or {}
            L += ["", "이 테마 제안에 대한 사람 결정: "
                  + (UNMEASURED if hd.get("상태") != "측정" else (" · ".join(f"{k} {v}" for k, v in sorted(hd.get("집계", {}).items())) or "0건"))]
    return "\n".join(L) + "\n"


def run(root: Path, today: date, conclusion: str = "", dry_run: bool = False) -> tuple[int, str]:
    ymd = today.strftime("%Y%m%d")
    report = root / REPORT_DIR / REPORT_NAME.format(ymd=ymd)
    prop = root / "ops/ledgers" / f"decision_inbox_proposed_{ymd}.csv"
    prop_rel = prop.relative_to(root).as_posix()

    # 관문 「자기진단 보고」가 이 보고를 포함해 세도록 자리를 먼저 둔다 — 같은 날 다시 돌려도 같은 값이 나온다.
    stub = not dry_run and not report.exists()
    if stub:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text("", encoding="utf-8")
    try:
        g = section_gates(root, today)  # --dry-run이면 이 보고는 세어지지 않는다
        routines = section_routines(root)
        layers = section_layers(root)
        inputs = section_inputs(root, today)
        theme = section_theme(root)
        rows = proposals(today, routines, inputs) + theme_proposals(root, today, theme)
        added = 0  # 이번 실행이 새로 붙인 행 — 같은 날 재실행이면 0이라 보고 본문에는 쓰지 않는다
        rc = 0
        if rows and not dry_run:
            added = merge_proposals(prop, rows)
            probs = inbox.check_file(prop, root)
            if probs:
                rc = 1
                print("\n".join(["결정함 제안 파일 NG:"] + [f"   {p}" for p in probs]), file=sys.stderr)
        box = section_inbox(root, today)
        todos = todo(g, routines, layers, inputs, box, len(rows), prop_rel, theme)
        text = render(today, conclusion, g, routines, layers, inputs, box, todos, len(rows), prop_rel, theme)
    except BaseException:
        if stub:
            report.unlink(missing_ok=True)
        raise
    if not dry_run:
        report.write_text(text, encoding="utf-8", newline="\n")
    if added:
        print(f"{prop_rel}에 {added}행을 붙였다")
    return rc, text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--today", type=date.fromisoformat, help="보고일(생략하면 Asia/Seoul 오늘)")
    ap.add_argument("--pipeline-conclusion", default="", help="workflow_run의 conclusion(success · failure …)")
    ap.add_argument("--dry-run", action="store_true", help="쓰지 않고 보고를 출력만")
    a = ap.parse_args(argv)
    today = a.today or datetime.now(gate.LOCAL_TZ).date()
    rc, text = run(a.root.resolve(), today, a.pipeline_conclusion.strip(), a.dry_run)
    if a.dry_run:
        print(text)
    else:
        print(f"{REPORT_DIR}/{REPORT_NAME.format(ymd=today.strftime('%Y%m%d'))} 씀")
    return rc


if __name__ == "__main__":
    sys.exit(main())
