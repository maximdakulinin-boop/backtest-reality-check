"""Backtest reality check — the maths that killed our own fake edge, packaged.

WHAT THIS IS FOR
There is a large and growing population of people building trading bots with
LLMs. Almost all of them will overfit, and almost none of them can tell. We
learned this expensively: a backtest reporting Sharpe 8.61 went 0-for-38 live,
because nobody counted how many variants had been tried before the winner was
picked.

Every function here is arithmetic on numbers the user already has. Nothing
predicts anything. There is no market data, no API, no account access, and
nothing to sell — it tells you whether your own number survives its own
statistics.

THE FOUR QUESTIONS IT ANSWERS
  1. How good would the BEST of N random strategies look? (expected_max_sharpe)
  2. Does my Sharpe survive that correction? (deflated_sharpe)
  3. How long must I trade before this is provable at all? (min_track_record)
  4. Can my sample size even detect the edge I claim? (min_detectable_edge)

WHAT IT CANNOT SEE — state this whenever you report a result
These tests catch OVERFITTING and LUCK. They cannot detect broken data. Run our
own dead bot through it (Sharpe 8.61 over 0.3 years, 25 trials) and it returns
"SURVIVES" at 99.4% — because a Sharpe that high over that many observations
genuinely IS extraordinary *if the returns are real*. V1's returns were not: the
P&L was mis-computed and the fills were at prices the market never offered. No
amount of deflation finds that. It is a different failure needing a different
detector, which is what `fill_realism` below is for. A backtest must pass BOTH.

Sources: Bailey & Lopez de Prado, "The Deflated Sharpe Ratio" (JPM 2014) and
"The Sharpe Ratio Efficient Frontier" (J. Risk 2012); Bailey, Borwein, Lopez de
Prado & Zhu, "Pseudo-Mathematics and Financial Charlatanism" (Notices of the
AMS, 2014); Harvey, Liu & Zhu (RFS 2016) for the multiple-testing hurdle.
"""

import math

TRADING_DAYS = 252
EULER = 0.5772156649015329


def _norm_ppf(p):
    """Inverse normal CDF (Acklam's rational approximation, ~1e-9 accurate)."""
    if not 0 < p < 1:
        raise ValueError("p must be in (0,1)")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    pl, ph = 0.02425, 1 - 0.02425
    if p < pl:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
               ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > ph:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
                ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / \
           (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


def _norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _max_z(n_trials, sharpe_variance=1.0):
    """The order-statistic term: expected max of n_trials standard normals.
    Dimensionless — must be scaled by sample length to become a Sharpe."""
    n = max(int(n_trials), 1)
    if n == 1:
        return 0.0
    sd = math.sqrt(max(sharpe_variance, 1e-12))
    a = (1 - EULER) * _norm_ppf(1 - 1.0 / n)
    b = EULER * _norm_ppf(1 - 1.0 / (n * math.e))
    return sd * (a + b)


def expected_max_sharpe(n_trials, years, sharpe_variance=1.0,
                        periods_per_year=TRADING_DAYS):
    """Best ANNUALISED Sharpe expected from n_trials strategies with ZERO real
    edge, over a sample of `years`.

    SCALING MATTERS AND IS EASY TO GET WRONG (this function did, first pass):
    under the null the per-observation Sharpe has SD ~ 1/sqrt(T), so the
    annualised benchmark is max_z / sqrt(years). Dropping that term makes the
    bar independent of sample length, which wrongly passes short backtests.
    Anchor: N=45 over 5 years -> 1.00, matching the published result that 45
    trials on 5 years of data all but guarantees an in-sample Sharpe of 1.0.
    """
    if years <= 0:
        return float("inf")
    return _max_z(n_trials, sharpe_variance) / math.sqrt(years)


def deflated_sharpe(sharpe_ann, n_obs, n_trials, skew=0.0, kurtosis=3.0,
                    sharpe_variance=1.0, periods_per_year=TRADING_DAYS):
    """Probability the TRUE Sharpe beats the best-of-N-noise benchmark.
    Below ~0.95 means the result is not distinguishable from luck."""
    if n_obs < 2:
        return 0.0
    sr = sharpe_ann / math.sqrt(periods_per_year)
    # benchmark in PER-OBSERVATION units: max_z scaled by the sample length
    bench = _max_z(n_trials, sharpe_variance) / math.sqrt(n_obs)
    denom = 1 - skew * sr + ((kurtosis - 1) / 4.0) * sr ** 2
    if denom <= 0:
        return 0.0
    z = (sr - bench) * math.sqrt(n_obs - 1) / math.sqrt(denom)
    return _norm_cdf(z)


def min_track_record(sharpe_ann, skew=0.0, kurtosis=3.0, target_ann=0.0,
                     confidence=0.95, periods_per_year=TRADING_DAYS):
    """YEARS of data needed before a Sharpe this size is statistically real.
    NOTE: takes the ANNUALISED Sharpe and converts internally — feeding the
    per-period value here is the classic error and understates it hugely."""
    sr = sharpe_ann / math.sqrt(periods_per_year)
    tgt = target_ann / math.sqrt(periods_per_year)
    if sr <= tgt:
        return float("inf")
    z = _norm_ppf(confidence)
    denom = 1 - skew * sr + ((kurtosis - 1) / 4.0) * sr ** 2
    n = 1 + denom * (z / (sr - tgt)) ** 2
    return n / periods_per_year


def min_detectable_edge(n_bets, per_bet_sd=1.0, z=1.96):
    """Smallest per-bet edge a sample of this size can distinguish from zero."""
    if n_bets < 2:
        return float("inf")
    return z * per_bet_sd / math.sqrt(n_bets)


def bets_needed(edge, per_bet_sd=1.0, z=1.96):
    """Sample size required to prove an edge of this size."""
    if edge <= 0:
        return float("inf")
    return math.ceil((z * per_bet_sd / edge) ** 2)


def max_trials_for_sharpe(sharpe_ann, years, periods_per_year=TRADING_DAYS):
    """How many variants you could try before a Sharpe this size becomes the
    EXPECTED result of pure noise. Exceeding this makes the backtest worthless.
    Anchor: SR=1.0 over 5 years -> ~45 trials (Bailey et al.)."""
    lo, hi = 1, 10 ** 7
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if expected_max_sharpe(mid, years, periods_per_year=periods_per_year) < sharpe_ann:
            lo = mid
        else:
            hi = mid - 1
    return lo


def verdict(sharpe_ann, years, n_trials, skew=0.0, kurtosis=3.0,
            periods_per_year=TRADING_DAYS):
    """The full reality check as a dict."""
    n_obs = max(int(years * periods_per_year), 2)
    dsr = deflated_sharpe(sharpe_ann, n_obs, n_trials, skew, kurtosis,
                          periods_per_year=periods_per_year)
    emax = expected_max_sharpe(n_trials, years, periods_per_year=periods_per_year)
    need = min_track_record(sharpe_ann, skew, kurtosis, periods_per_year=periods_per_year)
    safe = max_trials_for_sharpe(sharpe_ann, years, periods_per_year)
    if sharpe_ann <= emax:
        call = "FAILS — your Sharpe is at or below what pure noise produces at this trial count"
    elif dsr < 0.90:
        call = "FAILS — does not survive multiple-testing correction"
    elif dsr < 0.95:
        call = "MARGINAL — survives, but not at the conventional 95% bar"
    elif years < need:
        call = f"UNPROVEN — needs {need:.1f} years of data, you have {years:.1f}"
    else:
        call = "SURVIVES — deflated, corrected, and long enough to mean something"
    return {"sharpe_reported": round(sharpe_ann, 3),
            "trials_declared": int(n_trials),
            "expected_max_sharpe_from_noise": round(emax, 3),
            "deflated_sharpe_probability": round(dsr, 4),
            "years_supplied": round(years, 2),
            "years_required": round(need, 2) if need != float("inf") else None,
            "max_trials_before_this_sharpe_is_noise": safe,
            "verdict": call}


def fill_realism(fills):
    """The detector the deflated Sharpe CANNOT be: is the P&L even earnable?

    `fills`: list of dicts with
        price        — the price your backtest filled at
        market_price — what the market actually showed at that moment
        size         — your stake/clip
        market_volume— total volume available in that market (optional)

    V1's forensics found mean fill optimism of 14.7 cents, 25.5% of fills at
    prices the market never offered, and clips worth ~50% of a market's entire
    volume. Every one of those is arithmetic anyone can check, and none of them
    show up in a Sharpe ratio.
    """
    if not fills:
        return {"n": 0, "verdict": "NO FILLS SUPPLIED"}
    opt, never, oversized = [], 0, 0
    for f in fills:
        p, m = f.get("price"), f.get("market_price")
        if p is None or m is None:
            continue
        d = p - m
        opt.append(d)
        if d > 0:
            never += 1
        vol, sz = f.get("market_volume"), f.get("size")
        if vol and sz and sz > 0.01 * vol:
            oversized += 1
    if not opt:
        return {"n": len(fills), "verdict": "NO COMPARABLE PRICES SUPPLIED"}
    opt.sort()
    n = len(opt)
    mean_opt = sum(opt) / n
    med_opt = opt[n // 2]
    pct_never = never / n
    pct_over = oversized / n
    flags = []
    if mean_opt > 0.01:
        flags.append(f"fills average {mean_opt:+.3f} BETTER than the market")
    if pct_never > 0.05:
        flags.append(f"{pct_never:.1%} of fills beat the market price outright")
    if pct_over > 0.05:
        flags.append(f"{pct_over:.1%} of clips exceed 1% of market volume")
    return {"n": n,
            "mean_fill_optimism": round(mean_opt, 4),
            "median_fill_optimism": round(med_opt, 4),
            "pct_fills_better_than_market": round(pct_never, 4),
            "pct_clips_over_1pct_of_volume": round(pct_over, 4),
            "flags": flags,
            "verdict": ("FILLS LOOK EARNABLE" if not flags
                        else "FILLS ARE OPTIMISTIC — the P&L is partly fictional")}
