"""The injury-opening residual (pool_res.pkl) by how long the starter stayed out. Nov 29: back within
6 days -0.9 a game; out 21+ days +3.6 (33 players)."""
import pickle, math
from collections import defaultdict
from datetime import timedelta
from feat import LOGS
from load import HERE
rows = pickle.load(open(HERE / "pool_res.pkl", "rb"))
def out_days(q, d):
    """days from d until regular q plays again (cap 30)"""
    nxt = [g["d"] for g in LOGS.get(q, []) if g["d"] >= d and g["min"] > 0]
    return min(30, (nxt[0] - d).days) if nxt else 30
groups = defaultdict(list)
for r in rows:
    if r.get("res_pg14") is None: continue
    if not r["opening"]:
        groups["no opening"].append(r); continue
    longest = max(out_days(q, r["day"]) for q, role, gap, _ in r["reg_out"] if gap <= 1.0)
    groups["opening, regular back within 6 days" if longest < 7 else ("opening, out 7-20 days" if longest <= 20 else "opening, out 21+ days")].append(r)
print("%-40s %5s %5s %7s %7s %7s %7s" % ("", "rows", "plyr", "res7", "res14", "pg14", "min14"))
for k in ["no opening", "opening, regular back within 6 days", "opening, out 7-20 days", "opening, out 21+ days"]:
    s = groups[k]
    r7 = [r["res_pg7"] for r in s if r.get("res_pg7") is not None]
    print("%-40s %5d %5d %+7.2f %+7.2f %7.1f %7.1f" % (k, len(s), len({r["pid"] for r in s}), sum(r7)/len(r7), sum(r["res_pg14"] for r in s)/len(s),
          sum(r["pg14"] for r in s)/len(s), sum(r["min14"] for r in s if r["min14"])/len(s)))
