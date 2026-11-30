"""The free-agent pool each day: every relevant unrostered player, what was known that morning, what he did next."""
import pickle
from datetime import date, timedelta
from feat import *

R, names, *_ = rosters()
rows = []
d = date(2026, 10, 24)
while d <= day_of(LAST_DONE) - timedelta(days=7):     # 7 days of outcomes after each
    rostered = set()
    for t, ros in R[sp_of(d)].items():
        rostered |= set(ros)
    for pid in LOGS:
        if pid in rostered:
            continue
        f = features(pid, d)
        if f["gp"] < 2 or f.get("days_since", 99) > 10:      # needs a record and to be active
            continue
        prior = f["pre_fppg"] or f["last_fppg"]
        if max(f["avg"], f["l3"], prior or 0) < 18:
            continue
        o = outcome(pid, d)
        if not o["n7"] and not o["n14"]:
            continue
        team = team_on(pid, d)
        f["team_games7"] = sum(1 for x in TEAM_GAMES.get(team, []) if d <= x < d + timedelta(days=7))
        f.update(o)
        f["prior"] = prior
        rows.append(f)
    d += timedelta(days=1)
pickle.dump(rows, open(HERE / "pool.pkl", "wb"))
print(len(rows), "player-days;", len({r["pid"] for r in rows}), "players")
