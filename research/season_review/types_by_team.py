"""Pickup types from week 2: the top three teams by in-week move gain (week_moves.pkl), ours, the
rest. Nov 29: the top three's adds were 25% injury fill-ins and 20% rookies or second-years, ours
10% and 0%; next-14-day points a game alike (22.0, 22.6, 22.2)."""
import pickle
from collections import Counter
from load import *
L = pickle.load(open(HERE / "ledger.pkl", "rb"))
print("%-5s %4s %8s %8s %8s %8s %8s | %6s %6s %6s" % ("team", "adds", "opening", "young", "yr1-3", "minjump", "hot", "l3pre", "avpre", "pg14"))
W = pickle.load(open(HERE / "week_moves.pkl", "rb"))      # week_moves.py: {team: {week: (held, actual)}}
gain = {t: sum(a - h for h, a in w.values()) for t, w in W.items()}
top = [t for t in sorted(gain, key=lambda t: -gain[t]) if t != ME][:3]
groups = {"top three (%s)" % " ".join(ABBR[t] for t in top): [ABBR[t] for t in top], "us": [ABBR[ME]],
          "the rest": [ABBR[t] for t in ABBR if t not in top and t != ME]}
for name, ts in groups.items():
    rs = [r for r in L if r["team_abbr"] in ts and r["s0"] >= 7]
    n = len(rs)
    f = lambda c: 100 * sum(1 for r in rs if c(r)) / n
    m = lambda k: sum(r[k] for r in rs if r.get(k) is not None) / max(1, sum(1 for r in rs if r.get(k) is not None))
    print("%-18s %4d %7.0f%% %7.0f%% %7.0f%% %7.0f%% %7.0f%% | %6.1f %6.1f %6.1f" % (name, n, f(lambda r: r["opening"]), f(lambda r: r["young"]), f(lambda r: (r["season_n"] or 9) <= 3),
          f(lambda r: r.get("min_jump", 0) >= 5), f(lambda r: (r.get("l3") or 0) >= (r.get("avg") or 0) + 8), m("l3"), m("avg"), m("pg14")))
