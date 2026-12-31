# uptime-monitor

Free uptime checks for Samrudh's live projects, with a status page and an alert that
actually reaches him.

- **Checks:** GitHub Actions is *asked* for a run every 15 minutes (`*/15` in
  `.github/workflows/monitor.yml`), and GitHub throttles high-frequency schedules
  hard. Measured over the 79 runs from 11 to 31 December 2026: **median gap of 5.42
  hours**, mean 6.16 h, worst 20.1 h, 3.94 runs a day against the 96 requested.
  That is about four checks a day, not every fifteen minutes. **This is not a
  real-time monitor** - a site can be down for hours before a check sees it.
  `python3 cadence.py` prints the current numbers from `history.json`;
  `python3 check_claims.py` fails the run if this file or the page states any
  other cadence. Five page loads per check (see `targets.json`).
- **If you want a real 15-minute cadence:** something outside GitHub's scheduler
  has to fire it. A free external cron (cron-job.org, EasyCron) calling
  `POST /repos/Samrudh2006/uptime-monitor/actions/workflows/monitor.yml/dispatches`
  with `{"ref":"main"}` and a fine-grained token holding Actions: write, every 15
  minutes, is the only route that measures at the advertised rate. Changing the
  cron expression alone will not: the throttle ignores it.
- **Out until 1 January 2027:** the two Brahma API targets (`brahma-api-health`,
  `brahma-api-secret-leak-guard`) were removed on 27 December 2026 because that
  Render service is suspended until 1 January and answered 503 on every run. They go
  back in when it resumes. Removing them is a decision, not a deletion: a run that is
  red for a service that was deliberately switched off teaches everyone to ignore
  the alerts. The `brahma-web` page check stays on.
- **Status page:** GitHub Pages serves `index.html` from `main` at
  https://samrudh2006.github.io/uptime-monitor/ . It reads `status.json` and
  `history.json`, which the workflow commits after every run.
- **Alerts:** a failing target opens an issue labelled `uptime-alert` and
  `target:<name>`, assigned to @Samrudh2006, so GitHub emails it. One issue per
  failing target, reused while it stays down (a comment at 3h and 24h), and closed
  automatically on recovery.
- **Failure detection:** three attempts 10s apart, then fail. A 200 with the wrong
  page is a failure too, because each target declares text its body must contain.

## Run it by hand

Actions -> uptime -> Run workflow. Tick `self_test` to inject a dead target
(`self-test-target.invalid`) for that run only; it proves the alert path end to end.

## Add a target

Add an object to `targets.json`:

```json
{ "name": "new-site", "group": "New", "url": "https://example.com/", "expect_status": [200], "expect_contains": ["Example"] }
```

Optional: `expect_absent` (fails if the body contains it), `timeout_seconds`.

## How the cadence is measured

`history.json` records every run with its timestamp and the event that fired it
(`schedule`, `push` or `workflow_dispatch`). `cadence.py` reads it and prints the
median, mean and worst gap between consecutive checks, the runs per day, and the
rate the cron asked for. Nothing about the cadence is written down by hand: the
page renders it from the same record, and `check_claims.py` compares this file
and the page against it.

## Cost

Nothing here needs a paid tier. Public repo: Actions minutes and Pages are free.
