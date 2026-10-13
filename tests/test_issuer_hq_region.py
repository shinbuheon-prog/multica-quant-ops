"""본사 지역 대장(`ops/ledgers/issuer_hq_region.csv`)이 명단과 맞고, 이중 상장이 한 발행자로 묶이는지 검사한다.

★ 왜 (2026-10-13)
  대표가 지역 분류 기준을 「상장 시장」에서 「본사 지역」으로 바꿨다(IPS §3.1). 그런데 레포에는 본사 지역을 담은 열이 없어
  시트 태깅 · 대시보드 · 7번 집중도가 각자 따로 정하게 될 판이었다. 한 곳에 두고, 종목을 편입할 때 add_ticker.py가
  한 줄을 같이 쓰며, 빠지면 `add_ticker.py --check`가 잡는다. 이 시험은 그 검사를 pytest에도 건다(Actions에만 걸어 두면
  로컬에서는 모른다).
"""

import csv
import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
HQ = REPO_ROOT / "ops" / "ledgers" / "issuer_hq_region.csv"


def _add_ticker():
    spec = importlib.util.spec_from_file_location("add_ticker_for_hq_test", REPO_ROOT / "tools" / "add_ticker.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rows() -> dict[str, dict[str, str]]:
    with HQ.open(encoding="utf-8-sig", newline="") as fh:
        return {r["ticker"]: r for r in csv.DictReader(fh)}


def test_add_ticker_check_passes_on_the_repo_ledgers() -> None:
    mod = _add_ticker()
    assert mod.check(str(REPO_ROOT), None) is True


def test_add_ticker_self_test_passes() -> None:
    assert _add_ticker().self_test() is True


def test_dual_listed_issuers_share_one_issuer_and_one_region() -> None:
    rows = _rows()
    assert (rows["MUFG"]["issuer"], rows["8306"]["issuer"]) == ("MUFG", "MUFG")
    assert (rows["MUFG"]["hq_region"], rows["8306"]["hq_region"]) == ("일본", "일본")
    assert (rows["BABA"]["issuer"], rows["9988"]["issuer"]) == ("BABA", "BABA")
    assert (rows["BABA"]["hq_region"], rows["9988"]["hq_region"]) == ("중국+홍콩", "중국+홍콩")


def test_boss_confirmed_rows_are_the_dual_listings_and_the_seven_us_listed_exceptions() -> None:
    # 세션이 정한 값은 「세션제안」이다. 대표확정은 대표가 값을 말한 줄뿐이다:
    # MUFG·8306=일본, BABA·9988=중국+홍콩, 그리고 10-13 지시로 미국 거래소 상장 7종목=미국.
    confirmed = sorted(t for t, r in _rows().items() if r["status"] == "대표확정")
    assert confirmed == sorted(["8306", "9988", "BABA", "MUFG", "MDT", "ETN", "CCJ", "CRSP", "QBTS", "ARQQ", "POET"])


def test_us_listed_exceptions_are_us_and_say_they_are_exceptions_to_the_hq_rule() -> None:
    rows = _rows()
    for t in ("MDT", "ETN", "CCJ", "CRSP", "QBTS", "ARQQ", "POET"):
        assert rows[t]["hq_region"] == "미국", t
        assert "예외" in rows[t]["basis"], f"{t}: 본사 기준의 예외라는 말이 근거에 있어야 한다"
