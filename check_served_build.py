#!/usr/bin/env python3
"""The live page is the page in this checkout.

The status page's whole subject is its own measured state: a cadence, a strip of checks, and a
list of what is not being checked. If a deploy silently fails, the page keeps confidently
reporting numbers from a build nobody is running - which is the failure this repository exists
to catch in other people's services. So the page has to be able to prove it is the current one,
and a screenshot is evidence only when it shows the build being described.

This page carries no build stamp: no meta tag, no commit string in the footer. So the comparison
that means anything here is the page's content - fetch the live index.html, hash it, and compare
it with `git show HEAD:index.html` after CRLF normalisation.

    0  the served page is byte-identical to this checkout's page
    3  it is not, or the site did not answer: the deploy is behind, so a screenshot taken now
       shows a different build. Not a fault - a deploy is not instant - and not a pass either.
    1  the served page carries a build stamp naming a commit this repository does not have.
       There is no stamp today, so this branch cannot fire for the page as it stands. It is
       implemented rather than left as a branch nobody can reach, and --self-test proves it by
       injecting one; if a stamp is ever added, this check starts enforcing it unchanged.
    2  the arguments were wrong

The comparison is the page's content, not any stamp's commit line: a stamp names the commit the
page was built from, and a later commit that does not touch the page leaves it pointing at an
older one on purpose. What a screenshot has to match is the page.

Run by hand before attaching a screenshot; on its own schedule otherwise. It is deliberately not
a step in the uptime job: the deploy it asks about is the one a push has just started, so a run
there races the publish and can make a good deploy look failed.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
URL = "https://samrudh2006.github.io/uptime-monitor/index.html"
LOCAL = "index.html"

# <meta name="build" content="<sha>"> in either attribute order, single or double quotes.
META = re.compile(rb"<meta\b[^>]*>", re.I)
ATTR = re.compile(rb"""([A-Za-z-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
SHA = re.compile(r"^[0-9a-fA-F]{7,40}$")


def normalise(raw: bytes) -> bytes:
    """CRLF to LF, so a checkout with different line endings still compares equal.

    The page is served exactly as committed, but a Windows clone writes CRLF and the
    committed bytes are not the question - the text is.
    """
    return raw.replace(b"\r\n", b"\n")


def content_hash(raw: bytes) -> str:
    return hashlib.sha256(normalise(raw)).hexdigest()


def stamp_of(page: bytes) -> str:
    """The commit a build stamp names, or "" when the page carries none."""
    for tag in META.findall(page):
        attrs = {}
        for key, double, single in ATTR.findall(tag):
            attrs[key.decode("ascii", "replace").lower()] = (
                double or single).decode("utf-8", "replace")
        if attrs.get("name", "").lower() == "build" and SHA.match(attrs.get("content", "")):
            return attrs["content"]
    return ""


def head() -> str:
    out = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"],
                         capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else ""


def checkout_page(ref: str = "HEAD") -> bytes:
    out = subprocess.run(["git", "-C", ROOT, "show", "%s:%s" % (ref, LOCAL)],
                         capture_output=True)
    return out.stdout if out.returncode == 0 else b""


def repo_has(sha: str) -> bool:
    return subprocess.run(["git", "-C", ROOT, "cat-file", "-e", sha + "^{commit}"],
                          capture_output=True).returncode == 0


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "uptime-monitor-served-build"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


def describe(page: bytes, label: str) -> str:
    return "%d bytes sha256 %s, read from %s" % (len(page), content_hash(page)[:12], label)


def evaluate(served: bytes, label: str, local: bytes, here: str,
             known=repo_has) -> int:
    """0 identical, 3 behind or unreadable, 1 a stamp naming a commit this repo lacks."""
    if not local:
        print("cannot decide: this checkout has no %s at HEAD to compare with" % LOCAL)
        return 3
    stamp = stamp_of(served)
    if stamp and not known(stamp):
        print("FAIL the served page names build %s, which is not a commit in this repository "
              "(%s)" % (stamp[:7], describe(served, label)))
        return 1
    if normalise(served) == normalise(local):
        print("ok   the served page is byte-identical to this checkout's page at %s (%s)"
              % ((here[:7] or "HEAD"), describe(served, label)))
        return 0
    print("cannot decide: the served page is not this checkout's page at %s - served %s; this "
          "checkout %s - the deploy is behind, so a screenshot now shows a different build"
          % ((here[:7] or "HEAD"), describe(served, label),
             describe(local, "git show HEAD:" + LOCAL)))
    return 3


def self_test() -> int:
    """The cases this check is supposed to tell apart, run against bytes, not the network."""
    here = head()
    local = checkout_page()
    if not local:
        print("FAIL cannot self-test: this checkout has no %s at HEAD" % LOCAL)
        return 3
    scratch = tempfile.mkdtemp(prefix="served-build-")
    real = "0123456789abcdef0123456789abcdef01234567"
    cases = []

    cases.append(("the served page is the checkout's page", local, 0))
    flipped = bytearray(local)
    flipped[len(flipped) // 2] ^= 0x01
    cases.append(("one byte of the served page changed", bytes(flipped), 3))
    cases.append(("the served page differs only by CRLF line endings",
                  local.replace(b"\n", b"\r\n"), 0))
    cases.append(("the served page carries a stamp naming a commit this repository lacks",
                  b'<html><head><meta name="build" content="deadbeef0"></head></html>', 1))
    cases.append(("the served page carries a stamp naming a commit it does have, but the "
                  "content differs", b'<html><head><meta name="build" content="%s"></head>'
                  b"</html>" % here.encode(), 3))
    cases.append(("the site answers with an empty body", b"", 3))

    failed = 0
    for name, served, want in cases:
        path = os.path.join(scratch, "served.html")
        with open(path, "wb") as fh:
            fh.write(served)
        with open(path, "rb") as fh:
            got = evaluate(fh.read(), path, local, here)
        ok = got == want
        failed += 0 if ok else 1
        print("%s %s: expected %d, got %d" % ("ok  " if ok else "FAIL", name, want, got))
    print("%d of %d cases behaved as the check claims"
          % (len(cases) - failed, len(cases)))
    return 0 if failed == 0 else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default=URL, help="the live page (default %(default)s)")
    parser.add_argument("--served-file", default=None,
                        help="read the served page from this file instead of the network")
    parser.add_argument("--self-test", action="store_true",
                        help="run the cases this check claims to tell apart")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    here = head()
    if not here:
        print("cannot decide: this checkout has no HEAD to compare with")
        return 3
    if args.served_file:
        try:
            with open(args.served_file, "rb") as fh:
                served, label = fh.read(), args.served_file
        except OSError as exc:
            print("cannot decide: the served page could not be read (%s)" % exc)
            return 3
    else:
        try:
            served, label = fetch(args.url), args.url
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
            print("cannot decide: the live page could not be read (%s) - the deploy is behind "
                  "or the site is down, so a screenshot now is not evidence of %s"
                  % (exc, here[:7]))
            return 3
    return evaluate(served, label, checkout_page(), here)


if __name__ == "__main__":
    sys.exit(main())
