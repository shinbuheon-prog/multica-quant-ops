# Multica Quant Ops Instructions

## Mission

Build an agent-operated platform for US equities quant research and paper-trading operations.

## Operating constraints

- Do not add live order execution by default.
- Treat broker writes, credential handling, and money movement as high-risk operations.
- Prefer simulation, backtesting, and read-only market data integrations first.
- Every behavior change must come with tests or a clear explanation of why tests are blocked.

## Working style

- Read the relevant files before editing.
- Prefer small, reviewable changes.
- Keep agent orchestration logic separate from trading strategy logic.
- Keep research, backtest, and execution modules isolated.
- Avoid introducing hidden automation that can place or modify real orders.

## Verification

- Test command: `pytest -q`
- Lint command: `ruff check .`
- Type check command: `mypy src`
- Build command: `python -m compileall src`

Run the smallest relevant checks first. If behavior changes, add or update tests.

## Done when

- The requested behavior works.
- Relevant tests were added or updated.
- Relevant checks were run and reported.
- The change respects `docs/SAFETY_POLICY.md`.

## Review rules

- Follow `code_review.md` (checklists, preserved records, and past misses live there).
- For trading or broker-related changes, explicitly review failure modes and kill-switch behavior.

### Reviewer stance (applies to any independent reviewer, human or AI)

- Refute first. Do not agree with the author's reasoning; re-derive each claim from the source artifact (file, data, log, or a re-run) and compare. A claim you could not verify is not a pass.
- Recompute instead of reading: re-count numbers from the source CSV, run the shell step, grep for the stale value.
- Report each finding as claim, independent evidence (file:line, command, or count), and fix. If your result and the author's disagree and you cannot tell which is right, say CONFLICT and leave the decision to the owner; never pick a side silently.
- Preserved records are not defects: dated records, snapshots, and collected source text keep the values of their time (list in `code_review.md`). Do not ask to rewrite them to today's numbers. Only flag a record that reads as if it described the present.
- Honest wording: "confirmed", "done", "passing", and "normal" need execution evidence. Waiting on a human or an external reply is never "done". Keep expectations separate from results, and report risks before good news.
