#!/usr/bin/env python3
"""ci/check_fixture.py — every fixture game must have got a real verdict.

Run after match3.py. A source that was skipped at fetch time (Dolphin's bot
wall blocks CI) is reported but does not fail.
"""
import json
import sys

from make_fixture import KNOWN, ROOT, platforms


def problem(rep):
    """None if the known game was rated, else why not."""
    if (rep.get("source") or {}).get("skipped"):
        return None
    tiers = [r["tier"] for r in rep["results"]]
    if not tiers:
        return "known game not matched"
    return "known game has no rating" if tiers[0] == "untested" else None


def main():
    bad = 0
    for p in platforms():
        with open(f"{ROOT}/reports/{p}_dryrun_v3.json") as f:
            rep = json.load(f)
        why = problem(rep)
        skipped = (rep.get("source") or {}).get("skipped")
        print(f"{p}: {KNOWN[p]}: " + (f"FAIL {why}" if why else "skipped" if skipped else rep["results"][0]["tier"]))
        bad += bool(why)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
