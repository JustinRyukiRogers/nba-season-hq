"""Our pickups with what they produced, and the players we let go with what they did next and for whom."""
import pickle
from load import *
from feat import LOGS
D = pickle.load(open(HERE / "stints.pkl", "rb"))
S, ABBR, names = D["stints"], D["ABBR"], D["names"]
L = pickle.load(open(HERE / "ledger.pkl", "rb"))
def r1(x): return "-" if x is None else ("%.1f" % x)
print("OUR PICKUPS (ROG)")
print("%-22s %-6s %-21s %4s %4s %5s %5s %6s %5s %5s | %-20s %5s %4s" % ("player","date","kind","days","gp","pg_h","start","l3pre","avpre","pg14","dropped","dropFP","dgp"))
for r in sorted([r for r in L if r["team"] == ME], key=lambda r: r["s0"]):
    print("%-22s %-6s %-21s %4d %4d %5s %5.0f %6s %5s %5s | %-20s %5.0f %4d" % (r["name"][:22], r["d0"].strftime("%b%d"), r["kind"], r["days"], r["pick_gp"],
          r1(r["pick_fp"]/r["pick_gp"] if r["pick_gp"] else None), r["started"], r1(r.get("l3")), r1(r.get("avg")), r1(r["pg14"]), (r["drop_name"] or "-")[:20], r["drop_fp"], r["drop_gp"]))
# players we dropped: who had them next and what they did after
print("\nPLAYERS WE LET GO: what they did after (all teams), through Nov 28")
ours = [s for s in S if s["team"] == ME and s["s1"] < LAST_PULLED]
for s in sorted(ours, key=lambda s: s["s1"]):
    pid = s["pid"]; after = day_of(s["s1"] + 1)
    g = [x for x in LOGS.get(pid, []) if x["d"] >= after and x["d"] <= day_of(LAST_DONE) and x["min"] > 0]
    nxt = [t for t in S if t["pid"] == pid and t["s0"] > s["s1"]]
    who = ", ".join("%s %s (%dd, started %.0f)" % (ABBR[t["team"]], day_of(t["s0"]).strftime("%b%d"), t["days"], t["started"]) for t in sorted(nxt, key=lambda t: t["s0"]))
    print("%-22s let go %-6s held %2dd | after: %2d gp %5s fp/g | %s" % (s["name"][:22], after.strftime("%b%d"), s["days"], len(g), r1(sum(x["fp"] for x in g)/len(g) if g else None), who or "unclaimed"))
