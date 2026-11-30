"""A baseline for the free-agent pool's next 7 days (season average, last 3 games, preseason
projection, fitted on the pool) and the residual by pickup type. Writes pool_res.pkl. Nov 29: injury
opening +1.67 a game (se 0.93), young +0.13, hot streak +0.01, steady veteran +0.61, minutes jump
without an opening -0.61."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "data" / "history" / "season_2027"
import pickle, math, random
from collections import defaultdict
from ols import ols, predict
rows = pickle.load(open(HERE / "pool.pkl", "rb"))
def X(r):
    pr = r["prior"] if r["prior"] is not None else r["avg"]
    return [r["avg"], r["l3"], pr, 1.0 if r["prior"] is None else 0.0]
for target, ncol in (("pg7", "n7"), ("pg14", "n14")):
    data = [r for r in rows if r[target] is not None and r[ncol] >= 2]
    beta = ols([X(r) for r in data], [r[target] for r in data], [r[ncol] for r in data])
    print("\n%s ~ const avg l3 prior noprior: %s  (n=%d player-days)" % (target, [round(b, 3) for b in beta], len(data)))
    for r in data:
        r["res_" + target] = r[target] - predict(beta, X(r))
        r["base_" + target] = predict(beta, X(r))
    flags = {
        "injury opening (regular at his position Out)": lambda r: r["opening"],
        "any 25+ min teammate Out": lambda r: bool(r["reg_out"]),
        "minutes jump 5+ (last 3 vs before)": lambda r: r.get("min_jump", 0) >= 5,
        "minutes jump 5+, no opening": lambda r: r.get("min_jump", 0) >= 5 and not r["opening"],
        "young: rookie/2nd season": lambda r: r["young"],
        "young and minutes jump": lambda r: r["young"] and r.get("min_jump", 0) >= 5,
        "young and opening": lambda r: r["young"] and r["opening"],
        "3rd-4th season": lambda r: r["season_n"] in (3, 4),
        "vet 5+ seasons": lambda r: (r["season_n"] or 0) >= 5,
        "steady vet (5+ yrs, no jump, no opening, 8+ gp)": lambda r: (r["season_n"] or 0) >= 5 and abs(r.get("min_jump", 0)) < 4 and not r["opening"] and r["gp"] >= 8,
        "hot: last 3 >= avg + 8": lambda r: r["l3"] >= r["avg"] + 8,
        "everyone": lambda r: True,
    }
    print("%-50s %5s %4s %6s %6s %6s %7s %7s" % ("flag", "rows", "plyr", "base", "actual", "resid", "se", "P(>=28)"))
    for name, fn in flags.items():
        s = [r for r in data if fn(r)]
        if not s: continue
        # cluster by player for the standard error
        byp = defaultdict(list)
        for r in s: byp[r["pid"]].append(r["res_" + target])
        means = [sum(v)/len(v) for v in byp.values()]
        m = sum(r["res_" + target] for r in s) / len(s)
        sd = math.sqrt(sum((x - sum(means)/len(means))**2 for x in means) / max(1, len(means) - 1)) / math.sqrt(len(means))
        print("%-50s %5d %4d %6.1f %6.1f %+6.2f %7.2f %6.0f%%" % (name, len(s), len(byp), sum(r["base_" + target] for r in s)/len(s),
              sum(r[target] for r in s)/len(s), m, sd, 100*sum(1 for r in s if r[target] >= 28)/len(s)))
pickle.dump(rows, open(HERE / "pool_res.pkl", "wb"))
