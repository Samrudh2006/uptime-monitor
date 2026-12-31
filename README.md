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
- **Not checked, with the reason and the date it is due back:** `brahma-api-health` and
  `brahma-api-secret-leak-guard` since 27 December 2026. The Render service is
  **suspended, not broken**: the free workspace used its 750 instance hours and Render
  answers 503 with a "Service Suspended" page (checked 31 December 2026). Both are due
  back on 1 January 2027, when the monthly quota resets. They live in the `excluded`
  list in `targets.json`, not in a deleted commit, and `check_claims.py` fails once a
  `resume_by` date has passed and the target is still excluded - so the exclusion
  cannot quietly outlive its reason. The two open alert issues (#15, #16) are about
  that suspension and should be closed with it.
- **Two lessons from the first three weeks, both visible in the history strip:** a
  target pointing at a URL the site has moved away from reports the site as down.
  `curecoders-web` was red for 59 checks from 12 to 27 December because the check still
  pointed at `cure-coders.vercel.app`, which answers 404; the site had moved to
  `curecoders-ai.vercel.app`, which answers 200. The second: `omnirevive-web` was
  dropped on 27 December instead of repointed, while the site was alive at
  `omnirevive-os.onrender.com`. It is back as a target as of 31 December. A red mark is
  a fact about the URL the monitor was given, which is not always a fact about the site.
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

## Proving the page is the current build

`check_served_build.py` fetches the live `index.html`, hashes it and compares it with
`git show HEAD:index.html`, so "the page I am looking at is this commit" has an answer that
does not depend on a timestamp. 0 identical, 3 the deploy is behind or the site did not
answer, 1 a build stamp naming a commit this repository does not have. The page carries no
stamp today, so the content hash is the comparison that works here; the stamp case is
implemented anyway and proved by `--self-test`, which runs six cases against bytes rather
than the network. Run it before quoting or screenshotting the page. It has its own
workflow (`.github/workflows/served-build.yml`) rather than a step in the uptime job,
because the deploy it asks about is the one a push has just started. That workflow runs on
the push itself and on a six-hourly cron: the cron alone did not fire, which is this
account's habit (see the measured cadence above), so the push is the route that actually
runs and it waits up to ten minutes for the deploy instead of failing it for being in
flight.

## Known deviations

**Commit identity, before 2026-12-31.** 81 commits, from the first commit to `8ad0acc`, carry
`uptime-bot <uptime-bot@users.noreply.github.com>` as author and committer. That address resolves
to no GitHub account (`api.github.com/users/uptime-bot` returns 404), so no other person was
credited and the repository's Contributors list has only ever shown its owner. The workflow that
wrote those status commits now commits as
`Venkata Satya Samrudh Dwivedula <samrudhdwivedula12@gmail.com>`, and the subject of an automated
commit says so in as many words (`status (automated): ... - written by the uptime workflow, not by
hand`) because the identity no longer distinguishes it.

The old commits are not rewritten. Every one of them is a sha other records may name, and moving
81 of them to fix a label that credited nobody is churn in exchange for a cosmetic `git log`.

## Cost

Nothing here needs a paid tier. Public repo: Actions minutes and Pages are free.
