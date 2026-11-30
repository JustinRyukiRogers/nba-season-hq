"""Each team's points through Nov 28 split into: draft roster (held, best lineup each day), what roster
moves added (best lineup of the actual roster minus that), and lineup setting (actual minus best)."""
import json, pickle
from collections import defaultdict
from load import *

R, names, pos, proteam, elig = rosters()
meta = json.load(open(str(ROOT / "site/data.json")))["league"]
ABBR = {int(k): v["abbrev"] for k, v in meta["teams"].items()}
SLOTS = [0, 1, 2, 3, 4, 5, 6, 11, 11, 11]   # PG SG SF PF C G F UT UT UT
from collections import Counter
print("league starting slots:", meta["starting"])

def best(players):
    """players: [(pts, eligible slot ids)] -> max total over a valid lineup (greedy on a transversal matroid)."""
    match = [None] * len(SLOTS)          # slot index -> player index
    total = 0.0
    order = sorted(range(len(players)), key=lambda i: -players[i][0])
    for i in order:
        if players[i][0] <= 0 and players[i][0] != players[i][0]:
            continue
        seen = set()
        def aug(p):
            for j, s in enumerate(SLOTS):
                if s in players[p][1] and j not in seen:
                    seen.add(j)
                    if match[j] is None or aug(match[j]):
                        match[j] = p
                        return True
            return False
        if aug(i):
            total += players[i][0]
    return total

# each player's points by day, whoever had him (box scores only cover rostered players, so fill from logs)
from feat import LOGS
pts_day = defaultdict(dict)
for pid, gl in LOGS.items():
    for g in gl:
        if g["min"] > 0:
            pts_day[sp_of(g["d"])][pid] = g["fp"]
for sp in R:
    for t, ros in R[sp].items():
        for pid, (slot, p, mins) in ros.items():
            if mins:
                pts_day[sp][pid] = p                # ESPN's own number where we have it

def el(pid):
    return set(elig.get(pid) or [11])

day1 = {t: [pid for pid in ros] for t, ros in R[1].items()}
out = {}
for t in ABBR:
    held = actual_best = actual = 0.0
    for sp in range(1, LAST_DONE + 1):
        ros = R[sp][t]
        actual += sum(v[1] for v in ros.values() if v[0] in STARTING)
        actual_best += best([(pts_day[sp].get(pid, 0.0), el(pid)) for pid, v in ros.items() if v[0] != IR and pid in pts_day[sp]])
        held += best([(pts_day[sp].get(pid, 0.0), el(pid)) for pid in day1[t] if pid in pts_day[sp]])
    out[t] = (held, actual_best, actual)
pickle.dump(out, open(HERE / "decomp.pkl", "wb"))
print("%-5s %6s %9s %8s %9s %8s %8s" % ("team", "W-L", "held-d1", "moves", "lineups", "actual", "lu-eff"))
for t, (h, ab, a) in sorted(out.items(), key=lambda kv: -(kv[1][1] - kv[1][0])):
    rec = meta["teams"][str(t)]["record"]
    print("%-5s %2d-%-2d %9.0f %+8.0f %+9.0f %8.0f %7.1f%%" % (ABBR[t], rec["w"], rec["l"], h, ab - h, a - ab, a, 100 * a / ab))

# ---- how many starting slots each roster filled (games started) and the moves' share
def filled(players):
    match = [None] * len(SLOTS)
    n = 0
    for i in sorted(range(len(players)), key=lambda i: -players[i][0]):
        seen = set()
        def aug(p):
            for j, s in enumerate(SLOTS):
                if s in players[p][1] and j not in seen:
                    seen.add(j)
                    if match[j] is None or aug(match[j]):
                        match[j] = p
                        return True
            return False
        if aug(i):
            n += 1
    return n
print("\n%-5s %9s %9s %8s %9s %9s" % ("team", "starts_d1", "starts_act", "extra", "pts/extra", "d1_games_lost"))
for t in sorted(ABBR, key=lambda t: -(out[t][1] - out[t][0])):
    a = b = 0
    for sp in range(1, LAST_DONE + 1):
        ros = R[sp][t]
        b += filled([(pts_day[sp].get(pid, 0.0), el(pid)) for pid, v in ros.items() if v[0] != IR and pid in pts_day[sp]])
        a += filled([(pts_day[sp].get(pid, 0.0), el(pid)) for pid in day1[t] if pid in pts_day[sp]])
    h, ab, _ = out[t]
    print("%-5s %9d %9d %+8d %9.1f" % (ABBR[t], a, b, b - a, (ab - h) / (b - a) if b != a else float("nan")))
