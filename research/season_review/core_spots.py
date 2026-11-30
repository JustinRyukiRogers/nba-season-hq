"""Our roster by day: drafted or preseason players outside IR (the core), the spots left for
pickups, and who sat in IR."""
import pickle
from load import *
D = pickle.load(open(HERE / "stints.pkl", "rb"))
S, names = D["stints"], D["names"]
R, *_ = rosters()
origin = {}
for s in S:
    if s["team"] == ME:
        for sp in range(s["s0"], s["s1"] + 1): origin[(s["pid"], sp)] = s["origin"]
for sp in range(1, LAST_DONE + 1):
    ros = R[sp][ME]
    core = [pid for pid, v in ros.items() if origin.get((pid, sp)) in ("draft", "preseason") and v[0] != IR]
    ir = [names[pid] for pid, v in ros.items() if v[0] == IR]
    pick = [names[pid] for pid, v in ros.items() if origin.get((pid, sp)) == "add" and v[0] != IR]
    print(day_of(sp).strftime("%b%d"), "core active %2d, free spots %d | pickups: %-40s | IR: %s" % (len(core), ROSTER_SPOTS - len(core), ", ".join(pick), ", ".join(ir)))
