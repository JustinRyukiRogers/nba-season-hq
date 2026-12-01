"""The week plan's two planners replayed on this season's real days, every team's roster: the greedy
plan (advice.greedy_plan: each add judged as if he is kept to the week's end; a second add the same
day only with one to spare) against the whole-week search (advice.chain_plan: each day a streaming
spot is kept or handed to one of that day's best free agents, so a one-game pickup can make way for
the next day's). Both under ESPN's real limit, a weekly pool of one add per day of the matchup week
(found 2026-12-01), at most one add per streaming spot a day, two streaming spots (as shipped).

Why: 2026-12-01 the greedy plan for week 7 scored -5 against doing nothing in a week whose
Thursday-Sunday lineups had 2-4 of 10 slots filled, where four one-game pickups through one spot
scored +57 on the HQ's own lineups. One week is an anecdote; this is the test.

How it replays (as spots_replay.py, whose valuation and data it reuses): each matchup week from week 2
starts from the team's real roster and is played day by day. Every morning at 10 AM ET every player is
valued with the HQ's model on what was known then (injury status from the logs, or with --report that
day's report, roughly); the team's real IR moves are copied; then the planner picks that day's adds
over the rest of the matchup week, on the stream view, and only that day's are made. Free agents:
everyone not on another team's real roster that day and not on waivers. A player dropped sits on
waivers. Scoring: each day's best lineup on real points.

Result (2026-12-01, weeks 2-6 through Nov 29 and the first day of week 7, 12 rosters, 72 team-weeks;
points a team-week; "shipped" is advice.week_plan, the better of the two plans on plan_value each day):
                        logs only                       --report
  chain vs greedy       +13.2 (se 6.4), 39 better, 20   +11.9 (se 6.1), 34 better, 23
  shipped vs greedy     +14.9 (se 6.1), 38 better, 21   +15.6 (se 5.9), 37 better, 22
  by week, shipped      -8 -9 +28 +57 +21 (weeks 2-6)   -14 +11 +32 +56 +9
  adds a team-week      greedy 4.2, chain 5.1, shipped 5.2 (report: 4.3, 5.1, 5.3)
  us over holding       greedy +15.5, shipped +61.0     greedy +34.2, shipped +86.5
Worse in week 2, when values were still mostly preseason guesses and rosters held fringe players; better
in every week from week 4. Shipped 2026-12-01.

    python3 research/season_review/chain_replay.py [--report] [team id ...]
"""
import multiprocessing as mp
import pickle
import sys
import time

import spots_replay as sr
from load import ABBR, HERE, IR, LAST_DONE, ME, ROSTER_SPOTS, WEEKS, day_of

from seasonkit import advice

POLICIES = ("hold", "greedy", "chain", "shipped")


def greedy_week(held, room, pool, pick, cal, days, left):
    """The greedy plan's adds over the rest of the week, as advice.greedy_plan makes them."""
    acts, cur, open_, used = [], list(held), room, set()
    for i, d in enumerate(days):
        fresh, later = set(), len(days) - 1 - i
        while left > 0 and len(fresh) < advice.STREAM_SPOTS and (not fresh or left > later):
            spot = advice.stream_spots(pick, cur, open_) - fresh
            _, rows = advice.add_options(cur, days[i:], [p for p in pool if p["id"] not in used], pick, sr.STARTING, cal,
                                         spot, open_, keep=fresh)
            row = next((r for r in rows if r["ok"]), None)
            if not row:
                break
            acts.append((d, "add", row["id"], row["drop"]))
            fresh.add(row["id"])
            used |= {row["id"], row["drop"]}
            cur = [x for x in cur if x != row["drop"]] + [row["id"]]
            open_ -= row["drop"] is None
            left -= 1
    return acts


def day_adds(policy, held, room, pool, pick, cal, days, left):
    """That day's adds by one planner: [(pid in, pid out or None)]."""
    if policy == "hold" or left <= 0:
        return []
    if policy in ("chain", "shipped"):
        c_score, acts = advice.chain_plan(held, days, set(days), pool, pick, sr.STARTING, cal, left, room)
        if policy == "shipped":          # advice.week_plan: the better of the two plans on plan_value
            g = greedy_week(held, room, pool, pick, cal, days, left)
            if c_score <= advice.plan_value(days, held, g, pick, sr.STARTING, cal) + 0.5:
                acts = g
        return [(pid, x) for d, kind, pid, x in acts if kind == "add" and d == days[0]]
    out, fresh, cur, open_ = [], set(), list(held), room
    later = len(days) - 1
    while left > 0 and len(out) < advice.STREAM_SPOTS and (not out or left > later):
        spot = advice.stream_spots(pick, cur, open_) - fresh
        _, rows = advice.add_options(cur, days, [p for p in pool if p["id"] not in fresh], pick, sr.STARTING, cal,
                                     spot, open_, keep=fresh)
        row = next((r for r in rows if r["ok"]), None)
        if not row:
            break
        out.append((row["id"], row["drop"]))
        fresh.add(row["id"])
        cur = [x for x in cur if x != row["drop"]] + [row["id"]]
        open_ -= row["drop"] is None
        left -= 1
    return out


def run_week(T, policy, a, b, end):
    """One team's week under one planner. -> (points, moves)."""
    start = sr.R[a - 1][T]
    active = [pid for pid, v in start.items() if v[0] != IR]
    ir = [pid for pid, v in start.items() if v[0] == IR]
    waived, total, moves = {}, 0.0, []
    left = end - a + 1                    # the week's pool: one add per day of the matchup week
    for sp in range(a, b + 1):
        base, pick, cal = sr.VALUES[sp]
        prev, cur = sr.R[sp - 1][T], sr.R[sp][T]
        for pid, v in cur.items():        # the team's real IR moves that day
            was = prev.get(pid)
            if was and was[0] != IR and v[0] == IR and pid in active:
                active.remove(pid)
                ir.append(pid)
        for pid, v in cur.items():
            was = prev.get(pid)
            if was and was[0] == IR and v[0] != IR and pid in ir:
                ir.remove(pid)
                if len(active) >= ROSTER_SPOTS:
                    drop = advice.weakest(base, [{"id": x} for x in active])
                    if drop is not None:
                        active.remove(drop)
                        waived[drop] = sp + 1
                active.append(pid)
        held = [pid for pid in active if pid in pick]
        room = max(0, ROSTER_SPOTS - len(active))
        taken = sr.TAKEN[sp].get(T, set())
        pool = [p for pid, p in pick.items() if pid not in taken and pid not in active and pid not in ir
                and pid not in sr.WAIVED[sp] and waived.get(pid, 0) < sp and not p["ros"]["out"]]
        days = [day_of(x) for x in range(sp, end + 1)]
        for pid, drop in day_adds(policy, held, room, pool, pick, cal, days, left):
            if drop is not None:
                active.remove(drop)
                waived[drop] = sp + 1
            active.append(pid)
            moves.append((sp, pid, drop))
            left -= 1
        total += sr.score(active, sp)
    return total, moves


def replay(T):
    out = {}
    for wi, (a, b) in enumerate(WEEKS):
        if wi == 0:
            continue
        end = sr.FULL_WEEKS[wi][1]
        out[wi] = {"days": b - a + 1}
        for policy in POLICIES:
            out[wi][policy] = run_week(T, policy, a, b, end)
    return T, out


def main():
    args = sys.argv[1:]
    if "--report" in args:
        args.remove("--report")
        sr.REPORT = True
    teams = [int(x) for x in args] or sorted(ABBR)
    t0 = time.time()
    for sp in range(WEEKS[1][0], LAST_DONE + 1):
        sr.VALUES[sp] = sr.value_day(sp)
    print("valued %d days (%.0fs); weeks %d-%d, through scoring day %d" % (len(sr.VALUES), time.time() - t0, 2, len(WEEKS), LAST_DONE), flush=True)
    res = {}
    with mp.get_context("fork").Pool(min(len(teams), mp.cpu_count())) as pool:
        for T, out in pool.imap_unordered(replay, teams):
            res[T] = out
            print("  %s done (%.0fs)" % (ABBR[T], time.time() - t0), flush=True)
    pickle.dump(res, open(HERE / ("chain_replay%s.pkl" % ("_report" if sr.REPORT else "")), "wb"))
    report(res)


def report(res):
    weeks = sorted(next(iter(res.values())))
    print("\nPoints a team-week over holding the roster (IR moves only), best lineups on real points")
    print("%-5s | %8s %8s | %6s %6s" % ("team", "greedy", "chain", "adds g", "adds c"))
    for T in sorted(res, key=lambda T: ABBR[T]):
        o = res[T]
        g = {p: sum(o[w][p][0] - o[w]["hold"][0] for w in weeks) / len(weeks) for p in ("greedy", "chain")}
        n = {p: sum(len(o[w][p][1]) for w in weeks) / len(weeks) for p in ("greedy", "chain")}
        print("%-5s | %+8.1f %+8.1f | %6.1f %6.1f%s" % (ABBR[T], g["greedy"], g["chain"], n["greedy"], n["chain"],
                                                     "   <- us" if T == ME else ""))
    for pol in ("chain", "shipped"):
        d = [res[T][w][pol][0] - res[T][w]["greedy"][0] for T in res for w in weeks]
        mu = sum(d) / len(d)
        se = (sum((v - mu) ** 2 for v in d) / (len(d) - 1)) ** 0.5 / len(d) ** 0.5
        print("\n%s vs greedy: %+.1f a team-week (se %.1f, n %d); better in %d, worse in %d" % (
            pol, mu, se, len(d), sum(v > 1 for v in d), sum(v < -1 for v in d)))
        for w in weeks:
            dw = [res[T][w][pol][0] - res[T][w]["greedy"][0] for T in res]
            print("  week %d: %+.1f a team (better in %d, worse in %d)" % (w + 1, sum(dw) / len(dw), sum(v > 1 for v in dw), sum(v < -1 for v in dw)))
    adds = {p: sum(len(res[T][w][p][1]) for T in res for w in weeks) / (len(res) * len(weeks)) for p in POLICIES[1:]}
    print("adds a team-week: " + ", ".join("%s %.1f" % kv for kv in adds.items()))
    if ME in res:
        print("us (points over holding a week): " + ", ".join("%s %+.1f" % (p, sum(res[ME][w][p][0] - res[ME][w]["hold"][0] for w in weeks) / len(weeks)) for p in POLICIES[1:]))


if __name__ == "__main__":
    main()
