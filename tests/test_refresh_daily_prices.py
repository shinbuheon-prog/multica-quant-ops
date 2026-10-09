from datetime import UTC, date, datetime, time
from pathlib import Path

import pytest

from multica_quant_ops.data.providers.base import MarketQuote
from multica_quant_ops.data.providers.usage import (
    DailyCallLimitExceededError,
    ProviderRateLimitError,
)
from multica_quant_ops.data.refresh_daily_prices import (
    PriceRow,
    collect_alphavantage_api_keys,
    expected_trading_day,
    load_cursor,
    load_existing_prices,
    load_ticker_list,
    main,
    next_cursor_after,
    parse_close_utc,
    refresh_prices,
    run,
    save_cursor,
    select_not_fresh,
    select_ticker_batch,
    usage_file_for_key,
    write_prices_csv,
)

NOW = datetime(2026, 9, 3, 0, 0, tzinfo=UTC)


class _StubProvider:
    """Returns a canned quote per ticker, or raises for tickers in `failing`."""

    def __init__(self, quotes: dict[str, MarketQuote], failing: set[str] | None = None) -> None:
        self.quotes = quotes
        self.failing = failing or set()

    def fetch_quote(self, symbol: str) -> MarketQuote:
        if symbol in self.failing:
            raise ValueError(f"no data for {symbol}")
        return self.quotes[symbol]

    def fetch_daily_closes(self, symbol: str, limit: int) -> list[float]:
        raise NotImplementedError


def _quote(symbol: str, close: float) -> MarketQuote:
    return MarketQuote(
        symbol=symbol,
        latest_trading_day=date(2026, 9, 2),
        open_price=close - 1,
        high_price=close + 1,
        low_price=close - 2,
        price=close,
        previous_close=close - 0.5,
        volume=1000,
        change_percent=0.01,
    )


def test_load_ticker_list_skips_blank_lines_and_comments(tmp_path: Path) -> None:
    path = tmp_path / "tickers.txt"
    path.write_text("AAPL\n# comment\n\nmsft\n  tsla  \n", encoding="utf-8")

    assert load_ticker_list(path) == ["AAPL", "MSFT", "TSLA"]


def test_load_ticker_list_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_ticker_list(tmp_path / "does-not-exist.txt")


def test_refresh_prices_all_succeed() -> None:
    provider = _StubProvider({"AAPL": _quote("AAPL", 200.0), "MSFT": _quote("MSFT", 400.0)})

    results, failures = refresh_prices(["AAPL", "MSFT"], provider, existing={}, now=NOW)

    assert failures == []
    assert results["AAPL"].close_price == 200.0
    assert results["AAPL"].stale is False
    assert results["MSFT"].close_price == 400.0


def test_refresh_prices_falls_back_to_previous_row_on_failure() -> None:
    provider = _StubProvider({"AAPL": _quote("AAPL", 200.0)}, failing={"MSFT"})
    previous_msft = PriceRow(
        ticker="MSFT",
        trading_day=date(2026, 8, 28),
        open_price=390.0,
        high_price=395.0,
        low_price=385.0,
        close_price=392.0,
        volume=500,
        updated_at=datetime(2026, 8, 28, tzinfo=UTC),
        source="stooq",
        stale=False,
    )

    results, failures = refresh_prices(
        ["AAPL", "MSFT"], provider, existing={"MSFT": previous_msft}, now=NOW
    )

    assert failures == [("MSFT", "no data for MSFT")]
    assert results["MSFT"].close_price == 392.0  # carried forward, not blanked
    assert results["MSFT"].stale is True
    assert results["AAPL"].stale is False


def test_refresh_prices_ticker_with_no_history_and_failure_is_simply_missing() -> None:
    provider = _StubProvider({}, failing={"NEWCO"})

    results, failures = refresh_prices(["NEWCO"], provider, existing={}, now=NOW)

    assert "NEWCO" not in results
    assert failures == [("NEWCO", "no data for NEWCO")]


def test_write_and_load_prices_csv_roundtrip(tmp_path: Path) -> None:
    output = tmp_path / "prices" / "daily_prices.csv"
    rows = {
        "AAPL": PriceRow(
            ticker="AAPL",
            trading_day=date(2026, 9, 2),
            open_price=199.0,
            high_price=201.0,
            low_price=198.0,
            close_price=200.0,
            volume=1000,
            updated_at=NOW,
            source="stooq",
            stale=False,
        )
    }

    write_prices_csv(output, rows)
    loaded = load_existing_prices(output)

    assert loaded == rows


def test_load_existing_prices_missing_file_returns_empty_dict(tmp_path: Path) -> None:
    assert load_existing_prices(tmp_path / "nope.csv") == {}


def test_run_end_to_end_writes_csv_and_preserves_stale_row(tmp_path: Path) -> None:
    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\nMSFT\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"

    write_prices_csv(
        output_file,
        {
            "MSFT": PriceRow(
                ticker="MSFT",
                trading_day=date(2026, 8, 28),
                open_price=390.0,
                high_price=395.0,
                low_price=385.0,
                close_price=392.0,
                volume=500,
                updated_at=datetime(2026, 8, 28, tzinfo=UTC),
                source="stooq",
                stale=False,
            )
        },
    )

    provider = _StubProvider({"AAPL": _quote("AAPL", 200.0)}, failing={"MSFT"})
    exit_code = run(tickers_file, output_file, provider=provider)

    assert exit_code == 0
    reloaded = load_existing_prices(output_file)
    assert reloaded["AAPL"].close_price == 200.0
    assert reloaded["MSFT"].close_price == 392.0
    assert reloaded["MSFT"].stale is True


def test_run_passes_api_key_to_default_stooq_provider_when_none_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stooq's endpoint has required a key since 2026-03 (docs 9-7) -- when the
    caller doesn't supply a provider directly, run() must build the default
    StooqMarketDataProvider with whatever api_key it was given, not silently
    drop it.
    """
    import multica_quant_ops.data.refresh_daily_prices as refresh_module

    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"

    captured: dict[str, object] = {}

    class _CapturingProvider:
        def __init__(self, api_key: str | None = None) -> None:
            captured["api_key"] = api_key

        def fetch_quote(self, symbol: str) -> MarketQuote:
            raise ValueError("no data")

    monkeypatch.setattr(refresh_module, "StooqMarketDataProvider", _CapturingProvider)

    run(tickers_file, output_file, api_key="test-key-456")

    assert captured["api_key"] == "test-key-456"


def test_main_provider_stooq_reads_stooq_api_key_from_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import multica_quant_ops.data.refresh_daily_prices as refresh_module

    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"

    captured: dict[str, object] = {}

    def _fake_run(
        tickers_file_arg: Path,
        output_file_arg: Path,
        provider: object | None = None,
        **kwargs: object,
    ) -> int:
        captured["provider"] = provider
        return 0

    monkeypatch.setattr(refresh_module, "run", _fake_run)
    monkeypatch.setenv("STOOQ_API_KEY", "env-key-789")

    exit_code = main(
        ["--provider", "stooq", "--tickers-file", str(tickers_file), "--output", str(output_file)]
    )

    assert exit_code == 0
    assert captured["provider"].api_key == "env-key-789"  # type: ignore[attr-defined]


def test_main_provider_stooq_defaults_to_no_api_key_when_env_var_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import multica_quant_ops.data.refresh_daily_prices as refresh_module

    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"

    captured: dict[str, object] = {}

    def _fake_run(
        tickers_file_arg: Path,
        output_file_arg: Path,
        provider: object | None = None,
        **kwargs: object,
    ) -> int:
        captured["provider"] = provider
        return 0

    monkeypatch.setattr(refresh_module, "run", _fake_run)
    monkeypatch.delenv("STOOQ_API_KEY", raising=False)

    main(
        ["--provider", "stooq", "--tickers-file", str(tickers_file), "--output", str(output_file)]
    )

    assert captured["provider"].api_key is None  # type: ignore[attr-defined]


def test_main_defaults_to_alphavantage_provider_and_requires_its_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"

    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)

    with pytest.raises(SystemExit):
        main(["--tickers-file", str(tickers_file), "--output", str(output_file)])


def test_main_defaults_to_alphavantage_provider_when_key_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import multica_quant_ops.data.refresh_daily_prices as refresh_module
    from multica_quant_ops.data.providers.alphavantage import AlphaVantageMarketDataProvider

    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"

    captured: dict[str, object] = {}

    def _fake_run(
        tickers_file_arg: Path,
        output_file_arg: Path,
        provider: object | None = None,
        **kwargs: object,
    ) -> int:
        captured["provider"] = provider
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(refresh_module, "run", _fake_run)
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "av-key-123")

    exit_code = main(["--tickers-file", str(tickers_file), "--output", str(output_file)])

    assert exit_code == 0
    assert isinstance(captured["provider"], AlphaVantageMarketDataProvider)
    assert captured["provider"].api_key == "av-key-123"  # type: ignore[attr-defined]
    assert captured["source_name"] == "alphavantage"
    assert captured["batch_size"] == 20
    assert captured["cursor_file"] == Path("ops/prices/refresh_cursor.txt")


def test_select_ticker_batch_takes_batch_size_from_cursor() -> None:
    tickers = ["A", "B", "C", "D", "E"]

    batch, next_cursor = select_ticker_batch(tickers, cursor=0, batch_size=2)

    assert batch == ["A", "B"]
    assert next_cursor == 2


def test_select_ticker_batch_wraps_around_the_end_of_the_list() -> None:
    tickers = ["A", "B", "C", "D", "E"]

    batch, next_cursor = select_ticker_batch(tickers, cursor=4, batch_size=3)

    assert batch == ["E", "A", "B"]
    assert next_cursor == 2


def test_select_ticker_batch_caps_at_the_full_list_when_batch_size_is_larger() -> None:
    tickers = ["A", "B", "C"]

    batch, next_cursor = select_ticker_batch(tickers, cursor=0, batch_size=10)

    assert batch == ["A", "B", "C"]
    assert next_cursor == 0


def test_select_ticker_batch_handles_empty_ticker_list() -> None:
    assert select_ticker_batch([], cursor=0, batch_size=5) == ([], 0)


def test_load_cursor_missing_file_returns_zero(tmp_path: Path) -> None:
    assert load_cursor(tmp_path / "nope.txt") == 0


def test_load_cursor_ignores_corrupt_content(tmp_path: Path) -> None:
    path = tmp_path / "cursor.txt"
    path.write_text("not-a-number", encoding="utf-8")

    assert load_cursor(path) == 0


def test_save_and_load_cursor_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "cursor.txt"

    save_cursor(path, 17)

    assert load_cursor(path) == 17


def test_run_with_rotation_only_fetches_this_runs_batch_and_keeps_the_rest(
    tmp_path: Path,
) -> None:
    """With a 4-ticker universe and batch_size=2, one run must only spend
    provider calls on 2 of them, and the other 2 must keep whatever row they
    already had -- this is the free-tier rotation from
    docs/FUNDAMENTALS_INTEGRATION.md 9-10, not a failure.
    """
    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\nMSFT\nGOOGL\nAMZN\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"
    cursor_file = tmp_path / "cursor.txt"

    existing_googl = PriceRow(
        ticker="GOOGL",
        trading_day=date(2026, 8, 20),
        open_price=100.0,
        high_price=101.0,
        low_price=99.0,
        close_price=100.5,
        volume=10,
        updated_at=datetime(2026, 8, 20, tzinfo=UTC),
        source="alphavantage",
        stale=False,
    )
    write_prices_csv(output_file, {"GOOGL": existing_googl})

    provider = _StubProvider({"AAPL": _quote("AAPL", 200.0), "MSFT": _quote("MSFT", 400.0)})

    exit_code = run(
        tickers_file, output_file, provider=provider, cursor_file=cursor_file, batch_size=2
    )

    assert exit_code == 0
    reloaded = load_existing_prices(output_file)
    assert reloaded["AAPL"].close_price == 200.0
    assert reloaded["MSFT"].close_price == 400.0
    # GOOGL wasn't in this run's batch at all -- untouched, not marked stale.
    assert reloaded["GOOGL"] == existing_googl
    assert "AMZN" not in reloaded
    assert load_cursor(cursor_file) == 2


def test_run_with_rotation_advances_cursor_across_successive_runs(tmp_path: Path) -> None:
    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\nMSFT\nGOOGL\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"
    cursor_file = tmp_path / "cursor.txt"

    provider = _StubProvider(
        {
            "AAPL": _quote("AAPL", 200.0),
            "MSFT": _quote("MSFT", 400.0),
            "GOOGL": _quote("GOOGL", 150.0),
        }
    )

    run(tickers_file, output_file, provider=provider, cursor_file=cursor_file, batch_size=2)
    assert load_cursor(cursor_file) == 2

    run(tickers_file, output_file, provider=provider, cursor_file=cursor_file, batch_size=2)
    assert load_cursor(cursor_file) == 1  # wrapped around after GOOGL

    reloaded = load_existing_prices(output_file)
    assert set(reloaded) == {"AAPL", "MSFT", "GOOGL"}


def test_collect_alphavantage_api_keys_returns_only_primary_when_no_extras() -> None:
    assert collect_alphavantage_api_keys({"ALPHAVANTAGE_API_KEY": "av-key-123"}) == ["av-key-123"]


def test_collect_alphavantage_api_keys_returns_empty_list_when_unset() -> None:
    assert collect_alphavantage_api_keys({}) == []


def test_collect_alphavantage_api_keys_picks_up_numbered_extras_in_order() -> None:
    env = {
        "ALPHAVANTAGE_API_KEY": "key-1",
        "ALPHAVANTAGE_API_KEY_2": "key-2",
        "ALPHAVANTAGE_API_KEY_3": "key-3",
    }

    assert collect_alphavantage_api_keys(env) == ["key-1", "key-2", "key-3"]


def test_collect_alphavantage_api_keys_stops_at_the_first_missing_suffix() -> None:
    # _4 is set but _3 (the gap right before it) is not -- numbering must be
    # contiguous from 2, so collection stops at the gap and _4 is ignored.
    env = {
        "ALPHAVANTAGE_API_KEY": "key-1",
        "ALPHAVANTAGE_API_KEY_2": "key-2",
        "ALPHAVANTAGE_API_KEY_4": "key-4",
    }

    assert collect_alphavantage_api_keys(env) == ["key-1", "key-2"]


def test_collect_alphavantage_api_keys_treats_blank_extras_as_unset() -> None:
    env = {"ALPHAVANTAGE_API_KEY": "key-1", "ALPHAVANTAGE_API_KEY_2": ""}

    assert collect_alphavantage_api_keys(env) == ["key-1"]


def test_usage_file_for_key_one_keeps_the_original_path() -> None:
    base = Path("ops/prices/alphavantage_usage.json")

    assert usage_file_for_key(base, 1) == base


def test_usage_file_for_key_two_and_three_get_sibling_files() -> None:
    base = Path("ops/prices/alphavantage_usage.json")

    assert usage_file_for_key(base, 2) == Path("ops/prices/alphavantage_usage_2.json")
    assert usage_file_for_key(base, 3) == Path("ops/prices/alphavantage_usage_3.json")


def test_main_builds_multi_key_provider_but_keeps_the_default_batch_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Extra keys give MultiKeyAlphaVantageProvider backup capacity within a
    run, but must NOT grow --batch-size's default -- a real run showed extra
    keys don't reliably raise the total daily throughput (9-12), so growing
    the batch on the assumption they would would risk permanently starving
    whichever tickers land after the real cutoff every day."""
    import multica_quant_ops.data.refresh_daily_prices as refresh_module
    from multica_quant_ops.data.providers.alphavantage import MultiKeyAlphaVantageProvider

    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\nMSFT\nGOOGL\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"

    captured: dict[str, object] = {}

    def _fake_run(
        tickers_file_arg: Path,
        output_file_arg: Path,
        provider: object | None = None,
        **kwargs: object,
    ) -> int:
        captured["provider"] = provider
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(refresh_module, "run", _fake_run)
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "key-1")
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY_2", "key-2")

    exit_code = main(["--tickers-file", str(tickers_file), "--output", str(output_file)])

    assert exit_code == 0
    assert isinstance(captured["provider"], MultiKeyAlphaVantageProvider)
    assert captured["batch_size"] == 20  # unchanged by having 2 keys registered


def test_main_respects_explicit_batch_size_even_with_multiple_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import multica_quant_ops.data.refresh_daily_prices as refresh_module

    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\nMSFT\nGOOGL\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"

    captured: dict[str, object] = {}

    def _fake_run(
        tickers_file_arg: Path,
        output_file_arg: Path,
        provider: object | None = None,
        **kwargs: object,
    ) -> int:
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(refresh_module, "run", _fake_run)
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "key-1")
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY_2", "key-2")

    exit_code = main(
        ["--tickers-file", str(tickers_file), "--output", str(output_file), "--batch-size", "1"]
    )

    assert exit_code == 0
    assert captured["batch_size"] == 1


def test_run_reports_provider_usage_snapshot_when_available(tmp_path: Path) -> None:
    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("AAPL\n", encoding="utf-8")
    output_file = tmp_path / "daily_prices.csv"

    class _UsageSnapshot:
        date = "2026-09-03"
        used_calls = 5
        daily_limit = 25
        remaining_calls = 20

    class _ProviderWithUsage(_StubProvider):
        @property
        def last_usage_snapshot(self) -> _UsageSnapshot:
            return _UsageSnapshot()

    provider = _ProviderWithUsage({"AAPL": _quote("AAPL", 200.0)})

    exit_code = run(tickers_file, output_file, provider=provider)

    assert exit_code == 0  # the important thing: a usage snapshot never breaks the run


# ── 2026-10-08: 한도 소진으로 시도도 못 한 종목에서 커서를 멈춘다 ─────────────────────
# 10-07 실행에서 Alpha Vantage가 묶음 20종목을 첫 호출부터 한도로 거절했는데 커서가 넘어가,
# FORM..LHX가 10-01 값(stale)에 한 바퀴 동안 머물렀다.

class _QuotaAfterProvider(_StubProvider):
    """`allow`번째 호출까지는 답하고, 그 뒤로는 한도 소진(AV와 같은 예외)으로 거절한다."""

    def __init__(self, quotes: dict[str, MarketQuote], allow: int, failing: set[str] | None = None) -> None:
        super().__init__(quotes, failing)
        self.allow = allow
        self.calls = 0

    def fetch_quote(self, symbol: str) -> MarketQuote:
        self.calls += 1
        if self.calls == self.allow + 1:
            raise ProviderRateLimitError("our standard API rate limit is 25 requests per day")
        if self.calls > self.allow + 1:
            raise DailyCallLimitExceededError("Every configured Alpha Vantage key is exhausted for today.")
        return super().fetch_quote(symbol)


def _universe(tmp_path: Path, names: list[str]) -> tuple[Path, Path, Path]:
    tickers_file = tmp_path / "tickers.txt"
    tickers_file.write_text("\n".join(names) + "\n", encoding="utf-8")
    return tickers_file, tmp_path / "daily_prices.csv", tmp_path / "cursor.txt"


def test_next_cursor_after_keeps_the_plan_without_quota_failures() -> None:
    assert next_cursor_after(2, 6, ["C", "D"], [], 4) == 4


def test_next_cursor_after_stops_at_the_first_quota_refused_ticker() -> None:
    # 묶음 [C, D, E] (시작 2) 중 D부터 한도 거절 → 다음 실행은 D(3)부터
    assert next_cursor_after(2, 6, ["C", "D", "E"], ["D", "E"], 5) == 3


def test_next_cursor_after_wraps_around_the_list() -> None:
    assert next_cursor_after(5, 6, ["F", "A"], ["A"], 1) == 0


def test_run_does_not_advance_cursor_when_the_whole_batch_is_quota_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """10-07 재현: 첫 호출부터 한도 거절 → 커서는 그대로, 경고 한 줄."""
    names = ["AAPL", "MSFT", "GOOGL", "AMZN"]
    tickers_file, output_file, cursor_file = _universe(tmp_path, names)
    save_cursor(cursor_file, 1)
    provider = _QuotaAfterProvider({n: _quote(n, 100.0) for n in names}, allow=0)

    run(tickers_file, output_file, provider=provider, cursor_file=cursor_file, batch_size=2,
        source_name="alphavantage")

    assert load_cursor(cursor_file) == 1
    out = capsys.readouterr().out
    assert "Cursor held at 1 (not 3)" in out
    assert "Fetched 0/2 fresh" in out
    assert "::warning title=No fresh prices (alphavantage)::" in out
    assert "rate limit" in out


def test_run_holds_cursor_at_the_first_quota_refusal_mid_batch(tmp_path: Path) -> None:
    """앞 2종목은 받고 셋째부터 한도 거절 → 다음 실행은 셋째부터 다시."""
    names = ["A", "B", "C", "D", "E", "F"]
    tickers_file, output_file, cursor_file = _universe(tmp_path, names)
    provider = _QuotaAfterProvider({n: _quote(n, 10.0) for n in names}, allow=2)

    run(tickers_file, output_file, provider=provider, cursor_file=cursor_file, batch_size=4)

    assert load_cursor(cursor_file) == 2
    rows = load_existing_prices(output_file)
    assert {"A", "B"} <= set(rows) and not rows["A"].stale


def test_run_still_advances_past_a_per_symbol_failure(tmp_path: Path) -> None:
    """종목 자체 오류(데이터 없음)는 커서를 붙잡지 않는다 — 죽은 종목 하나가 순환을 멈추면 안 된다."""
    names = ["A", "B", "C", "D"]
    tickers_file, output_file, cursor_file = _universe(tmp_path, names)
    provider = _StubProvider({n: _quote(n, 10.0) for n in names}, failing={"A"})

    run(tickers_file, output_file, provider=provider, cursor_file=cursor_file, batch_size=2)

    assert load_cursor(cursor_file) == 2


def test_run_reports_fresh_and_stale_separately(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """stale로 유지한 행을 「갱신」으로 세지 않는다(10-07 로그는 전부 실패인데 Refreshed 20/20)."""
    names = ["AAPL", "MSFT"]
    tickers_file, output_file, _ = _universe(tmp_path, names)
    old = PriceRow(
        ticker="MSFT", trading_day=date(2026, 8, 20), open_price=1.0, high_price=1.0, low_price=1.0,
        close_price=1.0, volume=1, updated_at=datetime(2026, 8, 20, tzinfo=UTC), source="alphavantage",
        stale=False,
    )
    write_prices_csv(output_file, {"MSFT": old})
    provider = _StubProvider({"AAPL": _quote("AAPL", 200.0)}, failing={"MSFT"})

    run(tickers_file, output_file, provider=provider)

    out = capsys.readouterr().out
    assert "Fetched 1/2 fresh in this run's batch, 1 kept the previous price (stale), 0 have none" in out
    assert "::warning" not in out


# ── 2026-10-08 C: 미국 종목은 야후로 전부 받고, AV는 야후가 못 받은 종목만(--only-stale) ─────


def _row(t: str, day: date, stale: bool = False) -> PriceRow:
    return PriceRow(
        ticker=t, trading_day=day, open_price=1.0, high_price=1.0, low_price=1.0, close_price=1.0,
        volume=1, updated_at=datetime(2026, 10, 8, tzinfo=UTC), source="yahoo", stale=stale,
    )


def test_select_not_fresh_picks_missing_stale_and_behind_oldest_first() -> None:
    existing = {
        "A": _row("A", date(2026, 10, 7)),                # 신선 — 제외
        "B": _row("B", date(2026, 10, 1), stale=True),    # stale — 가장 오래됨
        "C": _row("C", date(2026, 10, 6)),                # 최신(10-07)보다 뒤처짐
    }
    out = select_not_fresh(["A", "B", "C", "D"], existing, lambda t: t, None)
    assert out == ["D", "B", "C"]                           # 없음(D) → 10-01 → 10-06


def test_select_not_fresh_respects_the_limit_and_is_empty_when_all_fresh() -> None:
    existing = {t: _row(t, date(2026, 10, 7)) for t in "ABC"}
    assert select_not_fresh(list("ABC"), existing, lambda t: t, 2) == []
    existing["B"] = _row("B", date(2026, 10, 1), stale=True)
    existing["C"] = _row("C", date(2026, 10, 2), stale=True)
    assert select_not_fresh(list("ABC"), existing, lambda t: t, 1) == ["B"]


def test_select_not_fresh_cycles_through_a_long_outage() -> None:
    """야후가 며칠 죽어도 AV가 같은 앞 N종목만 받지 않는다 — 받은 종목은 최신이 되어 뒤로 밀린다."""
    existing = {t: _row(t, date(2026, 10, 1), stale=True) for t in "ABCD"}
    first = select_not_fresh(list("ABCD"), existing, lambda t: t, 2)
    for t in first:
        existing[t] = _row(t, date(2026, 10, 7))
    second = select_not_fresh(list("ABCD"), existing, lambda t: t, 2)
    assert first == ["A", "B"] and second == ["C", "D"]


def test_run_only_stale_fetches_only_the_gaps_and_leaves_the_cursor_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    names = ["AAPL", "MSFT", "GOOGL"]
    tickers_file, output_file, cursor_file = _universe(tmp_path, names)
    save_cursor(cursor_file, 7)
    write_prices_csv(output_file, {
        "AAPL": _row("AAPL", date(2026, 9, 2)),
        "MSFT": _row("MSFT", date(2026, 8, 20), stale=True),
        "GOOGL": _row("GOOGL", date(2026, 9, 2)),
    })
    provider = _StubProvider({n: _quote(n, 10.0) for n in names})

    run(tickers_file, output_file, provider=provider, cursor_file=None, batch_size=20,
        source_name="alphavantage", only_stale=True)

    rows = load_existing_prices(output_file)
    assert rows["MSFT"].source == "alphavantage" and not rows["MSFT"].stale
    assert rows["AAPL"].source == "yahoo"                   # 신선한 행은 건드리지 않는다
    assert load_cursor(cursor_file) == 7                    # 순환 커서는 쓰지 않는다
    assert "--only-stale: 1/3 ticker(s) not fresh; attempting 1" in capsys.readouterr().out


def test_run_only_stale_makes_no_calls_when_everything_is_fresh(tmp_path: Path) -> None:
    names = ["AAPL", "MSFT"]
    tickers_file, output_file, _ = _universe(tmp_path, names)
    write_prices_csv(output_file, {t: _row(t, date(2026, 9, 2)) for t in names})

    class _Boom(_StubProvider):
        def fetch_quote(self, symbol: str) -> MarketQuote:
            raise AssertionError("AV must not be called when Yahoo already covered everything")

    assert run(tickers_file, output_file, provider=_Boom({}), batch_size=20, only_stale=True) == 0


def test_main_only_stale_passes_through_for_alphavantage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    def fake_run(*args: object, **kwargs: object) -> int:
        captured.update(kwargs)
        return 0

    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "k")
    monkeypatch.setattr("multica_quant_ops.data.refresh_daily_prices.run", fake_run)
    tickers = tmp_path / "t.txt"
    tickers.write_text("AAPL\n", encoding="utf-8")
    main(["--tickers-file", str(tickers), "--output", str(tmp_path / "o.csv"), "--only-stale",
          "--alphavantage-usage-file", str(tmp_path / "u.json")])
    assert captured["only_stale"] is True and captured["cursor_file"] is None and captured["batch_size"] == 20


def test_workflow_runs_yahoo_for_the_us_list_before_the_alphavantage_backup() -> None:
    """미국 목록은 Yahoo가 먼저 전부 받고, AV는 --only-stale 예비로만 뒤에 돈다(2026-10-08)."""
    yaml = pytest.importorskip("yaml")
    wf = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "refresh-daily-prices.yml"
    steps = yaml.safe_load(wf.read_text(encoding="utf-8"))["jobs"]["refresh-prices"]["steps"]
    us = [s for s in steps if "--tickers-file ops/tickers.txt" in s.get("run", "")]
    assert len(us) == 2
    assert "--provider yahoo" in us[0]["run"]
    assert "--only-stale" in us[1]["run"] and "--provider" not in us[1]["run"]   # 기본값 = alphavantage


def test_workflow_guards_every_pip_install() -> None:
    """설치 실패가 단계를 끊으면 AV 예비·다른 시장·커밋이 통째로 안 돈다(bash -e) — 리뷰 지적 2026-10-08."""
    wf = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "refresh-daily-prices.yml"
    lines = [ln.strip() for ln in wf.read_text(encoding="utf-8").splitlines() if ln.strip().startswith("pip install")]
    assert lines, "pip install 줄이 없어졌다 — 시험을 다시 본다"
    assert all("||" in ln for ln in lines), lines


# ── 2026-10-09: 예상 거래일 검사 — 「fresh」는 날짜를 보장하지 않는다 ──────────────────
# 첫 Yahoo 실행(10-09 01:20 UTC = 뉴욕 10-08 저녁)이 70종목 모두 10-07을 주고도 70/70 fresh였다.

US_CLOSE = time(21, 0)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 10, 9, 1, 20, tzinfo=UTC), date(2026, 10, 8)),    # 그 실행: 목 장 마감 뒤
        (datetime(2026, 10, 8, 15, 0, tzinfo=UTC), date(2026, 10, 7)),    # 목 장중 → 수요일
        (datetime(2026, 10, 8, 21, 0, tzinfo=UTC), date(2026, 10, 8)),    # 마감 시각 정각
        (datetime(2026, 10, 12, 1, 0, tzinfo=UTC), date(2026, 10, 9)),    # 월 새벽 → 금요일
        (datetime(2026, 10, 10, 12, 0, tzinfo=UTC), date(2026, 10, 9)),   # 토요일 → 금요일
    ],
)
def test_expected_trading_day(now: datetime, expected: date) -> None:
    assert expected_trading_day(now, US_CLOSE) == expected


def test_parse_close_utc() -> None:
    assert parse_close_utc("21:00") == time(21, 0)
    with pytest.raises(ValueError):
        parse_close_utc("noon")


def _old_quote(symbol: str, day: date, close: float) -> MarketQuote:
    q = _quote(symbol, close)
    return MarketQuote(
        symbol=q.symbol, latest_trading_day=day, open_price=q.open_price, high_price=q.high_price,
        low_price=q.low_price, price=q.price, previous_close=q.previous_close, volume=q.volume,
        change_percent=q.change_percent,
    )


def test_run_warns_when_fresh_rows_are_older_than_the_expected_day(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """10-09 재현: 공급자가 답은 했지만 하루 전 날짜를 줬다 → 신선 2/2여도 경고."""
    tickers_file, output_file, _ = _universe(tmp_path, ["AAPL", "MSFT"])
    provider = _StubProvider({
        "AAPL": _old_quote("AAPL", date(2026, 10, 7), 1.0),
        "MSFT": _old_quote("MSFT", date(2026, 10, 8), 1.0),
    })
    run(tickers_file, output_file, provider=provider, source_name="yahoo",
        expect_close_utc=US_CLOSE, now=datetime(2026, 10, 9, 1, 20, tzinfo=UTC))
    out = capsys.readouterr().out
    assert "Fetched 2/2 fresh" in out
    assert "Expected trading day 2026-10-08 (close 21:00 UTC): 1/2 fresh row(s) carry an older date." in out
    assert "::warning title=Prices older than expected (yahoo)::1 ticker(s) answered with 2026-10-07" in out
    assert "AAPL" in out.split("::warning")[1]


def test_run_without_expectation_prints_nothing_extra(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tickers_file, output_file, _ = _universe(tmp_path, ["AAPL"])
    run(tickers_file, output_file, provider=_StubProvider({"AAPL": _old_quote("AAPL", date(2026, 10, 1), 1.0)}))
    assert "Expected trading day" not in capsys.readouterr().out


def test_select_not_fresh_with_expected_picks_a_whole_list_that_is_one_day_late() -> None:
    """70종목이 모두 10-07이면 「가장 새 신선한 행」과 같아 예전 규칙으로는 0개 — 예상일을 주면 전부."""
    existing = {t: _row(t, date(2026, 10, 7)) for t in "ABC"}
    assert select_not_fresh(list("ABC"), existing, lambda t: t, None) == []
    assert select_not_fresh(list("ABC"), existing, lambda t: t, None, date(2026, 10, 8)) == list("ABC")


def test_run_only_stale_backs_up_rows_older_than_expected(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    names = ["AAPL", "MSFT", "GOOGL"]
    tickers_file, output_file, _ = _universe(tmp_path, names)
    write_prices_csv(output_file, {t: _row(t, date(2026, 10, 7)) for t in names})
    provider = _StubProvider({n: _old_quote(n, date(2026, 10, 8), 5.0) for n in names})
    run(tickers_file, output_file, provider=provider, batch_size=2, source_name="alphavantage",
        only_stale=True, expect_close_utc=US_CLOSE, now=datetime(2026, 10, 9, 1, 21, tzinfo=UTC))
    rows = load_existing_prices(output_file)
    assert "--only-stale: 3/3 ticker(s) not fresh; attempting 2" in capsys.readouterr().out
    assert sorted(t for t in names if rows[t].trading_day == date(2026, 10, 8)) == ["AAPL", "MSFT"]


def test_workflow_us_steps_expect_the_us_close() -> None:
    yaml = pytest.importorskip("yaml")
    wf = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "refresh-daily-prices.yml"
    steps = yaml.safe_load(wf.read_text(encoding="utf-8"))["jobs"]["refresh-prices"]["steps"]
    usd = [s["run"] for s in steps if "--currency USD" in s.get("run", "")]
    assert len(usd) == 3 and all("--expect-close-utc 21:00" in r for r in usd)


@pytest.mark.parametrize("provider", ["alphavantage", "stooq", "yahoo"])
def test_main_forwards_expect_close_utc_for_every_provider(
    provider: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """stooq 분기만 빠뜨렸다 — 2026-10-09 Codex 리뷰 지적."""
    captured: dict[str, object] = {}

    def fake_run(*args: object, **kwargs: object) -> int:
        captured.update(kwargs)
        return 0

    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "k")
    monkeypatch.setattr("multica_quant_ops.data.refresh_daily_prices.run", fake_run)
    tickers = tmp_path / "t.txt"
    tickers.write_text("AAPL\n", encoding="utf-8")
    main(["--provider", provider, "--tickers-file", str(tickers), "--output", str(tmp_path / "o.csv"),
          "--alphavantage-usage-file", str(tmp_path / "u.json"), "--expect-close-utc", "21:00"])
    assert captured["expect_close_utc"] == time(21, 0)
