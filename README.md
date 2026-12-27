# uptime-monitor

Free uptime checks for Samrudh's live projects, with a status page and an alert that
actually reaches him.

- **Checks:** GitHub Actions runs `check.py` every 15 minutes on a free runner. Five
  page loads today (see `targets.json`).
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

## Cost

Nothing here needs a paid tier. Public repo: Actions minutes and Pages are free.
