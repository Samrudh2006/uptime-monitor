#!/usr/bin/env python3
"""The page may not claim a cadence the record does not support.

GitHub throttles a `*/15` schedule. Measured over the runs from 11 to 31
December 2026, the median gap was 5.4 hours - a request of 96 checks a day that
actually delivered under 4. A page saying "every 15 minutes" would be claiming a
number nobody measured, and a reader could rely on it.

This guard reads the record and the prose and fails when they disagree:

  1. no literal interval claim ("every 15 minutes", "15-minute", "*/15 checks")
     in index.html or README.md - the cadence has to come from the record;
  2. README states the measured median, and it matches history.json;
  3. the page renders the cadence from data (a `cadence` element that is filled
     from status.json / history.json), not from a constant;
  4. status.json's cadence block, when present, matches history.json.

Exit 1 with the reason, 0 with the numbers.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys

import cadence

ROOT = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(ROOT, "index.html")
README = os.path.join(ROOT, "README.md")
STATUS = os.path.join(ROOT, "status.json")

LITERAL_CLAIMS = re.compile(
    r"(every\s+15\s+min|15[- ]minute\s+check|checks?\s+every\s+15|every\s+fifteen\s+min)",
    re.I)


MONTHS = {name: number for number, name in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}


def window(runs: list, prose: str):
    """The summary over the window a sentence names, or None when it names none.

    "from 11 to 31 December 2026" is a date range a reader can check; the numbers beside it are
    about that range. Nothing here guesses: a sentence with no range gets the all-time summary,
    which is what it was always compared with.
    """
    found = re.search(r"from (\d{1,2}) (?:to (\d{1,2}) )?(\w+) (\d{4})", prose, re.I)
    if not found:
        return None
    first, last, month, year = found.groups()
    month_number = MONTHS.get(month.lower())
    if not month_number:
        return None
    try:
        start = datetime.date(int(year), month_number, int(first))
        end = datetime.date(int(year), month_number, int(last or first))
    except ValueError:
        return None
    kept = []
    for run in runs:
        stamp = run.get("t")
        if not stamp:
            continue
        when = datetime.datetime.fromisoformat(stamp).date()
        if start <= when <= end:
            kept.append(run)
    summary = cadence.summary(kept)
    return summary if summary.get("measured") else None


def main() -> int:
    problems = []
    s = cadence.summary()
    if not s.get("measured"):
        print("could not measure the cadence: %d run(s) in history.json" % s.get("runs", 0))
        return 1

    page = open(PAGE, encoding="utf-8").read()
    readme = open(README, encoding="utf-8").read()

    # A literal interval is allowed only on a line that also says it is the
    # request rather than the rate. "Asks for every 15 minutes" is honest; "checks
    # every 15 minutes" is the claim this guard exists to catch.
    QUALIFIED = re.compile(r"ask|request|throttl|cron|not every|never|would be", re.I)
    for name, text in (("index.html", page), ("README.md", readme)):
        for line in text.splitlines():
            hit = LITERAL_CLAIMS.search(line)
            if hit and not QUALIFIED.search(line):
                problems.append("%s claims %r; the measured median gap is %.2f h"
                                % (name, hit.group(0), s["median_gap_h"]))

    if 'id="cadence"' not in page:
        problems.append("index.html has no cadence element to fill from the record")
    if "cadenceFrom(" not in page:
        problems.append("index.html does not compute the cadence from history.json")

    # A colour with no legend is not a measurement: the strip has to say what
    # green, red and grey mean, and it has to name the target behind each red
    # mark rather than leaving a stranger to guess whether the site or the
    # monitor failed.
    for need, why in (("legend", "the history strip has no legend"),
                      ("downsum", "the history strip does not name what the red marks were")):
        if not re.search(r"""id\s*=\s*["']%s["']""" % need, page):
            problems.append("index.html: " + why)
    history = json.load(open(os.path.join(ROOT, "history.json"), encoding="utf-8")).get("runs", [])
    targets = json.load(open(os.path.join(ROOT, "targets.json"), encoding="utf-8")).get("targets", [])
    live = {t["name"] for t in targets}
    seen = {n for r in history for n in (r.get("down") or []) if n != "self-test-dead-url"}
    retired = sorted(seen - live)
    if retired and "no longer a target" not in page:
        problems.append("history names targets that are no longer checked (%s) and the page "
                        "does not say so" % ", ".join(retired))
    if retired and not re.search(r"""id\s*=\s*["']excluded["']|Not checked""", page):
        problems.append("the page has no section for targets that are deliberately not checked")

    flat = re.sub(r"\s+", " ", readme)
    m = re.search(r"median gap of ([0-9.]+) hours", flat)
    if not m:
        problems.append("README does not state the measured median gap")
    else:
        stated = float(m.group(1))
        # A claim that names its window is checked over that window. The README says "measured
        # over the N runs from 11 to 31 December 2026", and the record keeps growing; comparing
        # that sentence with the all-time median fails the run the moment a new check lands, which
        # is a guard measuring a different thing from the sentence it is checking.
        windowed = window(history, flat)
        count = re.search(r"over the (\d+) runs from", flat)
        if windowed and count and int(count.group(1)) != windowed["runs"]:
            problems.append("README says the window holds %s runs; the record has %d"
                            % (count.group(1), windowed["runs"]))
        expected = windowed or s
        label = "over the window the README names" if windowed else "over the whole record"
        if abs(stated - expected["median_gap_h"]) > 0.2:
            problems.append("README says the median gap is %.2f h; the record gives %.2f h %s"
                            % (stated, expected["median_gap_h"], label))

    if os.path.exists(STATUS):
        try:
            block = json.load(open(STATUS, encoding="utf-8")).get("cadence")
        except ValueError:
            block = None
        if block and block.get("measured"):
            if abs(block.get("median_gap_h", 0) - s["median_gap_h"]) > 0.2:
                problems.append("status.json says the median gap is %s h; the record gives %.2f h"
                                % (block.get("median_gap_h"), s["median_gap_h"]))

    # A refresh rate beside a 5-hour cadence reads as a 60-second monitor unless
    # the page says what it refreshes. If a refresh interval is stated at all, it
    # has to say it refreshes the display, and it has to sit beside the measured
    # check cadence rather than replacing it.
    states_refresh = (re.search(r"refresh(es)?\s+every", page, re.I)
                      or re.search(r"""id\s*=\s*["']refreshnote["']""", page)
                      or re.search(r"re-reads its display", page, re.I))
    if states_refresh:
        if not re.search(r"""id\s*=\s*["']refreshnote["']""", page):
            problems.append("index.html states a refresh interval with no note saying what it refreshes")
        if "does not check the sites" not in page:
            problems.append("index.html states a refresh interval and does not say the refresh is not a check")
        if not re.search(r"setInterval\(\s*load\s*,\s*REFRESH_SECONDS\s*\*\s*1000\s*\)", page):
            problems.append("index.html's timer does not run off REFRESH_SECONDS, so the sentence "
                            "about the rate can drift from the rate")

    # An exclusion is a decision with a date on it. It must carry its reason, it
    # must not also be a live target, and it must not outlive the date it says it
    # ends - that is how "we stopped checking a suspended service" turns into a
    # site nobody watches.
    spec = json.load(open(os.path.join(ROOT, "targets.json"), encoding="utf-8"))
    live_names = {t["name"] for t in spec.get("targets", [])}
    today = datetime.date.today()
    for e in spec.get("excluded", []):
        if not e.get("reason"):
            problems.append("excluded target %r has no reason" % e.get("name"))
        if not e.get("since"):
            problems.append("excluded target %r has no date" % e.get("name"))
        if e.get("name") in live_names:
            problems.append("%r is both an excluded target and a live one" % e.get("name"))
        due = e.get("resume_by")
        if due:
            try:
                # Fail on the resume date itself, not the day after: a target due
                # back today is meant to be checked today, and a build that waits a
                # day has already missed a day of monitoring.
                if datetime.date.fromisoformat(due) <= today:
                    problems.append("excluded target %r was due back on %s and is still excluded"
                                    % (e.get("name"), due))
            except ValueError:
                problems.append("excluded target %r has an unreadable resume_by %r" % (e.get("name"), due))

    if problems:
        for p in problems:
            print("FAIL " + p)
        return 1
    print("cadence claim matches the record: %s" % cadence.line(s))
    print("index.html renders it from status.json / history.json; README states the same median")
    return 0


if __name__ == "__main__":
    sys.exit(main())
