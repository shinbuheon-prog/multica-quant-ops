# Code Review Guide

## Correctness

- Does the change solve the requested problem?
- Are data gaps, stale data, and time-window edge cases handled?
- Are async jobs and retries safe?

## Trading risk

- Can this change place, modify, or cancel real orders?
- Is paper-trading mode preserved?
- Is there an approval gate for risky actions?
- Is there a clear kill switch?

## Testing

- Was a regression or behavior test added?
- Are tests deterministic?
- Are time and market-calendar assumptions explicit?

## Maintainability

- Is orchestration separate from strategy logic?
- Is there unnecessary coupling to one broker or data vendor?
- Are audit logs and operator-visible states preserved?

## Claims and evidence

- Every "verified / confirmed / done" in a PR body, doc, or report needs an execution trail. Separate what was run from what was inferred, and say "not verified" for the rest.
- An expectation about the future (for example "this scheduled run will redeploy") is not a result. Check it against the mechanism that decides it (for example the UTC date inside the deploy fingerprint).
- Numbers in prose must be re-countable from a source file. A parenthesized breakdown must sum to the stated total, or be labeled as a different set.
- Warning and error messages must describe what the code actually does.

## Source-of-truth pointers (do not copy values into prose)

| Fact | Source |
|---|---|
| Core tickers = status 편입 or 보유 in `core_watch.csv`, not the row count | `fundamentals_pipeline/s9ac_core_screen.py` (`CORE_STATUS`) |
| Agent and ticker caps, `no_trading` | `ops/ledgers/orchestration.json` |
| Human-owned files (agents never edit them) | `ops/ledgers/protected_files.json` |
| The web dashboard reads no positions | `docs/AI투자시스템_3층구조_설계도_20260929.md` §5, decision 2 |
| Web deploy fingerprint = input hash + renderer hash + UTC date | `.github/workflows/deploy-web.yml` |
| Autonomy: level 3 (judgment, inclusion, orders) is never automated | `docs/AI투자시스템_3층구조_설계도_20260929.md` §18-6 |

## Preserved records (do not flag, do not bulk-rewrite)

These keep the values and wording of their time. An old number in them is not a defect, and replacing it with today's value creates false consistency.

- Result and history sections of design docs (for example §3-5 and §3-7 of the web design doc), dated analyses under `ops/analysis/`, collected source text under `ops/ir/`, ledger history, and PR or commit bodies.
- Do flag a preserved record when its wording presents a past value as the current fact.

## Checklist for docs, ledger, and web changes

- Does a snapshot read as present fact?
- Do parenthesized parts sum to the total, and are excluded members labeled?
- Are date boundaries explicit (UTC vs KST, scheduled vs manual run)?
- Do readers of human-owned CSVs tolerate legacy encodings (CP949)?
- Do warning texts match the actual handling?
- Is a copied pair (for example `.claude/*` and `tools/claude-config/*`) still identical?

## Past misses to catch (real, from this repository)

1. Counting core tickers by row count (22) instead of status 편입·보유 (12) in the web funnel (PR #54).
2. A breakdown "(편입 12 · 대기 9 · 관찰 1)" that summed to 22 beside "core 12" in a design-doc record (PR #55).
3. A record claiming a scheduled run should redeploy because the date changes, when that run fell before the UTC date rolled (PR #55).
4. A human-owned CSV saved in CP949 crashing a UTF-8-only reader (PR #54).
5. A warning saying an approval was removed from the count while the code kept it (PR #54).

Older defects: see `ops/ledgers/defect_ledger.json`.
