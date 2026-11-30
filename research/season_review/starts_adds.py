"""Games started and adds made per team and matchup week."""
import json
from collections import defaultdict
from load import *
R, names, pos, proteam, elig = rosters()
meta = json.load(open(str(ROOT / "site/data.json")))["league"]
ABBR = {int(k): v["abbrev"] for k, v in meta["teams"].items()}
weeks = WEEKS
TX = transactions()
adds_wk = defaultdict(lambda: defaultdict(int))
for t in TX:
    for i, (a, b) in enumerate(weeks):
        if a <= (t["sp"] or 0) <= b:
            adds_wk[t["team"]][i] += len(t["adds"])
print("Actual starts (players in a starting slot who played) per week, and adds used (max 7)")
print("%-5s " % "team" + " ".join("  wk%d st/add" % (i + 1) for i in range(len(weeks))) + "   total")
for t in sorted(ABBR, key=lambda t: ABBR[t]):
    cells, tot = [], 0
    for i, (a, b) in enumerate(weeks):
        n = sum(1 for sp in range(a, b + 1) for pid, v in R[sp][t].items() if v[0] in STARTING and v[2])
        tot += n
        cells.append("%9d/%-2d" % (n, adds_wk[t][i]))
    print("%-5s " % ABBR[t] + " ".join(cells) + "   %5d" % tot)
