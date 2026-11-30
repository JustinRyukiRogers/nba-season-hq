"""From week 3: games started, empty starting slots (and on days with 6+ NBA games) and adds per team."""
import json
from collections import defaultdict
from load import *
from feat import TEAM_GAMES
R, names, pos, proteam, elig = rosters()
meta = json.load(open(str(ROOT / "site/data.json")))["league"]
ABBR = {int(k): v["abbrev"] for k, v in meta["teams"].items()}
# NBA games per day
ngames = defaultdict(int)
for t, ds in TEAM_GAMES.items():
    for d in ds: ngames[d] += 1
ngames = {d: n // 2 for d, n in ngames.items()}
print("Days Nov 2 - Nov 28 (weeks 3-6): starting slots left empty in the lineup actually used")
print("%-5s %6s %10s %12s %10s" % ("team", "starts", "emptySlots", "emptyOn6+gm", "adds used"))
TX = transactions()
for t in sorted(ABBR, key=lambda t: ABBR[t]):
    empty = empty_busy = starts = 0
    for sp in range(14, LAST_DONE + 1):
        d = day_of(sp)
        n = sum(1 for pid, v in R[sp][t].items() if v[0] in STARTING and v[2])
        starts += n
        empty += 10 - n
        if ngames.get(d, 0) >= 6: empty_busy += 10 - n
    adds = sum(len(x["adds"]) for x in TX if x["team"] == t and 14 <= (x["sp"] or 0) <= LAST_DONE)
    print("%-5s %6d %10d %12d %10d" % (ABBR[t], starts, empty, empty_busy, adds))
print("\nNBA games per day:", " ".join("%s:%d" % (d.strftime('%d'), ngames.get(d,0)) for d in [day_of(sp) for sp in range(14, LAST_DONE + 1)]))
