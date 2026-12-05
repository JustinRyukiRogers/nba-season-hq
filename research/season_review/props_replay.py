"""The prop-line blend through the week planner: the gate a change to stream numbers has to pass before it
ships (props_test.py found DraftKings' lines, rebuilt into our points, beat the HQ's stream number on
free agents' games and on each day's best picks). Asked for 2026-12-05 after a look at how the league's
best streaming team beat the HQ: their pickups ran +4.2 a game over it, and the lines had seen half of
that (+2.1 over the HQ's number on their pickups' games, -0.8 on ours).

Arms, each run through the shipped planner (advice.week_plan: the better of the chain and greedy plans),
paired on the same team-weeks:
  base    the HQ's stream view, as shipped
  props   the same, with that morning's games re-numbered: 0.75 x the prop number (opening lines, as
          props_test.prop_fp) + 0.25 x the HQ's stream number, for every player with a points line that
          day. Later days stay on the HQ's number (their lines post the evening before), so each morning's
          adds see only that day's lines, as a day-of add would.
  bump    props, plus +2 a game on the stream number for a free agent whose regular at his position (25+ min
          over his last 5) is Out and stays out 7+ more days (season-review Nov 29: fill-ins for 7+ day
          absences beat the HQ by about +2 a game over four past seasons). The real return (or, for one
          still out, ESPN's return date now) stands in for ESPN's estimate at the time, so this arm is an
          upper bound.
Everything else as chain_replay.py: each matchup week from week 2 starts from the team's real roster and
is played day by day; every morning at 10 AM ET players are valued on what was known then (with
--report, that day's injury report roughly known); real IR moves copied; free agents are players on no
other real roster and not on waivers; scoring is each day's best lineup on real points.

Result (2026-12-05, weeks 2-7 through Dec 4, 12 rosters, 72 team-weeks, --report mode; points a team-week):
  props vs base   +7.2 (se 7.6 if team-weeks were independent); better in 42, worse in 26
                  by week +16.8 +17.9 -6.8 -75.1 +72.0 +18.1  -> counted by weeks, se about 20
  bump vs base    +11.5 (se 6.8); better in 42, worse in 27
                  by week +19.7 +21.7 +6.1 -58.4 +71.0 +8.8   -> counted by weeks, se about 17
  adds a team-week: base 5.81, props 5.90, bump 5.78 (no extra churn); us over holding: base +99, props +91,
  bump +100
Inconclusive. The replayed teams share one pool of free agents, so a week's result is mostly whether an arm
caught that week's breakout pickup, for all 12 rosters at once: week 5's -75 is the base plan's De'Andre
Hunter (added by 11 teams, 91 points while held) where the props arm took Bitadze (14); week 6's +72 is
the props arm's De'Anthony Melton (11 teams, 113). Six weeks are too few to resolve a few points a pick
this way; props_test.py's day-by-day pick test (each day's picks independent) is the sharper measure of
pick quality. The same sharing understates the standard errors of chain_replay.py and spots_replay.py.
Shipped the same day at the user's call on the pick-level evidence, the lines blend only (advice.PROPS_BLEND,
seasonkit/props.py); the fill-in bump stays out (live, it would run on ESPN's return estimates, untested).

    python3 research/season_review/props_replay.py [--logs] [team id ...]   # default: --report mode, every team
"""
import multiprocessing as mp
import pickle
import sys
import time
from collections import defaultdict
from datetime import date

import chain_replay as C
import props_test as T
import spots_replay as sr
from feat import BY_TEAM, LOGS, et_day, last_team_game, next_team_game, past, posnum, team_on
from load import ABBR, HERE, LAST_DONE, ME, SITE, WEEKS, day_of

W_PROPS = 0.75
BUMP = 2.0
BUMP_DAYS = 7
ROLE_MIN = 25.0
ARMS = ("base", "props", "bump")
LAST_DAY = day_of(LAST_DONE)

GID = {}                                      # (team, date) -> ESPN event id, as the props archive keys it
for g in sr.GAMES:
    for t in (g["home"], g["away"]):
        GID[(t, et_day(g["tip"]))] = str(g["id"])
RETURN = {int(k): date.fromisoformat(v["inj"]["return"]) for k, v in SITE["players"].items()
          if (v.get("inj") or {}).get("return")}  # players still out: ESPN's return date now
ARM_VALUES = {}                               # arm -> {sp: (base, pick, cal)}
STATS = defaultdict(lambda: defaultdict(int))


def long_out(team, d, cache={}):
    """Regulars on `team` Out on day d (missed the team's last game and its next) who stay out 7+ more
    days (their real return; one not back by the last day pulled counts only if 7+ days are seen). ->
    [position number]."""
    key = (team, d)
    if key in cache:
        return cache[key]
    lg, ng = last_team_game(team, d), next_team_game(team, d)
    out = []
    for q in BY_TEAM[team]:
        qp = past(q, d)
        if len(qp) < 3 or qp[-1]["team"] != team:
            continue
        if sum(g["min"] for g in qp[-5:]) / len(qp[-5:]) < ROLE_MIN:
            continue
        if not (lg is not None and qp[-1]["d"] < lg) or (ng is not None and any(g["d"] == ng for g in LOGS[q])):
            continue
        if (d - qp[-1]["d"]).days > 45:
            continue
        back = next((g["d"] for g in LOGS[q] if g["d"] >= d and g["min"] > 0), None)
        if back:
            days = (back - d).days
        elif q in RETURN:                     # still out: ESPN's current return date
            days = (RETURN[q] - d).days
        else:
            days = (LAST_DAY - d).days + 1
        if days >= BUMP_DAYS:
            out.append(posnum(q))
    cache[key] = out
    return out


def arm_pick(sp, pick, arm):
    """The stream view for one arm on day sp."""
    if arm == "base":
        return pick
    d = day_of(sp)
    out = dict(pick)
    held = {pid for ros in sr.R[sp - 1].values() for pid in ros}     # rostered the night before
    for pid, p in pick.items():
        ros = p["ros"]
        fppg, lim = ros["fppg"], dict(ros.get("limit") or {})
        changed = False
        if arm == "bump" and pid not in held:     # waiver-level players, as the Nov 29 test
            team = team_on(pid, d)
            if team and any(abs(x - posnum(pid)) <= 1.0 for x in long_out(team, d)):
                fppg += BUMP
                changed = True
                STATS[arm]["bumped"] += 1
        gid = GID.get((p["team"], d))
        if gid and fppg >= 1.0:
            po = T.prop_fp(gid, pid, d, "open")
            if po:
                hq_today = fppg * lim.get(str(d), 1.0)
                lim[str(d)] = (W_PROPS * po[0] + (1 - W_PROPS) * hq_today) / fppg
                changed = True
                STATS[arm]["lined"] += 1
        if changed:
            out[pid] = dict(p, ros=dict(ros, fppg=fppg, limit=lim))
    return out


def replay(task):
    T_, arm = task
    sr.VALUES = ARM_VALUES[arm]
    out = {}
    for wi, (a, b) in enumerate(WEEKS):
        if wi == 0:
            continue
        end = sr.FULL_WEEKS[wi][1]
        out[wi] = {"days": b - a + 1, "shipped": C.run_week(T_, "shipped", a, b, end)}
        if arm == "base":
            out[wi]["hold"] = C.run_week(T_, "hold", a, b, end)
    return T_, arm, out


def main():
    args = sys.argv[1:]
    sr.REPORT = "--logs" not in args
    args = [x for x in args if x != "--logs"]
    teams = [int(x) for x in args] or sorted(ABBR)
    t0 = time.time()
    base = {}
    for sp in range(WEEKS[1][0], LAST_DONE + 1):
        base[sp] = sr.value_day(sp)
    for arm in ARMS:
        ARM_VALUES[arm] = {sp: (b, arm_pick(sp, pk, arm), cal) for sp, (b, pk, cal) in base.items()}
    sr.VALUES = ARM_VALUES["base"]
    print("valued %d days (%.0fs), %s; weeks 2-%d through scoring day %d; player-days lined %d, bumped %d" % (
        len(base), time.time() - t0, "with each day's injury report" if sr.REPORT else "logs only", len(WEEKS),
        LAST_DONE, STATS["props"]["lined"], STATS["bump"]["bumped"]), flush=True)
    res = defaultdict(dict)
    tasks = [(t, arm) for t in teams for arm in ARMS]
    with mp.get_context("fork").Pool(min(len(tasks), mp.cpu_count())) as pool:
        for T_, arm, out in pool.imap_unordered(replay, tasks):
            res[T_][arm] = out
            print("  %s %s done (%.0fs)" % (ABBR[T_], arm, time.time() - t0), flush=True)
    res = dict(res)
    pickle.dump(res, open(HERE / ("props_replay%s.pkl" % ("" if sr.REPORT else "_logs")), "wb"))
    report(res)


def report(res):
    weeks = sorted(next(iter(res.values()))["base"])
    pts = lambda T_, arm, w: res[T_][arm][w]["shipped"][0]
    for arm in ARMS[1:]:
        d = [pts(T_, arm, w) - pts(T_, "base", w) for T_ in res for w in weeks]
        mu = sum(d) / len(d)
        se = (sum((v - mu) ** 2 for v in d) / (len(d) - 1)) ** 0.5 / len(d) ** 0.5
        print("\n%s vs base: %+.1f a team-week (se %.1f, n %d); better in %d, worse in %d" % (
            arm, mu, se, len(d), sum(v > 1 for v in d), sum(v < -1 for v in d)))
        for w in weeks:
            dw = [pts(T_, arm, w) - pts(T_, "base", w) for T_ in res]
            print("  week %d: %+.1f a team (better in %d, worse in %d)" % (
                w + 1, sum(dw) / len(dw), sum(v > 1 for v in dw), sum(v < -1 for v in dw)))
    adds = {arm: sum(len(res[T_][arm][w]["shipped"][1]) for T_ in res for w in weeks) / (len(res) * len(weeks)) for arm in ARMS}
    print("\nadds a team-week: " + ", ".join("%s %.2f" % kv for kv in adds.items()))
    hold = lambda T_, w: res[T_]["base"][w]["hold"][0]
    print("points a team-week over holding: " + ", ".join("%s %+.1f" % (arm, sum(
        pts(T_, arm, w) - hold(T_, w) for T_ in res for w in weeks) / (len(res) * len(weeks))) for arm in ARMS))
    if ME in res:
        print("us over holding, a week: " + ", ".join("%s %+.1f" % (arm, sum(
            pts(ME, arm, w) - hold(ME, w) for w in weeks) / len(weeks)) for arm in ARMS))
    print("\nby team, props minus base a week:")
    for T_ in sorted(res, key=lambda t: ABBR[t]):
        print("  %-5s %+6.1f   bump minus base %+6.1f%s" % (
            ABBR[T_], sum(pts(T_, "props", w) - pts(T_, "base", w) for w in weeks) / len(weeks),
            sum(pts(T_, "bump", w) - pts(T_, "base", w) for w in weeks) / len(weeks), "   <- us" if T_ == ME else ""))


if __name__ == "__main__":
    main()
