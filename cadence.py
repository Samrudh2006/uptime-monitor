#!/usr/bin/env python3
"""How often this monitor actually runs, measured from its own record.

GitHub throttles high-frequency schedules: a workflow asking for `*/15` is not
fired 96 times a day. The cron expression is a request; `history.json` is the
record of what happened. Every number this module prints is computed from that
record, so a claim on the page can be checked against it instead of believed.

    python3 cadence.py          # the measured cadence, one line per fact
    python3 cadence.py --json   # the same numbers for another program
"""
from __future__ import annotations

import json
import os
import statistics
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
HISTORY_FILE = os.path.join(ROOT, "history.json")

# What the workflow asks for. Kept here so the difference between the request
# and the achieved rate is stated in one place rather than in prose.
REQUESTED_PER_DAY = 96.0
REQUESTED_CRON = "*/15 * * * *"


def _parse(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp)


def summary(runs=None) -> dict:
    """Median, mean and worst gap between consecutive checks, in hours."""
    if runs is None:
        runs = json.load(open(HISTORY_FILE, encoding="utf-8")).get("runs", [])
    stamps = sorted(_parse(r["t"]) for r in runs if r.get("t"))
    gaps = [ (b - a).total_seconds() / 3600.0 for a, b in zip(stamps, stamps[1:]) ]
    if not gaps:
        return {"runs": len(stamps), "gaps": 0, "measured": False}
    days = (stamps[-1] - stamps[0]).total_seconds() / 86400.0
    return {
        "runs": len(stamps),
        "gaps": len(gaps),
        "measured": True,
        "median_gap_h": round(statistics.median(gaps), 2),
        "mean_gap_h": round(sum(gaps) / len(gaps), 2),
        "max_gap_h": round(max(gaps), 2),
        "min_gap_h": round(min(gaps), 2),
        "per_day": round(len(stamps) / days, 2) if days else None,
        "since": stamps[0].isoformat(timespec="seconds"),
        "until": stamps[-1].isoformat(timespec="seconds"),
        "requested_per_day": REQUESTED_PER_DAY,
        "requested_cron": REQUESTED_CRON,
    }


def line(s: dict) -> str:
    if not s.get("measured"):
        return "cadence: not measured yet (%d run(s) recorded)" % s.get("runs", 0)
    return ("cadence: %d checks over %d gaps - median %.2f h, mean %.2f h, worst %.2f h; "
            "%.2f runs/day against %g requested (cron %s)"
            % (s["runs"], s["gaps"], s["median_gap_h"], s["mean_gap_h"], s["max_gap_h"],
               s["per_day"], s["requested_per_day"], s["requested_cron"]))


if __name__ == "__main__":
    s = summary()
    if "--json" in sys.argv:
        print(json.dumps(s, indent=1))
    else:
        print(line(s))
