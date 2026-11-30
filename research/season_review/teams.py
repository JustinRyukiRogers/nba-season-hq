"""Each team's pickups: how many, how long kept, started points from them."""
import pickle, json
from collections import defaultdict
from load import *
D = pickle.load(open(HERE / "stints.pkl", "rb"))
S, ABBR = D["stints"], D["ABBR"]
R, *_ = rosters()
meta = SITE["league"]["teams"]

tot = defaultdict(float)
for sp in R:
    if sp > LAST_DONE: continue
    for t, ros in R[sp].items():
        tot[t] += sum(v[1] for v in ros.values() if v[0] in STARTING)

print("%-5s %5s %5s %6s %7s %6s %6s %7s %7s %6s %6s" % ("team", "W-L", "adds", "1-2d", "kept14+", "medDay", "pts", "fromAdd", "share", "perAdd", "bench"))
rows = []
for t in sorted(ABBR):
    a = [s for s in S if s["team"] == t and s["origin"] != "draft"]
    finished = [s for s in a if not s["ongoing"]]
    short = sum(1 for s in a if s["days"] <= 2 and not s["ongoing"])
    kept = sum(1 for s in a if s["days"] >= 14)
    days = sorted(s["days"] for s in a)
    started = sum(s["started"] for s in a)
    bench = sum(s["benched"] for s in S if s["team"] == t)
    rec = meta[str(t)]["record"]
    rows.append((t, rec, len(a), short, kept, days[len(days)//2] if days else 0, tot[t], started, bench))
for t, rec, n, short, kept, med, total, started, bench in sorted(rows, key=lambda r: -r[6]):
    print("%-5s %2d-%-2d %5d %6d %7d %6d %6.0f %7.0f %6.1f%% %6.1f %6.0f" % (ABBR[t], rec["w"], rec["l"], n, short, kept, med, total, started, 100*started/total, started/n if n else 0, bench))
