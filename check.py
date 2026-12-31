#!/usr/bin/env python3
"""Uptime checks for Samrudh's live projects.

Free stack, no accounts beyond GitHub:
  * GitHub Actions is asked for a run every 15 minutes (cron `*/15`), but GitHub
    throttles high-frequency schedules: measured over 79 runs from 11 to 31
    December 2026 the median gap was 5.4 hours. The request is not the rate.
    `cadence.py` measures what actually happened; the page states that, not the
    cron. See README.
  * Each run records the event that fired it, so a scheduled gap can be told
    apart from a push.
  * GitHub Pages serves status.json / history.json to index.html.
  * A failure opens a GitHub issue assigned to the repo owner, which GitHub
    emails. One issue per failing target, reused until it recovers.

Exit code is 1 when any target is down, so the Actions run goes red too.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.abspath(__file__))
TARGETS_FILE = os.path.join(ROOT, "targets.json")
STATUS_FILE = os.path.join(ROOT, "status.json")
HISTORY_FILE = os.path.join(ROOT, "history.json")

import cadence  # noqa: E402  - the measured rate, from history.json

OWNER = os.environ.get("MONITOR_OWNER", "Samrudh2006")
REPO = os.environ.get("GITHUB_REPOSITORY", "")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
SERVER = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
RUN_ID = os.environ.get("GITHUB_RUN_ID", "")
RUN_URL = "%s/%s/actions/runs/%s" % (SERVER, REPO, RUN_ID) if REPO and RUN_ID else ""
SELF_TEST = os.environ.get("SELF_TEST", "").strip().lower() in ("1", "true", "yes")
DRY_RUN = "--dry-run" in sys.argv

ATTEMPTS = 3
RETRY_SLEEP = 10
UA = "samrudh-uptime-monitor/1.0"
ALERT_LABEL = "uptime-alert"
HISTORY_KEEP = 96

DEAD_TARGET = {
    "name": "self-test-dead-url",
    "group": "self-test",
    "url": "https://self-test-target.invalid/",
    "expect_status": [200],
    "note": "Injected by a self-test run only, to prove the alert path fires. Not part of the normal schedule.",
}


def now_ist() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")


def load_json(path, fallback):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return fallback


def write_json(path, payload):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def check_target(t: dict) -> dict:
    url = t["url"]
    expect = [int(s) for s in t.get("expect_status", [200])]
    contains = t.get("expect_contains") or []
    absent = t.get("expect_absent") or []
    timeout = float(t.get("timeout_seconds", 45))
    result = {}
    for attempt in range(1, ATTEMPTS + 1):
        started = time.time()
        code, body, error = None, "", ""
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "*/*",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = resp.status
                body = resp.read(65536).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            code = exc.code
            error = "HTTP %s %s" % (exc.code, exc.reason)
            try:
                body = exc.read(65536).decode("utf-8", "replace")
            except Exception:
                body = ""
        except Exception as exc:
            error = "%s: %s" % (type(exc).__name__, exc)
        latency = int((time.time() - started) * 1000)

        problems = []
        if code is None:
            problems.append("no response (%s)" % (error or "no HTTP status"))
        elif code not in expect:
            problems.append("status %s (expected %s)" % (code, "/".join(str(c) for c in expect)))
        for needle in contains:
            if needle.lower() not in body.lower():
                problems.append('body missing "%s"' % needle)
        for needle in absent:
            if needle.lower() in body.lower():
                problems.append('body unexpectedly contains "%s"' % needle)

        result = {
            "status": code,
            "latency_ms": latency,
            "error": error,
            "attempts": attempt,
            "detail": "; ".join(problems),
            "ok": not problems,
            "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        if not problems:
            break
        if attempt < ATTEMPTS:
            time.sleep(RETRY_SLEEP)
    return result


def api(method: str, path: str, payload=None):
    if DRY_RUN:
        print("[dry-run] %s %s %s" % (method, path, json.dumps(payload, ensure_ascii=False)[:300] if payload else ""))
        return None
    if not (REPO and TOKEN):
        print("!! no GitHub token/repo in this run; skipping %s %s" % (method, path))
        return None
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request("https://api.github.com" + path, data=data, method=method, headers={
        "Authorization": "Bearer " + TOKEN,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": UA,
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        print("!! %s %s -> HTTP %s: %s" % (method, path, exc.code, exc.read().decode("utf-8", "replace")[:400]))
    except Exception as exc:
        print("!! %s %s -> %s: %s" % (method, path, type(exc).__name__, exc))
    return None


def alert_body(entry: dict, consecutive: int) -> str:
    lines = [
        "**%s failed its uptime check.**" % entry["name"],
        "",
        "- URL: %s" % entry["url"],
        "- Status: %s" % (entry["status"] if entry["status"] is not None else "no response"),
        "- What went wrong: %s" % (entry["detail"] or entry["error"] or "unknown"),
        "- Attempts: %d over ~%ds" % (entry["attempts"], RETRY_SLEEP * (ATTEMPTS - 1)),
        "- Checked: %s" % now_ist(),
        "- Consecutive failing runs: %d" % consecutive,
    ]
    if RUN_URL:
        lines.append("- Run log: %s" % RUN_URL)
    lines += [
        "",
        "@%s this issue is assigned to you, so GitHub emails it to you." % OWNER,
        "One issue per failing target: it is reused rather than re-created while the target stays down, "
        "and it closes itself when the target comes back.",
        "",
        "_Automatic check from the uptime-monitor repo. Interval 15 minutes._",
    ]
    return "\n".join(lines)


def main() -> int:
    config = load_json(TARGETS_FILE, {"targets": []})
    targets = list(config.get("targets", []))
    if SELF_TEST:
        targets.append(DEAD_TARGET)

    previous = load_json(STATUS_FILE, {})
    prev_by_name = {t["name"]: t for t in previous.get("targets", [])}

    entries = []
    for target in targets:
        print("checking %s ..." % target["name"])
        res = check_target(target)
        prev = prev_by_name.get(target["name"], {})
        res["consecutive"] = (prev.get("consecutive", 0) + 1) if not res["ok"] else 0
        res.update({"name": target["name"], "url": target["url"], "group": target.get("group", "other")})
        if target.get("note"):
            res["note"] = target["note"]
        print("  %s  %sms  %s" % ("UP" if res["ok"] else "DOWN", res["latency_ms"], res["detail"] or res["error"] or "-"))
        entries.append(res)

    failing = [e for e in entries if not e["ok"]]
    overall = "operational" if not failing else ("degraded" if len(failing) < len(entries) else "down")

    status = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generated_at_ist": now_ist(),
        "run_url": RUN_URL,
        "overall": overall,
        "self_test": SELF_TEST,
        "targets": entries,
    }
    write_json(STATUS_FILE, status)

    history = load_json(HISTORY_FILE, {"runs": []})
    runs = history.get("runs", [])
    runs.append({
        "t": status["generated_at"],
        "event": os.environ.get("GITHUB_EVENT_NAME", ""),
        "self_test": SELF_TEST,
        "overall": overall,
        "down": [e["name"] for e in failing],
    })
    write_json(HISTORY_FILE, {"runs": runs[-HISTORY_KEEP:]})
    # The rate this monitor actually achieves, measured from the record it just
    # wrote. The page prints this and check_claims.py compares the prose to it.
    status["cadence"] = cadence.summary(runs)
    write_json(STATUS_FILE, status)
    print(cadence.line(status["cadence"]))

    # ---- alerting -------------------------------------------------------
    open_issues = api("GET", "/repos/%s/issues?state=open&labels=%s&per_page=100" % (REPO, ALERT_LABEL)) or []
    by_target = {}
    for issue in open_issues if isinstance(open_issues, list) else []:
        for label in issue.get("labels", []):
            lname = label.get("name", "") if isinstance(label, dict) else str(label)
            if lname.startswith("target:"):
                by_target[lname[len("target:"):]] = issue

    for entry in failing:
        existing = by_target.get(entry["name"])
        if existing is None:
            print("ALERT: opening issue for %s" % entry["name"])
            api("POST", "/repos/%s/issues" % REPO, {
                "title": "[down] %s (%s)" % (entry["name"], entry["status"] if entry["status"] is not None else "no response"),
                "body": alert_body(entry, entry["consecutive"]),
                "labels": [ALERT_LABEL, "target:" + entry["name"]],
                "assignees": [OWNER],
            })
        elif entry["consecutive"] in (12, 96):
            print("ALERT: still down after %d runs, commenting on #%s" % (entry["consecutive"], existing.get("number")))
            api("POST", "/repos/%s/issues/%s/comments" % (REPO, existing.get("number")), {
                "body": "Still down after %d consecutive runs (%s). %s\n\n@%s" % (
                    entry["consecutive"], now_ist(), entry["detail"] or entry["error"] or "", OWNER),
            })

    for entry in entries:
        existing = by_target.get(entry["name"])
        if entry["ok"] and existing is not None:
            print("RECOVERED: closing issue #%s for %s" % (existing.get("number"), entry["name"]))
            api("POST", "/repos/%s/issues/%s/comments" % (REPO, existing.get("number")), {
                "body": "Back up. %s returned %s in %d ms at %s. Closing." % (
                    entry["url"], entry["status"], entry["latency_ms"], now_ist()),
            })
            api("PATCH", "/repos/%s/issues/%s" % (REPO, existing.get("number")), {"state": "closed"})

    print("overall: %s (%d/%d up)" % (overall, len(entries) - len(failing), len(entries)))
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
