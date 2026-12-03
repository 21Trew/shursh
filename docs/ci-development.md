# Development gate and focused UI diagnosis

Scope: CI tooling only; no application, database, production or release changes.

## Workflow

1. Reproduce the defect against the baseline SHA using the same regression assertion, with a fresh disposable local PostgreSQL database for each pytest session. Record the SHA, test ID, browser, original failure, and artifact. A setup failure or a missing browser is not RED.
2. Run the same assertion against the candidate (GREEN). Do not relax assertions, force clicks on hidden controls, add arbitrary delays, or bypass CSP. Use existing Chromium and WebKit binaries, the existing pinned Playwright image, and mocked external Auth only.
3. Before opening a PR, use an existing local/CI-equivalent environment: `python tools/ci_auth_preflight.py --profile all` (10 cases), `--profile session` (4) or `--profile overlays` (6). A diagnosis run is not a release gate. The manual workflow UI diagnostic (not release acceptance) provides the same profiles on one standard runner once that workflow is available on the default branch. Run only deliberately, not concurrently with a redundant full run. Each RED/GREEN run needs its own fresh disposable database and worktree; the existing fixture creates roles and schema.
4. Open/update the Draft PR only once the focused regression is green. The automatic Tests workflow runs the complete mandatory 10-case preflight on ui-0. The remaining four UI runners and the existing browser-e2e job depend on it. Static and backend checks may execute in parallel. Two dedicated soak runners remain isolated. The other 72 ordinary cases are balanced between ui-1 and ui-2. Every collected test executes exactly once. New non-focused cases are included automatically; missing focused IDs fail closed.
5. The final pr4-ui-acceptance job requires both phases, all five manifests, matching checkout SHA, exact inventories and passing JUnit results, and restores original screenshot/metrics paths. Diagnostic artifacts have a different name and never satisfy the full gate. No automatic release. Inspect original screenshots before any separately authorized deployment.

## Evidence and budget

- CI #645 (run 47108703801): original focused JUnit set rejected; WebKit auth geometry failed.
- CI #646 (run 47111931326, SHA 96c6a861c8ff576f8df9cdedf526ad123dcc1728): original focused JUnit set accepted, 10/10; the full historical inventory has 84 cases.
- Replay verifies the gate using real historical JUnit data, not a fresh browser run.
- Local tooling tests: 27 passed, including missing/duplicate/failed/skipped cases, stale SHA, exact profiles, partial acceptance and unsafe database targets.
- Timings are sourced from all 82 ordinary JUnit cases in #646, not extrapolated from old #521. The estimated stage loads are 106.98s focused, 521.00s ui-1, 521.87s ui-2; soak runners remain separate.
- On green: same five UI runners, same 84 executions, same pinned dependencies. Sequential preflight can increase successful wall-clock time (historical test-only critical path ~629s vs ~410s), not the sum of UI case durations; actual billed runner minutes depend on job setup/queue overhead and must be measured on the candidate. On red: four regression UI jobs and browser-e2e do not start. No additional runner on automatic full PR runs, no paid resources, no automatic retries.
- Manual diagnostic runs are explicitly requested and cost runner time if quota is exhausted; they replace a diagnostic full run rather than being added by default. Manual dispatch cannot be used until the workflow is available on the default branch. Do not treat skipped tests, setup errors, or a diagnostic-only run as full acceptance.
