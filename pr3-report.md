# PR 3 report — swap CLI command

- **Branch**: `feat/swap-cli-command` (commit `682df31`, based on `main` @ `6b165e8`)
- **PR**: https://github.com/3pm-baking/wright/pull/5 (label: `enhancement`) — **not merged**, per task
- **CI status**: all green — `test (3.11)`, `test (3.12)`, `test (3.13)` passed on run `51238768651` (11–14s each). Local: `uv run pytest -q` = 517 passed, `ruff check` + `ruff format --check --preview` clean, pre-commit hooks pass on all touched files.

## Changed files

| File | Change |
|---|---|
| `src/wright_recipes/cli.py` | New `swap` command (+ `_swap_targets` reporting helper, docstring/command-list updates) |
| `tests/test_agent_cli.py` | 14 new swap test cases appended in a `swap command` section |
| `README.md` | One swap chain example added to the command-chain block |
| `skills/wright-recipes/SKILL.md` | `swap` row in command table; pipeline sentence → "extract → scale → swap → shop" |
| `skills/weekly-meal-plan/SKILL.md` | Troubleshooting-table row for ingredient swaps |
| `docs/guides/agents.md` | `swap` subsection, "The four commands" heading, substitution FAQ, chain example |
| `docs/guides/meal-prep.md` | One "Swap an ingredient" bullet in *Making it your own* |

## Design notes

- Wraps `Assembly.swap()` exclusively; matching stays in the library (case-insensitive exact name). `_swap_targets` only *reports* what will match (for the stderr summary and the no-match error) using the documented rule — it never performs substitution. No `names.py variant_key` coupling.
- `--share N` builds the `Substitution` directly (`Replacement(share=N)`, `total=N`) because `swap()`'s string-target path keeps the replacement share at 1.0 and a mass-changing `total` would fail validation.
- No-match → exit 1 with available ingredient names (unconditional, per spec); `--strict` is accepted and forwarded to the library but is effectively redundant at CLI level since the CLI enforces the no-match error either way (help text says so). Bad args (≠1 recipe, unknown format, `--share <= 0`) → exit 2.
- Recipe → stdout (json default / `--format yaml`), one-line summary → stderr; mirrors `scale`.

## Deviations / notes

- An early `uv run ruff format .` (without `--preview`, as per generic habit) reformatted 8 unrelated files; reverted all of them and re-applied formatting with `--preview` (what pre-commit uses) so only my two code files carry formatting changes.
- `pre-commit run --all-files` fails on **`CNAME`** (missing end-of-file newline — pre-existing on `main`, file not touched by this PR). All hooks pass on the files this PR touches (verified with `pre-commit run --files <my files>`), so the commit was made normally (hooks passed on commit); CNAME was reverted, not committed.
- `docs/guides/core/models.md` does not yet document `Substitution`/`swap` — meal-prep guide links to it generically. Could be a follow-up.

## Validation

- `uv run pytest -q` → 517 passed (94 in `tests/test_agent_cli.py`)
- `uv run ruff check .` → clean; `uv run ruff format --check --preview .` → 58 files already formatted
- `uv run pre-commit run --files <touched files>` → all passed
- Manual smoke: multi-component case-insensitive swap, share+only-in, no-match, yaml, stdin, exit-2 paths
