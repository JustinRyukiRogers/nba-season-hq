"""Streams (held 1-3 days) and holds (4+ days) by team: starts, points a start, started points per
pickup. Nov 29, league: 131 streams at 1.22 starts and 24.1 started points a pickup (ours: 17 at
24.9); 130 holds at 5.0 starts and 122.9."""
import pickle, json
from collections import defaultdict
from load import *
L = pickle.load(open(HERE / "ledger.pkl", "rb"))
R, *_ = rosters()
# starts per stint and started FP; split short (<=3 days) vs long
def starts(r):
    n = 0
    for sp in range(r["s0"], min(r["s1"], LAST_DONE) + 1):
        v = R[sp][r["team"]].get(r["pid"])
        if v and v[0] in STARTING and v[2]: n += 1
    return n
agg = defaultdict(lambda: [0, 0, 0.0, 0.0])
for r in L:
    k = (r["team_abbr"], "short" if r["days"] <= 3 else "long")
    a = agg[k]; a[0] += 1; s = starts(r); a[1] += s; a[2] += r["started"]; a[3] += r["drop_fp"]
print("%-5s | %-28s | %-28s" % ("team", "streams (held <=3 days)", "holds (4+ days)"))
print("%-5s | %4s %6s %7s %7s | %4s %6s %7s %7s" % ("", "n", "starts", "FP/strt", "FP/add", "n", "starts", "FP/strt", "FP/add"))
tot = defaultdict(lambda: [0, 0, 0.0])
for t in sorted({r["team_abbr"] for r in L}):
    s, l = agg[(t, "short")], agg[(t, "long")]
    for k, a in (("short", s), ("long", l)):
        tt = tot[k]; tt[0] += a[0]; tt[1] += a[1]; tt[2] += a[2]
    f = lambda a: (a[0], a[1], a[2] / a[1] if a[1] else 0, a[2] / a[0] if a[0] else 0)
    print("%-5s | %4d %6d %7.1f %7.1f | %4d %6d %7.1f %7.1f" % ((t,) + f(s) + f(l)))
for k, a in tot.items():
    print("league %s: %d pickups, %.2f starts each, %.1f FP per start, %.1f started FP per pickup" % (k, a[0], a[1]/a[0], a[2]/a[1], a[2]/a[0]))
