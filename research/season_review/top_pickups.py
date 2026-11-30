"""The season's biggest pickups by started points, and what each team's pickups produced."""
import pickle
from collections import defaultdict
from load import *
L = pickle.load(open(HERE / "ledger.pkl", "rb"))
def r1(x): return "-" if x is None else ("%.1f" % x)
print("TOP 30 pickups by points started for the team that added them")
print("%-4s %-22s %-6s %-5s %-21s %4s %5s %5s %5s %6s %5s | %-20s %5s" % ("team","player","date","type","kind","days","gp","pg_h","start","l3pre","avpre","dropped","dropFP"))
for r in sorted(L, key=lambda r: -r["started"])[:30]:
    print("%-4s %-22s %-6s %-5s %-21s %4d %5d %5s %5.0f %6s %5s | %-20s %5.0f" % (r["team_abbr"], r["name"][:22], r["d0"].strftime("%b%d"), "W" if r["tx_type"]=="WAIVER" else "FA",
          r["kind"], r["days"], r["pick_gp"], r1(r["pick_fp"]/r["pick_gp"] if r["pick_gp"] else None), r["started"], r1(r.get("l3")), r1(r.get("avg")), (r["drop_name"] or "-")[:20], r["drop_fp"]))
# net per team: pickup FP while held minus dropped player's FP in the same window
print()
net = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
for r in L:
    n = net[r["team_abbr"]]
    n[0] += 1; n[1] += r["pick_fp"]; n[2] += r["drop_fp"]; n[3] += r["started"]
print("%-5s %4s %8s %8s %8s" % ("team", "adds", "pickFP", "dropFP", "net"))
for t, (n, p, d, s) in sorted(net.items(), key=lambda kv: -(kv[1][1]-kv[1][2])):
    print("%-5s %4d %8.0f %8.0f %+8.0f" % (t, n, p, d, p - d))
