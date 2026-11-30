"""How fast the league claims a free agent who starts a 27+ points-a-game five-game run. Nov 29: a
median 4 days in (20 of 71 within 2 days)."""
import pickle
from collections import defaultdict
from datetime import timedelta
from load import *
from feat import LOGS, BIO, features
D = pickle.load(open(HERE / "stints.pkl", "rb"))
S, ABBR, names = D["stints"], D["ABBR"], D["names"]
R, *_ = rosters()
rostered_on = defaultdict(set)
for sp in R:
    for t, ros in R[sp].items():
        for pid in ros: rostered_on[pid].add(sp)
# Breakout runs: a player who, from some game while a free agent, averaged 27+ over his next 5 games
out = []
for pid, gl in LOGS.items():
    g = [x for x in gl if x["min"] > 0]
    for i in range(len(g) - 4):
        nxt = g[i:i+5]
        if sum(x["fp"] for x in nxt) / 5 < 27: continue
        sp0 = sp_of(g[i]["d"])
        if sp0 < 2 or sp0 in rostered_on[pid]: continue
        # first day he was rostered after this game
        later = sorted(s for s in rostered_on[pid] if s > sp0)
        first = later[0] if later else None
        who = [st for st in S if st["pid"] == pid and first and st["s0"] == first]
        out.append((pid, g[i]["d"], first, who[0]["team"] if who else None, sum(x["fp"] for x in nxt)/5))
        break
print("Players who went on a 27+ FP/G five-game run starting while a free agent: %d" % len(out))
print("%-24s %-6s %-7s %-6s %5s  %s" % ("player", "run", "claimed", "by", "days", "5g avg / yr / age"))
lags = []
for pid, d, first, team, avg in sorted(out, key=lambda x: x[1]):
    lag = (day_of(first) - d).days if first else None
    if lag is not None: lags.append(lag)
    b = BIO.get(pid, {})
    print("%-24s %-6s %-7s %-6s %5s  %.1f / yr%s / %s" % (names.get(pid, b.get("name"))[:24], d.strftime("%b%d"), day_of(first).strftime("%b%d") if first else "never", ABBR.get(team, "-"), lag if lag is not None else "-", avg, b.get("season_n"), b.get("age")))
lags.sort()
print("median days from run start to claim: %s; claimed within 2 days: %d of %d" % (lags[len(lags)//2], sum(1 for x in lags if x <= 2), len(out)))
