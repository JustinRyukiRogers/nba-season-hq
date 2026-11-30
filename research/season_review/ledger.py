"""The pickup ledger: every in-season add with what was knowable that morning (feat.features), what he
did next (feat.outcome) and what the dropped player did, labelled by kind (first match wins: IR stash,
injury opening, minutes jump, young, steady/other). Writes ledger.pkl.

Nov 29 (261 pickups), points a game over the next 14 days: injury opening 24.8 (n 48), steady/other
22.8 (155), minutes jump 20.3 (35), young 16.5 (20)."""
import pickle, json
from collections import defaultdict, Counter
from feat import *

D = pickle.load(open(HERE / "stints.pkl", "rb"))
S, ABBR, names = D["stints"], D["ABBR"], D["names"]
for pid, a in BIO.items():
    names.setdefault(pid, a.get("name"))

def kind(f, st):
    """One label per pickup, first match wins."""
    if st["first_slot"] == IR:
        return "IR stash"
    if f["opening"]:
        return "injury opening"
    if f.get("min_jump", 0) >= 5 and f["gp"] >= 3:
        return "minutes jump"
    if f["young"]:
        return "young (rookie/2nd yr)"
    return "steady/other"

ledger = []
for st in S:
    if st["origin"] != "add" or st["s0"] > LAST_DONE:
        continue
    d0 = day_of(st["s0"])
    d1 = day_of(min(st["s1"], LAST_DONE))
    f = features(st["pid"], d0)
    o = outcome(st["pid"], d0)
    drop = st["dropped"]
    dg = [g for g in LOGS.get(drop, []) if d0 <= g["d"] <= d1 and g["min"] > 0] if drop else []
    pg = [g for g in LOGS.get(st["pid"], []) if d0 <= g["d"] <= d1 and g["min"] > 0]
    row = dict(st, **{k: v for k, v in f.items() if k not in ("pid",)}, **o)
    row.update(kind=kind(f, st), d0=d0, team_abbr=ABBR[st["team"]],
               drop_name=names.get(drop), drop_fp=sum(g["fp"] for g in dg), drop_gp=len(dg),
               pick_fp=sum(g["fp"] for g in pg), pick_gp=len(pg))
    ledger.append(row)
pickle.dump(ledger, open(HERE / "ledger.pkl", "wb"))

print("in-season pickups:", len(ledger))
print(Counter(r["kind"] for r in ledger))
# by kind: outcomes
def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else float("nan")
print("\n%-22s %4s %6s %6s %6s %6s %6s %7s %7s %6s" % ("kind", "n", "pre-l3", "pre-av", "pg7", "pg14", "pg28", "held_d", "started", "hit25"))
for k in ["injury opening", "minutes jump", "young (rookie/2nd yr)", "steady/other", "IR stash"]:
    rs = [r for r in ledger if r["kind"] == k]
    hit = [r for r in rs if r["n14"] >= 3]
    print("%-22s %4d %6.1f %6.1f %6.1f %6.1f %6.1f %7.1f %7.1f %5.0f%%" % (k, len(rs), mean(r.get("l3") for r in rs), mean(r.get("avg") for r in rs),
          mean(r["pg7"] for r in rs), mean(r["pg14"] for r in rs), mean(r["pg28"] for r in rs),
          mean(r["days"] for r in rs), mean(r["started"] for r in rs),
          100 * sum(1 for r in hit if r["pg14"] >= 25) / max(1, len(hit))))
