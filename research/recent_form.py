"""Recent form for streams (the user, 2026-12-01: "the weighting on the last 7-15 days for a streamer
should be weighed higher than the season average"). Does leaning on a player's last 7-15 days
forecast his next week better than the HQ's stream number?

The HQ's stream number (seasonkit/model.py "near") is expected minutes x points a minute. Minutes
already lean on now: the last 12 games, each game's weight halving every 5 games back, and his own
minutes count as much as the preseason guess after 2 games (NEAR_PRIOR_GAMES). Points a minute do
not: the preseason rate blended with the whole season's (RATE_PRIOR_MINUTES 400). Tried here, on the
same four past seasons and checkpoints as research/minutes_backtest.py (every 3 days; target his
points a game over the next 7 days):

    shipped   the HQ's stream number as it is
    rate      points a minute moved toward his last N days' rate, k of those minutes counting half
              (N 7, 10, 15, 21 days; k 50-800 minutes)
    blend     (1 - w) x the stream number + w x his points a game over the last N days
    form      his points a game with each game's weight halving every h games, pulled toward the
              preseason number by kp games (no minutes model)

Fitted on three seasons, scored on the fourth, each season in turn. Rows: waiver-level players
(preseason projection under 24, or none: the streaming pool) and everyone. Pick test: at each
checkpoint each model's 3 best from the waiver-level pool, their points over the next week.

Result (2026-12-01), change against the shipped stream number, held-out seasons 2022 2024 2025 2026:
    blend 7 days, w 0.1 (chosen in all four folds): next week's error for waiver-level players
        -0.017 -0.032 -0.030 -0.034 points a game (all rows -0.004 -0.007 -0.000 -0.010); picks
        -0.04 +1.27 +3.60 +0.14 points a week per pick (mean +1.24)
    w 0.15-0.2 or 15-21 days: about the same or worse; w 0.5: error +0.45, picks -1.6
    rate (points a minute toward the last N days): best at k 800 minutes (a light touch), error -0.014,
        picks +0.9 but -2.3 in 2022
    form (recency-weighted points a game, no minutes model): error +0.06, worse in every season
Shipped: model.RECENT_FORM_DAYS 7, RECENT_FORM_WEIGHT 0.1 (streams only; values keep the season view).

    python3 research/recent_form.py
"""
import bisect
import itertools
import math
import sys
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from research import minutes_backtest as mb

WINDOWS = (7, 10, 15, 21)
RATE_K = (50.0, 100.0, 200.0, 400.0, 800.0)
BLEND_W = (0.1, 0.25, 0.5)
FORM_HL = (3.0, 5.0, 10.0)
FORM_KP = (2.0, 5.0, 10.0)
POOL_BELOW = 24.0
KM, HL, KR, RECENT = 2.0, 5.0, 400.0, 12      # the shipped stream number (model.NEAR_PRIOR_GAMES etc.)


def rows_for(season):
    out = []
    day = season.start + timedelta(days=mb.CHECK_EVERY)
    while day < season.end - timedelta(days=mb.WEEK):
        for pid, g in season.games.items():
            i = bisect.bisect_left(season.dates[pid], day)
            past, future = g[:i], g[i:]
            if not past or not future or future[0][2] != past[-1][2]:
                continue
            week = [x for x in future if x[0] < day + timedelta(days=mb.WEEK)]
            if not week:
                continue
            pfppg, pmpg, on_board = season.prior.get(pid, (None, None, False))
            avg = sum(x[4] for x in past) / len(past)
            if max(pfppg or 0, avg) < mb.RELEVANT:
                continue
            out.append(prepare({"y": season.year, "day": day, "pfppg": pfppg, "pmpg": pmpg, "board": on_board,
                                "past": [((day - x[0]).days, x[3], x[4]) for x in past],
                                "week": sum(x[4] for x in week) / len(week), "nweek": len(week)}))
        day += timedelta(days=mb.CHECK_EVERY)
    return out


def prepare(r):
    past = r["past"]
    tail = past[-RECENT:]
    ws = [0.5 ** ((len(tail) - 1 - j) / HL) for j in range(len(tail))]
    played = sum(w * m for w, (_, m, _) in zip(ws, tail)) / sum(ws)
    pm = r["pmpg"] or played
    n = min(RECENT, len(past))
    mins = pm + n / (n + KM) * (played - pm)
    tot_min, tot_pts = sum(m for _, m, _ in past), sum(f for _, _, f in past)
    prate = (r["pfppg"] / r["pmpg"]) if r["pfppg"] and r["pmpg"] else (tot_pts / tot_min if tot_min else 0.8)
    if r["pfppg"] and not r["board"]:
        prate *= 0.92
    rate = (prate * KR + tot_pts) / (KR + tot_min)
    r["mins"], r["rate"] = mins, rate
    r["shipped"] = mins * rate
    r["win"] = {}
    for d in WINDOWS:
        inw = [(m, f) for a, m, f in past if a <= d]
        r["win"][d] = (sum(m for m, _ in inw), sum(f for _, f in inw), len(inw))
    prior = r["pfppg"] if r["pfppg"] else tot_pts / len(past)
    if r["pfppg"] and not r["board"]:
        prior *= 0.92
    r["form"] = {}
    for hl in FORM_HL:
        fw = [0.5 ** ((len(past) - 1 - j) / hl) for j in range(len(past))]
        fav = sum(w * f for w, (_, _, f) in zip(fw, past)) / sum(fw)
        neff = sum(fw)
        for kp in FORM_KP:
            r["form"][(hl, kp)] = prior + neff / (neff + kp) * (fav - prior)
    del r["past"]
    return r


def m_rate(d, k):
    def f(r):
        rm, rp, _ = r["win"][d]
        return r["mins"] * (r["rate"] * k + rp) / (k + rm)
    return f


def m_blend(d, w):
    def f(r):
        rm, rp, n = r["win"][d]
        return r["shipped"] if not n else (1 - w) * r["shipped"] + w * rp / n
    return f


def m_form(hl, kp):
    return lambda r: r["form"][(hl, kp)]


MODELS = {("rate", d, k): m_rate(d, k) for d in WINDOWS for k in RATE_K}
MODELS.update({("blend", d, w): m_blend(d, w) for d in WINDOWS for w in BLEND_W})
MODELS.update({("form", hl, kp): m_form(hl, kp) for hl in FORM_HL for kp in FORM_KP})


def rmse(rows, f):
    se = w = 0.0
    for r in rows:
        se += r["nweek"] * (f(r) - r["week"]) ** 2
        w += r["nweek"]
    return math.sqrt(se / w)


def pick_points(rows, f, n=3):
    """Mean over checkpoints of the n best picks' points over the next week (per pick)."""
    by = defaultdict(list)
    for r in rows:
        by[r["day"]].append(r)
    vals = [sum(r["week"] * r["nweek"] for r in sorted(pool, key=lambda r: -f(r))[:n]) / n for pool in by.values() if len(pool) >= n]
    return sum(vals) / len(vals)


def main():
    rows = []
    for y in mb.SEASONS:
        rr = rows_for(mb.Season(y))
        print(y, len(rr), "player-checkpoints", file=sys.stderr)
        rows += rr
    pool = lambda rs: [r for r in rs if (r["pfppg"] or 0) < POOL_BELOW]
    shipped = lambda r: r["shipped"]
    print("rows: %d, waiver-level %d" % (len(rows), len(pool(rows))))
    # held out: each family's best setting on three seasons (waiver-level rmse), scored on the fourth
    for fam in ("rate", "blend", "form"):
        print("\n== %s (best on the other three seasons, then the held-out one) ==" % fam)
        print("  season  setting          rmse pool: shipped -> model    all: shipped -> model    picks: shipped -> model")
        agg = defaultdict(list)
        for test in mb.SEASONS:
            train = pool([r for r in rows if r["y"] != test])
            key = min((k for k in MODELS if k[0] == fam), key=lambda k: rmse(train, MODELS[k]))
            te = [r for r in rows if r["y"] == test]
            f = MODELS[key]
            a, b = rmse(pool(te), shipped), rmse(pool(te), f)
            c, e = rmse(te, shipped), rmse(te, f)
            p0, p1 = pick_points(pool(te), shipped), pick_points(pool(te), f)
            agg["pool"].append(b - a)
            agg["all"].append(e - c)
            agg["picks"].append(p1 - p0)
            print("  %d    %-16s %.3f -> %.3f       %.3f -> %.3f        %.1f -> %.1f" % (test, key[1:], a, b, c, e, p0, p1))
        print("  mean change: rmse pool %+.3f, all %+.3f; picks %+.2f points a week per pick" % tuple(
            sum(v) / len(v) for v in (agg["pool"], agg["all"], agg["picks"])))
    # the full grid, every season pooled (in-sample: for the shape, not the choice)
    print("\n== every setting, four seasons pooled (in-sample) ==")
    base_p, base_a, base_k = rmse(pool(rows), shipped), rmse(rows, shipped), pick_points(pool(rows), shipped)
    print("  shipped: rmse pool %.3f all %.3f picks %.1f" % (base_p, base_a, base_k))
    res = sorted(((rmse(pool(rows), f), rmse(rows, f), pick_points(pool(rows), f), k) for k, f in MODELS.items()))
    for p, a, k_, key in res[:12]:
        print("  %-22s pool %+.3f  all %+.3f  picks %+.2f" % (key, p - base_p, a - base_a, k_ - base_k))
    for key in [("rate", 15, 400.0), ("rate", 7, 200.0), ("blend", 15, 0.25), ("blend", 7, 0.5)]:
        f = MODELS[key]
        print("  check %-16s pool %+.3f  all %+.3f  picks %+.2f" % (key, rmse(pool(rows), f) - base_p, rmse(rows, f) - base_a,
                                                                    pick_points(pool(rows), f) - base_k))


if __name__ == "__main__":
    main()
