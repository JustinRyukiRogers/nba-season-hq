"""In-week moves, per team and matchup week: best lineups (real points) of the roster actually used,
against the roster the week started with, held all week. A player back from IR takes the place of
the held roster's weakest player by points a game so far (a return is not a move). Writes
week_moves.pkl: {team: {week index: (held, actual)}}.

Nov 29 (weeks 1-6, week 6 through Nov 28): us +55 a week, 7th of 12; the top three +114 to +131.
Our weeks: +25, +21, +28, +109, +80, +67. Every held roster left about the same open starting slots
(101-125 in weeks 2-6), so the gap is not opportunity.
"""
import pickle
from collections import defaultdict

from feat import LOGS, TEAM_GAMES
from load import (ABBR, HERE, IR, LAST_DONE, ROSTER_SPOTS, WEEKS, best, day_of, points_by_day, rosters,
                  transactions)

R, names, pos, proteam, elig = rosters()
fp_day = points_by_day(R, LOGS)
EL = lambda pid: set(elig.get(pid) or [11])


def avg_before(q, sp):
    g = [x["fp"] for x in LOGS.get(q, []) if x["d"] < day_of(sp) and x["min"] > 0]
    return sum(g) / len(g) if g else 0.0


res = defaultdict(dict)
for wi, (a, b) in enumerate(WEEKS):
    for t in ABBR:
        start = R[a][t]
        cur = [pid for pid, v in start.items() if v[0] != IR]
        ir_ids = [pid for pid, v in start.items() if v[0] == IR]
        held = act = 0.0
        for sp in range(a, b + 1):
            for pid in ir_ids:
                if pid in R[sp][t] and R[sp][t][pid][0] != IR and pid not in cur:
                    if len(cur) >= ROSTER_SPOTS:
                        cur.remove(min(cur, key=lambda q: avg_before(q, sp)))
                    cur.append(pid)
            day = fp_day.get(sp, {})
            held += best([(day[pid], EL(pid)) for pid in cur if pid in day])
            act += best([(day[pid], EL(pid)) for pid, v in R[sp][t].items() if v[0] != IR and pid in day])
        res[t][wi] = (held, act)
pickle.dump(dict(res), open(HERE / "week_moves.pkl", "wb"))

n = len(WEEKS)
print("In-week moves: best lineups of the roster used minus the start-of-week roster held (real points)")
print("%-5s" % "team" + "".join("%8s" % ("wk%d" % (i + 1)) for i in range(n)) + "   total  per week")
for t in sorted(ABBR, key=lambda t: -sum(res[t][i][1] - res[t][i][0] for i in range(n))):
    d = [res[t][i][1] - res[t][i][0] for i in range(n)]
    print("%-5s" % ABBR[t] + "".join("%+8.0f" % x for x in d) + "  %+6.0f  %+7.1f" % (sum(d), sum(d) / n))

# opportunity: empty starting slots the start-of-week roster would leave (days with 8+ teams playing)
ng = defaultdict(int)
for tm, ds in TEAM_GAMES.items():
    for d in ds:
        ng[d] += 1
TX = transactions()
print("\nFrom week 2: open slots the start-of-week roster would leave (days with 8+ teams playing), "
      "move points per open slot, adds made")
print("%-5s %10s %8s %10s %6s" % ("team", "openSlots", "moves", "pts/slot", "adds"))
for t in sorted(ABBR, key=lambda t: ABBR[t]):
    empty = 0
    for wi, (a, b) in enumerate(WEEKS):
        if wi == 0:
            continue
        held_ids = [pid for pid, v in R[a][t].items() if v[0] != IR]
        for sp in range(a, b + 1):
            if ng[day_of(sp)] < 8:
                continue
            empty += 10 - best([(1.0, EL(pid)) for pid in held_ids if pid in fp_day.get(sp, {})], count=True)
    mv = sum(res[t][i][1] - res[t][i][0] for i in range(1, n))
    adds = sum(len(x["adds"]) for x in TX if x["team"] == t and WEEKS[1][0] <= (x["sp"] or 0) <= LAST_DONE)
    print("%-5s %10d %+8.0f %10.1f %6d" % (ABBR[t], empty, mv, mv / empty if empty else 0, adds))
