"""Pick-rule test on the free-agent pool (pool_res.pkl): the top 3 a day by each rule, scored on
points over the next 7 days. Nov 29: baseline 70.8, season average 70.8, hot hand 67.7, preseason
projection 56.4, +2 for an injury opening 69.2, +2 young 71.6, +2 minutes jump 71.9, baseline x
games 82.7."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "data" / "history" / "season_2027"
import pickle
from collections import defaultdict
rows = pickle.load(open(HERE / "pool_res.pkl", "rb"))
by = defaultdict(list)
for r in rows:
    if r.get("base_pg14") is not None and r.get("base_pg7") is not None:
        by[r["day"]].append(r)
rules = {
    "baseline (avg+last3+prior)": lambda r: r["base_pg7"],
    "season average only ('reliable')": lambda r: r["avg"] if r["gp"] >= 5 else r["base_pg7"],
    "last 3 games ('hot hand')": lambda r: r["l3"],
    "preseason projection only": lambda r: r["prior"] or 0,
    "baseline +2 if injury opening": lambda r: r["base_pg7"] + (2 if r["opening"] else 0),
    "baseline +2 if young (yr1-2)": lambda r: r["base_pg7"] + (2 if r["young"] else 0),
    "baseline +2 if yr1-4": lambda r: r["base_pg7"] + (2 if (r["season_n"] or 9) <= 4 else 0),
    "baseline +2 if minutes jump 5+": lambda r: r["base_pg7"] + (2 if r.get("min_jump", 0) >= 5 else 0),
    "baseline x games next 7 (stream value)": lambda r: r["base_pg7"] * r["team_games7"],
    "baseline x games +opening": lambda r: (r["base_pg7"] + (2 if r["opening"] else 0)) * r["team_games7"],
}
print("%-40s %8s %8s %8s %8s" % ("pick the top 3 FAs each day by", "FP 7d", "FP/G 7d", "FP/G 14d", "FP/G 28d"))
for name, f in rules.items():
    a = []; b = []; c = []; e = []
    for day, pool in sorted(by.items()):
        top = sorted(pool, key=lambda r: -f(r))[:3]
        a.append(sum(r["fp7"] for r in top) / 3)
        b.append(sum(r["pg7"] or 0 for r in top) / 3)
        c.append(sum(r["pg14"] or 0 for r in top) / 3)
        e.append(sum(r["pg28"] or 0 for r in top) / 3)
    print("%-40s %8.1f %8.1f %8.1f %8.1f" % (name, sum(a)/len(a), sum(b)/len(b), sum(c)/len(c), sum(e)/len(e)))
print("days:", len(by))
