"""산출물 가격일이 daily_prices 최신일보다 영업일 1일 넘게 늦으면 경고하는지 (tools/price_freshness.py).

2026-10-08: 산출물 다섯 개가 09-25에 멈췄는데 daily_prices는 10-08이었다. 아무것도 실패하지 않았다.
시험은 임시 폴더에 작은 CSV를 만들어 판정만 본다 — 레포의 실제 날짜에 기대지 않는다.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("price_freshness", REPO / "tools" / "price_freshness.py")
assert _SPEC and _SPEC.loader
pf = importlib.util.module_from_spec(_SPEC)
sys.modules["price_freshness"] = pf   # dataclass가 모듈을 sys.modules에서 찾는다
_SPEC.loader.exec_module(pf)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))   # 레포 CSV처럼 CRLF


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    _write(tmp_path / "ops/prices/daily_prices.csv",
           "ticker,date,close,stale\nAAPL,2026-10-07,1,false\n7203,2026-10-08,1,false\nX,2026-10-30,1,true\n")
    return tmp_path


def test_영업일_차이는_주말을_세지_않는다() -> None:
    d = date.fromisoformat
    assert pf.business_gap(d("2026-09-25"), d("2026-10-08")) == 9
    assert pf.business_gap(d("2026-10-02"), d("2026-10-05")) == 1   # 금→월
    assert pf.business_gap(d("2026-10-08"), d("2026-10-08")) == 0


def test_09_25에_멈춘_산출물은_경고(repo: Path) -> None:
    _write(repo / "ops/quant/sheet_export_generated.csv", "티커,가격일\nAAPL,2026-09-25\nMSFT,2026-09-24\n")
    ref, res = pf.evaluate(repo, pf.DAILY, [("sheet", "ops/quant/sheet_export_generated.csv", "가격일")])
    assert ref == date(2026, 10, 8)        # stale=true 행(10-30)은 기준일이 되지 않는다
    assert res[0].asof == date(2026, 9, 25)
    assert res[0].gap == 9 and res[0].warn


def test_영업일_1일_차이까지는_경고하지_않는다(repo: Path) -> None:
    _write(repo / "u.csv", "ticker,px_last\nAAPL,2026-10-07\n")
    _, res = pf.evaluate(repo, pf.DAILY, [("u", "u.csv", "px_last")])
    assert (res[0].gap, res[0].warn) == (1, False)


def test_영업일_2일이면_경고(repo: Path) -> None:
    _write(repo / "u.csv", "ticker,px_last\nAAPL,2026-10-06\n")
    _, res = pf.evaluate(repo, pf.DAILY, [("u", "u.csv", "px_last")])
    assert (res[0].gap, res[0].warn) == (2, True)


def test_파일이나_열이_없으면_미측정_경고(repo: Path) -> None:
    _write(repo / "u.csv", "ticker,other\nAAPL,x\n")
    _, res = pf.evaluate(repo, pf.DAILY, [("없음", "none.csv", "px"), ("열없음", "u.csv", "px_last")])
    assert all(r.gap is None and r.warn for r in res)
    assert "파일 없음" in res[0].note and "px_last" in res[1].note


def test_종료코드는_기본_0_strict면_1(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(repo / "u.csv", "ticker,px_last\nAAPL,2026-09-25\n")
    argv = ["--repo", str(repo), "--check", "u=u.csv:px_last"]
    assert pf.main(argv) == 0
    out = capsys.readouterr().out
    assert "::warning title=가격일 낡음 (u)::" in out and "영업일 9일" in out
    assert pf.main(argv + ["--strict"]) == 1


def test_기본_검사는_다섯_산출물이다() -> None:
    paths = {p for _, p, _ in pf.DEFAULT_CHECKS}
    assert paths == {
        "ops/quant/universe_generated.csv",
        "ops/quant/sheet_export_generated.csv",
        "ops/quant/candidates.csv",
        "ops/signals/local_change_events.csv",
        "ops/quant/watchlist_priceonly_export_generated.csv",
    }
    for _, path, column in pf.DEFAULT_CHECKS:     # 열 이름이 실제 헤더에 있는지 — 오타면 영원히 「미측정」
        header = (REPO / path).read_text(encoding="utf-8-sig").splitlines()[0].split(",")
        assert column in header, f"{path}에 {column} 열이 없다"


def test_self_test가_통과한다() -> None:
    assert pf.self_test() == 0


def test_종목별_모드는_한_종목이_신선해도_나머지_낡은_종목을_잡는다(repo: Path) -> None:
    """파일 최대만 보면 7203(10-08) 하나가 AAPL(09-25)을 가린다 — 2026-10-08 리뷰 지적."""
    _write(repo / "h.csv", "ticker,timestamp\nAAPL,2026-09-24\nAAPL,2026-09-25\n7203,2026-10-08\nZZZ,2026-01-02\n")
    _, whole = pf.evaluate(repo, pf.DAILY, [("h", "h.csv", "timestamp")])
    assert whole[0].warn is False                       # 파일 최대 10-08 → 가려진다
    r = pf.evaluate_per_ticker(repo, pf.DAILY, "ticker", "h", "h.csv", "timestamp")
    assert r.warn and r.gap == 8                        # AAPL 09-25 → 자기 daily 10-07까지 평일 8일
    assert r.asof == date(2026, 9, 25)
    assert "종목 2개 중 1개" in r.note and "AAPL" in r.note and "7203" not in r.note.split(":")[1]
    assert "뺀 종목 1개" in r.note                     # ZZZ는 daily 기준이 없어 판정에서 빠진다


def test_종목별_모드는_종목마다_자기_날짜와_견준다(repo: Path) -> None:
    """미국 종목은 daily가 10-07이라 10-07이면 차이 0 — 전체 최신일(10-08)과 견주지 않는다."""
    _write(repo / "h.csv", "ticker,timestamp\nAAPL,2026-10-07\n7203,2026-10-07\n")
    r = pf.evaluate_per_ticker(repo, pf.DAILY, "ticker", "h", "h.csv", "timestamp")
    assert (r.gap, r.warn) == (1, False)


def test_종목별_모드_CLI(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(repo / "h.csv", "ticker,timestamp\nAAPL,2026-09-25\n7203,2026-10-08\n")
    argv = ["--repo", str(repo), "--per-ticker", "ticker", "--check", "h=h.csv:timestamp", "--strict"]
    assert pf.main(argv) == 1
    assert "종목 2개 중 1개" in capsys.readouterr().out


def test_멈춤_문턱_2일_늦음은_경고만_통과(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """--block-after 3: 영업일 1~3일 늦음은 경고만 내고 단계는 통과한다(2026-10-08 결정)."""
    _write(repo / "h.csv", "ticker,timestamp\nAAPL,2026-10-05\n7203,2026-10-08\n")   # AAPL: 10-05→10-07 = 2일
    argv = ["--repo", str(repo), "--per-ticker", "ticker", "--check", "h=h.csv:timestamp", "--block-after", "3"]
    assert pf.main(argv) == 0
    out = capsys.readouterr().out
    assert "::warning title=가격일 낡음 (h)::" in out and "::error" not in out


def test_멈춤_문턱_4일_늦음은_실패(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(repo / "h.csv", "ticker,timestamp\nAAPL,2026-10-01\n7203,2026-10-08\n")   # AAPL: 10-01→10-07 = 4일
    argv = ["--repo", str(repo), "--per-ticker", "ticker", "--check", "h=h.csv:timestamp", "--block-after", "3"]
    assert pf.main(argv) == 1
    out = capsys.readouterr().out
    assert "::error title=가격일 멈춤 (h)::" in out and "영업일 4일" in out


def test_멈춤_문턱은_미측정으로_멈추지_않는다(repo: Path) -> None:
    assert pf.main(["--repo", str(repo), "--check", "x=none.csv:px", "--block-after", "3"]) == 0


def test_멈춤_문턱은_경고_문턱보다_작을_수_없다(repo: Path) -> None:
    with pytest.raises(SystemExit):
        pf.main(["--repo", str(repo), "--check", "x=none.csv:px", "--block-after", "0"])
