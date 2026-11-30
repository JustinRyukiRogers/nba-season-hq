"""Leave-one-season-out: does an experience offset on the HQ's minutes model improve week/ros error and picks?"""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "data" / "history" / "season_2027"
import json, math, sys
from collections import defaultdict
sys.argv = [sys.argv[0], str(HERE / "athletes.json")]
exec(open(Path(__file__).with_name("hist_young.py")).read().split("def summarize")[0])     # rows with r["p"], r["g"], r["open"]

GROUPS = ["rookie", "2nd season", "3rd season", "4th season", "5-7 seasons", "8+ seasons"]
SEASONS = [2022, 2024, 2025, 2026]

def fit_offsets(train, target, shrink):
    off = {}
    for g in GROUPS:
        s = [r for r in train if r["g"] == g and r[target] is not None]
        if target == "week":
            num = sum((r["week"] - r["p"]) * r["nweek"] for r in s); den = sum(r["nweek"] for r in s)
        else:
            num = sum(r["ros"] - r["p"] for r in s); den = len(s)
        # center on everyone so the offsets are relative, not a level shift
        off[g] = num / den if den else 0.0
    allr = [r for r in train if r[target] is not None]
    if target == "week":
        lvl = sum((r["week"] - r["p"]) * r["nweek"] for r in allr) / sum(r["nweek"] for r in allr)
    else:
        lvl = sum(r["ros"] - r["p"] for r in allr) / len(allr)
    return {g: shrink * (v - lvl) for g, v in off.items()}

def rmse(rows, f, target):
    se = w = 0.0
    for r in rows:
        if r[target] is None: continue
        n = r["nweek"] if target == "week" else 1
        se += n * (f(r) - r[target]) ** 2; w += n
    return math.sqrt(se / w)

def picks(rows, f, target, n=3, pool_below=24.0):
    by = defaultdict(list)
    for r in rows:
        if r["week"] is not None and (r["pfppg"] or 0) < pool_below:
            by[r["day"]].append(r)
    vals = []
    for day, pool in by.items():
        best = sorted(pool, key=lambda r: -f(r))[:n]
        if target == "week":
            vals.append(sum(r["week"] * r["nweek"] for r in best) / n)
        else:
            vals.append(sum(r["ros"] for r in best) / n)
    return sum(vals) / len(vals)

for target in ("ros", "week"):
    for shrink in (0.5, 1.0):
        print("\n== target %s, offsets x%.1f (fit on 3 seasons, scored on the 4th)" % (target, shrink))
        print("  season   base_rmse  exp_rmse   diff | base_pick exp_pick  diff   offsets")
        for test in SEASONS:
            train = [r for r in rows if r["y"] != test]
            te = [r for r in rows if r["y"] == test]
            off = fit_offsets(train, target, shrink)
            f0 = lambda r: r["p"]
            f1 = lambda r: r["p"] + off.get(r["g"], 0.0)
            a, b = rmse(te, f0, target), rmse(te, f1, target)
            pa, pb = picks(te, f0, target), picks(te, f1, target)
            print("  %d   %8.3f  %8.3f  %+6.3f | %8.2f %8.2f %+6.2f   %s" % (test, a, b, b - a, pa, pb, pb - pa,
                  " ".join("%s%+.1f" % (g.split()[0][:3], v) for g, v in off.items())))
