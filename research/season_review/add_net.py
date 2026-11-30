"""Each add's marginal value on real outcomes: over the days the new player held the spot (to the
week's end at most), his started points against what the player he replaced would have started
(on days with a game and an open slot he fits, the rest of the actual roster unchanged)."""
import pickle, sys
from collections import defaultdict
from load import *
from feat import LOGS
L = pickle.load(open(HERE / "ledger.pkl", "rb"))
R, names, pos, proteam, elig = rosters()
SLOTS = [0, 1, 2, 3, 4, 5, 6, 11, 11, 11]
def count(players):
    match = [None] * len(SLOTS); n = 0
    for i in range(len(players)):
        seen = set()
        def aug(p):
            for j, s in enumerate(SLOTS):
                if s in players[p] and j not in seen:
                    seen.add(j)
                    if match[j] is None or aug(match[j]):
                        match[j] = p; return True
            return False
        if aug(i): n += 1
    return n
fp_day = defaultdict(dict)
for pid, gl in LOGS.items():
    for g in gl:
        if g["min"] > 0: fp_day[sp_of(g["d"])][pid] = g["fp"]
EL = lambda pid: set(elig.get(pid) or [11])
week_end = lambda sp: WEEKS[week_of_sp(min(sp, LAST_DONE))][1]

def net(r, to_week_end=False):
    t, q = r["team"], r["dropped"]
    end = min(week_end(r["s0"]) if to_week_end else min(r["s1"], week_end(r["s0"])), LAST_DONE)
    gain = sum(R[sp][t][r["pid"]][1] for sp in range(r["s0"], min(r["s1"], end) + 1)
               if r["pid"] in R[sp][t] and R[sp][t][r["pid"]][0] in STARTING)
    cost = 0.0
    for sp in range(r["s0"], end + 1):
        if not q or q not in fp_day[sp]: continue
        active = [pid for pid, v in R[sp][t].items() if v[0] != IR and pid in fp_day[sp] and pid != r["pid"]]
        if count([EL(p) for p in active] + [EL(q)]) > count([EL(p) for p in active]):
            cost += fp_day[sp][q]
    return gain, cost

if __name__ == "__main__":
    for label, sel in (("streams (held 1-3 days)", lambda r: r["days"] <= 3), ("holds (4+ days, through week end)", lambda r: r["days"] > 3)):
        agg = defaultdict(lambda: [0, 0.0, 0.0, []])
        for r in L:
            if not sel(r) or r["s0"] > LAST_DONE: continue
            g, c = net(r)
            k = "us" if r["team"] == ME else "others"
            a = agg[k]; a[0] += 1; a[1] += g; a[2] += c; a[3].append(g - c)
        print(label)
        for k in ("us", "others"):
            n, g, c, xs = agg[k]
            mu = sum(xs) / n
            sd = (sum((x - mu) ** 2 for x in xs) / (n - 1)) ** 0.5
            print("  %-6s n %3d  new player started %5.1f | replaced player would have started %5.1f | net %+5.1f (se %.1f), total %+.0f" % (k, n, g/n, c/n, mu, sd / n ** 0.5, sum(xs)))
