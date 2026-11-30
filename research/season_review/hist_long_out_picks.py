"""Pick test on four past seasons (hist_long_out.pkl): the HQ's pick against the HQ's pick with +2 a
game for a fill-in whose starter is out 7+ days. Nov 29: 98.04 -> 99.63 points per pick per week
(by season +0.1, +4.2, +1.8, +0.3); the 'already missed 1+ games' proxy 98.07."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "data" / "history" / "season_2027"
import pickle
from collections import defaultdict
D = pickle.load(open(HERE / "hist_long_out.pkl", "rb"))
# one record per row: keep the opening info (stay/missed) from the out-* groups, else none
rec = {}
for k, v in D.items():
    for (y, day, pid, pf, wk, nw, ros, pb, stay, missed) in v:
        key = (y, day, pid)
        if key not in rec or stay is not None:
            rec[key] = dict(y=y, day=day, pid=pid, pf=pf, week=wk, nweek=nw, ros=ros, pb=pb, stay=stay, missed=missed)
rows = [r for r in rec.values() if r["week"] is not None and (r["pf"] or 0) < 24]
by = defaultdict(list)
for r in rows: by[(r["y"], r["day"])].append(r)
rules = {
    "HQ minutes model (as now)": lambda r: r["pb"],
    "+2 if fill-in, starter out 7+ days (needs a return date)": lambda r: r["pb"] + (2.0 if r["stay"] is not None and r["stay"] >= 7 else 0),
    "+1.5 if fill-in, starter already missed 1+ (known now)": lambda r: r["pb"] + (1.5 if r["missed"] is not None and r["missed"] >= 1 else 0),
    "+1 if any fill-in (incl. short absences)": lambda r: r["pb"] + (1.0 if r["stay"] is not None else 0),
}
print("pick the top 3 waiver-level players each checkpoint; points over the next 7 days per pick")
for name, f in rules.items():
    season = defaultdict(list)
    for (y, day), pool in by.items():
        top = sorted(pool, key=lambda r: -f(r))[:3]
        season[y].append(sum(r["week"] * r["nweek"] for r in top) / 3)
    allv = [v for vs in season.values() for v in vs]
    print("  %-58s %.2f | %s" % (name, sum(allv)/len(allv), " ".join("%d %.1f" % (y, sum(v)/len(v)) for y, v in sorted(season.items()))))
