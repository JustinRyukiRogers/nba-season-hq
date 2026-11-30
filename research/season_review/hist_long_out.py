"""Four past seasons: a regular at the player's position is Out now. Split by how long he stays out
(known afterwards) and by how many team games he has already missed (known now). Residual of the
HQ's minutes model on the next week and rest of season."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "data" / "history" / "season_2027"
import bisect, json, math, sys
from collections import defaultdict
from datetime import date, timedelta
sys.path.insert(0, str(ROOT / "research"))
sys.path.insert(0, str(ROOT))
import minutes_backtest as mb
sys.argv = [sys.argv[0], str(HERE / "athletes.json")]
src = open(Path(__file__).with_name("hist_young.py")).read()
exec(src[src.index("def pred"):src.index("def group")])      # pred(r, km, hl, kr)

rows = json.load(open(str(ROOT / "data/history/minutes_backtest_rows.json")))
by_season = defaultdict(list)
for r in rows:
    by_season[r["y"]].append(r)

def bump_pred(r):
    """the HQ today: minutes weight km 2 after a 5+ minute jump over his projection (MINUTES_BUMP)"""
    past = r["past"]
    tail = past[-len(r["past_vac"]):] if r["past_vac"] else past[-12:]
    n = len(tail)
    ws = [0.5 ** ((n - 1 - j) / 5.0) for j in range(n)]
    recent = sum(w * m for w, (m, _) in zip(ws, tail)) / sum(ws)
    pm = r["pmpg"] or recent
    return pred(r, km=2.0 if recent - pm >= 5 else 4.0)

out = defaultdict(list)
for y, rs in sorted(by_season.items()):
    S = mb.Season(y)
    cache = {}
    for r in rs:
        pid = r["pid"]
        day = date.fromisoformat(r["day"])
        g = S.games[pid]
        i = bisect.bisect_left(S.dates[pid], day)
        team = g[i - 1][2]
        key = (team, day)
        if key not in cache:
            cache[key] = S.out_now(team, day)
        now = cache[key]
        if now is None:
            continue
        _, who = now
        best = None
        for q in who:
            if abs(S.pos.get(q, 3) - r["pos"]) > 1 or S.role(q, day) < 25:
                continue
            # how long he stays out: days until his next game (ex-post), capped
            qi = bisect.bisect_left(S.dates[q], day)
            nxt = S.games[q][qi][0] if qi < len(S.games[q]) else S.end
            stay = (nxt - day).days
            # games already missed: team games since his last game, before today
            last = S.games[q][qi - 1][0] if qi else S.start
            tg = S.team_games[team]
            missed = bisect.bisect_left(tg, (day, "")) - bisect.bisect_right(tg, (last, "￿"))
            cand = (stay, missed, q)
            if best is None or cand[0] > best[0]:
                best = cand
        r["p"] = pred(r)
        r["pb"] = bump_pred(r)
        if best is None:
            out["none"].append(r)
        else:
            stay, missed, _ = best
            r["stay"], r["missed"] = stay, missed
            out["out <7 days" if stay < 7 else ("out 7-20 days" if stay <= 20 else "out 21+ days")].append(r)
            out["already missed 1-2" if missed <= 2 else ("already missed 3-5" if missed <= 5 else "already missed 6+")].append(r)
    print(y, "done", flush=True)

def show(label, s):
    s = [r for r in s if r["week"] is not None]
    if not s: return
    byp = defaultdict(list)
    for r in s: byp[(r["y"], r["pid"])].append(r["week"] - r["pb"])
    pm = [sum(v)/len(v) for v in byp.values()]; mu = sum(pm)/len(pm)
    se = math.sqrt(sum((x-mu)**2 for x in pm)/max(1,len(pm)-1))/math.sqrt(len(pm))
    wk = sum((r["week"] - r["pb"]) * r["nweek"] for r in s) / sum(r["nweek"] for r in s)
    ros = sum(r["ros"] - r["pb"] for r in s) / len(s)
    seas = " ".join("%d %+.1f" % (y, sum((r["week"] - r["pb"]) * r["nweek"] for r in s if r["y"] == y) / max(1, sum(r["nweek"] for r in s if r["y"] == y))) for y in (2022, 2024, 2025, 2026))
    print("  %-22s rows %6d plyr %4d | week %+5.2f (se %.2f) ros %+5.2f | wk min %4.1f | by season week: %s" % (label, len(s), len(byp), wk, se, ros, sum(r["week_min"] for r in s)/len(s), seas))

for pool, f in (("waiver-level (preseason proj < 24)", lambda r: (r["pfppg"] or 0) < 24), ("all relevant", lambda r: True)):
    print("\n" + pool + " — residual vs the HQ's minutes model (with the minutes bump)")
    for k in ["none", "out <7 days", "out 7-20 days", "out 21+ days", "already missed 1-2", "already missed 3-5", "already missed 6+"]:
        show(k, [r for r in out[k] if f(r)])
import pickle
pickle.dump({k: [(r["y"], r["day"], r["pid"], r["pfppg"], r["week"], r["nweek"], r["ros"], r["pb"], r.get("stay"), r.get("missed")) for r in v] for k, v in out.items()}, open(HERE / "hist_long_out.pkl", "wb"))
