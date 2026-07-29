#!/usr/bin/env python3
"""Regression anchors — every one is a PUBLISHED value, not a value we chose.

These exist because the first version of expected_max_sharpe() dropped the
sample-length scaling and returned 3 where the literature says 45. A tool that
audits other people's numbers has to be auditable itself.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from verdict import (min_track_record, max_trials_for_sharpe,
                     expected_max_sharpe, fill_realism, verdict)

CASES = [
    ("MinTRL at SR 1.0 -> 2.71 years", lambda: min_track_record(1.0), 2.71, 0.01),
    ("max trials, SR 1.0 over 5y -> 45", lambda: max_trials_for_sharpe(1.0, 5), 45, 1),
    ("max trials, SR 1.0 over 2y -> 7", lambda: max_trials_for_sharpe(1.0, 2), 7, 1),
    ("E[max Sharpe] N=45 over 5y -> 1.00", lambda: expected_max_sharpe(45, 5), 1.00, 0.02),
]

def main():
    bad = 0
    for name, fn, want, tol in CASES:
        got = fn()
        ok = abs(got - want) <= tol
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name:38s} got {got:.4g}")

    # the documented limitation must stay true: a broken backtest can still pass
    v = verdict(8.61, 0.3, 25)
    ok = v["verdict"].startswith("SURVIVES")
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {'deflation CANNOT see broken data':38s} "
          f"got {v['verdict'][:28]}")

    # ...and the second detector must catch what the first one missed
    r = fill_realism([{"price": .62, "market_price": .48, "size": 400, "market_volume": 900},
                      {"price": .55, "market_price": .41, "size": 350, "market_volume": 800}])
    ok = r["verdict"].startswith("FILLS ARE OPTIMISTIC")
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {'check_fills catches it':38s} got {r['verdict'][:28]}")

    print(f"\n{'ALL ANCHORS HOLD' if not bad else str(bad) + ' FAILED'}")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
