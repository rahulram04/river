# Workbet Team Edition

A runnable, separate development MVP based on the earlier Workbet Jira prediction-market pitch. This is an additive development edition in the existing repository; the original Jira MVP is preserved. It starts with an empty SQLite database; no seeded customers, usage, revenue, trades or agent predictions. Test users exist only in an isolated test database.

## Run locally (macOS / Linux)

```bash
cd workbet-team
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Create your company account, then send the workspace invite code to a teammate. Use a second browser profile to register their separate account. Sign in as administrator to create a market, assign a deliverable, and record evidence. Members can submit forecasts and buy/sell shares with nonredeemable credits. The account assigned the deliverable cannot trade or submit an independent forecast on it. Two independent workflows exist: cutoff status or early verified completion (a separate contract definition). Manual evidence is admin-attested, not independently verified; Jira evidence is fetched from the service.

## Live Jira (optional, not tested with real credentials)

1. Create an organization and retrieve its ID from `/api/workspace` while logged in.
2. Set server-side environment variables `WORKBET_JIRA_ORG` to that ID, `JIRA_URL` (HTTPS Atlassian site), `JIRA_EMAIL`, `JIRA_API_TOKEN`. Restart the server. Never commit credentials or put them in frontend code. The configured Jira account is read-only from Workbet.
3. The Admin market form can import a key. Sync from the market page; the server checks the complete paginated status history, including reopened issues. Unknown/inconsistent history prevents settlement. A due Jira market is nontradeable even if its settlement is pending.
4. For automated discovery and sync, export the same variables in a second shell, plus `JIRA_PROJECT_KEY`, `WORKBET_ADMIN_EMAIL`, `WORKBET_ADMIN_PASSWORD`, then `python jira_worker.py`. This explicitly opts into importing non-Done issues created in the last day in the chosen project. It opens one market per key, default 60-minute deadline, default 5-second polling. Tune `WORKBET_DEADLINE_MINUTES` and `WORKBET_POLL_SECONDS`; use a test project first to avoid unwanted imports and excessive Jira calls. A Jira rename may require handling a duplicate key; numeric-ID deduplication is a remaining improvement. Cutoff policies are immutable after creation.

## AI-agent forecasting

An admin can create an agent account in People & agents and obtain a one-time bearer key. The agent can read its own workspace, submit a probability with evidence, or trade using its own balance. API docs: http://127.0.0.1:8000/docs. Example:

```bash
curl -H "Authorization: Bearer $WORKBET_AGENT_KEY" http://127.0.0.1:8000/api/workspace
curl -X POST -H "Authorization: Bearer $WORKBET_AGENT_KEY" -H 'Content-Type: application/json' -d '{"probability":0.72,"evidence":"Integration tests passed; review is still pending."}' http://127.0.0.1:8000/api/tasks/TASK_ID/forecast
```

For actual model inference, set `WORKBET_AGENT_KEY`, `MODEL_CHAT_COMPLETIONS_URL` (full compatible endpoint), `MODEL_NAME`, `MODEL_API_KEY` and explicitly `WORKBET_ALLOW_MODEL_DATA=yes` after getting company permission. Run `python agent_runner.py`. It uses model outputs, not predetermined simulated values. No model provider was contacted in tests. The agent does not perform the assigned work itself; you can assign deliverables to an agent and record status from your real agent runtime or Jira.

## Metrics

Dashboard reflects registered account counts, not active customers. Insights compute Brier scores on each participant's first forecast for each resolved market, separately for humans and agents. Assigned deliverable resolution rates use the chosen event contract, not labor efficiency or individual performance ratings. CSV export is aggregate. No claim of causal productivity improvement. No paid billing, external customer traction, quarterly commercial dataset or automatic AI narrative insights are implemented.

## Test

```bash
pip install pytest httpx
pytest -q
```

The included test verifies real separate registration, invite membership, cross-company authorization, owner-trading prohibition, LMSR price change, idempotent trade and settlement, correct balance, agent authentication, human/agent Brier scores and NO resolution at cutoff. No live Atlassian or external model test was performed. The browser is local; deployment, migration of your existing repository/database, production auth/rate limiting, account recovery, org administration, secure secrets storage, financial-style double-entry market-maker reserve accounting, background reconciliation durability and security review remain necessary. SQLite serializes writes for this development version. Do not expose this app directly to the public internet.

## YC recording (under 2 minutes)

Record this app with two actual consenting users in a test workspace. Clearly identify any test deliverables and agent test runs as demonstrations. Show company workspace > open Jira-linked market (or clearly identify manual contract) > second user buys YES > agent submits independent forecast > verified status changes > settlement and aggregate insights. Only claim customer/user counts that reflect real external usage, not test accounts. No customer logos or fabricated metrics.

## Repeatable agent-driven acceptance demo

```bash
pip install pytest httpx playwright
playwright install chromium
python demo_agent.py
```

This runs actual browser interactions against the real FastAPI application and a fresh, isolated SQLite database through an in-process browser test transport. It exercises registration, invites, tenant isolation, agent keys, assignment, trade quotes and buy/sell orders, forecast scoring, manual evidence, Jira import and changelog settlement using a disclosed Jira fixture, and analytics. The agent is deterministic QA software, not an external LLM; all identities and tasks are test fixtures. Actual external Jira and model credentials have not been tested. Do not count demo participants as customers. To record the browser workflow, install Playwright's FFmpeg with `playwright install ffmpeg` and set `WORKBET_DEMO_RECORD` to a local output directory. The normal app remains available via `python -m uvicorn app:app --port 8000`.


## Autonomous Exchange Terminal

Run in an isolated demo database:

```bash
pip install -r requirements.txt httpx
python exchange_demo.py --serve
```

Open http://127.0.0.1:8765/terminal. Sign in as observer@example.test with demo-observer-2027. Five rule-based agents forecast and trade automatically through the real API. A separate fixture controller creates markets and submits synthetic work evidence; test accounts are not customers. The finite sequence then remains inspectable. Restart for a fresh run.

To observe existing workspaces, run `python -m uvicorn terminal:app --port 8000` and open /terminal. The terminal shows organization-scoped market records, actual trade history, agent balances, independent forecasts and resolved scores with one-second polling. LMSR is an AMM, not a limit order book. For browser verification, install playwright and Chromium, then run `python exchange_demo.py --record ./frames`. External LLM and Jira calls are not part of this fixture test.

## Contract terms and review dossiers

Manual markets can specify immutable acceptance checks and the evidence source at creation. The API requires the administrator to attest all required checks before a Done event; these are attestations, not independent verification of CI. The terminal shows full UTC cutoff timestamps, countdowns, resolution policy, evidence source, and settlement timestamp. The demo deliberately includes one short-lived contract that misses its deadline. The review dossier is scoped to the subject or a workspace admin and supports 7/30/90-day review windows, evidence and first-forecast scoring, and Markdown export with reviewer notes. It is a draft evidence document, not an automated employee rating. Jira remains fixture-tested; live Jira, external models, and production deployment require separate testing.
