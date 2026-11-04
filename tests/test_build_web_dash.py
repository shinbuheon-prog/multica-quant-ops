"""`tools/build_web_dash.py`(웹 대시보드 렌더러, W1-1)를 검사한다.

★ 왜 (2026-09-30)
  웹은 「보는 곳」이라 틀린 값이나 낡은 값을 조용히 보이면 안 되고, 포지션은 애초에 올리지 않는다(설계도 §5 결정 ②).
  여기서는 입력 계약(§2-1) · 검사(§2-3) · 캐시·빌드 표시(§17 ⑨)가 코드로 지켜지는지를 본다.

  ① 자체검사 통과 · 실제 레포 입력이 계약을 통과
  ② 실제 입력의 **모든 열**이 사람 · 계산 · 수집 · 식별로 분류돼 있다 — 분류표에 없는 열은 「미분류」로 보이고 계산으로 치지 않는다
  ③ 개요 타일 숫자(data-measure)는 입력에서 따로 센 값과 같다 — 종목 수는 고유 티커
  ④ 실패: 파일 없음 · 빈 파일 · 필수 열 없음 · 기준일 없음 · 유니버스와 종목 표 티커 불일치
  ⑤ 경고: 새 열은 build.json과 개요 신선도 띠에 남는다 · 낡음은 배지만(빌드 성공)
  ⑥ kill_status 기준일은 run_summary에서 빌리고 화면에 그 사실을 밝힌다
  ⑦ build.json의 input_sha는 입력 내용만으로 — 빌드 시각 · 커밋 SHA와 따로
  ⑧ 관문 표는 입력 파일이 없으면 「미측정」
  ⑨ 산출물에 포지션 열 · 이메일 · 토큰이 없다 — 입력에 섞여 들어오면 빌드가 멈춘다
  ⑩ _headers가 페이지 · data/* · build.json을 재검증시킨다
  ⑪ (리뷰 P2) 표 정렬은 ISO 날짜를 시간순으로, 값 전체가 숫자일 때만 숫자로 비교한다 — base.html의 비교 JS를 Node로 실행
     · 우선순위 큐에도 사람 값의 나이(채점일 「n일 전 · 사람」)가 붙는다
  ⑫ (W1-4) 개요 퍼널 띠 — 등록(유니버스 ∪ 가격전용) → 분류(분모 · 미분류) → 투자대기 → 심층분석 승인(누적) → 보유 「—」
     · 숫자는 세 명단을 **따로 읽어** 센 값과 같다(리터럴 없음) · 티커는 문자열(앞자리 0)
     · 명단은 선택 입력 — 없음 · 빈 파일 · 열 부족이면 그 단계 「—」 + 경고, 빌드는 성공
     · core_watch(편입일)는 낡음 배지 없음 · 세 파일 모두 「레포 사본 기준」 · 새 탭 · 열 계약 변경 없음
"""

import csv
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "build_web_dash.py"

_spec = importlib.util.spec_from_file_location("build_web_dash", TOOL)
assert _spec and _spec.loader
bw = importlib.util.module_from_spec(_spec)
sys.modules["build_web_dash"] = bw
_spec.loader.exec_module(bw)

DAY = date(2026, 9, 30)
NOW = datetime(2026, 9, 30, 1, 2, 3, tzinfo=timezone.utc)


def read_csv(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"), newline="")))


def raw(path: Path) -> str:
    """CRLF를 그대로 읽는다 — Path.read_text는 줄바꿈을 LF로 바꾼다."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return f.read()


def measures_in(html: str) -> dict[str, int]:
    """페이지의 data-measure 값. 같은 키가 여러 번 나오면 모두 같아야 한다."""
    seen: dict[str, set[str]] = {}
    for k, v in re.findall(r'data-measure="([^"]+)"[^>]*>(\d+)<', html):
        seen.setdefault(k, set()).add(v)
    assert all(len(v) == 1 for v in seen.values()), seen
    return {k: int(next(iter(v))) for k, v in seen.items()}


@pytest.fixture
def fixture_root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    bw.make_fixture(root, DAY)
    return root


@pytest.fixture(scope="module")
def real_build(tmp_path_factory) -> tuple[Path, dict]:
    out = tmp_path_factory.mktemp("dist")
    meta = bw.build(REPO, out, DAY, NOW)
    return out, meta


# ① ──────────────────────────────────────────────────────────────────────
def test_self_test_passes():
    r = subprocess.run([sys.executable, str(TOOL), "--self-test"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "NG 0" in r.stdout


def test_real_repo_check_passes():
    r = subprocess.run([sys.executable, str(TOOL), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_real_build_writes_everything(real_build):
    out, meta = real_build
    for rel in ["index.html", "build.json", "_headers", "data/overview.json", "data/queue.json",
                "data/stocks.json", "data/ops.json"]:
        assert (out / rel).is_file(), rel
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "{{" not in html and "}}" not in html  # 템플릿 자리가 전부 채워졌다
    assert "매매 신호 아님" in html
    assert [t for t, _ in bw.TABS] == ["today", "overview", "queue", "stocks", "ops"]   # 「오늘」은 2026-10-10 사용자 지시
    assert "cdn" not in html.lower() and "<script src" not in html  # 외부 스크립트 없음


# ② ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("key", ["sheet_export", "candidates"])
def test_every_real_column_is_classified(key):
    header = next(csv.reader(io.StringIO(
        (REPO / bw.INPUTS[key]["path"]).read_text(encoding="utf-8-sig"), newline="")))
    missing = [c for c in header if bw.column_kind(c) == bw.UNCLASSIFIED]
    assert missing == [], f"COLUMN_KIND에 근거와 함께 넣어야 할 열: {missing}"


def test_every_classification_has_a_reason():
    kinds = {bw.HUMAN, bw.CALC, bw.COLLECT, bw.IDENT}
    for col, (kind, why) in bw.COLUMN_KIND.items():
        assert kind in kinds, col
        assert why.strip(), f"{col}: 분류 근거가 비었다"


def test_human_columns_are_human():
    # 사람이 매긴 값과 사람 값을 조합한 파생을 헷갈리지 않는다
    for c in ["판정", "투자점수", "채점일", "목표주가", "논지", "킬기준", "코어상태"]:
        assert bw.column_kind(c) == bw.HUMAN, c
    for c in ["매력도", "건전성v2", "건전성v2등급", "킬상태", "태그"]:
        assert bw.column_kind(c) == bw.CALC, c


def test_unknown_column_shows_as_unclassified_not_calc(fixture_root, tmp_path):
    p = fixture_root / bw.INPUTS["sheet_export"]["path"]
    rows = list(csv.reader(io.StringIO(p.read_text(encoding="utf-8-sig"), newline="")))
    rows[0].append("수수께끼열")
    for r in rows[1:]:
        r.append("?")
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows(rows)
    p.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")

    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    th = re.search(r'<th class="([^"]*)" data-col="수수께끼열"[^>]*>(.*?)</th>', html, re.S)
    assert th, "새 열이 종목 표에 없다"
    assert "k-unclassified" in th.group(1) and "미분류" in th.group(2)
    assert "k-calc" not in th.group(1)
    assert "미분류 열 1개" in html
    stocks = json.loads((tmp_path / "d" / "data" / "stocks.json").read_text(encoding="utf-8"))
    assert stocks["columns"]["수수께끼열"] == "미분류"


# ③ ──────────────────────────────────────────────────────────────────────
def test_overview_measures_match_inputs(real_build):
    out, meta = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    shown = measures_in(html)

    q = REPO / "ops" / "quant"
    uni = {r["ticker"] for r in read_csv(q / "universe_generated.csv")}
    cand = read_csv(q / "candidates.csv")
    kill = read_csv(q / "kill_status.csv")
    health = read_csv(q / "health_generated.csv")
    rs = json.loads((q / "run_summary.json").read_text(encoding="utf-8"))
    lh = json.loads((REPO / "ops" / "ledgers" / "loop_health.json").read_text(encoding="utf-8"))
    ch = read_csv(REPO / "ops" / "signals" / "local_change_events.csv")

    expect = {"universe.n": len(uni), "queue.n": len({r["티커"] for r in cand}),
              "kill.fired": len({r["ticker"] for r in kill if r["status"] == "발동"}),
              "routine.n": len(lh["루틴"])}
    for axis in ["조정", "저평가", "추세"]:
        expect[f"queue.tag.{axis}"] = len({r["티커"] for r in cand if axis in r["태그"]})
    expect["queue.tag.기타"] = len({r["티커"] for r in cand
                                  if not any(a in r["태그"] for a in ["조정", "저평가", "추세"])})
    for st, n in Counter(r["status"] for r in kill).items():
        expect[f"kill.status.{st}"] = n
    for g, n in Counter((r["grade_v2"] or "없음") for r in health if r["ticker"] in uni).items():
        expect[f"health.grade.{g}"] = n
    for k in ("ok", "ng", "died", "ran", "skipped", "steps"):
        expect[f"pipeline.{k}"] = rs[k]
    for st, n in Counter(r["상태"] for r in lh["루틴"]).items():
        expect[f"routine.{st}"] = n
    last = max(r["run_date"] for r in ch)
    expect["changes.latest"] = sum(1 for r in ch if r["run_date"] == last)

    for k, v in expect.items():
        assert shown.get(k) == v, f"{k}: 화면 {shown.get(k)} · 입력 {v}"
    assert set(shown) <= set(meta["measures"]), "화면에 계산표에 없는 숫자가 있다"
    assert meta["universe_n"] == len(uni)


def _queue_tag_stats(rows: list[dict]) -> tuple[int, int]:
    """(고유 종목 수, 태그별 종목 수의 합) — 원본 행에서 다시 센다."""
    axes = ["조정", "저평가", "추세"]
    unique = {r["티커"] for r in rows}
    total = sum(len({r["티커"] for r in rows if a in r["태그"]}) for a in axes)
    total += len({r["티커"] for r in rows if not any(a in r["태그"] for a in axes)})
    return len(unique), total


def test_투자대기_태그_합이_고유_종목보다_크면_중복_문구가_붙는다(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    unique, total = _queue_tag_stats(read_csv(REPO / "ops" / "quant" / "candidates.csv"))
    # 43은 고유 종목 수(행 수와도 같다) — 태그는 종목마다 세므로 여러 태그에 속한 종목이 합을 부풀린다
    assert measures_in(html)["queue.n"] == unique
    note_count = html.count(f"({bw.TAG_OVERLAP_NOTE})")
    if total > unique:
        assert note_count == 2, "개요 타일과 퍼널 두 곳 모두에 문구가 있어야 한다"
    else:
        assert note_count == 0, "중복이 없는데 문구가 붙었다"


def test_투자대기_중복_문구는_태그_중복이_있을_때만(fixture_root, tmp_path):
    # 기본 픽스처: AAA가 「조정 · 추세」 → 태그 합 4 > 고유 3 → 문구가 있다
    bw.build(fixture_root, tmp_path / "a", DAY, NOW)
    html = (tmp_path / "a" / "index.html").read_text(encoding="utf-8")
    cand = read_csv(fixture_root / bw.INPUTS["candidates"]["path"])
    unique, total = _queue_tag_stats(cand)
    assert total > unique and html.count(f"({bw.TAG_OVERLAP_NOTE})") == 2
    # 중복을 없애면(AAA를 「조정」 하나로) 문구도 사라진다
    p = fixture_root / bw.INPUTS["candidates"]["path"]
    p.write_text(raw(p).replace("조정 · 추세", "조정"), encoding="utf-8-sig", newline="")
    unique, total = _queue_tag_stats(read_csv(p))
    assert total == unique
    bw.build(fixture_root, tmp_path / "b", DAY, NOW)
    html = (tmp_path / "b" / "index.html").read_text(encoding="utf-8")
    assert bw.TAG_OVERLAP_NOTE not in html


def test_universe_counts_unique_tickers(fixture_root):
    u = fixture_root / bw.INPUTS["universe"]["path"]
    text = raw(u)
    first_row = text.split("\r\n")[1]
    u.write_text(text + first_row + "\r\n", encoding="utf-8-sig", newline="")
    meta = bw.build(fixture_root, None, DAY)
    assert meta["universe_n"] == 3
    assert meta["inputs"]["universe"]["rows"] == 4


# ④ ──────────────────────────────────────────────────────────────────────
def _fails(root: Path) -> str:
    with pytest.raises(bw.BuildError) as e:
        bw.build(root, None, DAY)
    return str(e.value)


def test_missing_file_fails(fixture_root):
    (fixture_root / bw.INPUTS["candidates"]["path"]).unlink()
    assert "입력 파일이 없다" in _fails(fixture_root)


def test_empty_file_fails(fixture_root):
    (fixture_root / bw.INPUTS["kill_status"]["path"]).write_bytes(b"")
    assert "빈 파일" in _fails(fixture_root)


def test_header_only_fails(fixture_root):
    p = fixture_root / bw.INPUTS["changes"]["path"]
    p.write_text("run_date,ticker,event\r\n", encoding="utf-8-sig", newline="")
    assert "데이터 행이 없다" in _fails(fixture_root)


def test_missing_required_column_fails(fixture_root):
    p = fixture_root / bw.INPUTS["candidates"]["path"]
    p.write_text(p.read_text(encoding="utf-8-sig").replace("태그", "tag", 1), encoding="utf-8-sig", newline="")
    assert "필수 열" in _fails(fixture_root)


def test_missing_json_key_fails(fixture_root):
    p = fixture_root / bw.INPUTS["run_summary"]["path"]
    d = json.loads(p.read_text(encoding="utf-8"))
    del d["measured_on"]
    p.write_text(json.dumps(d), encoding="utf-8")
    assert "필수 열" in _fails(fixture_root)


def test_missing_date_fails(fixture_root):
    p = fixture_root / bw.INPUTS["sheet_export"]["path"]
    rows = read_csv(p)
    header = list(rows[0])
    for r in rows:
        r["가격일"] = ""
    buf = io.StringIO()
    w = csv.DictWriter(buf, header, lineterminator="\r\n")
    w.writeheader()
    w.writerows(rows)
    p.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")
    assert "기준일" in _fails(fixture_root)


def test_universe_mismatch_fails(fixture_root):
    p = fixture_root / bw.INPUTS["universe"]["path"]
    p.write_text(p.read_text(encoding="utf-8-sig") + "ZZZ,Z,infra,active,2026-09-30\r\n",
                 encoding="utf-8-sig", newline="")
    msg = _fails(fixture_root)
    assert "고유 티커가 다르다" in msg and "ZZZ" in msg


def test_no_hardcoded_ticker_counts():
    src = TOOL.read_text(encoding="utf-8")
    for n in ("69", "85", "16"):
        assert not re.search(rf"==\s*{n}\b", src), f"하드코딩된 종목 수 {n}"


# ⑤ ──────────────────────────────────────────────────────────────────────
def test_new_column_is_warning_in_build_json_and_band(fixture_root, tmp_path):
    p = fixture_root / bw.INPUTS["kill_status"]["path"]
    lines = raw(p).split("\r\n")
    lines = [lines[0] + ",new_metric"] + [ln + ",1" for ln in lines[1:] if ln]
    p.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8-sig", newline="")
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    assert meta["inputs"]["kill_status"]["new_cols"] == ["new_metric"]
    assert any("새 열" in w and "kill_status" in w for w in meta["warnings"])
    saved = json.loads((tmp_path / "d" / "build.json").read_text(encoding="utf-8"))
    assert saved["warnings"] == meta["warnings"]
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    band = html.split("결정 요약")[0]
    assert "새 열" in band and "kill_status" in band


def test_known_columns_are_not_new(real_build):
    _, meta = real_build
    assert all(i["new_cols"] == [] for i in meta["inputs"].values()), \
        {k: i["new_cols"] for k, i in meta["inputs"].items() if i["new_cols"]}


def test_stale_is_badge_not_failure(fixture_root, tmp_path):
    later = date.fromordinal(DAY.toordinal() + bw.STALE_DAYS)
    meta = bw.build(fixture_root, tmp_path / "d", later, NOW)
    assert all(i["stale"] for i in meta["inputs"].values())
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert html.count('class="badge stale"') >= len(bw.INPUTS)
    fresh = bw.build(fixture_root, None, date.fromordinal(later.toordinal() - 1))
    assert not any(i["stale"] for i in fresh["inputs"].values())


def test_missing_health_ticker_is_listed(fixture_root, tmp_path):
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    assert any("CCC" in w for w in meta["warnings"])
    assert "CCC" in (tmp_path / "d" / "index.html").read_text(encoding="utf-8")


# ⑥ ──────────────────────────────────────────────────────────────────────
def test_kill_date_is_borrowed_and_said(real_build):
    out, meta = real_build
    rs = json.loads((REPO / "ops" / "quant" / "run_summary.json").read_text(encoding="utf-8"))
    assert meta["inputs"]["kill_status"]["asof"] == rs["measured_on"]
    html = (out / "index.html").read_text(encoding="utf-8")
    li = re.search(r'<li class="fresh[^"]*" data-input="kill_status">(.*?)</li>', html, re.S).group(1)
    assert "(run_summary 기준 · 돌았는지의 날짜이며 기준선 통과 아님)" in li


# ⑦ ──────────────────────────────────────────────────────────────────────
def test_input_sha_depends_on_inputs_only(fixture_root, tmp_path):
    a = bw.build(fixture_root, tmp_path / "a", DAY, NOW)
    b = bw.build(fixture_root, tmp_path / "b", date(2027, 1, 1), datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert a["input_sha"] == b["input_sha"]
    assert a["built_at"] != b["built_at"]
    assert {"built_at", "git_sha", "input_sha"} <= set(a)

    p = fixture_root / bw.INPUTS["changes"]["path"]
    p.write_text(p.read_text(encoding="utf-8-sig") + "2026-09-30,BBB,하나 더\r\n",
                 encoding="utf-8-sig", newline="")
    c = bw.build(fixture_root, None, DAY)
    assert c["input_sha"] != a["input_sha"]


def test_build_json_shows_on_page(real_build):
    out, meta = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    assert meta["built_at"] in html
    assert meta["input_sha"][:12] in html
    if meta["git_sha"]:
        assert meta["git_sha"][:12] in html


# ⑧ ──────────────────────────────────────────────────────────────────────
def test_gate_unmeasured_without_inputs(fixture_root, tmp_path):
    # 합성 입력에는 assets.jsonl · routines.json · manual_time_log.csv가 없다
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    gates = json.loads((tmp_path / "d" / "data" / "overview.json").read_text(encoding="utf-8"))["gates"]
    by = {g["label"]: g["verdict"] for g in gates}
    assert by["의미 빈칸 자산"] == "미측정"
    assert by["증거 없음 · 사유 미기재"] == "미측정"
    assert by["주간 손작업 시간(기계적)"] == "미측정"
    assert by["밀림 · 임박 루틴"] == "통과"  # loop_health는 있다


# ⑨ ──────────────────────────────────────────────────────────────────────
def test_no_position_columns_in_real_output(real_build):
    out, _ = real_build
    outputs = {str(p.relative_to(out)): p.read_text(encoding="utf-8") for p in out.rglob("*") if p.is_file()}
    assert bw.forbidden_findings(outputs) == []
    bad = {c.lower() for c in bw.FORBIDDEN_COLUMNS}
    for rel, text in outputs.items():
        if rel.endswith(".json"):
            keys = bw._json_keys(json.loads(text), set())
            assert not {k.lower() for k in keys} & bad, rel
    html = outputs["index.html"]
    cols = set(re.findall(r'data-col="([^"]*)"', html))
    assert not {c.lower() for c in cols} & bad


def test_position_column_in_input_stops_build(fixture_root):
    p = fixture_root / bw.INPUTS["sheet_export"]["path"]
    lines = raw(p).split("\r\n")
    lines = [lines[0] + ",보유수량"] + [ln + ",10" for ln in lines[1:] if ln]
    p.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8-sig", newline="")
    with pytest.raises(bw.BuildError, match="보유수량"):
        bw.build(fixture_root, fixture_root / "dist", DAY, NOW)
    assert not (fixture_root / "dist").exists()


def test_email_in_input_stops_build(fixture_root):
    p = fixture_root / bw.INPUTS["changes"]["path"]
    p.write_text(p.read_text(encoding="utf-8-sig") + "2026-09-30,AAA,someone@example.com 메모\r\n",
                 encoding="utf-8-sig", newline="")
    with pytest.raises(bw.BuildError, match="이메일"):
        bw.build(fixture_root, fixture_root / "dist", DAY, NOW)


def test_positions_file_is_not_an_input():
    for spec in bw.INPUTS.values():
        assert "position" not in spec["path"].lower()
    src = TOOL.read_text(encoding="utf-8")
    assert "positions_export.csv" not in src


# ⑩ ──────────────────────────────────────────────────────────────────────
def test_headers_revalidate_data(real_build):
    out, _ = real_build
    text = (out / "_headers").read_text(encoding="utf-8")
    blocks = {}
    cur = None
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if not line.startswith(" "):
            cur = line.strip()
            blocks[cur] = []
        else:
            blocks[cur].append(line.strip())
    for path in ["/", "/index.html", "/build.json", "/data/*"]:
        assert "Cache-Control: no-cache" in blocks.get(path, []), path


def test_dist_is_gitignored():
    r = subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", "web/dist/index.html"])
    assert r.returncode == 0, "web/dist/는 커밋하지 않는다(.gitignore)"


# ⑪ 리뷰 P2 (2026-09-30) ─────────────────────────────────────────────────
def _sort_js() -> str:
    text = (REPO / "web" / "templates" / "base.html").read_text(encoding="utf-8")
    m = re.search(r"// <sort-key>(.*?)// </sort-key>", text, re.S)
    assert m, "base.html에 정렬 비교 구간 표식이 없다"
    return m.group(1)


def _js_sort(values: list[str], direction: int = 1) -> list[str]:
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 정렬 비교 JS를 실행할 수 없다")
    script = _sort_js() + (
        f"\nvar vs = {json.dumps(values, ensure_ascii=False)};"
        f"\nvs.sort(function (a, b) {{ return cmpVals(a, b, {direction}); }});"
        "\nprocess.stdout.write(JSON.stringify(vs));")
    r = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_sort_iso_dates_chronologically():
    dates = ["2026-09-25", "2026-08-28", "2026-09-05", "", "2025-12-31"]
    assert _js_sort(dates) == ["2025-12-31", "2026-08-28", "2026-09-05", "2026-09-25", ""]
    assert _js_sort(dates, -1) == ["2026-09-25", "2026-09-05", "2026-08-28", "2025-12-31", ""]


def test_sort_dates_with_age_suffix():
    # 채점일 칸의 data-v는 날짜 원문이다 — 뒤에 글이 붙어도 날짜 앞부분으로 시간순
    vals = ["2026-09-05 x", "2026-06-30 y", "2026-09-01 z"]
    assert _js_sort(vals) == ["2026-06-30 y", "2026-09-01 z", "2026-09-05 x"]


def test_sort_numbers_only_when_whole_value_is_numeric():
    assert _js_sort(["10", "9", "-1.5", "1,200", "$35.27", "8.9%"]) == \
        ["-1.5", "8.9%", "9", "10", "$35.27", "1,200"]
    # 숫자로 시작하지만 숫자 형식이 아닌 값은 숫자로 읽지 않는다(날짜가 2026이 되던 경로)
    node_check = _sort_js() + "\nprocess.stdout.write(JSON.stringify([num('2026-09-25'), num('3/8 · 논지'), num('12.5')]));"
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    r = subprocess.run([node, "-e", node_check], capture_output=True, text=True, timeout=30)
    assert json.loads(r.stdout) == [None, None, 12.5]


def test_queue_shows_human_value_age(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    queue = html.split('id="panel-queue"')[1].split('id="panel-stocks"')[0]
    th = re.search(r'<th class="([^"]*)" data-col="채점일"', queue)
    assert th and "k-human" in th.group(1), "큐에 채점일(사람) 열이 없다"

    scored = {r["티커"]: r["채점일"] for r in read_csv(REPO / "ops" / "quant" / "sheet_export_generated.csv")}
    cand = read_csv(REPO / "ops" / "quant" / "candidates.csv")
    col = bw.QUEUE_COLS.index("채점일")
    rows = re.findall(r"<tr data-market[^>]*>(.*?)</tr>", queue, re.S)
    assert len(rows) == len(cand)
    checked = 0
    for r, tr in zip(cand, rows):
        cell = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)[col]
        d = scored.get(r["티커"], "")
        if d:
            age = (DAY - date.fromisoformat(d)).days
            assert f"{d} <span class=\"age\">{age}일 전 · 사람</span>" in cell, r["티커"]
            checked += 1
        else:
            assert cell == "—", r["티커"]
    assert checked > 0

    snap = json.loads((out / "data" / "queue.json").read_text(encoding="utf-8"))
    assert snap["columns"]["채점일"] == "사람"
    assert [x["채점일"] for x in snap["rows"]] == [scored.get(r["티커"], "") for r in cand]


# ⑫ 퍼널 띠 (W1-4) ────────────────────────────────────────────────────────
OPT_KEYS = ["core_watch", "priceonly", "deep_index"]


def read_tickers(root: Path, key: str) -> set[str]:
    """렌더러를 거치지 않고 csv를 직접 읽어 센다 — 화면 숫자와 맞대는 정답지."""
    return {r["ticker"].strip() for r in read_csv(root / bw.OPTIONAL_INPUTS[key]["path"]) if r["ticker"].strip()}


CORE_DEF = {"편입", "보유"}      # s9ac_core_screen.py의 CORE_STATUS — 아래 시험이 그 파일에서 읽어 맞댄다


def core_status_by_ticker(root: Path) -> dict[str, str]:
    """core_watch.csv를 직접 읽은 티커 → status(빈 값은 「미기재」). 겹치면 마지막 행이 이긴다."""
    out: dict[str, str] = {}
    for r in read_csv(root / bw.OPTIONAL_INPUTS["core_watch"]["path"]):
        if r["ticker"].strip():
            out[r["ticker"].strip()] = r["status"].strip() or "미기재"
    return out


def funnel_expect(root: Path) -> dict[str, int]:
    uni = {r["ticker"] for r in read_csv(root / bw.INPUTS["universe"]["path"])}
    st = core_status_by_ticker(root)
    core = {t for t, v in st.items() if v in CORE_DEF}
    po, deep = read_tickers(root, "priceonly"), read_tickers(root, "deep_index")
    reg = uni | po
    cls = (core | po) & reg
    out = {"funnel.universe": len(uni), "funnel.core": len(core), "funnel.core.excluded": len(st) - len(core),
           "funnel.priceonly": len(po), "funnel.approved": len(deep), "funnel.registered": len(reg),
           "funnel.classified": len(cls), "funnel.unclassified": len(reg - cls)}
    for v, n in Counter(st.values()).items():
        out[f"funnel.core.status.{v}"] = n
    return out


def funnel_html(html: str) -> str:
    return re.search(r'<ol class="funnel".*?</ol>', html, re.S).group(0)


def stage_html(html: str, stage: str) -> str:
    return re.search(rf'<li class="stage" data-stage="{stage}">.*?(?=<li class="stage"|</ol>)', funnel_html(html), re.S).group(0)


def test_funnel_measures_match_separately_read_inputs_real(real_build):
    out, meta = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    shown = measures_in(html)
    expect = funnel_expect(REPO)
    for k, v in expect.items():
        assert shown.get(k) == v, f"{k}: 화면 {shown.get(k)} · 입력 {v}"
        assert meta["measures"][k] == v
    assert shown["queue.n"] == len({r["티커"] for r in read_csv(REPO / bw.INPUTS["candidates"]["path"])})
    assert not [w for w in meta["warnings"] if "선택 입력" in w], meta["warnings"]


def test_funnel_measures_match_fixture(fixture_root, tmp_path):
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    shown = measures_in(html)
    for k, v in funnel_expect(fixture_root).items():
        assert shown[k] == v == meta["measures"][k], k
    # 분류의 분모와 미분류가 같이 보인다: 「분류 a / N · 미분류 b」
    s2 = stage_html(html, "classified")
    assert re.search(r"분류.*?funnel\.classified.*?/.*?funnel\.registered.*?미분류.*?funnel\.unclassified", s2, re.S)
    assert shown["funnel.classified"] + shown["funnel.unclassified"] == shown["funnel.registered"]


def test_leading_zero_tickers_survive(fixture_root, tmp_path):
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert "<code>0056</code>" in stage_html(html, "classified")
    assert "<code>0056</code>" in stage_html(html, "approved")
    assert "<code>56</code>" not in html
    bw.build(REPO, tmp_path / "real", DAY, NOW)
    real_html = (tmp_path / "real" / "index.html").read_text(encoding="utf-8")
    lead0 = [t for t in read_tickers(REPO, "priceonly") if t.startswith("0")]
    assert lead0 and all(f"<code>{t}</code>" in stage_html(real_html, "classified") for t in lead0)


def test_details_lists_hold_ticker_and_name(fixture_root, tmp_path):
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert "<li><code>0056</code> 원타 고배당</li>" in stage_html(html, "classified")
    # 심층분석 승인은 종목 표에 없는 종목(0056)도 이름을 가격전용에서 얻는다
    s4 = stage_html(html, "approved")
    assert "<details" in s4 and "<li><code>0056</code> 원타 고배당</li>" in s4
    assert "<li><code>AAA</code> AAA Inc</li>" in s4


def test_clicks_go_to_existing_tables_only(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    assert 'data-goto="stocks" data-target="stocks-table"' in stage_html(html, "registered")
    assert 'data-goto="stocks" data-target="stocks-table"' in stage_html(html, "classified")   # 코어
    assert 'data-goto="queue" data-target="queue-table"' in stage_html(html, "queue")
    for stage in ("approved", "held"):
        assert "data-goto" not in stage_html(html, stage)
    for tab, target in (("stocks", "stocks-table"), ("queue", "queue-table")):
        assert f'id="{target}"' in html and f'data-tab="{tab}"' in html
    assert [k for k, _ in bw.TABS] == ["today", "overview", "queue", "stocks", "ops"]   # 그 밖의 새 탭 없음(「오늘」은 2026-10-10 사용자 지시)


@pytest.mark.parametrize("key", OPT_KEYS)
@pytest.mark.parametrize("mode", ["missing", "empty", "header_only", "col_missing"])
def test_optional_input_unreadable_is_dash_and_warning_not_failure(fixture_root, tmp_path, key, mode):
    spec = bw.OPTIONAL_INPUTS[key]
    p = fixture_root / spec["path"]
    if mode == "missing":
        p.unlink()
    elif mode == "empty":
        p.write_bytes(b"")
    elif mode == "header_only":
        p.write_text(raw(p).split("\r\n")[0] + "\r\n", encoding="utf-8-sig", newline="")
    else:
        p.write_text(raw(p).replace(spec["cols"][0], "renamed", 1), encoding="utf-8-sig", newline="")
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)                       # 실패하지 않는다
    assert any(spec["path"] in w and "선택 입력" in w for w in meta["warnings"]), meta["warnings"]
    assert meta["optional_inputs"][key]["present"] is False
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    shown = measures_in(html)
    own = {"core_watch": ["funnel.core"], "priceonly": ["funnel.priceonly", "funnel.registered"],
           "deep_index": ["funnel.approved"]}[key]
    for k in own:
        assert k not in shown and k not in meta["measures"], f"{k}는 0이 아니라 없어야 한다"
    if key != "deep_index":
        assert "funnel.classified" not in shown and "funnel.unclassified" not in shown
    if key == "core_watch":   # 상태 분포 · 빠진 명단 키도 함께 없다(0이 아니다)
        assert not [k for k in meta["measures"] if k.startswith("funnel.core")]
        assert "f-dist" not in funnel_html(html) and "분류에서 빠진 코어" not in funnel_html(html)
    assert f'<code>{spec["path"]}</code> · <span class="f-miss">입력 없음</span>' in funnel_html(html)
    assert "—" in funnel_html(html)
    assert (tmp_path / "d" / "index.html").is_file()


def test_registered_falls_back_to_universe_when_priceonly_missing(fixture_root, tmp_path):
    (fixture_root / bw.OPTIONAL_INPUTS["priceonly"]["path"]).unlink()
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    s1 = stage_html(html, "registered")
    assert 'data-measure="universe.n"' in s1 and "funnel.registered" not in s1
    assert "가격전용 사본 없음" in s1
    assert meta["measures"]["universe.n"] == len({r["ticker"] for r in read_csv(fixture_root / bw.INPUTS["universe"]["path"])})


def test_held_is_always_dash_and_no_position_reading(fixture_root, tmp_path, real_build):
    for out in (real_build[0], None):
        if out is None:
            bw.build(fixture_root, tmp_path / "d", DAY, NOW)
            out = tmp_path / "d"
        html = (out / "index.html").read_text(encoding="utf-8")
        s5 = stage_html(html, "held")
        assert '<b class="f-num f-na">—</b>' in s5 and "data-measure" not in s5
        # 「보유」 단계의 숫자는 없다. (코어 status 값 「보유」의 분포 키 funnel.core.status.보유는 별개다)
        assert not any("held" in k or k.startswith(("funnel.보유", "보유")) for k in measures_in(html))
    assert all("position" not in sp["path"] and "포지션" not in sp["path"] for sp in bw.OPTIONAL_INPUTS.values())


def test_core_since_has_no_stale_badge_but_others_do(fixture_root, tmp_path):
    later = date.fromordinal(DAY.toordinal() + bw.STALE_DAYS * 3)
    meta = bw.build(fixture_root, tmp_path / "d", later, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    core_line = re.search(r'<div class="f-src"><code>[^<]*core_watch[^<]*</code>.*?</div>', stage_html(html, "classified")).group(0)
    assert "마지막 편입일" in core_line and "낡음" not in core_line
    assert meta["optional_inputs"]["core_watch"]["stale"] is None
    po_line = re.search(r'<div class="f-src"><code>[^<]*priceonly[^<]*</code>.*?</div>', stage_html(html, "classified")).group(0)
    assert "가격일" in po_line and "낡음" in po_line and meta["optional_inputs"]["priceonly"]["stale"] is True
    deep_line = re.search(r'<div class="f-src">.*?</div>', stage_html(html, "approved")).group(0)
    assert "마지막 분석일" in deep_line and "낡음" in deep_line and meta["optional_inputs"]["deep_index"]["stale"] is True


def test_every_optional_source_line_says_repo_copy(real_build):
    out, meta = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    for spec in bw.OPTIONAL_INPUTS.values():
        lines = [ln for ln in re.findall(r'<div class="f-src">.*?</div>', funnel_html(html)) if spec["path"] in ln]
        assert lines and all(bw.COPY_NOTE in ln for ln in lines), spec["path"]
    for k in OPT_KEYS:
        assert meta["optional_inputs"][k]["note"] == bw.COPY_NOTE


def test_real_optional_inputs_have_no_new_columns(real_build):
    _, meta = real_build
    assert all(i["new_cols"] == [] for i in meta["optional_inputs"].values() if i["present"])


def test_input_sha_covers_optional_inputs(fixture_root):
    base = bw.build(fixture_root, None, DAY)["input_sha"]
    for key in OPT_KEYS:
        p = fixture_root / bw.OPTIONAL_INPUTS[key]["path"]
        orig = p.read_bytes()
        p.write_bytes(orig + b"ZZZ9,x,2026-09-30\r\n" if key != "core_watch" else orig + b"ZZZ9,\xed\x8e\xb8\xec\x9e\x85,2026-09-30,\r\n")
        assert bw.build(fixture_root, None, DAY)["input_sha"] != base, key
        p.write_bytes(orig)
        assert bw.build(fixture_root, None, DAY)["input_sha"] == base
        p.unlink()
        assert bw.build(fixture_root, None, DAY)["input_sha"] != base, f"{key} 삭제"
        p.write_bytes(orig)


def test_core_outside_registry_is_warned_and_not_classified(fixture_root):
    p = fixture_root / bw.OPTIONAL_INPUTS["core_watch"]["path"]
    p.write_bytes(p.read_bytes() + "ZZZ9,편입,2026-09-30,\r\n".encode())
    meta = bw.build(fixture_root, None, DAY)
    m = meta["measures"]
    assert any("ZZZ9" in w and "코어" in w and "분류에서는 뺀다" in w for w in meta["warnings"])
    assert m["funnel.classified"] + m["funnel.unclassified"] == m["funnel.registered"]
    assert m["funnel.core"] == funnel_expect(fixture_root)["funnel.core"]         # 코어 수에는 든다(편입·보유)


def test_approved_is_cumulative_no_registry_intersection(fixture_root, tmp_path):
    """승인은 누적 — 등록 밖 티커도 수에 들고 목록에 보이며, 「뺀다」는 경고는 나오지 않는다(리뷰 P2)."""
    p = fixture_root / bw.OPTIONAL_INPUTS["deep_index"]["path"]
    p.write_bytes(p.read_bytes() + "ZZZ9,2026-09-30,1.0\r\n".encode())
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    assert meta["measures"]["funnel.approved"] == len(read_tickers(fixture_root, "deep_index"))
    assert not any("ZZZ9" in w for w in meta["warnings"]), meta["warnings"]
    assert "<code>ZZZ9</code>" in stage_html((tmp_path / "d" / "index.html").read_text(encoding="utf-8"), "approved")


@pytest.mark.parametrize("key", OPT_KEYS)
def test_optional_cp949_is_read_with_warning(fixture_root, tmp_path, key):
    """Excel이 CP949로 저장한 사람 파일 — 빌드가 죽지 않고 읽되 경고한다(리뷰 P1)."""
    spec = bw.OPTIONAL_INPUTS[key]
    p = fixture_root / spec["path"]
    extra_row = {"core_watch": "KOR1,편입,2026-09-30,한글메모\r\n", "priceonly": "KOR1,가나다,라마바,2026-09-30\r\n",
                 "deep_index": "KOR1,2026-09-30,중립\r\n"}[key]
    p.write_bytes((raw(p) + extra_row).encode("cp949"))
    with pytest.raises(UnicodeDecodeError):
        p.read_bytes().decode("utf-8")
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    assert meta["optional_inputs"][key]["present"] is True
    assert any(spec["path"] in w and "cp949" in w for w in meta["warnings"]), meta["warnings"]
    own = {"core_watch": "funnel.core", "priceonly": "funnel.priceonly", "deep_index": "funnel.approved"}[key]
    assert own in meta["measures"] and meta["measures"][own] >= 2


@pytest.mark.parametrize("key", OPT_KEYS)
def test_optional_undecodable_bytes_are_dash_and_warning(fixture_root, tmp_path, key):
    spec = bw.OPTIONAL_INPUTS[key]
    (fixture_root / spec["path"]).write_bytes(b"ticker,x\r\n\x81\x20,1\r\n")     # UTF-8도 CP949도 아니다
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    assert meta["optional_inputs"][key]["present"] is False
    assert any(spec["path"] in w and "CP949" in w for w in meta["warnings"]), meta["warnings"]


def test_required_inputs_stay_utf8_only(fixture_root):
    """CP949 허용은 사람 소유 선택 입력만 — 기계 산출물이 깨지면 조용히 넘기지 않는다."""
    (fixture_root / bw.INPUTS["universe"]["path"]).write_bytes("ticker,name\r\n한,글\r\n".encode("cp949"))
    with pytest.raises(bw.BuildError, match="UTF-8이 아니다"):
        bw.build(fixture_root, None, DAY)


def test_no_hardcoded_funnel_numbers_in_renderer():
    src = TOOL.read_text(encoding="utf-8")
    body = src.split("def render_funnel")[1].split("def render_overview")[0]
    assert not re.search(r"(?<![\w.#-])\d{2,}(?![\w.%-])", re.sub(r"px|#[0-9a-f]{3,6}", "", body)), "퍼널 렌더러에 숫자 리터럴"


# ⑫-b 코어 = 편입·보유 (PR #54 리뷰, 2026-09-30) ─────────────────────────────
def test_core_definition_matches_s9ac_core_screen():
    """렌더러의 코어 정의가 코어 워크플로의 CORE_STATUS와 같다 — 한쪽만 바뀌면 화면 숫자가 어긋난다."""
    src = (REPO / "fundamentals_pipeline" / "s9ac_core_screen.py").read_text(encoding="utf-8")
    mo = re.search(r"CORE_STATUS\s*=\s*\{([^}]*)\}", src)
    assert mo, "s9ac_core_screen.py에서 CORE_STATUS를 못 찾았다"
    assert set(re.findall(r"'([^']+)'", mo.group(1))) == set(bw.CORE_STATUS) == CORE_DEF


def test_core_counts_only_active_status_real(real_build):
    out, meta = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    shown = measures_in(html)
    rows = read_csv(REPO / bw.OPTIONAL_INPUTS["core_watch"]["path"])
    st = core_status_by_ticker(REPO)
    core = {t for t, v in st.items() if v in CORE_DEF}
    assert len(core) < len({r["ticker"] for r in rows}), "실제 파일에 대기·관찰이 섞여 있어야 이 시험이 의미가 있다"
    assert shown["funnel.core"] == len(core) == sum(1 for r in rows if r["status"].strip() in CORE_DEF)
    for v, n in Counter(st.values()).items():
        assert shown[f"funnel.core.status.{v}"] == n, v
    assert shown["funnel.core.excluded"] == len(st) - len(core)
    # 분류 = 코어 + 가격전용(대기·관찰은 안 센다) · 미분류 = 등록 − 분류
    po = read_tickers(REPO, "priceonly")
    uni = {r["ticker"] for r in read_csv(REPO / bw.INPUTS["universe"]["path"])}
    assert shown["funnel.classified"] == len((core | po) & (uni | po))
    assert shown["funnel.unclassified"] == len(uni | po) - shown["funnel.classified"]
    assert not [w for w in meta["warnings"] if "정의 밖" in w or "겹치는" in w], meta["warnings"]


def test_status_distribution_and_excluded_list_are_visible(real_build):
    out, _ = real_build
    s2 = stage_html((out / "index.html").read_text(encoding="utf-8"), "classified")
    st = core_status_by_ticker(REPO)
    dist = re.search(r'<div class="f-dist">.*?</div>', s2, re.S).group(0)
    for v in set(st.values()):
        assert v in dist
    assert "분류에 세지 않음" in dist
    not_core = sorted(t for t, v in st.items() if v not in CORE_DEF)
    lst = re.search(r'<details class="f-list"><summary>분류에서 빠진 코어 명단.*?</details>', s2, re.S).group(0)
    assert sorted(re.findall(r"<li><code>([^<]+)</code>", lst)) == not_core
    for t in not_core:
        assert f"· {st[t]}</span>" in lst
    assert not [t for t, v in st.items() if v in CORE_DEF and f"<code>{t}</code>" in lst]
    assert 'data-goto="stocks" data-target="stocks-table">코어' in s2         # 코어 클릭은 종목 표 탭 그대로


def test_fixture_core_counts_by_status(fixture_root, tmp_path):
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    m = meta["measures"]
    exp = funnel_expect(fixture_root)
    assert (m["funnel.core"], m["funnel.core.excluded"]) == (exp["funnel.core"], exp["funnel.core.excluded"])
    assert m["funnel.core.excluded"] >= 1 and m["funnel.core"] >= 2      # 합성 입력에 편입·보유·대기가 다 있다


def test_unknown_status_warns_and_is_not_core(fixture_root):
    p = fixture_root / bw.OPTIONAL_INPUTS["core_watch"]["path"]
    p.write_bytes(p.read_bytes() + "QQQ1,편입중,2026-09-30,\r\n".encode())
    before = funnel_expect(fixture_root)
    meta = bw.build(fixture_root, None, DAY)
    assert any("정의 밖 status" in w and "편입중" in w and "QQQ1" in w for w in meta["warnings"]), meta["warnings"]
    assert meta["measures"]["funnel.core"] == before["funnel.core"]                  # 코어에 안 센다
    assert meta["measures"]["funnel.core.status.편입중"] == 1


def test_blank_status_is_shown_but_not_warned(fixture_root):
    p = fixture_root / bw.OPTIONAL_INPUTS["core_watch"]["path"]
    p.write_bytes(p.read_bytes() + "QQQ2,,2026-09-30,\r\n".encode())
    meta = bw.build(fixture_root, None, DAY)
    assert meta["measures"]["funnel.core.status.미기재"] == 1
    assert not any("정의 밖" in w for w in meta["warnings"])


def test_missing_status_column_makes_core_dash_and_warns(fixture_root, tmp_path):
    spec = bw.OPTIONAL_INPUTS["core_watch"]
    p = fixture_root / spec["path"]
    p.write_text(raw(p).replace("status", "상태", 1), encoding="utf-8-sig", newline="")
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    assert any(spec["path"] in w and "status" in w for w in meta["warnings"]), meta["warnings"]
    assert not [k for k in meta["measures"] if k.startswith("funnel.core")]
    assert "funnel.classified" not in meta["measures"]


def test_duplicate_ticker_last_row_wins_and_warns(fixture_root):
    p = fixture_root / bw.OPTIONAL_INPUTS["core_watch"]["path"]
    p.write_bytes(p.read_bytes() + "AAA,대기,2026-09-30,\r\n".encode())          # AAA: 편입 → 대기
    meta = bw.build(fixture_root, None, DAY)
    assert any("겹치는" in w and "AAA" in w for w in meta["warnings"]), meta["warnings"]
    assert meta["measures"]["funnel.core"] == funnel_expect(fixture_root)["funnel.core"]
    assert "AAA" not in {t for t, v in core_status_by_ticker(fixture_root).items() if v in CORE_DEF}


# ⑬ ──────────────────────────────────────────────────────────────────────
# (W2-4 첫 조각, 2026-10-08) 종목 탭의 가격전용 관심종목 표 — 대장 × 매일 시세 × 시세 이력 × 심층분석 색인.
#   · 행 수는 대장의 고유 티커와 같다 · 종가·통화·가격일은 매일 시세에서 따로 읽은 값과 같다
#   · 이동평균·낙폭은 이력에서 따로 계산한 값과 같고, 관측이 모자라면 비운다(지어내지 않는다)
#   · 시세 입력이 없거나 깨져도 빌드는 성공 — 그 칸 「—」 + 경고 · 새 탭은 없다
def _po(out: Path) -> dict:
    return json.loads((out / "data" / "stocks.json").read_text(encoding="utf-8"))["priceonly"]


def test_priceonly_rows_match_ledger_and_daily_prices_real(real_build):
    out, meta = real_build
    po = _po(out)
    ledger = read_csv(REPO / bw.OPTIONAL_INPUTS["priceonly"]["path"])
    assert [r["티커"] for r in po["rows"]] == [r["ticker"] for r in ledger]
    assert meta["priceonly_n"] == len({r["ticker"] for r in ledger})
    daily: dict[str, dict] = {}
    for r in read_csv(REPO / bw.PRICE_INPUTS["daily_prices"]["path"]):
        if r["ticker"] not in daily or r["date"] > daily[r["ticker"]]["date"]:
            daily[r["ticker"]] = r
    for r in po["rows"]:
        d = daily.get(r["티커"])
        if d and r["가격일"] == d["date"]:
            # 화면은 소수 둘째 자리로 반올림해 싣는다(16.655 → 16.66) — 반올림 오차 안에서 같으면 된다.
            assert float(r["종가"]) == pytest.approx(float(d["close"]), abs=0.0051)
            assert r["통화"] == d["currency"]
    html = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="priceonly-table"' in html and measures_in(html)["priceonly.rows"] == meta["priceonly_n"]


def test_priceonly_markets_are_named_or_passed_through_real(real_build):
    out, _ = real_build
    ledger = {r["ticker"]: r["exchange"] for r in read_csv(REPO / bw.OPTIONAL_INPUTS["priceonly"]["path"])}
    for r in _po(out)["rows"]:
        ex = ledger[r["티커"]]
        assert r["시장"] == bw.MARKET_NAMES.get(ex, ex)


def test_priceonly_moving_averages_match_fixture(fixture_root, tmp_path):
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    (row,) = _po(tmp_path / "d")["rows"]
    closes = [100.0 + i for i in range(210)]
    assert row["티커"] == "0056" and row["종가"] == "300.00" and row["통화"] == "TWD" and row["가격일"] == DAY.isoformat()
    assert row["50일선%"] == f"{(300 / (sum(closes[-50:]) / 50) - 1) * 100:+.1f}"
    assert row["200일선%"] == f"{(300 / (sum(closes[-200:]) / 200) - 1) * 100:+.1f}"
    assert row["52주낙폭%"] == f"{(300 / 309 - 1) * 100:+.1f}"
    assert row["심층분석일"] == DAY.isoformat() and row["stale"] is False


def test_priceonly_short_history_leaves_blanks_not_guesses(fixture_root, tmp_path):
    p = fixture_root / bw.PRICE_INPUTS["long_history"]["path"]
    lines = raw(p).split("\r\n")
    p.write_text("\r\n".join(lines[:1] + lines[-61:]), encoding="utf-8-sig", newline="")   # 60개만 남김
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    (row,) = _po(tmp_path / "d")["rows"]
    assert row["50일선%"] != "" and row["200일선%"] == "" and row["52주낙폭%"] == ""


@pytest.mark.parametrize("key", list(bw.PRICE_INPUTS))
@pytest.mark.parametrize("mode", ["missing", "empty", "col_missing"])
def test_price_input_unreadable_is_dash_and_warning_not_failure(fixture_root, tmp_path, key, mode):
    spec = bw.PRICE_INPUTS[key]
    p = fixture_root / spec["path"]
    if mode == "missing":
        p.unlink()
    elif mode == "empty":
        p.write_bytes(b"")
    else:
        p.write_text(raw(p).replace(spec["cols"][-1], "renamed", 1), encoding="utf-8-sig", newline="")
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)                       # 실패하지 않는다
    assert any(spec["path"] in w and "시세 입력" in w for w in meta["warnings"]), meta["warnings"]
    assert meta["price_inputs"][key]["present"] is False
    (row,) = _po(tmp_path / "d")["rows"]
    if key == "daily_prices":   # 이력의 마지막 종가로 대신하고, 이동평균은 그 종가 기준으로 그대로 계산한다
        assert row["종가"] == "309.00" and row["통화"] == ""                        # 대장에 통화 열이 없는 합성 입력
        assert row["50일선%"] == f"{(309 / (sum(100.0 + i for i in range(160, 210)) / 50) - 1) * 100:+.1f}"
    else:                       # 이력이 없으면 매일 종가는 보이되 이동평균·낙폭은 비운다
        assert row["종가"] == "300.00" and row["50일선%"] == row["200일선%"] == row["52주낙폭%"] == ""


def test_priceonly_ledger_missing_is_dash(fixture_root, tmp_path):
    (fixture_root / bw.OPTIONAL_INPUTS["priceonly"]["path"]).unlink()
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    assert meta["priceonly_n"] is None and _po(tmp_path / "d") is None
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert "가격전용 관심종목 — <span class=\"f-miss\">입력 없음</span>" in html


def test_priceonly_stale_flag_from_daily_prices(fixture_root, tmp_path):
    p = fixture_root / bw.PRICE_INPUTS["daily_prices"]["path"]
    p.write_text(raw(p).replace(",false,", ",true,"), encoding="utf-8-sig", newline="")
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    assert _po(tmp_path / "d")["rows"][0]["stale"] is True
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert 'class="is-stale"' in html


def test_priceonly_columns_are_classified():
    assert all(bw.column_kind(c) != bw.UNCLASSIFIED for c in bw.PO_COLS)
    assert bw.column_kind("심층분석일") == bw.HUMAN and bw.column_kind("종가") == bw.COLLECT


def test_input_sha_covers_price_inputs(fixture_root):
    before = bw.build(fixture_root, None, DAY)["input_sha"]
    p = fixture_root / bw.PRICE_INPUTS["daily_prices"]["path"]
    p.write_text(raw(p).replace("300.0000", "301.0000"), encoding="utf-8-sig", newline="")
    assert bw.build(fixture_root, None, DAY)["input_sha"] != before


# ⑭ ──────────────────────────────────────────────────────────────────────
# (W2-1, 2026-10-08) 종목 상세 — 티커를 누르면 대화상자(새 탭 아님). 레포에 이미 있는 근거만 모은다.
#   · 두 표의 모든 티커에 버튼과 상세 템플릿이 있다 · 절마다 행 수는 입력을 따로 읽어 센 값과 같다
#   · 심층분석 보고서가 레포에 있으면 GitHub 링크, 없으면 「레포에 없음」 글자 — 지어낸 주소가 없다
#   · 상세 입력이 없어도 빌드는 성공 · 사람 문장은 이스케이프 · 관문 타일은 관문 표와 같은 수
def _detail(out: Path) -> dict:
    return json.loads((out / "data" / "detail.json").read_text(encoding="utf-8"))


def _tpl(html: str, t: str) -> str:
    mo = re.search(rf'<template id="d-{re.escape(t)}">(.*?)</template>', html, re.DOTALL)
    assert mo, t
    return mo.group(1)


def test_every_ticker_has_button_and_detail_real(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    sx = {r["티커"] for r in read_csv(REPO / bw.INPUTS["sheet_export"]["path"])}
    po = {r["ticker"] for r in read_csv(REPO / bw.OPTIONAL_INPUTS["priceonly"]["path"])}
    assert set(_detail(out)["counts"]) == sx | po
    for t in sx | po:
        assert f'data-t="{t}"' in html
        _tpl(html, t)
    assert [k for k, _ in bw.TABS] == ["today", "overview", "queue", "stocks", "ops"]   # 그 밖의 새 탭 없음(「오늘」은 2026-10-10 사용자 지시)
    assert '<dialog id="detail"' in html


def test_detail_counts_match_inputs_read_separately_real(real_build):
    out, _ = real_build
    counts = _detail(out)["counts"]
    kill = Counter(r["ticker"] for r in read_csv(REPO / bw.INPUTS["kill_status"]["path"]))
    ir = Counter(r["ticker"] for r in read_csv(REPO / bw.DETAIL_FILES["ir"]))
    deep = Counter(r["ticker"] for r in read_csv(REPO / bw.OPTIONAL_INPUTS["deep_index"]["path"]))
    street: Counter = Counter()
    for p in (REPO / bw.DETAIL_FILES["street_dir"]).glob("*.csv"):
        street.update(r["ticker"] for r in read_csv(p))
    for t, c in counts.items():
        assert c["kill"] == kill[t] and c["ir"] == ir[t] and c["deep"] == deep[t] and c["street"] == street[t], t


def test_deep_report_link_opens_a_repo_file_real(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    hrefs = re.findall(r'href="https://github\.com/[^/"]+/[^/"]+/blob/main/(ops/analysis/deep/[^"]+)"', html)
    assert hrefs, "레포에 있는 심층분석 보고서 링크가 하나는 있어야 한다"
    from urllib.parse import unquote
    for h in hrefs:
        assert (REPO / unquote(h)).is_file(), h
    rows = read_csv(REPO / bw.OPTIONAL_INPUTS["deep_index"]["path"])
    missing = [r for r in rows if r["file"] and not (REPO / bw.DETAIL_FILES["deep_dir"] / r["file"]).is_file()]
    for r in missing:   # 레포에 없는 보고서는 링크가 아니라 글자
        assert "레포에 없음" in _tpl(html, r["ticker"])


def test_detail_without_inputs_builds_and_says_none(fixture_root, tmp_path):
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    d = _detail(tmp_path / "d")
    assert d["present"] == {"ir": False, "quality_approved": False, "quality_draft": False, "street": False}
    assert d["counts"]["AAA"]["ir"] is None and d["counts"]["AAA"]["kill"] == 2
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert "이 종목 행 없음" in _tpl(html, "CCC") and meta["universe_n"] == 3


def test_detail_escapes_human_text_and_no_link_without_repo_web(fixture_root, tmp_path, monkeypatch):
    p = fixture_root / bw.OPTIONAL_INPUTS["deep_index"]["path"]
    p.write_text("ticker,analyzed_on,file,note\r\nAAA,2026-09-30,AAA_분석.md,<script>x</script>\r\n",
                 encoding="utf-8-sig", newline="")
    (fixture_root / bw.DETAIL_FILES["deep_dir"]).mkdir(parents=True)
    (fixture_root / bw.DETAIL_FILES["deep_dir"] / "AAA_분석.md").write_text("# 합성\n", encoding="utf-8")
    monkeypatch.setattr(bw, "repo_web", lambda root: None)
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    t = _tpl((tmp_path / "d" / "index.html").read_text(encoding="utf-8"), "AAA")
    assert "<script>x" not in t and "&lt;script&gt;" in t
    assert "github.com" not in t and "<code>ops/analysis/deep/AAA_분석.md</code>" in t


def test_repo_web_reads_actions_env(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo-x")
    assert bw.repo_web(tmp_path) == "https://github.com/owner/repo-x"
    monkeypatch.setenv("GITHUB_REPOSITORY", "not a slug; rm")
    assert bw.repo_web(tmp_path) is None or bw.repo_web(tmp_path).startswith("https://github.com/")


def test_gate_tiles_match_gate_table_real(real_build):
    out, meta = real_build
    gates = json.loads((out / "data" / "overview.json").read_text(encoding="utf-8"))["gates"]
    for s in {g["stage"] for g in gates}:
        assert meta["measures"][f"gate.s{s}.n"] == sum(1 for g in gates if g["stage"] == s)
        assert meta["measures"][f"gate.s{s}.pass"] == sum(1 for g in gates if g["stage"] == s and g["verdict"] == "통과")
    shown = measures_in((out / "index.html").read_text(encoding="utf-8"))
    assert all(shown[f"gate.s{s}.pass"] == meta["measures"][f"gate.s{s}.pass"] for s in {g["stage"] for g in gates} if s >= 1)


def test_input_sha_covers_detail_files(fixture_root):
    before = bw.build(fixture_root, None, DAY)["input_sha"]
    (fixture_root / bw.DETAIL_FILES["street_dir"]).mkdir(parents=True)
    (fixture_root / bw.DETAIL_FILES["street_dir"] / "AAA_20260930.csv").write_text("ticker\r\nAAA\r\n", encoding="utf-8")
    assert bw.build(fixture_root, None, DAY)["input_sha"] != before


# ⑮ ──────────────────────────────────────────────────────────────────────
# 결정함 결과 (W2-2 · 2026-10-08) — 운영 탭에 **결과만**. 입력 폼이 없고, 사본이 없으면 「없음」이고 빌드는 성공한다.
def _inbox_file(root: Path, rows: list[list[str]], header: list[str] | None = None) -> None:
    p = root / bw.INBOX_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header or bw.INBOX_HEADER_V1)
    w.writerows(rows)
    p.write_text("﻿" + buf.getvalue(), encoding="utf-8")


_IB = ["2026-10-08", "session", "AAA", "확인요청", "이름 확인", "ops/ledgers/x.csv"]


def test_inbox_missing_builds_and_says_none(fixture_root, tmp_path):
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert "결정함 결과" in html and f"{bw.INBOX_PATH} 없음" in html
    assert not any(k.startswith("inbox.") for k in meta["measures"])
    assert json.loads((tmp_path / "d" / "data" / "ops.json").read_text(encoding="utf-8"))["decision_inbox"] is None


def test_inbox_counts_and_recent_rows_match_file(fixture_root, tmp_path):
    _inbox_file(fixture_root, [_IB + ["승인", "2026-10-07", ""], _IB[:4] + ["두 번째", _IB[5], "기각", "2026-10-08", "<b>x</b>"],
                               _IB[:4] + ["대기 행", _IB[5], "", "", ""]])
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    m = meta["measures"]
    assert (m["inbox.rows"], m["inbox.done"], m["inbox.pending"]) == (3, 2, 1)
    assert (m["inbox.approved"], m["inbox.rejected"], m["inbox.deferred"]) == (1, 1, 0)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    shown = measures_in(html)
    assert shown["inbox.done"] == 2 and shown["inbox.pending"] == 1
    assert "&lt;b&gt;x" in html and "<b>x</b>" not in html          # 사람 메모는 글자로
    ops_panel = html[html.index('id="panel-ops"'):]
    ops_panel = ops_panel[:ops_panel.index("</section>")]
    assert "결정함 결과" in ops_panel
    assert "<form" not in ops_panel and "<input" not in ops_panel and "<select" not in ops_panel   # 결과만(설계 §4)
    ops = json.loads((tmp_path / "d" / "data" / "ops.json").read_text(encoding="utf-8"))["decision_inbox"]
    assert [r["decided_on"] for r in ops["recent"]] == ["2026-10-08", "2026-10-07"]   # 최근 처리 먼저 · 대기 행 없음


def test_inbox_v2_columns_are_ignored_not_shown(fixture_root, tmp_path):
    _inbox_file(fixture_root, [_IB + ["승인", "2026-10-07", "", "4", "비밀예상문구"], _IB[:4] + ["대기", _IB[5], "", "", "", "", ""]],
                header=bw.INBOX_HEADER)
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    m = meta["measures"]
    assert (m["inbox.rows"], m["inbox.done"], m["inbox.pending"]) == (2, 1, 1)
    assert "비밀예상문구" not in (tmp_path / "d" / "index.html").read_text(encoding="utf-8")


def test_inbox_wrong_header_is_none_not_guess(fixture_root, tmp_path):
    _inbox_file(fixture_root, [_IB + ["승인", "2026-10-07"]], header=bw.INBOX_HEADER_V1[:-1])
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    assert "inbox.rows" not in meta["measures"]


def test_inbox_header_matches_tools():
    spec = importlib.util.spec_from_file_location("decision_inbox_for_web", REPO / "tools" / "decision_inbox.py")
    assert spec and spec.loader
    di = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(di)
    assert bw.INBOX_HEADER == di.INBOX_HEADER and bw.INBOX_HEADER_V1 == di.INBOX_HEADER_V1 and bw.INBOX_DECISIONS == di.DECISIONS
    assert bw.INBOX_PATH == f"{di.LEDGERS}/{di.INBOX_FILE}" and bw.INBOX_PATH in bw.GATE_FILES


def test_input_sha_covers_inbox(fixture_root):
    before = bw.build(fixture_root, None, DAY)["input_sha"]
    _inbox_file(fixture_root, [_IB + ["보류", "2026-10-08", ""]])
    assert bw.build(fixture_root, None, DAY)["input_sha"] != before


def test_수동확인_루틴은_기록없음과_따로_흐리게_보인다(fixture_root, tmp_path):
    """2026-10-12 — loop_health의 다섯째 상태. 행 색(st-수동확인)과 계산표 숫자가 따로 잡혀야 한다."""
    meta = bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert 'class="st-수동확인"' in html and 'class="st-기록없음"' in html
    assert meta["measures"]["routine.수동확인"] == 1 and meta["measures"]["routine.기록없음"] == 1
    assert "tr.st-수동확인 td" in html


# 집중도 (2026-10-13 — 옛 85종목 아티팩트 「집중모니터링」을 웹 개요로) ────────────────────────
def _conc_csv_rows() -> list[dict]:
    return read_csv(REPO / bw.CONCENTRATION_FILE)


def test_overview_shows_concentration_exactly_as_the_csv(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    want = {(r["단위"], r["이름"]): r["가상비중"] for r in _conc_csv_rows() if r["단위"] in ("바구니", "섹터", "지역")}
    got = dict(re.findall(r'data-conc-row="([^"|]+\|[^"]+)">.*?<span class="num conc-pct">([0-9.]+)%</span>', html))
    assert {tuple(k.split("|", 1)): v for k, v in got.items()} == want, "화면의 가상 비중이 concentration.csv와 다르다"


def test_concentration_region_rows_are_never_warnings(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    block = html[html.index('data-conc-unit="지역"'):]
    block = block[:block.index("</ul>")]
    assert "집중 주의" not in block, "지역 줄은 참고뿐이다 — 목표 비교 · 경고를 하지 않는다(IPS §3.1)"
    assert 'data-conc-row="지역|' in block


def test_concentration_core_count_matches_the_core_ledger(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    n = int(re.search(r"<b data-conc-core>(\d+)</b>", html).group(1))
    assert n == sum(1 for r in _conc_csv_rows() if r["단위"] == "종목")


def test_missing_concentration_file_shows_no_data_and_still_builds(fixture_root, tmp_path):
    p = fixture_root / bw.CONCENTRATION_FILE
    if p.exists():
        p.unlink()
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert 'data-conc="none"' in html


# ── 홈(2026-10-16) — 「오늘」 탭 맨 위 구역. 새 탭이 아니다 ──────────────────────────
def _inp(rows):
    return bw.Input(key="x", path="x", label="x", raw=b"", rows=rows)


def test_home_change_hides_split_like_jumps():
    ser = [(date(2026, 10, 1), 100.0), (date(2026, 10, 2), 5.0)]     # −95% — 분할 · 결측 의심
    ch = bw.home_change(ser)
    assert ch and ch["suspect"] is True
    assert "—" in bw._home_chg_html(ch, "USD") and "−" not in bw._home_chg_html(ch, "USD").replace("—", "")
    assert bw.home_change([(date(2026, 10, 1), 100.0)]) is None        # 한 점으로는 등락을 못 센다


def test_home_direction_treats_rounding_zero_as_flat():
    assert bw._home_dir(0.004) == "flat" and bw._home_dir(-0.004) == "flat"
    assert bw._home_dir(0.02) == "up" and bw._home_dir(-0.02) == "down"


def test_home_series_daily_prices_override_history_on_same_date():
    hist = _inp([{"ticker": "AAA", "timestamp": "2026-10-01", "close": "10"},
                 {"ticker": "AAA", "timestamp": "2026-10-02", "close": "11"},
                 {"ticker": "ZZZ", "timestamp": "2026-10-02", "close": "99"}])
    daily = _inp([{"ticker": "AAA", "date": "2026-10-02", "close": "12"},
                  {"ticker": "AAA", "date": "2026-10-03", "close": "13"}])
    ser = bw.home_series({"long_history": hist, "daily_prices": daily}, {"AAA"})
    assert ser == {"AAA": [(date(2026, 10, 1), 10.0), (date(2026, 10, 2), 12.0), (date(2026, 10, 3), 13.0)]}


def test_home_is_first_block_of_today_panel_and_adds_no_tab(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    panel = html[html.index('id="panel-today"'):html.index('id="panel-overview"')]
    assert '<div class="hm">' in panel and panel.index('<div class="hm">') < panel.index("오늘 — 조건 상태")
    assert [k for k, _ in bw.TABS] == ["today", "overview", "queue", "stocks", "ops"]


def test_home_benchmark_card_prices_match_the_price_files(real_build):
    """카드의 종가 · 기준일은 시세 CSV에서 따로 읽은 마지막 값과 같다(대조)."""
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    hist = read_csv(REPO / "ops" / "prices" / "prices_long_history.csv")
    for tk, cur in (("SPY", "USD"), ("1306", "JPY"), ("069500", "KRW")):
        last = max((r for r in hist if r["ticker"] == tk), key=lambda r: r["timestamp"])
        card = html[html.index(f'data-hm="{tk}"'):]
        card = card[:card.index("</button>")]
        assert bw._home_px(float(last["close"]), cur) in card, tk
        assert f'{last["timestamp"]} 종가' in card, tk


def test_home_shows_no_position_words_and_marks_non_realtime(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    block = html[html.index('<div class="hm">'):html.index("오늘 — 조건 상태")]
    assert "실시간 아님" in block
    for w in bw.FORBIDDEN_WORDS if hasattr(bw, "FORBIDDEN_WORDS") else ("보유", "평단", "수량"):
        assert w not in re.sub(r"<[^>]+>", "", block), w


def test_home_without_price_inputs_still_builds_with_empty_cards(fixture_root, tmp_path):
    for rel in ("ops/prices/daily_prices.csv", "ops/prices/prices_long_history.csv"):
        p = fixture_root / rel
        if p.exists():
            p.unlink()
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert "시세 입력 없음" in html and "차트를 그릴 시세 입력이 없다" in html


def test_home_universe_counts_cover_every_ticker_and_match_an_independent_recount(real_build):
    """시장별 상승 · 하락 수의 합은 (종목 지표 ∪ 가격전용) 고유 티커 수와 같고, 한국 · 중국 줄은 따로 센 값과 같다."""
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    box = html[html.index("유니버스 등락"):]
    box = box[:box.index("</table>")]
    cells = {m[0]: [int(x) for x in m[1:]] for m in
             re.findall(r"<tr><td>(\S+?)</td><td class=\"up\">(\d+)</td><td class=\"flat\">(\d+)</td><td class=\"down\">(\d+)</td><td class=\"muted\">(\d+)</td></tr>", box)}
    sheet = {r["티커"] for r in read_csv(REPO / "ops" / "quant" / "sheet_export_generated.csv")}
    po = {r["ticker"] for r in bw._soft_csv(REPO / "ops" / "ledgers" / "watchlist_priceonly.csv")}
    assert sum(sum(v) for v in cells.values()) == len(sheet | po)
    hist = read_csv(REPO / "ops" / "prices" / "prices_long_history.csv")
    daily = read_csv(REPO / "ops" / "prices" / "daily_prices.csv")
    px: dict[str, dict[str, float]] = {}
    for r in hist:
        px.setdefault(r["ticker"], {})[r["timestamp"]] = float(r["close"])
    for r in daily:
        px.setdefault(r["ticker"], {})[r["date"]] = float(r["close"])

    def kind(t):
        s = sorted(px.get(t, {}).items())
        if len(s) < 2:
            return 3
        pct = (s[-1][1] / s[-2][1] - 1) * 100
        return 3 if abs(pct) > 40 else (1 if abs(round(pct, 2)) < 0.005 else (0 if pct > 0 else 2))

    ex = {r["ticker"]: r["exchange"] for r in bw._soft_csv(REPO / "ops" / "ledgers" / "watchlist_priceonly.csv")}
    for panel, codes in (("한국", ("KRX", "KOSDAQ")), ("중국", ("SHA", "SHE"))):
        mine = [t for t, e in ex.items() if e in codes]
        want = [0, 0, 0, 0]
        for t in mine:
            want[kind(t)] += 1
        assert cells[panel] == want, panel


# ── 오늘 볼 것 띠 · 코어 카드 (2026-10-16) ─────────────────────────────────────
def _focus(out: Path) -> dict[str, str]:
    html = (out / "index.html").read_text(encoding="utf-8")
    strip = html[html.index('class="hm-focus"'):]
    strip = strip[:strip.index("</div>")]
    return {m.group(1): m.group(2) for m in re.finditer(r'<span class="k">([^<]+)</span><b>([^<]+)</b>', strip)}


def test_focus_strip_is_in_home_and_every_chip_target_exists(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    assert html.index('class="hm-focus"') < html.index("오늘 — 조건 상태")
    for tid in re.findall(r'class="hm-focus-chip[^"]*" data-goto="[a-z]+" data-target="([^"]+)"', html):
        assert f'id="{tid}"' in html, tid


def test_focus_strip_numbers_match_an_independent_recount(real_build):
    """칩 숫자는 원본 CSV에서 따로 센 값과 같다(킬 발동 · 근접 · 실적 D-7 · 결정함 대기 · 바뀐 신호)."""
    out, _ = real_build
    f = _focus(out)
    kill = read_csv(REPO / "ops" / "quant" / "kill_status.csv")
    fired = len({r["ticker"] for r in kill if r["status"] == "발동"})
    near = len({r["ticker"] for r in kill if r["status"] == "근접"})
    assert f["킬 발동·근접"] == f"{fired}·{near}"
    today = date.fromisoformat(json.loads((out / "build.json").read_text(encoding="utf-8"))["today"])
    cal = read_csv(REPO / "ops" / "earnings" / "calendar.csv")
    n7 = sum(1 for r in cal if 0 <= (date.fromisoformat(r["report_date"]) - today).days <= bw.FOCUS_EARN_DAYS)
    assert f[f"실적 D-{bw.FOCUS_EARN_DAYS}"] == str(n7)
    inbox = read_csv(REPO / "ops" / "ledgers" / "decision_inbox.csv")
    assert f["결정함 대기"] == str(sum(1 for r in inbox if not r["decision"].strip()))
    sig = read_csv(REPO / "ops" / "quant" / "today_signals.csv")
    assert f["바뀐 신호"] == str(len(sig))


def test_focus_strip_has_no_directive_words(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    strip = html[html.index('class="hm-focus"'):html.index('class="hm-grid"')]
    text = re.sub(r"<[^>]+>", " ", strip)
    for w in ("매수", "매도", "추천", "보유", "평단", "수량"):
        assert w not in text, w


def test_core_cards_show_sparkline_and_52w_position_for_each_priced_core(real_build):
    out, _ = real_build
    html = (out / "index.html").read_text(encoding="utf-8")
    box = html[html.index('class="hm-list hm-mine"'):]
    box = box[:box.index("</ul>")]
    lis = re.findall(r"<li>.*?</li>", box, flags=re.S)
    assert lis and all('class="hm-spark' in li and 'class="hm-52s"' in li for li in lis)


# 나란히 표 열 (2026-10-15 N2 — fundamentals_lineup.csv를 종목 표에 티커로 붙인다) ──────────────
def _stocks_html(out: Path) -> str:
    html = (out / "index.html").read_text(encoding="utf-8")
    start = html.index('id="stocks-table"')
    return html[start:html.index("</table>", start)]


def _lineup_cells(table_html: str, ticker: str) -> dict[str, str]:
    cols = re.findall(r'<th class="[^"]*" data-col="([^"]+)"', table_html)
    row = re.search(rf'<tr[^>]*>(?:(?!</tr>).)*?data-t="{re.escape(ticker)}".*?</tr>', table_html, re.DOTALL)
    if row is None:  # 상세가 없으면 티커 칸이 버튼이 아니라 글자다
        row = re.search(rf"<tr[^>]*>(?:(?!</tr>).)*?<td[^>]*>{re.escape(ticker)}</td>.*?</tr>", table_html, re.DOTALL)
    assert row, ticker
    tds = re.findall(r"<td[^>]*>(.*?)</td>", row.group(0), re.DOTALL)
    assert len(tds) == len(cols)
    return dict(zip(cols, tds))


def test_lineup_columns_are_classified_with_reasons():
    for c in bw.LINEUP_COLS:
        assert bw.column_kind(c) == bw.CALC, c
        assert bw.COLUMN_KIND[c][1].strip(), c


def test_real_stocks_table_has_lineup_columns_matching_the_csv(real_build):
    out, _ = real_build
    tbl = _stocks_html(out)
    want = {r["티커"]: r for r in read_csv(REPO / bw.LINEUP_FILE)}
    sx = read_csv(REPO / bw.INPUTS["sheet_export"]["path"])
    checked = 0
    for r in sx:
        li = want.get(r["티커"])
        if li is None:
            continue
        cells = _lineup_cells(tbl, r["티커"])
        for c in ["PER", "PBR", "ROE", "영업이익률"]:
            exp = li[c].strip()
            got = re.sub(r"<[^>]+>", "", cells[c]).strip()
            assert got == (exp or "—"), (r["티커"], c, got, exp)
        got_k = re.sub(r"<[^>]+>", "", cells["기준선충족"]).strip()
        exp_k = li["기준선충족"].strip()
        assert got_k.startswith(exp_k or "—"), (r["티커"], got_k, exp_k)
        if exp_k and li["기준선상태"]:
            assert li["기준선상태"] in cells["기준선충족"]
        checked += 1
    assert checked >= 60, "종목 표 대부분이 나란히 표와 대조돼야 한다"


def test_missing_lineup_file_shows_dash_and_still_builds(fixture_root, tmp_path):
    assert not (fixture_root / bw.LINEUP_FILE).exists()
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    tbl = _stocks_html(tmp_path / "d")
    for t in ["AAA", "BBB", "CCC"]:
        cells = _lineup_cells(tbl, t)
        assert [cells[c] for c in bw.LINEUP_COLS] == ["—"] * 5, t


def test_lineup_attached_by_ticker_with_proposal_label(fixture_root, tmp_path):
    cols = ["구분", "티커", "PER", "PBR", "ROE", "영업이익률", "기준선충족", "기준선상태"]
    p = fixture_root / bw.LINEUP_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(cols)
    w.writerow(["SEC", "AAA", "12.5", "1.8", "15.0", "22.0", "3/5", "제안 기준선(대표 확정 전)"])
    w.writerow(["SEC", "BBB", "", "0.9", "", "-3.0", "1/4", "제안 기준선(대표 확정 전)"])
    p.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    tbl = _stocks_html(tmp_path / "d")
    a = _lineup_cells(tbl, "AAA")
    assert (a["PER"], a["PBR"], a["ROE"], a["영업이익률"]) == ("12.5", "1.8", "15.0", "22.0")
    assert a["기준선충족"].startswith("3/5") and "제안 기준선" in a["기준선충족"]
    b = _lineup_cells(tbl, "BBB")
    assert (b["PER"], b["ROE"]) == ("—", "—") and b["PBR"] == "0.9"
    c = _lineup_cells(tbl, "CCC")   # 나란히 표에 없는 종목
    assert [c[x] for x in bw.LINEUP_COLS] == ["—"] * 5
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert "{{" not in html


def test_lineup_changes_input_sha(fixture_root):
    before = bw.build(fixture_root, None, DAY)["input_sha"]
    p = fixture_root / bw.LINEUP_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("구분,티커,PER,PBR,ROE,영업이익률,기준선충족,기준선상태\r\nSEC,AAA,1,1,1,1,1/1,제안 기준선\r\n",
                 encoding="utf-8-sig", newline="")
    assert bw.build(fixture_root, None, DAY)["input_sha"] != before


# 나란히 표 리뷰 반영 (Codex P2 2건 · 2026-10-15) ────────────────────────────────────────────
def _write_lineup(root: Path, rows: list[list[str]]) -> None:
    p = root / bw.LINEUP_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["구분", "티커", "주가일", "PER", "PBR", "ROE", "영업이익률", "기준선충족", "기준선상태"])
    w.writerows(rows)
    p.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")


def test_stocks_json_carries_the_lineup_columns_and_values_like_the_screen(fixture_root, tmp_path):
    _write_lineup(fixture_root, [["SEC", "AAA", "2026-09-30", "12.5", "1.8", "15.0", "22.0", "3/5", "제안 기준선(대표 확정 전)"]])
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    snap = json.loads((tmp_path / "d" / "data" / "stocks.json").read_text(encoding="utf-8"))
    for c in [*bw.LINEUP_COLS, *bw.LINEUP_EXTRA]:
        assert c in snap["columns"] and snap["columns"][c] != "미분류", c
    aaa = next(r for r in snap["rows"] if r["티커"] == "AAA")
    assert (aaa["PER"], aaa["기준선충족"], aaa["기준선상태"], aaa["나란히주가일"]) == ("12.5", "3/5", "제안 기준선(대표 확정 전)", "2026-09-30")
    ccc = next(r for r in snap["rows"] if r["티커"] == "CCC")
    assert ccc["PER"] == "" and ccc["나란히주가일"] == "", "표에 없는 종목은 빈 값"
    assert snap["lineup_asof"] == "2026-09-30"


def test_stale_lineup_price_date_is_shown_not_hidden(fixture_root, tmp_path):
    _write_lineup(fixture_root, [["SEC", "AAA", "2020-01-01", "9.0", "1.0", "10.0", "11.0", "1/5", "확정 기준선"]])
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert "2020-01-01" in html, "나란히 표 주가일이 화면에 없다"
    tbl = _stocks_html(tmp_path / "d")
    cells = _lineup_cells(tbl, "AAA")
    assert "낡음" in cells["PER"] and "2020-01-01" in cells["PER"] and "낡음" in cells["PBR"]
    assert "낡음" not in cells["ROE"], "가격과 무관한 열에는 달지 않는다"
    snap = json.loads((tmp_path / "d" / "data" / "stocks.json").read_text(encoding="utf-8"))
    assert snap["lineup_asof"] == "2020-01-01"


def test_fresh_lineup_shows_its_date_line_without_stale_badge(fixture_root, tmp_path):
    _write_lineup(fixture_root, [["SEC", "AAA", "2026-09-30", "9.0", "1.0", "10.0", "11.0", "1/5", "확정 기준선"]])
    bw.build(fixture_root, tmp_path / "d", DAY, NOW)
    html = (tmp_path / "d" / "index.html").read_text(encoding="utf-8")
    assert "주가일 최대 2026-09-30" in html
    assert "낡음" not in _lineup_cells(_stocks_html(tmp_path / "d"), "AAA")["PER"]
