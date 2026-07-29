#!/usr/bin/env python3
"""Backtest Reality Check — an MCP server.

Point any MCP client at this and ask "is my backtest real?". It answers with
arithmetic, not opinion, using the corrections that professional quant research
applies and hobby trading bots almost never do.

WHY IT EXISTS
A large and growing number of people are building trading bots with LLMs. The
failure mode is universal and invisible from the inside: try enough variants and
an impressive backtest becomes the DEFAULT outcome rather than evidence of skill.
We learned it the expensive way — a Sharpe of 8.61 that went 0-for-38 live.

DESIGN CONSTRAINTS, deliberate:
  * No market data, no API keys, no broker access, no account connection.
  * It never suggests a trade, never predicts, and has nothing to sell.
  * It only ever tells you your own number is weaker than you think, or that
    you cannot yet tell. Those are the only two honest answers available.

Install (Claude Desktop / any MCP client), in mcpServers config:
    "backtest-reality-check": {
      "command": "python3",
      "args": ["/absolute/path/to/backtest-reality-check/src/server.py"]
    }

Pure stdlib. Speaks MCP over stdio.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verdict import (verdict, expected_max_sharpe, min_track_record,
                     min_detectable_edge, bets_needed,
                     max_trials_for_sharpe, fill_realism)

TOOLS = [
    {
        "name": "check_backtest",
        "description": (
            "The main one. Given a backtest's Sharpe ratio, its length in years, and "
            "HOW MANY STRATEGY VARIANTS WERE TRIED before settling on it, return whether "
            "the result survives multiple-testing correction (deflated Sharpe), how long "
            "a track record it would actually need, and how many trials would make a "
            "Sharpe that size the expected result of pure noise. The trial count is the "
            "number people omit and it is the one that decides the answer."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "sharpe": {"type": "number", "description": "Annualised Sharpe ratio reported by the backtest"},
                "years": {"type": "number", "description": "Length of the backtest in years"},
                "trials": {"type": "integer", "description": "How many strategy/parameter variants were tested before choosing this one. Count honestly: every threshold, lookback and filter you swapped counts. If unsure, estimate high."},
                "skew": {"type": "number", "description": "Return skewness (optional, default 0)"},
                "kurtosis": {"type": "number", "description": "Return kurtosis (optional, default 3 = normal)"}
            },
            "required": ["sharpe", "years", "trials"]
        }
    },
    {
        "name": "noise_sharpe",
        "description": (
            "What Sharpe ratio would the BEST of N random, edgeless strategies show over "
            "a sample of this length? If your backtest is at or below this, it is "
            "indistinguishable from having tried a lot of things and kept the luckiest."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "trials": {"type": "integer"},
                "years": {"type": "number"}
            },
            "required": ["trials", "years"]
        }
    },
    {
        "name": "how_long_to_prove",
        "description": (
            "Minimum track record length: years of data needed before a Sharpe this size "
            "is statistically distinguishable from zero. Sobering for anything under ~0.7 "
            "— a Sharpe of 0.35 needs roughly 22 years."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "sharpe": {"type": "number"},
                "skew": {"type": "number"},
                "kurtosis": {"type": "number"}
            },
            "required": ["sharpe"]
        }
    },
    {
        "name": "sample_size_check",
        "description": (
            "For bet-style strategies: given N settled bets, what is the smallest per-bet "
            "edge you could actually detect, and how many bets would you need to prove the "
            "edge you claim? Most people's samples cannot detect the edge they believe in."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "n_bets": {"type": "integer"},
                "claimed_edge": {"type": "number", "description": "Claimed per-bet ROI as a decimal, e.g. 0.05 for 5%"},
                "per_bet_sd": {"type": "number", "description": "Std dev of per-bet P&L in stake units (default 1.0; measure yours)"}
            },
            "required": ["n_bets"]
        }
    },
    {
        "name": "check_fills",
        "description": (
            "The check a Sharpe ratio CANNOT do: are your backtest's fills earnable? Pass "
            "a list of fills with the price you filled at, the price the market actually "
            "showed, your size, and market volume. Flags fills better than the market ever "
            "offered and clips too large for the book. Overfitting and fantasy fills are "
            "different failures; a backtest must pass both tests."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "fills": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "price": {"type": "number"},
                            "market_price": {"type": "number"},
                            "size": {"type": "number"},
                            "market_volume": {"type": "number"}
                        },
                        "required": ["price", "market_price"]
                    }
                }
            },
            "required": ["fills"]
        }
    }
]


def call(name, args):
    if name == "check_backtest":
        v = verdict(args["sharpe"], args["years"], args["trials"],
                    args.get("skew", 0.0), args.get("kurtosis", 3.0))
        lines = [
            f"REPORTED: Sharpe {v['sharpe_reported']} over {v['years_supplied']} years, "
            f"{v['trials_declared']} variants tried",
            "",
            f"Noise alone, at {v['trials_declared']} trials over that sample, produces "
            f"Sharpe {v['expected_max_sharpe_from_noise']}",
            f"Deflated-Sharpe probability the edge is real: "
            f"{v['deflated_sharpe_probability']:.1%}  (want >95%)",
            f"Track record actually required: "
            f"{v['years_required']} years (you have {v['years_supplied']})",
            f"Trials at which this Sharpe becomes pure noise: "
            f"{v['max_trials_before_this_sharpe_is_noise']}",
            "",
            f">>> {v['verdict']}",
            "",
            "Caveat, always: this catches overfitting and luck. It CANNOT detect broken "
            "data — a mis-computed P&L or fills at prices the market never offered will "
            "sail through. Run check_fills as well.",
        ]
        return "\n".join(lines)
    if name == "noise_sharpe":
        e = expected_max_sharpe(args["trials"], args["years"])
        return (f"The best of {args['trials']} edgeless strategies over "
                f"{args['years']} years shows Sharpe {e:.3f}.\n"
                f"Any backtest at or below that is indistinguishable from luck.")
    if name == "how_long_to_prove":
        y = min_track_record(args["sharpe"], args.get("skew", 0.0),
                             args.get("kurtosis", 3.0))
        if y == float("inf"):
            return "A Sharpe of zero or below can never be proven positive."
        return (f"A Sharpe of {args['sharpe']} needs {y:.1f} years of daily data before "
                f"it is statistically distinguishable from zero at 95% confidence.\n"
                f"Reference points: SR 1.5 -> 1.2y · 1.0 -> 2.7y · 0.7 -> 5.5y · "
                f"0.5 -> 10.8y · 0.35 -> 22y.")
    if name == "sample_size_check":
        n = args["n_bets"]
        sd = args.get("per_bet_sd", 1.0)
        mde = min_detectable_edge(n, sd)
        out = [f"With {n} settled bets (per-bet SD {sd}), the smallest edge you can "
               f"distinguish from zero is {mde:+.2%} per bet."]
        ce = args.get("claimed_edge")
        if ce:
            need = bets_needed(ce, sd)
            out.append(f"To prove a claimed edge of {ce:.2%} you need {need:,} bets.")
            out.append("VERDICT: sample is adequate." if n >= need else
                       f"VERDICT: sample is {need/max(n,1):.0f}x too small — any "
                       f"profit you see at {n} bets is not yet distinguishable from noise.")
        return "\n".join(out)
    if name == "check_fills":
        r = fill_realism(args["fills"])
        if r.get("n", 0) == 0:
            return r["verdict"]
        lines = [f"Checked {r['n']} fills.",
                 f"  mean fill optimism vs market: {r['mean_fill_optimism']:+.4f}",
                 f"  median: {r['median_fill_optimism']:+.4f}",
                 f"  fills better than the market showed: {r['pct_fills_better_than_market']:.1%}",
                 f"  clips over 1% of market volume: {r['pct_clips_over_1pct_of_volume']:.1%}"]
        for f in r["flags"]:
            lines.append(f"  ! {f}")
        lines += ["", f">>> {r['verdict']}"]
        return "\n".join(lines)
    raise ValueError(f"unknown tool {name}")


def main():
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            continue
        mid, method = req.get("id"), req.get("method")
        try:
            if method == "initialize":
                res = {"protocolVersion": "2024-11-05",
                       "capabilities": {"tools": {}},
                       "serverInfo": {"name": "backtest-reality-check", "version": "1.0.0"}}
            elif method == "tools/list":
                res = {"tools": TOOLS}
            elif method == "tools/call":
                p = req.get("params", {})
                res = {"content": [{"type": "text",
                                    "text": call(p.get("name"), p.get("arguments") or {})}]}
            elif method in ("notifications/initialized", "initialized"):
                continue
            else:
                res = {}
            out = {"jsonrpc": "2.0", "id": mid, "result": res}
        except Exception as e:
            out = {"jsonrpc": "2.0", "id": mid,
                   "error": {"code": -32000, "message": str(e)}}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
