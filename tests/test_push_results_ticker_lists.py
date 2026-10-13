"""`tools/push_results.ps1`이 종목 수집 목록을 빠짐없이 커밋 대상으로 두는지 검사한다.

★ 왜 이 시험이 있는가 (2026-10-13)
  add_ticker.py는 거래소를 늘릴 때마다(홍콩·상해 10-08, 선전·뉴욕 10-13) 수집 목록 파일을 하나씩 더했지만
  push_results.ps1의 「종목 편입 자리」 목록은 tickers.txt · tickers_jp.txt에서 멈춰 있었다.
  그래서 현대모비스(012330)가 관심종목 대장에는 들어가고 tickers_kr.txt에는 안 들어간 채 푸시돼
  main에서 `add_ticker.py --check`가 NG가 됐다. 목록을 손으로 맞추는 데서 끝내지 않고 값으로 검사한다.
"""

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _price_only_ticker_files() -> set[str]:
    spec = importlib.util.spec_from_file_location("add_ticker_for_push_test", REPO_ROOT / "tools" / "add_ticker.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {"ops/" + row[3] for row in mod.PRICE_ONLY.values()}


def _hq_ledger_file() -> str:
    spec = importlib.util.spec_from_file_location("add_ticker_for_push_test_hq", REPO_ROOT / "tools" / "add_ticker.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return "ops/ledgers/" + mod.HQ_FILE


def test_every_price_only_ticker_list_is_in_the_push_results_file_list() -> None:
    files = _price_only_ticker_files()
    assert files, "add_ticker.PRICE_ONLY에서 수집 목록 파일을 하나도 못 읽었다 — 검사가 빈 채 통과한다"
    text = (REPO_ROOT / "tools" / "push_results.ps1").read_text(encoding="utf-8-sig")
    missing = sorted(f for f in files if f'"{f}"' not in text)
    assert not missing, (
        "push_results.ps1의 커밋 대상 목록에 없는 수집 목록: " + ", ".join(missing)
        + " — 종목을 편입해도 이 파일이 푸시되지 않아 main 수집 목록과 관심종목 대장이 어긋납니다."
    )


def test_the_ticker_lists_named_in_the_push_results_file_exist_in_the_repo() -> None:
    for name in _price_only_ticker_files():
        assert (REPO_ROOT / name).is_file(), f"{name} 이(가) 레포에 없다 — add_ticker가 쓰는 수집 목록이다"


def test_the_hq_region_ledger_add_ticker_writes_is_in_the_push_results_file_list() -> None:
    # add_ticker.py는 종목마다 본사 지역 대장에도 한 줄을 쓴다. 이 파일이 목록에 없으면 수집 목록 때와 같은 일이 되풀이된다.
    name = _hq_ledger_file()
    text = (REPO_ROOT / "tools" / "push_results.ps1").read_text(encoding="utf-8-sig")
    assert f'"{name}"' in text, f"push_results.ps1의 커밋 대상 목록에 {name} 이(가) 없다"
    assert (REPO_ROOT / name).is_file()
