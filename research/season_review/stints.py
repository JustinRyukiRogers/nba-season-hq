"""Every roster stint this season, and each in-season pickup with what it produced.

Every roster stint this season, and each in-season pickup with what it produced. Writes stints.pkl."""
import json, pickle
from collections import defaultdict
from datetime import timedelta
from load import *

R, names, pos, proteam, elig = rosters()
TX = transactions()
LOGS = logs()
BIO = bios()
draft = json.load(open(str(ROOT / "data/draft_state.json")))["picks"]
drafted = {(p["team"], p["player_id"]) for p in draft}
priors = json.load(open(str(ROOT / "data/priors.json")))["players"]
for pid, a in BIO.items():
    names.setdefault(pid, a.get("name"))

# days on roster per (team, pid)
on = defaultdict(list)
for sp in sorted(R):
    for t, ros in R[sp].items():
        for pid in ros:
            on[(t, pid)].append(sp)

def runs(sps):
    out, cur = [], [sps[0]]
    for s in sps[1:]:
        if s == cur[-1] + 1:
            cur.append(s)
        else:
            out.append(cur); cur = [s]
    out.append(cur)
    return out

adds_by = defaultdict(list)
for tx in TX:
    for a in tx["adds"]:
        adds_by[(tx["team"], a)].append(tx)

def games_between(pid, d0, d1):
    return [g for g in LOGS.get(pid, []) if d0 <= g["d"] <= d1 and g["min"] > 0]

stints = []
for (t, pid), sps in on.items():
    for run in runs(sps):
        s0, s1 = run[0], run[-1]
        origin = "draft" if (s0 == 1 and (t, pid) in drafted) else ("preseason" if s0 == 1 else "add")
        tx = None
        if origin != "draft":
            cands = [x for x in adds_by.get((t, pid), []) if x["sp"] <= s0]
            tx = max(cands, key=lambda x: x["at"]) if cands else None
        rows = [R[sp][t][pid] for sp in run]
        last_done = min(s1, LAST_DONE)
        started = sum(r[1] for sp, r in zip(run, rows) if r[0] in STARTING and sp <= LAST_DONE)
        benched = sum(r[1] for sp, r in zip(run, rows) if r[0] == BENCH and sp <= LAST_DONE)
        ir_days = sum(1 for r in rows if r[0] == IR)
        played = [(sp, r) for sp, r in zip(run, rows) if r[2] and sp <= LAST_DONE]
        st = {"team": t, "pid": pid, "name": names.get(pid), "s0": s0, "s1": s1, "ongoing": s1 == LAST_PULLED,
              "origin": origin, "days": len([sp for sp in run if sp <= LAST_DONE]),
              "started": started, "benched": benched, "ir_days": ir_days, "gp": len(played),
              "fp_held": sum(r[1] for _, r in played),
              "first_slot": rows[0][0],
              "tx_type": tx["type"] if tx else None, "tx_at": tx["at"] if tx else None, "tx_sp": tx["sp"] if tx else None,
              "dropped": (tx["drops"] or [None])[0] if tx else None}
        stints.append(st)

pickle.dump({"stints": stints, "names": names, "pos": pos, "proteam": proteam, "elig": elig, "ABBR": ABBR,
             "drafted": drafted}, open(HERE / "stints.pkl", "wb"))
adds = [s for s in stints if s["origin"] != "draft"]
print("stints", len(stints), "acquisitions", len(adds), "(in-season", sum(1 for s in adds if s["origin"] == "add"), ")")
print("unmatched tx", sum(1 for s in adds if not s["tx_type"]))
