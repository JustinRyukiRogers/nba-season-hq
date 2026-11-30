"""Per team from week 2: adds, started points per add, what the replaced player would have started
(add_net.net), net per add. Nov 29: our pickups started as much as the top teams' (34.9 points a
pickup) but the players we cut would have started 14.9 (the top three 8-11), and we made 21 adds
to their 27-32."""
from collections import defaultdict
from load import *
from add_net import net, L
print("Weeks 2-6, every add judged over the days the new player held the spot (to week end at most)")
print("%-5s %5s %9s %9s %8s %9s" % ("team", "adds", "started", "replaced", "net/add", "net/week"))
rows = []
for t in sorted({r["team_abbr"] for r in L}):
    rs = [r for r in L if r["team_abbr"] == t and 7 <= r["s0"] <= LAST_DONE]
    g = sum(net(r)[0] for r in rs); c = sum(net(r)[1] for r in rs)
    rows.append((t, len(rs), g / len(rs), c / len(rs), (g - c) / len(rs), (g - c) / 5))
for r in sorted(rows, key=lambda r: -r[5]):
    print("%-5s %5d %9.1f %9.1f %+8.1f %+9.1f" % r)
