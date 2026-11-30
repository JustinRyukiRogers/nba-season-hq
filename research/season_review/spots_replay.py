"""The HQ's streams replayed on this season's real days: one streaming spot (advice.STREAM_SPOTS 1,
shipped) against two and three, on every team's roster.

Why: the Nov 29 review (add_net_by_team.py) found our pickups started as many points as anyone's, but
the player each one replaced would still have started 14.9 points over the new player's stay (the
top three teams 8-11). With one spot, a stream mostly cuts the last stream while he still has games
that week. With two, each stream can cut whichever of the two lowest-valued players costs the week
less (advice.add_options picks the drop on simulated lineups), and a second streamer can be held
through his games while the other spot turns over. STREAM_MAX_SEASON_LOSS (30) still stops a stream
from cutting a player worth holding.

How it replays. Each matchup week from week 2 starts from the team's real roster the day before the
week and is played out day by day. Every morning at 10 AM ET:
  - every player is valued with the HQ's own model (model.value_player, finish_values) on what was
    known then: his games before that day, the board priors, ESPN's preseason projection. Injury
    news was not kept, so status comes from the game logs: played his team's last game -> healthy,
    missed one -> day-to-day, missed two or more in a row -> Out (back in a week, the HQ's rule for
    an Out player with no date). No season notes, injury report tags or depth charts.
  - IR moves copy what the team really did that day: an activation drops the lowest-valued player
    when the roster is full (advice.weakest, as advice.activated does), a move to IR frees a spot.
  - the HQ picks the day's add as week_plan does for today: advice.add_options over the rest of
    the matchup week on the stream view (advice.stream_view), the first row that is "ok"; one add a
    day (the league's limit). Free agents: everyone not on another team's real roster that day and
    not on waivers (24 hours: dropped that day or the day before).
Scoring: each day's best lineup on real points (teams set theirs at 94-100% of best this season).
The last week stops at the last finished day. Policy 0 holds the roster (IR moves only); "real" is
the team's real roster, scored the same way.

Result (2026-11-30, add_options as shipped that day; weeks 2-6 through Nov 29, 12 rosters, 60
team-weeks; best lineups on real points):
                          logs only                    --report (that day's injury report known)
  2 spots vs 1          +17.9 a team-week (se 4.0)     +16.0 (se 3.3)
                        better in 30, worse in 11      better in 36, worse in 7
  3 spots vs 2          +9.8 (se 2.9)                  +10.6 (se 3.2)
  us, 2 vs 1            +2.4 a week                    +17.2 a week (3 spots no better for us)
Two spots led in every week (+5 to +37 a team-week, most in week 2, when rosters still held fringe
players). It does not cut more players who go on to produce (Nov 29 run): 14-15% of drops averaged
27+ over the next 4 weeks under either, and the drops only two spots made averaged about 21 a game.
The one spot, followed every day on this information, scored about what the teams' real moves did
(+2.1 a team-week, se 9.6; +14.8 with the report) and below our real moves (+16 to +28 a week
against +78): the live HQ has news, notes and takes. The Nov 29 run, before add_options preferred a
drop the plan may make, gave +15.4 and +14.1 (three spots +5.5 and +10.7).
Shipped 2026-11-30: advice.STREAM_SPOTS 2 (a third spot not taken).

    python3 research/season_review/spots_replay.py [--report] [--samples N] [team id ...]   # default: every team
"""
import json
import multiprocessing as mp
import pickle
import sys
import time
from collections import defaultdict
from datetime import date, datetime

from feat import BIO, LAST as LAST_SEASON, LOGS, TEAM_GAMES
from load import (ABBR, HERE, IR, LAST_DONE, ME, ROOT, ROSTER_SPOTS, SITE, WEEKS, best, day_of, points_by_day,
                  rosters, sp_of, transactions)

from draftkit import calibrate  # noqa: E402  (load put the repo root on sys.path)
from draftkit.config import SLOT_NAMES, TEAMS  # noqa: E402
from seasonkit import advice, model  # noqa: E402

POLICIES = (0, 1, 2, 3)                      # streaming spots; 0 holds the roster
STARTING = SITE["league"]["starting"]        # slot names, as the HQ has them
FULL_WEEKS = [(sp_of(date.fromisoformat(a)), sp_of(date.fromisoformat(b))) for a, b in SITE["calendar"]["weeks"]]
FINAL = FULL_WEEKS[-1][1]
PERIODS, REGULAR = SITE["league"]["periods"], SITE["league"]["regular"]
GAMES = json.load(open(ROOT / "cache" / "schedule.json"))["data"]
PRIORS = json.load(open(ROOT / "data" / "priors.json"))
CAL_FIT = PRIORS.get("calibration") or calibrate.load()
ESPN = {e["player"]["id"]: e for e in json.load(open(ROOT / "data" / "raw" / "espn_players.json"))["players"]}

R, NAMES, _, PROTEAM, ELIG = rosters()
FP = points_by_day(R, LOGS)
BIO_SLOTS = {"PG": [0, 5, 11], "SG": [1, 5, 11], "SF": [2, 6, 11], "PF": [3, 6, 11], "C": [4, 11],
             "G": [0, 1, 5, 11], "F": [2, 3, 6, 11]}


def split(stats, sid):
    """[games, minutes a game, points a game] of one ESPN stat split, as build._split reads it."""
    s = next((x for x in stats if x.get("id") == sid), None)
    if not s or not s.get("stats") or not s["stats"].get("42"):
        return None
    gp = s["stats"]["42"]
    return [int(round(gp)), round(s["stats"].get("40", 0) / gp, 1), round((s.get("appliedTotal") or 0) / gp, 1)]


U = set(ESPN) | set(LOGS) | {pid for sp in R for t in R[sp].values() for pid in t}
SLOT_IDS, INFO = {}, {}
for pid in U:
    pl = (ESPN.get(pid) or {}).get("player") or {}
    ids = ELIG.get(pid) or pl.get("eligibleSlots") or BIO_SLOTS.get((BIO.get(pid) or {}).get("pos"), [11])
    SLOT_IDS[pid] = set(ids)
    last = split(pl.get("stats") or [], "002026")
    if not last and pid in LAST_SEASON:
        x = LAST_SEASON[pid]
        last = [x["gp"], round(x["mpg"], 1), round(x["fppg"], 1)]
    INFO[pid] = {"name": NAMES.get(pid) or pl.get("fullName") or (BIO.get(pid) or {}).get("name") or str(pid),
                 "slots": sorted(n for n in {SLOT_NAMES.get(s) for s in ids} if n in STARTING),
                 "droppable": pl.get("droppable", True), "proj": split(pl.get("stats") or [], "102027"), "last": last,
                 "team0": TEAMS.get(pl.get("proTeamId")) if pl else PROTEAM.get(pid)}

WAIVED = defaultdict(set)                    # scoring day -> players on waivers that morning
for t in transactions(kinds=None):
    x = sp_of(model.et_date(t["at"]))
    for pid in t["drops"]:
        WAIVED[x].add(pid)
        WAIVED[x + 1].add(pid)
TAKEN = {sp: {T: {pid for U2, ros in R[sp].items() if U2 != T for pid in ros} for T in R[sp]} for sp in R}


def team_on(pid, d):
    gl = LOGS.get(pid) or []
    past = [g for g in gl if g["d"] < d]
    return past[-1]["team"] if past else gl[0]["team"] if gl else INFO[pid]["team0"]


def status_on(team, past, d):
    """What the logs say that morning: healthy, day-to-day (missed his team's last game) or Out (two+)."""
    before = [x for x in TEAM_GAMES.get(team, []) if x < d]
    if not past:
        return "OUT" if len(before) >= 3 else "ACTIVE"
    missed = sum(1 for x in before if x > past[-1]["d"])
    return "ACTIVE" if missed == 0 else "DAY_TO_DAY" if missed == 1 else "OUT"


def value_day(sp):
    """Every player as the HQ would have valued him at 10 AM ET on scoring day sp. -> (players,
    stream view, calendar)."""
    d = day_of(sp)
    cal = model.Calendar(GAMES, PERIODS, FINAL, REGULAR, now=int(datetime(d.year, d.month, d.day, 10, tzinfo=model.ET).timestamp()))
    rostered = {pid for ros in R[sp].values() for pid in ros}
    ps = {}
    for pid in U:
        team = team_on(pid, d)
        if team not in cal.by_team:
            continue
        past = [g for g in LOGS.get(pid, []) if g["d"] < d and g["min"] > 0]
        info, gp = INFO[pid], len(past)
        stats = {k: info[k] for k in ("proj", "last") if info[k]}
        if gp:
            stats["season"] = [gp, round(sum(g["min"] for g in past) / gp, 1), round(sum(g["fp"] for g in past) / gp, 1)]
        status, tags = status_on(team, past, d), {}
        if REPORT and cal.game_on(team, d):
            # that day's injury report, roughly: a player who plays is cleared; a regular (15+ minutes
            # over his last 5 games) who sits was on it as Out. Fringe players who sit were usually a
            # coach's decision, which the report does not show.
            if any(g["d"] == d and g["min"] > 0 for g in LOGS.get(pid, [])):
                status = "ACTIVE"
            elif past and sum(g["min"] for g in past[-5:]) / len(past[-5:]) >= 15:
                tags[str(d)] = "Out"
        p = {"id": pid, "name": info["name"], "team": team, "pos": [], "slots": info["slots"], "owner": 0,
             "fa": "FREEAGENT", "status": status, "droppable": info["droppable"], "stats": stats,
             "tags": tags, "inj": None}
        model.value_player(p, PRIORS, {}, {}, cal, CAL_FIT, [(g["fp"], g["min"]) for g in past], None)
        ps[pid] = p
    model.finish_values(ps.values(), model.replacement_level([p for pid, p in ps.items() if pid not in rostered]))
    return ps, advice.stream_view(ps), cal


VALUES = {}
REPORT = False                # --report: each day's injury report known (see value_day)


def score(ids, sp):
    day = FP.get(sp, {})
    return best([(day[pid], SLOT_IDS.get(pid, {11})) for pid in ids if pid in day])


def run_week(T, k, a, b, end):
    """One team's week with k streaming spots. -> (points, moves)."""
    start = R[a - 1][T]
    active = [pid for pid, v in start.items() if v[0] != IR]
    ir = [pid for pid, v in start.items() if v[0] == IR]
    waived, total, moves = {}, 0.0, []
    advice.STREAM_SPOTS = k
    for sp in range(a, b + 1):
        base, pick, cal = VALUES[sp]
        prev, cur = R[sp - 1][T], R[sp][T]
        # the team's real IR moves that day: moves into IR first (they free the spots), then activations
        for pid, v in cur.items():
            was = prev.get(pid)
            if was and was[0] != IR and v[0] == IR and pid in active:
                active.remove(pid)
                ir.append(pid)
                moves.append((sp, "to IR", pid, None, None, None))
        for pid, v in cur.items():
            was = prev.get(pid)
            if was and was[0] == IR and v[0] != IR and pid in ir:
                ir.remove(pid)
                drop = None
                if len(active) >= ROSTER_SPOTS:
                    drop = advice.weakest(base, [{"id": x} for x in active])
                    if drop is not None:
                        active.remove(drop)
                        waived[drop] = sp + 1
                moves.append((sp, "activate", pid, drop, None, None))
                active.append(pid)
        if k:
            held = [pid for pid in active if pid in pick]
            room = max(0, ROSTER_SPOTS - len(active))
            taken = TAKEN[sp].get(T, set())
            pool = [p for pid, p in pick.items() if pid not in taken and pid not in active and pid not in ir
                    and pid not in WAIVED[sp] and waived.get(pid, 0) < sp and not p["ros"]["out"]]
            spot = advice.stream_spots(pick, held, room)
            days = [day_of(x) for x in range(sp, end + 1)]
            _, rows = advice.add_options(held, days, pool, pick, STARTING, cal, spot, room)
            row = next((r for r in rows if r["ok"]), None)
            if row:
                if row["drop"] is not None:
                    active.remove(row["drop"])
                    waived[row["drop"]] = sp + 1
                active.append(row["id"])
                moves.append((sp, "add", row["id"], row["drop"], row["gain"], row["season"]))
        total += score(active, sp)
    return total, moves


def replay(T):
    out = {}
    for wi, (a, b) in enumerate(WEEKS):
        if wi == 0:
            continue
        end = FULL_WEEKS[wi][1]
        real = sum(score([pid for pid, v in R[sp][T].items() if v[0] != IR], sp) for sp in range(a, b + 1))
        out[wi] = {"real": real, "days": b - a + 1}
        for k in POLICIES:
            out[wi][k] = run_week(T, k, a, b, end)
    return T, out


def main():
    args = [x for x in sys.argv[1:]]
    if "--samples" in args:
        i = args.index("--samples")
        n = int(args[i + 1])
        del args[i:i + 2]
        model.project_days.__defaults__ = (None, n, False)       # (now, samples, weighted); the HQ uses 200
    global REPORT
    if "--report" in args:
        args.remove("--report")
        REPORT = True
    teams = [int(x) for x in args] or sorted(ABBR)
    t0 = time.time()
    for sp in range(WEEKS[1][0], LAST_DONE + 1):
        VALUES[sp] = value_day(sp)
    print("valued %d players a day for %d days (%.0fs)" % (len(VALUES[LAST_DONE][0]), len(VALUES), time.time() - t0), flush=True)
    res = {}
    with mp.get_context("fork").Pool(min(len(teams), mp.cpu_count())) as pool:
        for T, out in pool.imap_unordered(replay, teams):
            res[T] = out
            print("  %s done (%.0fs)" % (ABBR[T], time.time() - t0), flush=True)
    pickle.dump(res, open(HERE / ("spots_replay%s.pkl" % ("_report" if REPORT else "")), "wb"))
    report(res)


def report(res):
    weeks = sorted(next(iter(res.values())))
    print("\nPoints over holding the roster (policy 0), best lineups on real points, weeks %d-%d" % (weeks[0] + 1, weeks[-1] + 1))
    print("%-5s %8s | %8s %8s %8s | %5s %5s %5s | %8s" % ("team", "hold/wk", "1 spot", "2 spots", "3 spots", "adds1", "adds2", "adds3", "real"))
    for T in sorted(res, key=lambda T: ABBR[T]):
        o = res[T]
        hold = sum(o[w][0][0] for w in weeks)
        g = {k: sum(o[w][k][0] for w in weeks) - hold for k in POLICIES}
        n = {k: sum(sum(m[1] == "add" for m in o[w][k][1]) for w in weeks) for k in POLICIES}
        real = sum(o[w]["real"] for w in weeks) - hold
        print("%-5s %8.0f | %+8.1f %+8.1f %+8.1f | %5d %5d %5d | %+8.1f%s" % (
            ABBR[T], hold / len(weeks), g[1] / len(weeks), g[2] / len(weeks), g[3] / len(weeks), n[1], n[2], n[3],
            real / len(weeks), "   <- us" if T == ME else ""))
    print("(points a week over holding; adds over the weeks)")
    for x, y in ((2, 1), (3, 2), (1, "real")):
        d = []
        for T in res:
            for w in weeks:
                o = res[T][w]
                vx = o[x][0]
                vy = o["real"] if y == "real" else o[y][0]
                d.append(vx - vy)
        mu = sum(d) / len(d)
        se = (sum((v - mu) ** 2 for v in d) / (len(d) - 1)) ** 0.5 / len(d) ** 0.5
        print("%s vs %s: %+.1f a team-week (se %.1f, n %d); better in %d, worse in %d" % (
            "%d spots" % x if x != 1 else "1 spot", y if y == "real" else ("%d spot%s" % (y, "s" if y > 1 else "")),
            mu, se, len(d), sum(v > 1 for v in d), sum(v < -1 for v in d)))
    if ME in res:
        o = res[ME]
        print("\nUs, by week (points over holding): real, 1 spot, 2 spots, 3 spots")
        for w in weeks:
            h = o[w][0][0]
            print("  week %d (%d days): real %+6.0f | 1 spot %+6.0f (%d adds) | 2 spots %+6.0f (%d adds) | 3 spots %+6.0f (%d adds)" % (
                w + 1, o[w]["days"], o[w]["real"] - h,
                o[w][1][0] - h, sum(m[1] == "add" for m in o[w][1][1]),
                o[w][2][0] - h, sum(m[1] == "add" for m in o[w][2][1]),
                o[w][3][0] - h, sum(m[1] == "add" for m in o[w][3][1])))


if __name__ == "__main__":
    main()
