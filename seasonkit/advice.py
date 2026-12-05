"""What to do with the roster: IR moves, today's lineup, pickups, stashes and streams, how urgent
each one is, and how your players are doing against their projections.

Everything here reads the normalized league and the valued players from build.py and returns
plain data for the page. Nothing writes to ESPN.
"""
from collections import defaultdict
from datetime import datetime, timedelta
from itertools import combinations

from .model import ET, NEAR_TERM_PLAY, OUT_TAGS, REPLACEMENT_FA_RANK, best_lineup, game_pts, lineup_day, parse_day, project_days

STREAM_DROPS = 0          # drop candidates tried for each stream besides the streaming spot (see below)
STREAM_POOL = 40          # free agents tried as streams, by expected points this week
LINEUP_MIN_GAIN = 0.5     # expected points before a lineup change is worth suggesting
PLAN_MIN_NET = 10.0       # points, net of rest-of-season value given up, before an add for a real player is planned
# The streaming spot: your lowest-valued healthy player's roster spot turned over to a new free agent
# most days. Tested 2026-10-19 on this roster with the lineup simulation over the whole season: one
# spot streamed day by day beat holding Saddiq Bey by +15 to +47 points a week (pessimistic: other
# teams take the best 50 free agents and free agents score 15% under projection), and won every week.
# A second spot was worth nothing in the pessimistic case. Picking the add on the next day alone
# beat looking 2, 3 or 7 days ahead, and the minimum gain barely mattered (1 to 10 points).
# Changed 2026-10-21 at the user's request (they want holdable players, not a new one every day):
# dropping the spot's holder now costs half the rest-of-season value given up (credits half of any
# gained). Before, the spot was free and the plan turned 100-value free agents (Holiday, Tre Jones,
# Carter) over a day apart. Same season test with every free agent available: about 70 adds a season
# instead of 118, at +30 to +47 points a week over holding instead of +55 to +74.
# Changed 2026-10-29: an add is judged on the rest of the matchup week, not its first day alone. With
# the spot holding players (above), a one-day look made dropping a player with games later in the week
# look free (Coulibaly for Draymond Green: +2 on Friday, -22 over the week as Green also played
# Sunday). research/stream_horizon.py, the rest of the season replayed with the HQ's own pick: +296
# points over holding against +148 for one day (better in 4 of 21 weeks, worse in none); with the
# best 30 free agents gone and the rest 10% under projection, +29 against 0. A move that loses points
# this week waits (the same add can be made next week): +22 more, in the one week it came up.
# Changed 2026-11-01 at the user's request: streams and season-long adds are separate lists, each ranked
# on its own number, so a player who is middling on both no longer tops either ("I also don't want
# people who are going to be mediocre across both because they fit both groups"). The week 2 review
# found the losses came from dropping 29-30 a game players (Braun, Gillespie), not from streaming.
# Streams: points over the rest of the week only (on the near-term number, model.NEAR_PRIOR_GAMES),
# and only out of the streaming spot, never a kept player (STREAM_DROPS 0). Season value is shown, not
# counted. Season-long adds: rest-of-season value only, and they must clear KEEPER_MIN_GAIN.
# Changed 2026-11-30 at the user's request: two streaming spots. A stream may drop either of your two
# lowest-valued healthy players, whichever costs the rest of the week's lineups less, so it no longer
# has to cut the last streamer while he still has games (the Nov 29 review: the players our adds
# replaced would still have started 14.9 points over each add's stay, the top three teams' 8-11).
# Replayed on this season's real days with this pick, weeks 2-6, every team's roster
# (research/season_review/spots_replay.py): +17.9 points a team-week over one spot (se 4.0, better in
# 30 of 60 team-weeks, worse in 11, ahead in every week); +16.0 (se 3.3) with each day's injury report
# known; no more cuts of players who went on to produce. A third spot added about 10 more (se 3), none
# for us; not taken. STREAM_MAX_SEASON_LOSS still keeps a stream off a player worth holding. Season-long adds are still measured against the
# player above your lowest spot (UPGRADE_SPOTS): the replay tested streams only.
STREAM_SPOTS = 2
UPGRADE_SPOTS = 1
STREAM_DEFER = True       # no add that loses points over the rest of the week, however much season it adds
STREAM_MIN_GAIN = 5.0     # points before a streaming-spot add is worth the move
SPOT_VALUE_SHARE = 0.0    # share of the rest-of-season value change that counts when the spot turns over
STREAM_MAX_SEASON_LOSS = 30.0  # season value a stream may give up (~0.6 a game for the rest of the season); a
                               # filter, not part of the rank: past it the stream is listed but not planned
KEEPER_MIN_GAIN = 100.0   # upside value (about season points) a season-long add must beat your weakest kept
                          # player by: ~2 points a game over the rest of the season. A judgment call, untested.
# Prop lines (2026-12-05, the user: "ship the lines blend"): a stream's points for a game with a DraftKings
# points line are PROPS_BLEND of the lines' number (seasonkit/props.py) and the rest the HQ's own. On this
# season's games the lines forecast free agents' games better (error -0.42 a game on opening lines, se
# 0.10) and picked better streams (each day's best 3 free agents +3.3 a pick, se 1.3; blends of 0.6-1.0
# about equal). Through the week planner (research/season_review/props_replay.py, weeks 2-7, every team)
# +7.2 points a team-week with no extra adds, but too noisy to call: the replayed rosters share the free
# agents, so each week turned on one or two pickups (se about 20 counted by weeks).
PROPS_BLEND = 0.75

# Trade ideas: a quick screen on rest-of-season value, then the best few per team re-scored with
# the lineup simulation for both sides.
TRADE_SCREEN_FLOOR = -50.0   # value change a trade may show and still be tried (consolidation can beat it)
TRADE_SCREEN = 25            # trades per team re-scored
TRADE_SAMPLES = 60           # simulated days per lineup; every trade is scored on the same draws
TRADE_MIN_GAIN = 100.0       # rest-of-season lineup points (playoff weeks 1.5x) before a trade is listed
TRADE_SHOW, TRADE_PER_TEAM, TRADE_PER_PLAYER = 10, 3, 3
TRADE_ACTION_GAIN = 250.0    # a trade idea this good goes on the to-do list
# How the other manager is assumed to judge a trade: not ESPN's projections but what he sees, this
# season's points a game shrunk toward last season's (his reputation), and whether it fixes a hole in
# his lineups now. Judgment calls, untested: there is no record of what managers here accept.
GUT_GAMES = 8.0              # this-season games that count as much as last season's points a game
NEED_DAYS = 21               # "now" for a manager: his lineups over the next three weeks
NEED_MIN = 15.0              # lineup points over those weeks that make a trade fix a hole
LOOKS_SLACK = 0.10           # share of what he gives up he will let go on looks when it fixes a hole
HOT, COLD = 1.15, 0.85       # this season against our rest-of-season number: sell high / buy low
ARG_MIN_GAMES = 3            # this-season games before hot or cold counts
COVER_OUT_DAYS = 7           # a teammate out this long (or with no date) is a hole to fill
COVER_FPPG = 25.0            # ...if he is a starter's level
INJURED_LOOKS = 0.7          # a player out for weeks is worth this share on looks: a manager discounts what he can't use
INJURED_LOOKS_DAYS = 14
STAR_PREMIUM = 0.10          # a manager giving up the best player in the deal wants this much more on looks
LEAGUE_MOVES_SHOW = 80       # the league's latest moves (trades, claims, pickups) on the Trades tab
LEAGUE_MOVES_JUDGED = 30     # of those, the latest non-trades whose lineup change is simulated
LEAGUE_TRADE_RECENT = 2 * 86400  # a move this fresh whose players are not on their new rosters yet is flagged

# How urgent a to-do is. now: it costs points or blocks you today. soon: it has a deadline, or
# someone may get there first. optional: a small gain, or no one is racing you. fyi: nothing to do.
URGENCY = ("now", "soon", "optional", "fyi")
STASH_SOON_VALUE = 75.0   # a stash worth at least this much is worth beating a deadline for
INTEREST_OWNED = 25.0     # % of ESPN leagues rostering him: managers here will want him too
INTEREST_ADDS = 0.5       # rise in % owned in a day that counts as interest
HOT_ADDS = 2.0            # rise in % owned in a day: he is being added fast and will not last

# Team report flags: enough games, and far enough off the projection, to be more than noise.
HOT_GAMES, HOT_SHARE = 8, 0.15    # points per game 15% off the projection over 8+ games
ROLE_GAMES, ROLE_MINUTES = 3, 4.0  # minutes per game 4+ off over 3+ games (minutes settle fastest)

# Hunch streams: signs of a bigger role than the projections know about. Judgment calls, untested.
HUNCH_GAMES = 3           # his last few games, for minutes
HUNCH_MINUTES = 5.0       # minutes a game above ESPN's projection over those games
HUNCH_MATE_MINUTES = 24.0  # a teammate projected for this many minutes whose absence opens a role
HUNCH_NEWS_DAYS = 4       # an injury report updated this recently is news, not yet in the projections
HUNCH_ADDS = 1.0          # rise in % owned in a day across ESPN: others smell something

# When to make a stream (the user, 2026-12-01): right after the previous day's first tip-off, when the
# add already counts from the stream's day and the player dropped keeps that night's game, or in the
# hour before the stream's day's first tip-off, once its injury news is in. Wait when a starter on a
# team playing that day is in doubt and a free agent at his position would take his minutes, or when
# the pick himself is in doubt, unless the pick stands out (a rival can take him while you wait). With
# no such news, add early. A judgment call, untested; the fill-in numbers come from the 2026-11-17 test
# (a bench player's first game with a starter newly out).
WAIT_MINUTES = 26.0        # a player in doubt who plays this much is a starter: his minutes go to someone
WAIT_ODDS = (0.15, 0.85)   # chance of playing that day that counts as in doubt (day-to-day 0.6, Questionable 0.5, back from Out ~0.7)
WAIT_TIP_GAP = 90 * 60     # ...when his game tips within this of the day's first tip: later calls often come after adds lock (assumed)
WAIT_LEAD = 3600           # the late window opens this long before the day's first tip-off
FILL_IN_MINUTES = 10.0     # a free agent at his position playing this much would take his minutes (the test's bench: 10-22)
FILL_IN_BUMP = 7.8         # points a fill-in gains that game: the test's big-hole case (one starter out: +3.6), so no wait is missed
STRONG_EDGE = 5.0          # points this week by which a pick beats the next option: he is added early anyway
# Only the next add gets a window: one counting from today or tomorrow. Injury news for later days
# changes too fast to call now (the user, 2026-12-01); the daily recap sets each window the day before.
TIMING_DAYS = 1
# The week plan is also searched as a whole (chain_plan), not only one greedy add at a time: each day an
# add counts, every streaming spot is kept or handed to one of that day's CHAIN_CANDS best free agents,
# so a one-game pickup can make way for the next day's, and an IR return is timed and given whichever
# streaming spot costs the week least. The greedy plan judges each add as if he is kept to the week's
# end, so it missed exactly that (2026-12-01: its plan scored -5 against doing nothing in a week whose
# Thursday-Sunday lineups had 2-4 of 10 slots filled; four one-game pickups through one spot scored
# +57). Both plans are scored the same way (plan_value) and the better is kept. Replayed on this
# season's real days, weeks 2-6, every team's roster, the weekly add pool, 2 spots
# (research/season_review/chain_replay.py, 2026-12-01): +14.9 points a team-week over the greedy plan
# alone (se 6.1; better in 38 of 72 team-weeks, worse in 21), +15.6 (se 5.9) with each day's injury
# report; weeks 4-6 +21 to +57, weeks 2-3 -15 to +11 (values still mostly preseason guesses then);
# 5.2 adds a team-week against 4.2. Us: +61 a week over holding against +16 (+87 against +34).
CHAIN_CANDS = 4
CHAIN_BEAM = 300


def roster(league, team_id, include_ir=True, today=False):
    """A team's roster from tomorrow (moves made after today's lock included), or as it is today."""
    t = league["teams"][str(team_id)]
    return [e for e in (t.get("roster_today", t["roster"]) if today else t["roster"]) if include_ir or e["slot"] != "IR"]


def weakest(players, entries, exclude=()):
    """The droppable player with the lowest rest-of-season value. -> pid or None."""
    pool = [players[e["id"]] for e in entries if e["id"] in players and e["id"] not in exclude
            and players[e["id"]].get("droppable", True)]
    return min(pool, key=lambda p: p["ros"]["value"])["id"] if pool else None


def name(players, pid):
    return players[pid]["name"] if pid in players else "Player %s" % pid


def clock(ts):
    return datetime.fromtimestamp(ts, ET).strftime("%a %b %-d, %-I:%M %p ET")


def hour(ts):
    return datetime.fromtimestamp(ts, ET).strftime("%-I:%M %p ET")


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


# ---------- injured reserve ----------

def ir_returns(league, players, team_id):
    """Players in a team's IR slots who are no longer tagged Out: ESPN blocks the team's adds until
    they are activated."""
    return [e["id"] for e in roster(league, team_id) if e["slot"] == "IR" and e["id"] in players
            and players[e["id"]]["status"] != "OUT"]


def activated(league, players, team_id, ids):
    """The roster `ids` (outside IR) once every player back from IR is activated, each in place of the
    lowest-valued player when no roster spot is open (as the ir_blocked to-do says).
    -> (ids, [{"id", "drop"}], open roster spots left)."""
    ids, acts, room = list(ids), [], open_room(league, ids)
    for pid in ir_returns(league, players, team_id):
        drop = None if room > 0 else weakest(players, [{"id": x} for x in ids])
        room -= drop is None
        acts.append({"id": pid, "drop": drop})
        ids = [x for x in ids if x != drop] + [pid]
    return ids, acts, room


def held(league, players, team_id):
    """A team's roster if it is held with no moves but the forced ones: each player in IR is activated
    on his projected return (the first day his odds are above 0), into an open roster spot or in place of
    the lowest-valued player outside IR. -> (ids outside IR, [(day, pid in, pid out or None)])."""
    ids = [e["id"] for e in roster(league, team_id, include_ir=False) if e["id"] in players]
    back = sorted((min(d for d, x in players[e["id"]]["odds"].items() if x > 0), e["id"]) for e in roster(league, team_id)
                  if e["slot"] == "IR" and e["id"] in players and any(x > 0 for x in players[e["id"]]["odds"].values()))
    now, room, swaps = list(ids), open_room(league, ids), []
    for day, pid in back:
        drop = None if room > 0 else weakest(players, [{"id": x} for x in now], exclude=[s[1] for s in swaps])
        room -= drop is None
        now = [x for x in now if x != drop] + [pid]
        swaps.append((parse_day(day), pid, drop))
    return ids, swaps


def held_on(ids, swaps, day, players, skip=()):
    """The roster `ids` on `day` with the swaps from `held` that have landed by then (skip: players
    already activated some other way). A swap whose player out is already gone (a planned move
    dropped him) takes the lowest-valued player instead."""
    cur = list(ids)
    for d, pid, drop in swaps:
        if d <= day and pid not in cur and pid not in skip:
            if drop is not None and drop not in cur:
                drop = weakest(players, [{"id": x} for x in cur], exclude=[s[1] for s in swaps])
            cur = [x for x in cur if x != drop] + [pid]
    return cur


def project_held(ids, swaps, days, players, starting, calendar, **kw):
    """project_days for a roster that changes on the swap days (from `held`): the days split where a
    swap lands, each stretch projected with the roster of its first day."""
    total, per_day, by = 0.0, [], defaultdict(lambda: [0.0, 0.0])
    cur, i, days = list(ids), 0, list(days)
    while i < len(days):
        for d, pid, drop in swaps:
            if d <= days[i] and pid not in cur:
                cur = [x for x in cur if x != drop] + [pid]
        nxt = next((d for d, pid, _ in swaps if d > days[i] and pid not in cur), None)
        j = i
        while j < len(days) and (nxt is None or days[j] < nxt):
            j += 1
        pts, pd, bp = project_days(cur, days[i:j], players, starting, calendar, **kw)
        total += pts
        per_day += pd
        for pid, (st, p) in bp.items():
            by[pid][0] += st
            by[pid][1] += p
        i = j
    return total, per_day, dict(by)


def ir_actions(league, players, me):
    """ESPN only lets a player tagged Out into an IR slot, and a player in IR who is no longer Out
    blocks every add and claim until he is activated."""
    entries = roster(league, me)
    on_ir = [e for e in entries if e["slot"] == "IR"]
    active = [e for e in entries if e["slot"] != "IR"]
    free_ir = league["ir_slots"] - len(on_ir)
    acts = []
    for e in on_ir:
        p = players.get(e["id"])
        if p and p["status"] != "OUT":
            drop = weakest(players, active)
            acts.append({"kind": "ir_blocked", "urgency": "now", "player": p["id"], "drop": drop,
                         "title": "%s is no longer Out, so ESPN blocks your adds" % p["name"],
                         "detail": "Activate him from IR before any pickup or claim. That needs a free roster "
                                   "spot: %s has the lowest value on your roster." % name(players, drop),
                         "why": "Every add and claim is blocked until he is out of IR."})
    outs = [players[e["id"]] for e in active if e["id"] in players and players[e["id"]]["status"] == "OUT"]
    outs.sort(key=lambda p: -p["ros"]["absent"])
    ir_players = [players[e["id"]] for e in on_ir if e["id"] in players and players[e["id"]]["status"] == "OUT"]
    for p in outs:
        back = p["ros"]["back"]
        when = "out for the season" if p["ros"]["season_over"] else ("expected back %s" % back if back else "no return date")
        if free_ir > 0:
            free_ir -= 1
            acts.append({"kind": "to_ir", "urgency": "soon", "player": p["id"],
                         "title": "Move %s to IR" % p["name"],
                         "detail": "He is tagged Out (%s). The move is free and opens a roster spot for a pickup." % when,
                         "why": "Free to do; do it before your next add."})
            continue
        soonest = min(ir_players, key=lambda q: q["ros"]["absent"]) if ir_players else None
        if soonest and p["ros"]["absent"] > soonest["ros"]["absent"] + 1:
            acts.append({"kind": "ir_swap", "urgency": "soon", "player": p["id"], "other": soonest["id"],
                         "title": "IR is full: swap %s in for %s" % (p["name"], soonest["name"]),
                         "detail": "%s is due back sooner (%s), so he costs you fewer games on the bench than "
                                   "%s (%s)." % (soonest["name"], soonest["ros"]["back"], p["name"], when)})
        else:
            acts.append({"kind": "ir_full", "urgency": "fyi", "player": p["id"],
                         "title": "%s is Out but both IR slots are taken" % p["name"],
                         "detail": "He holds a bench spot until he is back (%s). Keep him unless his value "
                                   "(%.0f) is below the best free agent's." % (when, p["ros"]["value"])})
    return acts, league["ir_slots"] - len(on_ir)


# ---------- today's lineup ----------

def lineup_check(league, players, me, calendar):
    """Compare today's lineup on ESPN with the best one, given who plays and who is hurt. Players
    whose game has tipped off are locked where they are."""
    today, now = calendar.today, calendar.now
    if today < calendar.start:
        return {"state": "preseason", "first_day": str(calendar.start)}
    if today > calendar.end:
        return {"state": "over"}
    starting = league["starting"]
    rows, locked_slots, movable = [], [], []
    for e in roster(league, me, include_ir=False, today=True):
        p = players.get(e["id"])
        if not p:
            continue
        g = next((g for g in calendar.by_team.get(p["team"], []) if g["date"] == today), None)
        prob = p["odds"].get(str(today), 0.0) if g else 0.0
        locked = bool(g and g["tip"] <= now)
        pts = prob * game_pts(p, today) if g and not locked else 0.0
        rows.append({"id": p["id"], "slot": e["slot"], "tip": g["tip"] if g else None,
                     "opp": g["opp"] if g else None, "home": g["home"] if g else None, "locked": locked,
                     "p": round(prob, 2), "pts": round(pts, 1), "status": p["status"]})
        if locked:
            if e["slot"] in starting:
                locked_slots.append(e["slot"])
        else:
            movable.append((p["id"], pts, p["slots"]))
    open_slots = list(starting)
    for s in locked_slots:
        open_slots.remove(s)
    owner, best = best_lineup(movable, open_slots)
    chosen = set(owner.values())
    current = sum(r["pts"] for r in rows if not r["locked"] and r["slot"] in starting)
    start = [r["id"] for r in rows if r["id"] in chosen and r["slot"] not in starting]
    sit = [r["id"] for r in rows if not r["locked"] and r["slot"] in starting and r["id"] not in chosen]
    warnings = []
    for r in rows:
        if r["slot"] in starting and r["tip"] and not r["locked"]:
            if r["p"] == 0:
                warnings.append({"player": r["id"], "text": "%s is Out tonight but in your lineup" % name(players, r["id"])})
            elif r["status"] == "DAY_TO_DAY":
                warnings.append({"player": r["id"], "text": "%s is day-to-day: check his status before tip-off"
                                 % name(players, r["id"])})
    gain = best - current
    return {"state": "season", "date": str(today), "rows": rows, "current": round(current, 1),
            "best": round(best, 1), "gain": round(gain, 1),
            "start": start if gain >= LINEUP_MIN_GAIN else [], "sit": sit if gain >= LINEUP_MIN_GAIN else [],
            "warnings": warnings, "starters_possible": len(chosen) + len(locked_slots),
            "with_games": sum(1 for r in rows if r["tip"])}


# ---------- pickups ----------

def upside_view(players):
    """The players as the pickup logic sees them: points a game and value at their upside
    (model.UPSIDE_RISK), so adds, streams and the plan lean to players who could go off."""
    return {pid: dict(p, ros=dict(p["ros"], fppg=p["ros"]["upside"], value=p["ros"]["value_up"]))
            for pid, p in players.items()}


def stream_view(players, lines=None):
    """The players as streams are picked: points a game at the near-term number with the upside lean
    (model.NEAR_PRIOR_GAMES, UPSIDE_RISK). Values stay the season's upside values: the season change
    shown on a stream (and the streaming spot itself) still read them. lines: {player id: {day: {"fp":
    the lines' number}}} (props.numbers): a game with a points line counts PROPS_BLEND of the lines'
    number, through the day's share in ros["limit"] (game_pts)."""
    view = {pid: dict(p, ros=dict(p["ros"], fppg=p["ros"].get("near_up", p["ros"]["upside"]), value=p["ros"]["value_up"]))
            for pid, p in players.items()}
    for pid, days in (lines or {}).items():
        r = (view.get(pid) or {}).get("ros")
        if not r or r["fppg"] < 1.0:
            continue
        lim = dict(r.get("limit") or {})
        for day, x in days.items():
            here = r["fppg"] * lim.get(day, 1.0)
            lim[day] = (PROPS_BLEND * x["fp"] + (1 - PROPS_BLEND) * here) / r["fppg"]
        r["limit"] = lim
    return view


def free_agents(players, instant_only=False, mine=False):
    """mine: the pool for suggestions to you, without the players you've passed on (a season note's "skip")."""
    return [p for p in players.values() if p["owner"] == 0 and not (mine and p.get("skip"))
            and (p["fa"] == "FREEAGENT" or (not instant_only and p["fa"] == "WAIVERS"))]


def upgrades(league, players, me, top=12):
    """Free agents worth more over the rest of the season than your weakest player outside your
    lowest streaming spot (the spot turns over to a new free agent most days, so a season-long pickup
    has to beat a player you would otherwise keep). UPGRADE_SPOTS keeps this at one spot since the
    second streaming spot came in (2026-11-30): that change was tested on streams only."""
    active = roster(league, me, include_ir=False)
    ids = [e["id"] for e in active if e["id"] in players]
    drop = weakest(players, active, exclude=stream_spots(players, ids, open_room(league, ids), n=UPGRADE_SPOTS))
    if drop is None:
        return {"drop": None, "list": []}
    floor = players[drop]["ros"]["value"]
    fas = sorted((p for p in free_agents(players, mine=True) if not p["ros"]["out"]),   # Out players: see stash()
                 key=lambda p: -p["ros"]["value"])
    rows = [{"id": p["id"], "gain": round(p["ros"]["value"] - floor, 1)} for p in fas if p["ros"]["value"] - floor >= KEEPER_MIN_GAIN]
    # with an open spot the add needs no drop: the open spot is the streaming spot until he takes it,
    # and then `drop` holds it, so he is still measured against `drop`
    return {"drop": drop, "open": open_room(league, ids), "bar": KEEPER_MIN_GAIN, "list": rows[:top]}


def stash(league, players, me, free_ir, top=12):
    """Free agents tagged Out (so IR-eligible) ranked by what they add once back. Holding one costs
    nothing while he is Out, but the add itself needs a free roster spot (confirmed on ESPN
    2026-10-19: with a full roster it asked for a drop). The drop is the streaming spot: once the
    stash is in IR the spot is free again and streaming carries on, so it costs a day of streaming."""
    rows = [p for p in free_agents(players, mine=True) if p["status"] == "OUT" and not p["ros"]["season_over"]
            and p["ros"]["value"] > 0]
    rows.sort(key=lambda p: -p["ros"]["value"])
    active, _, room = activated(league, players, me,        # after activating anyone back from IR
                                [e["id"] for e in roster(league, me, include_ir=False) if e["id"] in players])
    spot = stream_spots(players, active, room)
    drop = None if room > 0 else (min(spot, key=lambda pid: players[pid]["ros"]["value"]) if spot
                                  else weakest(players, [{"id": x} for x in active]))
    healthy = sorted((p for p in free_agents(players) if not p["ros"]["out"]), key=lambda p: -p["ros"]["value"])
    return {"free_ir": free_ir, "drop": drop, "open": room > 0, "drop_is_spot": drop in spot,
            "refill": healthy[0]["id"] if healthy else None,
            "list": [{"id": p["id"], "back": p["ros"]["back"], "games_after": p["ros"]["games"]} for p in rows[:top]]}


# ---------- this week: when you can make a move, what to add, each day's lineup ----------

def week_cap(league, calendar, week):
    """ESPN's add limit for matchup week `week` (0-based), None for no limit. With
    matchupLimitPerScoringPeriod ("per_day") the limit is per day of the matchup week, pooled: 1 a day
    makes 7 in a 7-day week, to use on any days, several on one day if you like. Found 2026-12-01 over
    the whole league's season: 54 times a team made 2-3 adds counting from the same day, and no team
    went past the week's days (7; 6 in the 6-day opening week)."""
    if not week_limited(league):
        return None
    lo, hi = calendar.weeks[week]
    return int(league["acq"]["limit"]) * ((hi - lo).days + 1 if league["acq"].get("per_day") else 1)


def week_limited(league):
    """Whether the league limits adds at all (week_cap is None when it does not)."""
    limit = league["acq"].get("limit")
    return bool(limit) and limit > 0


def adds_left(league, calendar, tid, week):
    """Adds team `tid` can still make that count in matchup week `week` (0-based), None for no limit.
    ESPN's own counter (teams[id].adds, matchupAcquisitionTotals by matchup period) charges an add to
    the week it takes effect in: one made after a day's first tip-off counts from the next day, so a
    Sunday-night add uses next week's (it matched that in 72 of 74 team-weeks; the week an add was made,
    47). A waiver claim uses one when it goes through."""
    cap = None if week is None else week_cap(league, calendar, week)
    if cap is None:
        return None
    return max(0, cap - int((league["teams"][str(tid)].get("adds") or {}).get(str(week + 1), 0)))


def week_days(calendar):
    """Days left in this matchup week (opening week before the season starts)."""
    week = calendar.current_week()
    if week is None:
        return []
    return [d for d in calendar.days_left_in_week(week) if d >= calendar.start]


def next_week_days(calendar):
    """The next matchup week's days, or [] after the last one."""
    week = calendar.current_week()
    if week is None or week + 1 >= len(calendar.weeks):
        return []
    lo, hi = calendar.weeks[week + 1]
    return [lo + timedelta(days=i) for i in range((hi - lo).days + 1)]


def move_days(league, calendar, me):
    """Days left this week on which an add still counts: from the next day whose first game has not
    tipped off (conservative: ESPN locks rosters at the day's first game), while the week has adds
    left (adds_left; any number can count from one day). When none is left (the week's last day after
    its lock, or the week's adds used up), the next week's days: the next add counts from its first
    day, made after this week's last first tip-off."""
    week = calendar.current_week()
    days = week_days(calendar)
    if days and days[0] == calendar.today:
        first = calendar.first_tip(calendar.today)
        if first and calendar.now >= first:
            days = days[1:]
    if days and adds_left(league, calendar, me, week) == 0:
        days = []
    if not days:
        days = next_week_days(calendar)
        if days and adds_left(league, calendar, me, week + 1) == 0:
            days = []
    return days


def open_room(league, ids):
    """Empty roster spots outside IR: starting slots plus bench, less the players holding them."""
    return max(0, len(league["starting"]) + (league.get("slots") or {}).get("BE", 0) - len(ids))


def stream_spots(players, ids, room=0, n=None):
    """The players holding your streaming spots (n of them, STREAM_SPOTS by default): the
    lowest-valued droppable ones not tagged Out (an Out player belongs in IR). An empty roster spot
    is a streaming spot already, so `room` of them leave fewer players to name. Once a streamer holds
    a spot he is among the lowest, so it stays put."""
    n = STREAM_SPOTS if n is None else n
    pool = [pid for pid in ids if players[pid].get("droppable", True) and not players[pid]["ros"]["out"]]
    return set(sorted(pool, key=lambda pid: players[pid]["ros"]["value"])[:max(0, n - room)])


def add_options(ids, days, pool, players, starting, calendar, free=(), open_spots=0, keep=()):
    """Every free agent in `pool` tried in place of each of your lowest-valued players and the
    streaming spot (`free`), over `days` of simulated daily lineups. -> (points now, [row for each
    free agent's best drop, best first]). net = points gained minus the rest-of-season value given
    up when the player dropped is worth more. For the streaming spot (or an open roster spot, worth
    nothing) the cost is SPOT_VALUE_SHARE of the value change either way, so a holdable player is not
    turned over for a day's gain, and adding one is credited. With an open roster spot, an add needs
    no drop (drop None). keep: players never dropped (one added the same day)."""
    base, _, _ = project_days(ids, days, players, starting, calendar)

    def horizon_points(p):
        return sum(p["odds"].get(str(d), 0.0) * game_pts(p, d) for d in days)

    cands = sorted(pool, key=lambda p: -horizon_points(p))[:STREAM_POOL]
    drops = sorted((pid for pid in ids if players[pid].get("droppable", True) and pid not in keep),
                   key=lambda pid: players[pid]["ros"]["value"])[:STREAM_DROPS]
    drops += [pid for pid in free if pid in ids and pid not in drops and pid not in keep]
    if open_spots > 0:
        drops.append(None)
    best = {}
    for c in cands:
        for x in drops:
            alt, _, by = project_days([pid for pid in ids if pid != x] + [c["id"]], days, players, starting, calendar)
            gain = alt - base
            spot = x is None or x in free
            held = players[x]["ros"]["value"] if x is not None else 0.0
            cost = SPOT_VALUE_SHARE * (held - c["ros"]["value"]) if spot else max(0.0, held - c["ros"]["value"])
            row = {"kind": "add", "id": c["id"], "drop": x, "spot": spot, "gain": round(gain, 1), "ros_cost": round(cost, 1),
                   "season": round(c["ros"]["value"] - held, 1),
                   "net": round(gain - cost, 1), "games": sum(1 for d in days if str(d) in c["odds"]),
                   "starts": round(by.get(c["id"], [0.0])[0], 1)}
            row["ok"] = row["net"] >= (STREAM_MIN_GAIN if row["spot"] else PLAN_MIN_NET) and not (STREAM_DEFER and gain < 0) \
                and not (spot and x is not None and row["season"] < -STREAM_MAX_SEASON_LOSS)
            # a drop the plan may make beats one it may not, whatever the points: with two streaming spots
            # the cheaper drop can be past the season cap while the other is fine (2026-11-30)
            if c["id"] not in best or (row["ok"], row["net"]) > (best[c["id"]]["ok"], best[c["id"]]["net"]):
                best[c["id"]] = row
    return base, sorted(best.values(), key=lambda r: -r["net"])


def add_timing(players, calendar, day, pick, lead=None):
    """When to make an add that counts from `day` (see WAIT_MINUTES): early, from the previous day's
    first tip-off ("from" None: open now) until `day`'s, or late ("wait"), in the hour before `day`'s
    first tip-off. -> {"wait", "from", "by", "early", "late", "lead", "doubt", "watch", "why"}: early
    and late are the two windows' opening times. doubt: every starter in doubt on that day's teams, each
    with his chance of playing, his tip-off, whether that is too late for his call to come before adds
    lock ("late"), the free agents who would take his minutes ("fill") and the best one's points that
    game with the fill-in bump ("could"); the daily recap checks them against fresher news. watch: the
    ones the call rests on (decided in time, with a free agent behind him). lead: what the pick adds
    this week over the next option (None: there is no other)."""
    ds, p = str(day), players[pick]
    by = calendar.first_tip(day)
    prev = calendar.first_tip(day - timedelta(days=1))
    opens = prev if prev and prev > calendar.now else None
    pts = game_pts(p, day)
    fas = [q for q in free_agents(players, instant_only=True, mine=True) if not q["ros"]["out"] and q["id"] != pick]
    doubts = []
    for q in players.values():
        g, odds = calendar.game_on(q["team"], day), q["odds"].get(ds)
        if (g is None or odds is None or q["id"] == pick or not WAIT_ODDS[0] <= odds <= WAIT_ODDS[1]
                or (q["ros"].get("mpg") or 0.0) < WAIT_MINUTES):
            continue
        fill = sorted((b for b in fas if b["team"] == q["team"] and b["id"] != q["id"] and set(b["pos"]) & set(q["pos"])
                       and (b["ros"].get("mpg") or 0.0) >= FILL_IN_MINUTES and ds in b["odds"]),
                      key=lambda b: -(b["ros"].get("mpg") or 0.0))[:2]
        doubts.append({"id": q["id"], "odds": round(odds, 2), "tip": g["tip"], "late": bool(by and g["tip"] - by > WAIT_TIP_GAP),
                       "fill": [b["id"] for b in fill],
                       "could": round(max(game_pts(b, day) for b in fill) + FILL_IN_BUMP, 1) if fill else None})
    doubts.sort(key=lambda w: -(players[w["id"]]["ros"].get("mpg") or 0.0))
    watch = sorted((w for w in doubts if w["fill"] and not w["late"]), key=lambda w: -w["could"])
    own = p["odds"].get(ds)
    unsure = own is not None and own < WAIT_ODDS[1]
    beat = [w for w in watch if w["could"] > pts]
    strong = lead is None or lead >= STRONG_EDGE
    wait = unsure or (bool(beat) and not strong)

    def doubt(ws):
        return " and ".join("%s (%s, %d%% to play; free agent %s behind him)" % (
            name(players, w["id"]), players[w["id"]]["team"], round(100 * w["odds"]),
            " or ".join(name(players, b) for b in w["fill"])) for w in ws[:2])
    dname, yname = day.strftime("%A"), (day - timedelta(days=1)).strftime("%A")
    late = "in the hour before %s's first tip-off (%s)" % (dname, hour(by)) if by else "before %s's first game" % dname
    early = "right after %s's first tip-off (%s)" % (yname, hour(opens)) if opens else "now"
    after = (" It counts from %s, and the player dropped keeps his %s game." % (dname, yname)
             if day > calendar.today and not wait else "")
    if unsure:
        why = "%s is %d%% to play %s: wait for the call and add %s; if he sits, take the next option." % (
            p["name"], round(100 * own), dname, late)
    elif wait:
        why = ("Wait for the news on %s: if %s sits, a fill-in could top %s's %.0f that game, and %s %s this week, "
               "so a rival taking him meanwhile costs little. Add %s, once the calls are in: %s if nothing changes." % (
                   doubt(beat), "he" if len(beat[:2]) == 1 else "either", p["name"], pts, p["name"],
                   "is level with the next option" if lead < 1 else "leads the next option by only %.0f" % lead, late, p["name"]))
    elif lead is not None and lead >= STRONG_EDGE:
        why = "%s leads the next option by %.0f this week, too much to risk on a wait: add him %s.%s%s" % (
            p["name"], lead, early, " %s may sit, but %s is the better add either way." % (doubt(beat), p["name"]) if beat else "", after)
    elif lead is None:
        why = "%s is the only add worth making: take him %s.%s" % (p["name"], early, after)
    elif watch:
        why = "%s may sit, but no free agent behind him would top %s's %.0f that game, so there is no news to wait for: add %s, before a rival can.%s" % (
            doubt(watch), p["name"], pts, early, after)
    else:
        why = "No starter on %s's teams is in doubt with a free agent behind him, so there is no news to wait for: add %s, before a rival can.%s" % (
            dname, early, after)
    return {"wait": wait, "from": (by - WAIT_LEAD) if wait and by else opens, "by": by,
            "early": opens, "late": by - WAIT_LEAD if by else None,
            "lead": lead, "doubt": doubts[:8], "watch": watch[:3], "why": why}


def race_first(m, calendar):
    """A planned add who is also the opponent's best stream is made early, whatever the news: a free
    agent goes to whoever adds first."""
    w, day = m["when"], parse_day(m["day"])
    prev = calendar.first_tip(day - timedelta(days=1))
    opens = prev if prev and prev > calendar.now else None
    w.update({"wait": False, "race": True, "from": opens,
              "why": "He is their best stream too, and a free agent goes to whoever adds first: add him %s rather than wait for %s's news." % (
                  "right after %s's first tip-off (%s)" % ((day - timedelta(days=1)).strftime("%A"), hour(opens)) if opens else "now",
                  day.strftime("%A"))})


def streams(league, players, me, calendar, top=10):
    """Best adds for the next day an add still counts, judged on the rest of that matchup week as the
    streaming spot is, and when to make the best one (add_timing). left: the adds left in that week."""
    days = move_days(league, calendar, me)
    if not days:
        return {"days": [], "list": []}
    left = adds_left(league, calendar, me, calendar.week_of(days[0]))
    ids = [e["id"] for e in roster(league, me, include_ir=False) if e["id"] in players]
    pool = [p for p in free_agents(players, instant_only=True, mine=True) if not p["ros"]["out"]]
    room = open_room(league, ids)
    spot = stream_spots(players, ids, room)
    base, rows = add_options(ids, days, pool, players, league["starting"], calendar, spot, room)
    ok = [r for r in rows if r["ok"]]
    when = add_timing(players, calendar, days[0], ok[0]["id"],
                      round(ok[0]["net"] - ok[1]["net"], 1) if len(ok) > 1 else None) \
        if ok and (days[0] - calendar.today).days <= TIMING_DAYS else None
    return {"days": [str(d) for d in days], "base": round(base, 1), "spot": sorted(spot), "open": room,
            "list": [r for r in rows if r["gain"] > 0][:top], "when": when, "left": left}


def hunches(league, players, me, calendar, stream_list, top=8):
    """Streams on a hunch: free agents playing on the stream day whose role may be bigger than the
    model knows (it reads projections, not minutes or teammates' injuries). Signs: minutes over his
    last few games above ESPN's projection, a teammate at his positions newly ruled out, or adds
    across ESPN. Each is scored as streams are, so you see what the hunch costs against the top pick."""
    if not stream_list["days"]:
        return {"days": [], "list": []}
    day = parse_day(stream_list["days"][0])
    fresh = calendar.now - HUNCH_NEWS_DAYS * 86400
    signs = {}
    for p in free_agents(players, instant_only=True, mine=True):
        if p["ros"]["out"] or not p["odds"].get(str(day)):
            continue
        why = []
        proj = (p.get("stats") or {}).get("proj")
        games = [g for g in p.get("recent") or [] if g[2]][:HUNCH_GAMES]
        if proj and games:
            mins = sum(g[2] for g in games) / len(games)
            if mins - proj[1] >= HUNCH_MINUTES:
                why.append("%.0f min a game over his last %s, ESPN projects %.0f; %.1f fantasy points a game" % (
                    mins, plural(len(games), "game"), proj[1], sum(g[1] for g in games) / len(games)))
        for q in players.values():
            inj = q.get("inj") or {}
            back = q["ros"]["back"]
            if (q["team"] != p["team"] or q["id"] == p["id"] or not q["ros"]["out"] or (back and parse_day(back) <= day)
                    or not set(q["pos"]) & set(p["pos"])
                    or ((q.get("stats") or {}).get("proj") or [0, 0])[1] < HUNCH_MATE_MINUTES or not _since(inj.get("updated"), fresh)):
                continue
            why.append("%s (%s, out%s) plays his position" % (
                q["name"], (inj.get("type") or "injury").lower(),
                " until ~%s" % parse_day(back).strftime("%b %-d") if back else ""))
        if p["own_chg"] >= HUNCH_ADDS:
            why.append("%+.1f%% owned across ESPN today" % p["own_chg"])
        if why:
            signs[p["id"]] = why
    if not signs:
        return {"days": stream_list["days"], "list": []}
    ids = [e["id"] for e in roster(league, me, include_ir=False) if e["id"] in players]
    room = open_room(league, ids)
    _, rows = add_options(ids, [parse_day(d) for d in stream_list["days"]], [players[pid] for pid in signs], players,
                          league["starting"], calendar,
                          stream_spots(players, ids, room), room)
    best = stream_list["list"][0]["net"] if stream_list["list"] else 0.0
    for r in rows:
        r["signs"], r["vs_top"] = signs[r["id"]], round(r["net"] - best, 1)
    return {"days": stream_list["days"], "list": rows[:top]}


def _since(stamp, cutoff):
    """Whether an ESPN timestamp ("2026-10-20T23:50Z") is at or after `cutoff` (epoch seconds)."""
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() >= cutoff
    except (AttributeError, ValueError):
        return False


def greedy_plan(league, players, me, calendar, stash=None, pick=None, wait=False):
    """The rest of this matchup week, day by day: the adds worth making and when (each counting from
    the day's first tip-off), and the lineup to set each day with the roster you will have then. Each
    day the streaming spot goes to the free agent who adds most to the week's lineups from that day on,
    counting half the season value changed (SPOT_VALUE_SHARE); a real player is dropped only if the
    gain beats his rest-of-season value. The week's adds are a pool (adds_left): one a day, and a
    second the same day (at most one a streaming spot) only with an add to spare after keeping one for
    each later day an add counts, for that day's injury news. stash: {"id", "drop"} of an IR stash to
    make first; it uses one of the adds, and the spot it frees (when ESPN wants a drop for it) is
    streamed the same day with an add to spare, else the next day. Re-planned on every refresh. pick:
    the players as the adds are chosen on (upside_view); the lineups and points use `players`.
    adds: the pool for the week planned ("left" None: no limit)."""
    pick = pick or players
    asked = stash                 # the loop below uses it up
    days = week_days(calendar)
    if not days or calendar.today > calendar.end:
        return {"days": [], "moves": [], "activate": [], "lineups": [], "points": 0.0, "points_now": 0.0}
    starting = league["starting"]
    can_move = set(move_days(league, calendar, me))
    if wait:                      # moves start a day later (see the activation check at the end)
        can_move.discard(min(can_move, default=None))
    next_week = bool(can_move) and min(can_move) > days[-1]
    if next_week:                 # this week is done for moves: plan the next one
        days = sorted(can_move)
    week = calendar.week_of(days[0])
    cap = None if week is None else week_cap(league, calendar, week)
    left = adds_left(league, calendar, me, week)
    pool_adds = {"left": left, "cap": cap, "used": None if cap is None else cap - left, "next_week": next_week}
    ids = [e["id"] for e in roster(league, me, include_ir=False) if e["id"] in players]
    held = list(ids)
    used, moves = set(ids), []
    # a player in IR who is no longer Out blocks every add: he is activated first (no add used)
    held, activate, open_spots = activated(league, players, me, ids)
    for a in activate:
        used |= {a["id"], a["drop"]}
    spot = stream_spots(pick, held, open_spots)
    for i, d in enumerate(days):
        if d not in can_move:
            continue
        later = sum(1 for x in days[i + 1:] if x in can_move)
        made = []                 # this day's moves: an add made today is never dropped today
        while left is None or left > 0:
            if made and ((left is not None and left <= later) or sum(x["kind"] == "add" for x in made) >= STREAM_SPOTS):
                break             # a second add today only with one to spare, one kept for each later day
            if stash:
                m = {"kind": "stash", "id": stash["id"], "drop": stash.get("drop"), "spot": False, "gain": 0.0,
                     "ros_cost": 0.0, "net": 0.0, "games": 0, "starts": 0.0, "day": str(d), "by": calendar.first_tip(d)}
                if stash.get("drop") in held:
                    held.remove(stash["drop"])
                    spot.discard(stash["drop"])
                    open_spots += 1
                used |= {stash["id"], stash.get("drop")}
                stash = None
            else:
                pool = [p for p in free_agents(pick, instant_only=True, mine=True) if not p["ros"]["out"] and p["id"] not in used]
                fresh = {x["id"] for x in made}
                _, rows = add_options(held, days[i:], pool, pick, starting, calendar, spot - fresh, open_spots, keep=fresh)
                row = next((r for r in rows if r["ok"]), None)
                if not row:
                    break
                alt = next((r for r in rows if r["ok"] and r["id"] != row["id"]), None)
                m = dict(row, day=str(d), by=calendar.first_tip(d))
                if (d - calendar.today).days <= TIMING_DAYS:    # later adds: window set the day before
                    m["when"] = add_timing(pick, calendar, d, m["id"], round(row["net"] - alt["net"], 1) if alt else None)
                held = [pid for pid in held if pid != m["drop"]] + [m["id"]]
                used |= {m["id"], m["drop"]}
                if m["drop"] is None:
                    open_spots -= 1
                # the spot goes back to whoever is now worth least: a stream worth more than a kept player is
                # kept, and that player becomes the spot (2026-11-02: Champagnie, added Friday, was streamed
                # away Saturday at -72 of season value because he had inherited the spot)
                spot = stream_spots(pick, held, open_spots)
            moves.append(m)
            made.append(m)
            if left is not None:
                left -= 1

    locked = {e["id"]: e["slot"] for e in roster(league, me, include_ir=False, today=True)}
    today_ids = [pid for pid in locked if pid in players]
    # the same days with the roster as it is now, no adds: what you get if you make no move
    as_is, as_is_total = [], 0.0
    for d in days:
        day = day_lineup(today_ids if d == calendar.today else ids, d, players, starting, calendar,
                         locked if d == calendar.today else {})
        day["moves"] = []
        as_is_total += day["points"]
        as_is.append(day)

    def run():
        return plan_lineups(ids, today_ids, locked, days, activate, moves, players, starting, calendar)

    # an activation is made on the day that scores best, from now until the first planned move (adds
    # wait for it): the player dropped for him keeps his games until then, and an activation on a day
    # the returning player sits out, or the dropped one plays, can wait
    first_tip = calendar.first_tip(calendar.today)
    open_days = [d for d in days if d > calendar.today or not (first_tip and calendar.now >= first_tip)]
    last = min((parse_day(m["day"]) for m in moves), default=None)
    for a in activate:            # not yet placed: run() leaves him in IR while an earlier one is timed
        a["day"] = None           # (2026-11-22: Murphy and Ingram back at once crashed every refresh)
    for a in activate:
        best = None
        for d in [d for d in open_days if last is None or d <= last] or open_days[:1]:
            a["day"] = str(d)
            pts = run()[1]
            if best is None or pts > best[1] + 0.05:
                best = (d, pts)
        a["day"] = str(best[0]) if best else None
        a["by"] = calendar.first_tip(best[0]) if best else None
    lineups, total = run()
    # an activation the first move forces can drop a player before his game that day: try the
    # plan with its moves a day later too, and keep the better week
    first = activate and activate[0]["day"] == str(days[0]) and activate[0]["drop"] \
        and str(days[0]) in players[activate[0]["drop"]]["odds"]
    if first and not wait:
        later = greedy_plan(league, players, me, calendar, asked, pick, wait=True)
        if later["points"] > total:
            later["waited"] = {"drop": activate[0]["drop"], "gain": round(later["points"] - total, 1)}
            return later
    now_pts, _, _ = project_days(ids, days, players, starting, calendar)
    return {"days": [str(d) for d in days], "next_week": next_week, "moves": moves, "activate": activate,
            "lineups": lineups, "points": round(total, 1),
            "as_is": {"lineups": as_is, "points": round(as_is_total, 1)},
            "points_now": round(now_pts, 1), "move_days": sorted(str(d) for d in can_move), "adds": pool_adds,
            "spot": sorted(stream_spots(pick, ids, open_room(league, ids))), "open": open_room(league, ids)}


def plan_lineups(ids, today_ids, locked, days, activate, moves, players, starting, calendar):
    """Each day's lineup with the activations and moves made on their days (a stash goes to IR, out of
    the lineup). Today's roster is ESPN's (today_ids, locked slots held) with anything counting from
    today. -> (lineups, points)."""
    lineups, total, rosters, today_plan = [], 0.0, list(ids), list(today_ids)
    for d in days:
        for a in activate:
            if a.get("day") == str(d):
                rosters = [pid for pid in rosters if pid != a["drop"]] + [a["id"]]
                if d == calendar.today:
                    today_plan = [pid for pid in today_plan if pid != a["drop"]] + [a["id"]]
        for m in moves:
            if m["day"] == str(d):
                rosters = [pid for pid in rosters if pid != m["drop"]] + ([m["id"]] if m["kind"] == "add" else [])
                if d == calendar.today:
                    today_plan = [pid for pid in today_plan if pid != m["drop"]] + ([m["id"]] if m["kind"] == "add" else [])
        day = day_lineup(today_plan if d == calendar.today else rosters, d, players, starting, calendar,
                         locked if d == calendar.today else {})
        day["moves"] = [m for m in moves if m["day"] == str(d)]
        total += day["points"]
        lineups.append(day)
    return lineups, total


def plan_value(days, ids, acts, view, starting, calendar, locked=None, memo=None, friction=True):
    """A plan scored as chain_plan scores it: each day's simulated lineup on `view` with the roster of
    that day, less STREAM_MIN_GAIN for each add (friction). acts: [(day, kind, pid, drop)], kind
    "activate", "add" or "stash" (a stash goes to IR), applied on their days in order."""
    memo = {} if memo is None else memo
    total, r = 0.0, set(ids)
    for d in days:
        for ad, kind, pid, drop in acts:
            if ad == d:
                r.discard(drop)
                if kind != "stash":
                    r.add(pid)
        key = (d, frozenset(r))
        if key not in memo:
            memo[key] = day_lineup(sorted(r), d, view, starting, calendar, (locked or {}) if d == calendar.today else {})["points"]
        total += memo[key]
    return total - (STREAM_MIN_GAIN * sum(1 for a in acts if a[1] in ("add", "stash")) if friction else 0.0)


def chain_plan(held, days, can_move, pool, pick, starting, calendar, left, open_spots=0, pending=(),
               locked=None, act_days=None, memo=None):
    """The week's moves searched together: the days in order; on each day an add counts from
    (can_move), any IR returner still blocking adds (pending) may first be activated, into an open
    roster spot or for a streaming-spot player (act_days: the days an activation can count from,
    can_move by default), then up to STREAM_SPOTS adds, each one of that day's CHAIN_CANDS best free
    agents (by expected points that day) for a streaming-spot player (stream_spots, recomputed as the
    roster changes) or into an open spot, within STREAM_MAX_SEASON_LOSS and the week's adds (`left`,
    None: no limit). A free agent is added at most once. Scored by plan_value (each day's lineup on
    `pick`, less STREAM_MIN_GAIN an add, so every add pays for itself as in the greedy plan); beam
    search, CHAIN_BEAM plans kept a day. -> (score, [(day, kind, pid, drop)])."""
    act_days = set(can_move) if act_days is None else set(act_days)
    memo = {} if memo is None else memo
    locked = locked or {}
    cap = len(held) + open_spots
    budget = 99 if left is None else left
    cands = {}
    for d in days:
        if d in can_move:
            ds = str(d)
            playing = [p for p in pool if p["odds"].get(ds, 0.0) > 0 and calendar.game_on(p["team"], d)]
            cands[d] = [p["id"] for p in sorted(playing, key=lambda p: (-p["odds"][ds] * game_pts(p, d), p["id"]))[:CHAIN_CANDS]]

    def pts(d, r):
        key = (d, r)
        if key not in memo:
            memo[key] = day_lineup(sorted(r), d, pick, starting, calendar, locked if d == calendar.today else {})["points"]
        return memo[key]

    def spots(r):
        room = max(0, cap - len(r))
        return sorted(stream_spots(pick, sorted(r), room)) + [None] * room

    def fits(c, x):
        return x is None or (pick[x].get("droppable", True)
                             and pick[c]["ros"]["value"] - pick[x]["ros"]["value"] >= -STREAM_MAX_SEASON_LOSS)

    beam = [(0.0, frozenset(held), frozenset(pending), budget, frozenset(), ())]
    for d in days:
        nxt = {}
        for score, roster, pend, a, used, acts in beam:
            opts = [(roster, pend, acts)]
            if d in act_days:
                for pid in sorted(pend):
                    opts += [((r - {x}) | {pid}, p - {pid}, mv + ((d, "activate", pid, x),))
                             for r, p, mv in list(opts) if pid in p for x in spots(r)]
            for r, p, mv in opts:
                outs = [(r, a, used, mv)]
                if not p and d in can_move and a > 0:
                    sl = spots(r)
                    cs = [c for c in cands.get(d, []) if c not in r and c not in used]
                    for x in sl:
                        for c in cs:
                            if fits(c, x):
                                outs.append(((r - {x}) | {c}, a - 1, used | {c}, mv + ((d, "add", c, x),)))
                    if a >= 2 and STREAM_SPOTS >= 2:
                        for x1, x2 in combinations(sl, 2):
                            for c1, c2 in combinations(cs, 2):
                                for y1, y2 in ((c1, c2), (c2, c1)):
                                    if fits(y1, x1) and fits(y2, x2):
                                        outs.append(((r - {x1, x2}) | {y1, y2}, a - 2, used | {y1, y2},
                                                     mv + ((d, "add", y1, x1), (d, "add", y2, x2))))
                                        break
                for r2, a2, u2, mv2 in outs:
                    v = score + pts(d, r2) - STREAM_MIN_GAIN * (a - a2)
                    key = (r2, p, a2, u2)
                    if key not in nxt or v > nxt[key][0]:
                        nxt[key] = (v, r2, p, a2, u2, mv2)
        beam = sorted(nxt.values(), key=lambda b: -b[0])[:CHAIN_BEAM]
    best = max(beam, key=lambda b: b[0])
    return best[0], list(best[5])


def week_plan(league, players, me, calendar, stash=None, pick=None, wait=False):
    """The rest of this matchup week, day by day (greedy_plan), or the whole-week search (chain_plan)
    when it scores better on plan_value: then each add carries "until", the last day the plan holds
    him, and his gain is what the week loses without that add (the player he replaced kept instead).
    "planner" says which, "scores" both scores. An IR stash keeps the greedy plan."""
    plan = greedy_plan(league, players, me, calendar, stash, pick, wait)
    if stash or wait or not plan["days"] or not plan.get("adds"):
        return plan
    pick = pick or players
    starting = league["starting"]
    days = [parse_day(d) for d in plan["days"]]
    can_move = set(days) if plan.get("next_week") else set(move_days(league, calendar, me)) & set(days)
    ids = [e["id"] for e in roster(league, me, include_ir=False) if e["id"] in players]
    locked = {e["id"]: e["slot"] for e in roster(league, me, include_ir=False, today=True)}
    today_ids = [pid for pid in locked if pid in players]
    first_tip = calendar.first_tip(calendar.today)
    act_days = [d for d in days if d > calendar.today or not (first_tip and calendar.now >= first_tip)]
    # today is ESPN's roster and fixed once its first game has tipped: the search starts after it
    search = days[1:] if days[0] == calendar.today and calendar.today not in can_move else days
    if not can_move or not search:
        return plan
    pending = ir_returns(league, players, me)
    pool = [p for p in free_agents(pick, instant_only=True, mine=True) if not p["ros"]["out"]]
    memo = {}
    c_score, acts = chain_plan(ids, search, can_move, pool, pick, starting, calendar, plan["adds"]["left"],
                               open_room(league, ids), pending, locked, act_days, memo)
    g_acts = [(parse_day(a["day"]), "activate", a["id"], a["drop"]) for a in plan["activate"] if a.get("day")]
    g_acts += [(parse_day(m["day"]), m["kind"], m["id"], m["drop"]) for m in plan["moves"]]
    g_acts.sort(key=lambda a: (a[0], a[1] != "activate"))
    g_score = plan_value(search, ids, g_acts, pick, starting, calendar, locked, memo)
    plan["planner"], plan["scores"] = "greedy", {"greedy": round(g_score, 1), "chain": round(c_score, 1)}
    if c_score <= g_score + 0.5:
        return plan
    raw = plan_value(search, ids, acts, pick, starting, calendar, locked, memo, friction=False)
    activate = [{"id": pid, "drop": x, "day": str(d), "by": calendar.first_tip(d)} for d, kind, pid, x in acts if kind == "activate"]
    activate += [{"id": pid, "drop": None, "day": None, "by": None} for pid in pending if pid not in {a["id"] for a in activate}]
    adds = [(d, pid, x) for d, kind, pid, x in acts if kind == "add"]
    moves = []
    for d, c, x in adds:
        out = next((a[0] for a in acts if a[3] == c and a[0] > d), None)
        until = out - timedelta(days=1) if out else days[-1]
        rest = [(a[0], a[1], a[2], x if a[3] == c else a[3]) for a in acts if not (a[1] == "add" and a[0] == d and a[2] == c)]
        gain = raw - plan_value(search, ids, rest, pick, starting, calendar, locked, memo, friction=False)
        held_v = pick[x]["ros"]["value"] if x is not None else 0.0
        cost = SPOT_VALUE_SHARE * (held_v - pick[c]["ros"]["value"])
        m = {"kind": "add", "id": c, "drop": x, "spot": True, "gain": round(gain, 1), "ros_cost": round(cost, 1),
             "season": round(pick[c]["ros"]["value"] - held_v, 1), "net": round(gain - cost, 1),
             "games": sum(1 for dd in days if d <= dd <= until and str(dd) in players[c]["odds"]),
             "starts": 0.0, "ok": True, "day": str(d), "by": calendar.first_tip(d), "until": str(until)}
        if (d - calendar.today).days <= TIMING_DAYS:     # later adds: window set the day before
            ev = lambda q: pick[q]["odds"].get(str(d), 0.0) * game_pts(pick[q], d)
            others = [q["id"] for q in pool if q["id"] != c and q["id"] not in {y for _, y, _ in adds}]
            alt = max((ev(q) for q in others), default=None)
            m["when"] = add_timing(pick, calendar, d, c, round(ev(c) - alt, 1) if alt is not None else None)
        moves.append(m)
    lineups, total = plan_lineups(ids, today_ids, locked, days, activate, moves, players, starting, calendar)
    for m in moves:
        m["starts"] = round(sum(r[2] or 0.0 for lu in lineups if m["day"] <= lu["date"] <= m["until"]
                                for r in lu["slots"] if r[1] == m["id"]), 1)
    plan.update(moves=moves, activate=activate, lineups=lineups, points=round(total, 1), planner="chain",
                move_days=sorted(str(d) for d in can_move))
    plan.pop("waited", None)
    return plan


def locked_left(p, day=None):
    """A starter whose game has tipped: (points still expected from it, expected start). From the live
    line when there is one: a finished game adds nothing and counts as a start only if he played; one
    in progress adds his points a game for the share left, if he has played or is not ruled out.
    Without a live line, a player ruled out counts nothing and anyone else a full start."""
    out = p["ros"]["out"] or p["status"] in OUT_TAGS
    live = p.get("live")
    if not live:
        return 0.0, 0.0 if out else 1.0
    played = bool(live["min"])
    if live["state"] == "post":
        return 0.0, 1.0 if played else 0.0
    plays = 1.0 if played else 0.0 if out else NEAR_TERM_PLAY
    return plays * live["left"] * game_pts(p, day), plays


def day_lineup(ids, day, players, starting, calendar, slots_now):
    """The lineup to set on one day: the best by expected points among players whose game has not
    tipped off (slots_now: today's ESPN slots, which hold for anyone already locked). The points
    are simulated, allowing for swapping in a bench player when a starter sits."""
    now = calendar.now
    locked, cands, idle = [], [], []
    for pid in ids:
        p = players.get(pid)
        g = calendar.game_on(p["team"], day) if p else None
        if not g:
            idle.append(pid)
        elif g["tip"] <= now:
            if slots_now.get(pid) in starting:
                locked.append((slots_now[pid], pid))
        else:
            cands.append((pid, p["odds"].get(str(day), 0.0), game_pts(p, day), p["slots"], g))
    open_slots = list(starting)
    for s, _ in locked:
        open_slots.remove(s)
    owner, _ = best_lineup([(c[0], c[1] * c[2], c[3]) for c in cands], open_slots)
    pts, starts = lineup_day([c[:4] for c in cands if c[1] > 0], open_slots, str(day))
    info = {c[0]: c for c in cands}
    left = {pid: locked_left(players[pid], day) for _, pid in locked}
    pts += sum(x for x, _ in left.values())
    rows = [[s, pid, None, round(left[pid][0], 1), True, None] for s, pid in locked]
    for i, s in enumerate(open_slots):
        pid = owner.get(i)
        c = info.get(pid)
        rows.append([s, pid, round(c[1], 2) if c else None, round(c[1] * c[2], 1) if c else None, False,
                     c[4]["tip"] if c else None])
    rows.sort(key=lambda r: starting.index(r[0]))
    chosen = set(owner.values())
    bench = sorted(([c[0], round(c[1], 2), round(starts.get(c[0], 0.0), 2), c[4]["tip"]] for c in cands if c[0] not in chosen),
                   key=lambda b: -b[1])
    # points lost to the slots: what every player who plays would score if each could start, less the lineup's
    crunch = max(0.0, sum(c[1] * c[2] for c in cands) - pts)
    return {"date": str(day), "first_tip": calendar.first_tip(day), "points": round(pts, 1), "slots": rows,
            "bench": bench, "idle": idle, "games": len(cands) + len(locked), "crunch": round(crunch, 1),
            "starts": round(sum(starts.values()) + sum(st for _, st in left.values()), 1)}


def lineup_outlook(ids, players, starting, calendar, swaps=()):
    """Expected starts, not games, for the players you hold: this week and the rest of the season
    if you keep this roster (swaps: IR activations from `held`). -> {pid: {...}}, season points."""
    week = week_days(calendar)
    _, _, wk = project_held(ids, swaps, week, players, starting, calendar)
    rest = calendar.days_left()
    pts, _, ros = project_held(ids, swaps, rest, players, starting, calendar)
    out = {}
    for pid in list(ids) + [s[1] for s in swaps]:
        p = players[pid]
        out[pid] = {"week_games": sum(1 for d in week if str(d) in p["odds"]),
                    "week_starts": round(wk.get(pid, [0, 0])[0], 1), "week_points": round(wk.get(pid, [0, 0])[1], 1),
                    "starts": round(ros.get(pid, [0, 0])[0], 1), "points": round(ros.get(pid, [0, 0])[1])}
    return out, pts


# ---------- trades ----------

def espn_per_game(p):
    proj = p["stats"].get("proj")
    return proj[2] if proj and proj[0] else p["ros"]["fppg"]


def espn_value(p, replacement):
    """Rest-of-season worth as other managers see it: ESPN's per-game projection (what its trade
    screen shows), above a waiver pickup's, over the games he is expected to play. Counting above
    a pickup is what makes two middling players worth less than one star: the second one takes a
    roster spot a pickup could fill."""
    return (espn_per_game(p) - replacement) * p["ros"]["games"]


def after_trade(team, give, get, players, key, refill):
    """A roster after a trade, back to its size: an opened spot goes to the best free agent, and
    one player too many means dropping the lowest by `key` (not one just received)."""
    new = [pid for pid in team if pid not in give] + list(get)
    while len(new) > len(team):
        pool = [pid for pid in new if pid not in get and players[pid].get("droppable", True)] or new
        new.remove(min(pool, key=key))
    if len(new) < len(team) and refill and refill not in new:
        new.append(refill)
    return new


def gut_per_game(p):
    """Points a game as another manager sees him: this season's, shrunk toward last season's (his
    reputation; ESPN's preseason number for a player without one, which is where he was drafted)."""
    st = p["stats"]
    last = st.get("last")
    rep = last[2] if last and last[0] >= 20 else espn_per_game(p)
    gp, fp = (st.get("season") or [0, 0, 0])[0], (st.get("season") or [0, 0, 0])[2]
    return (gp * fp + GUT_GAMES * rep) / (gp + GUT_GAMES)


def trade_args(players, theirs, give, get, near, calendar):
    """Why the other manager might say yes, as he would see it: [{kind, text}]. Kinds: sell_high (a
    player you give is scoring well above what we expect from him), buy_low (one you get is well below,
    or out for a short while), cover (he has a starter out at a position you send, and the trade adds
    to his lineups over the next weeks), depth (two healthy players for one, the same), fair (none of
    those, but it looks even or better on this season's and last season's scoring)."""
    out = []
    n = lambda pid: players[pid]["name"]
    for pid in give:
        p = players[pid]
        gp, fp = (p["stats"].get("season") or [0, 0, 0])[0], (p["stats"].get("season") or [0, 0, 0])[2]
        if gp >= ARG_MIN_GAMES and fp >= HOT * p["ros"]["fppg"]:
            out.append({"kind": "sell_high", "text": "%s is scoring %.1f a game in %d games, %.0f%% above the %.1f we expect from here." % (
                n(pid), fp, gp, 100 * (fp / p["ros"]["fppg"] - 1), p["ros"]["fppg"])})
    for pid in get:
        p = players[pid]
        gp, fp = (p["stats"].get("season") or [0, 0, 0])[0], (p["stats"].get("season") or [0, 0, 0])[2]
        if gp >= ARG_MIN_GAMES and fp <= COLD * p["ros"]["fppg"]:
            out.append({"kind": "buy_low", "text": "%s is at %.1f a game in %d games against the %.1f we expect from here: a slow start his manager may be tired of." % (
                n(pid), fp, gp, p["ros"]["fppg"])})
        elif p["ros"]["out"] and p["ros"]["back"]:
            out.append({"kind": "buy_low", "text": "%s is out until about %s, so his manager gets nothing from him now; you can wait." % (
                n(pid), parse_day(p["ros"]["back"]).strftime("%b %-d"))})
    if near >= NEED_MIN:
        holes = []
        for pid in theirs:
            q = players[pid]
            if pid in get or not q["ros"]["out"] or q["ros"]["fppg"] < COVER_FPPG:
                continue
            back = q["ros"]["back"]
            if back and (parse_day(back) - calendar.today).days < COVER_OUT_DAYS:
                continue
            fits = [g for g in give if set(players[g]["pos"]) & set(q["pos"]) and not players[g]["ros"]["out"]]
            if fits:
                holes.append("%s (%s) is out%s, and %s %s %s" % (
                    q["name"], "/".join(q["pos"]), " until about " + parse_day(back).strftime("%b %-d") if back else " with no date",
                    " and ".join(n(g) for g in fits), "play" if len(fits) > 1 else "plays",
                    "/".join(x for x in q["pos"] if any(x in players[g]["pos"] for g in fits))))
        if holes:
            out.append({"kind": "cover", "text": "%s. It adds about %.0f points to their lineups over the next three weeks." % ("; ".join(holes[:2]), near)})
        elif len(give) > len(get):
            healthy = all(not players[g]["ros"]["out"] for g in give)
            out.append({"kind": "depth", "text": "%s for one: about %.0f more points in their lineups over the next three weeks." % (
                "Two healthy players" if healthy else "Two players", near)})
    if not out:
        out.append({"kind": "fair", "text": "Nothing pushes them, but on this season's scoring and last season's it looks even or better for them."})
    return out


def trade_ideas(league, players, me, calendar):
    """Trades with each other team that add to your simulated daily lineups over the rest of the
    season (playoff weeks 1.5x) and that the other manager has a reason to take. He is not assumed to
    read ESPN's projections: he sees this season's scoring against a player's reputation (gut_per_game),
    and holes in his lineup now. A trade qualifies when it looks even or better to him on those numbers,
    and leaves his lineups no worse over the next NEED_DAYS days (within NEED_MIN), or when it adds
    NEED_MIN+ points to them and costs him at most LOOKS_SLACK of what he gives on looks. Each idea carries its arguments (trade_args). 1-for-1,
    2-for-1 and 1-for-2; a quick screen on values picks the candidates, then the lineup simulation
    scores both sides."""
    if calendar.today > calendar.end:
        return {"list": [], "weeks_left": 0}
    days = calendar.days_left()
    near_days = days[:NEED_DAYS]
    starting = league["starting"]
    teams = {int(tid): [e["id"] for e in t["roster"] if e["id"] in players] for tid, t in league["teams"].items()}
    healthy = sorted((p for p in free_agents(players, instant_only=True) if not p["ros"]["out"]),
                     key=lambda p: -p["ros"]["value"])
    refill = healthy[0]["id"] if healthy else None

    def val(pid):
        return players[pid]["ros"]["value"]

    gut_repl = sorted((gut_per_game(p) for p in healthy), reverse=True)
    gut_repl = gut_repl[min(len(gut_repl) - 1, REPLACEMENT_FA_RANK - 1)] if gut_repl else 0.0

    def gut(pid):
        """Rest-of-season worth on looks, above a waiver pickup, over the games he should play; a
        player out for weeks is discounted further (INJURED_LOOKS)."""
        r = players[pid]["ros"]
        hurt = r["out"] and (not r["back"] or (parse_day(r["back"]) - calendar.today).days >= INJURED_LOOKS_DAYS)
        return (gut_per_game(players[pid]) - gut_repl) * r["games"] * (INJURED_LOOKS if hurt else 1.0)

    def sim(ids, span=None):
        return project_days(ids, span or days, players, starting, calendar, samples=TRADE_SAMPLES, weighted=True)[0]

    mine = teams[me]
    base_me = sim(mine)
    my_val = sum(val(x) for x in mine)
    out = []
    for tid, theirs in teams.items():
        if tid == me or not theirs:
            continue
        their_gut = sum(gut(x) for x in theirs)
        shapes = [(g, t) for g in combinations(mine, 1) for t in combinations(theirs, 1)]
        shapes += [(g, t) for g in combinations(mine, 2) for t in combinations(theirs, 1)]
        shapes += [(g, t) for g in combinations(mine, 1) for t in combinations(theirs, 2)]
        screened = []
        for give, get in shapes:
            dv = sum(val(x) for x in after_trade(mine, give, get, players, val, refill)) - my_val
            if dv < TRADE_SCREEN_FLOOR:
                continue
            looks = sum(gut(x) for x in after_trade(theirs, get, give, players, gut, refill)) - their_gut
            if looks < -LOOKS_SLACK * max(1.0, sum(max(0.0, gut(x)) for x in get)):
                continue
            star = max(give + get, key=lambda x: gut_per_game(players[x]))
            if star in get and not players[star]["ros"]["out"] and looks < STAR_PREMIUM * gut(star):
                continue          # he gives up the best player in the deal: it has to look clearly better
            screened.append((dv, give, get, looks))
        screened.sort(key=lambda s: -s[0])
        if not screened:
            continue
        base_them, base_near = sim(theirs), sim(theirs, near_days)
        rows = []
        for dv, give, get, looks in screened[:TRADE_SCREEN]:
            new_me = after_trade(mine, give, get, players, val, refill)
            gain = sim(new_me) - base_me
            if gain < TRADE_MIN_GAIN:
                continue
            new_them = after_trade(theirs, get, give, players, val, refill)
            near = sim(new_them, near_days) - base_near
            if not (near >= NEED_MIN or (looks >= 0 and near > -NEED_MIN)):
                continue          # neither fixes a hole now nor looks fair without making him worse now
            rows.append({"team": tid, "give": list(give), "get": list(get), "gain": round(gain),
                         "their_gain": round(sim(new_them) - base_them), "their_near": round(near), "their_looks": round(looks),
                         "args": trade_args(players, theirs, give, get, near, calendar),
                         "my_drop": next((x for x in mine if x not in new_me and x not in give), None),
                         "my_add": next((x for x in new_me if x not in mine and x not in get), None)})
        rows.sort(key=lambda r: -r["gain"])
        out += rows[:TRADE_PER_TEAM]
    out.sort(key=lambda r: -r["gain"])
    shown, uses = [], defaultdict(int)
    for r in out:                     # variety: one player of yours in at most TRADE_PER_PLAYER ideas
        if all(uses[x] < TRADE_PER_PLAYER for x in r["give"]):
            shown.append(r)
            for x in r["give"]:
                uses[x] += 1
    weeks_left = len(calendar.weeks) - (calendar.current_week() or 0)
    deadline = league.get("trade_deadline")
    return {"list": shown[:TRADE_SHOW], "weeks_left": weeks_left, "deadline": deadline // 1000 if deadline else None,
            "refill": refill, "base": round(base_me)}

def league_moves(league, players, me, calendar, feed, top=LEAGUE_MOVES_SHOW, judged=LEAGUE_MOVES_JUDGED):
    """The league's trades, waiver claims and pickups (pull.league_moves), judged on today's numbers: for
    each team in a move, what it got and gave, the change in its simulated daily lineups over the rest
    of the season (playoff weeks 1.5x: its roster now against the same roster with the move undone),
    the change in value on the dashboard's numbers and on ESPN's, and when it plays you next. The lineup
    change is simulated for every trade and the latest `judged` other moves. Each player also says where
    he is now: rosters are read fresh from ESPN on every refresh, so a player shown on his new team is
    in every recommendation; one found elsewhere soon after the move is listed in "unmatched"."""
    days = calendar.days_left()
    starting = league["starting"]
    rosters = {int(tid): [e["id"] for e in t["roster"] if e["id"] in players] for tid, t in league["teams"].items()}
    healthy = sorted((espn_per_game(p) for p in free_agents(players, instant_only=True) if not p["ros"]["out"]), reverse=True)
    espn_repl = healthy[min(len(healthy) - 1, REPLACEMENT_FA_RANK - 1)] if healthy else 0.0
    weeks_left = max(1, len(calendar.weeks) - (calendar.current_week() or 0))
    week_now = calendar.current_week() or 0
    val = lambda ids: sum(players[x]["ros"]["value"] for x in ids)
    espn = lambda ids: sum(espn_value(players[x], espn_repl) for x in ids)
    fill = [p["id"] for p in sorted((p for p in free_agents(players, instant_only=True)
                                     if not p["ros"]["out"] and p["ros"]["games"] > 0),
                                    key=lambda p: -p["ros"]["fppg"])][REPLACEMENT_FA_RANK - 1:]   # waiver level

    def sim(ids):
        return project_days(ids, days, players, starting, calendar, samples=TRADE_SAMPLES, weighted=True)[0]

    def even(a, b):
        """Both rosters at the same size, the short one topped up with waiver-level free agents (the
        replacement rank down): a spot a move opens or fills is worth a waiver pickup, not nothing."""
        a, b = list(a), list(b)
        for short, other in ((a, b), (b, a)):
            extra = [x for x in fill if x not in a and x not in b]
            while len(short) < len(other) and extra:
                short.append(extra.pop(0))
        return a, b

    def meets(tid):
        """The next matchup week (1-based) against you, from this week on."""
        return next((m["period"] for m in sorted(league["matchups"], key=lambda m: m["period"])
                     if m["period"] >= week_now + 1 and {m["home"], m["away"]} == {me, tid}), None)

    out, unmatched, others, seen = [], [], 0, set()
    for t in feed[:top]:
        simulate = bool(days) and (t["kind"] == "trade" or others < judged)
        others += t["kind"] != "trade"
        moves = []
        for pid, frm, to in t["moves"]:
            owner = players[pid]["owner"] if pid in players else None
            if t["kind"] == "trade" and to not in rosters:   # the feed left the receiver out: the trade's other side
                to = next((m[1] for m in t["moves"] if m[1] in rosters and m[1] != frm), owner)
            moves.append({"id": pid, "from": frm or 0, "to": to or 0, "now": owner})
            if (to and owner != to and pid in players and pid not in seen     # his latest move only
                    and t["at"] >= calendar.now - LEAGUE_TRADE_RECENT):
                unmatched.append(pid)
            seen.add(pid)
        sides = []
        for tid in sorted({m["to"] for m in moves} | {m["from"] for m in moves}):
            if tid not in rosters:
                continue
            got = [m["id"] for m in moves if m["to"] == tid and m["id"] in players]
            gave = [m["id"] for m in moves if m["from"] == tid and m["id"] in players]
            now = rosters[tid]
            before = [x for x in now if x not in got] + [x for x in gave if x not in now]
            if simulate:
                a, b = even(now, before)
                gain = sim(a) - sim(b)
            else:
                gain = None
            sides.append({"team": tid, "got": got, "gave": gave,
                          "gain": None if gain is None else round(gain),
                          "per_week": None if gain is None else round(gain / weeks_left),
                          "value": round(val(got) - val(gave)), "espn": round(espn(got) - espn(gave)),
                          "meets_me": meets(tid) if tid != me else None})
        out.append({"at": t["at"], "kind": t["kind"], "moves": moves, "sides": sides})
    return {"list": out, "unmatched": unmatched, "weeks_left": weeks_left}


def drop_order(league, players, me):
    active = [players[e["id"]] for e in roster(league, me, include_ir=False) if e["id"] in players]
    return [p["id"] for p in sorted(active, key=lambda p: p["ros"]["value"])]


# ---------- the matchup ----------

def matchup(league, players, me, calendar, ahead=0):
    """This week's matchup (ahead=0): the score so far plus each side's best daily lineups for the days
    left. ahead=1: next week's, projected over all its days from both rosters as they are now. Players in
    IR come back on their projected return, in place of the lowest-valued player (`held`), as in
    `week_outlook`."""
    week = calendar.current_week()
    if week is None:
        return None
    week += ahead
    if week >= len(calendar.weeks):
        return None
    period = week + 1
    m = next((m for m in league["matchups"] if m["period"] == period and me in (m["home"], m["away"])), None)
    if not m:
        return None
    opp = m["away"] if m["home"] == me else m["home"]
    days = ([d for d in calendar.days_left_in_week(week) if d >= calendar.start] if not ahead
            else [calendar.weeks[week][0] + timedelta(days=i) for i in range((calendar.weeks[week][1] - calendar.weeks[week][0]).days + 1)])
    score = {me: m["home_pts"] if m["home"] == me else m["away_pts"],
             opp: m["away_pts"] if m["home"] == me else m["home_pts"]}
    out = {"period": period, "opp": opp, "playoffs": week >= calendar.regular, "ahead": ahead,
           "dates": [str(calendar.weeks[week][0]), str(calendar.weeks[week][1])]}
    for side, tid in (("me", me), ("them", opp)):
        if tid is None:
            continue
        ids, swaps = held(league, players, tid)
        pts, per_day, _ = project_held(ids, swaps, days, players, league["starting"], calendar)
        live = None if ahead else live_today(league, players, tid, calendar)
        if live and per_day and per_day[0][0] == str(calendar.today):   # today's games already under way
            pts += live["left"]
            d0, p0, s0 = per_day[0]
            per_day[0] = (d0, round(p0 + live["left"], 1), round(s0 + live["starts"], 1))
        out[side] = {"team": tid, "score": round(score[tid] or 0.0, 1), "remaining": round(pts, 1),
                     "projected": round((score[tid] or 0.0) + pts, 1),
                     "starts": round(sum(n for _, _, n in per_day), 1), "by_day": per_day, "live": live}
    return out


WEEK_TABLE_WEEKS = 4     # the League tab's week table: this week and the next three


def week_outlook(league, players, calendar, past=None, weeks=WEEK_TABLE_WEEKS):
    """Every team's points and expected starts for this week and the next few, from its roster as it is
    (no moves but activating players in IR on their projected return, in place of the lowest-valued
    player when the roster is full: `held`), each week's best daily lineups as in `matchup`. This week adds the score so
    far (ESPN's live total), anyone still in today's games, and the starters who played on its finished
    days (past: build.past_days). -> {"weeks": [{period, dates}], "teams": {team id: [{period, opp,
    score, points, starts, games}]}}; games = expected games played by the roster, starts = those that
    fit the lineup (this week: plus the starts already made, which count as both)."""
    week = calendar.current_week()
    if week is None:
        return None
    span = [w for w in range(week, min(len(calendar.weeks), week + weeks))]
    out = {"weeks": [{"period": w + 1, "dates": [str(calendar.weeks[w][0]), str(calendar.weeks[w][1])]} for w in span],
           "teams": {}}
    for tid in league["teams"]:
        tid = int(tid)
        ids, swaps = held(league, players, tid)
        rows = []
        for w in span:
            lo, hi = calendar.weeks[w]
            days = calendar.days_left_in_week(w) if w == week else [lo + timedelta(days=i) for i in range((hi - lo).days + 1)]
            pts, per_day, _ = project_held(ids, swaps, days, players, league["starting"], calendar)
            starts = sum(n for _, _, n in per_day)
            on = lambda pid, d: (pid in ids and not any(o == pid and sd <= d for sd, _, o in swaps)) or \
                any(i == pid and sd <= d for sd, i, _ in swaps)
            games = sum(players[pid]["odds"].get(str(d), 0.0) for pid in list(ids) + [s[1] for s in swaps] for d in days
                        if on(pid, d) and (g := calendar.game_on(players[pid]["team"], d)) and g["tip"] > calendar.now)
            m = next((m for m in league["matchups"] if m["period"] == w + 1 and tid in (m["home"], m["away"])), None)
            opp = (m["away"] if m["home"] == tid else m["home"]) if m else None
            score = 0.0
            if w == week and m:
                score = (m["home_pts"] if m["home"] == tid else m["away_pts"]) or 0.0
                live = live_today(league, players, tid, calendar)
                if live:
                    pts += live["left"]
                    starts += live["starts"]
                done = sum(x["played"] for x in (past or {}).get(tid, []))
                starts += done
                games += done + (live["starts"] if live else 0.0)
            rows.append({"period": w + 1, "opp": opp, "score": round(score, 1), "points": round(score + pts, 1),
                         "starts": round(starts, 1), "games": round(games, 1)})
        out["teams"][str(tid)] = rows
    return out


def live_today(league, players, tid, calendar):
    """Today's starters whose games have tipped, as they stand -> {today: points so far, left: points
    still expected from games in progress, starts, expected (what they were projected at tip-off),
    rows: [[pid, slot, points, minutes, state, detail, expected, left]]}, or None before the first tip."""
    rows = []
    for e in roster(league, tid, include_ir=False, today=True):
        p = players.get(e["id"])
        g = p and calendar.game_on(p["team"], calendar.today)
        if not g or g["tip"] > calendar.now or e["slot"] not in league["starting"]:
            continue
        live = p.get("live") or {}
        left, start = locked_left(p, calendar.today)
        out = p["ros"]["out"] or p["status"] in OUT_TAGS
        expected = (0.0 if out and not live.get("min") else NEAR_TERM_PLAY) * game_pts(p, calendar.today)
        rows.append([p["id"], e["slot"], live.get("pts", 0.0), live.get("min"), live.get("state", "post"),
                     live.get("detail"), round(expected, 1), round(left, 1)])
    if not rows:
        return None
    rows.sort(key=lambda r: league["starting"].index(r[1]))
    return {"today": round(sum(r[2] for r in rows), 1), "left": round(sum(r[7] for r in rows), 1),
            "starts": round(sum(locked_left(players[r[0]], calendar.today)[1] for r in rows), 1),
            "expected": round(sum(r[6] for r in rows), 1), "rows": rows}


# Matchup calls. A margin within this share of their projected total is a toss-up. A guess, untested:
# week 1 here was decided by 76 to 212 points on totals of 950 to 1250.
H2H_CLOSE = 0.10
H2H_THREAT_POOL = 8       # free agents tried each day as the opponent's best stream
H2H_MOVES_DAYS = 10       # the opponent's moves shown, days back


def h2h(league, players, me, calendar, match, plan=None, moves=None, txs=()):
    """The head-to-head detail for a matchup from `matchup`. Each side two ways ("views"): its roster as
    it is, and with moves: yours the week plan's (IR activations, stashes, adds), theirs anyone back
    from IR activated plus the best free agent streamed each day an add counts, in place of their
    lowest-valued player, on as many days as they have adds left (the days that gain most). Each view:
    the best lineup for every day left (today's ESPN slots hold for anyone locked), its points and
    expected starts, and who carries it. Also the opponent's recent moves, each side's adds made and
    left this week, their players in doubt, and the calls that follow. Adds `match["h2h"]`."""
    if not match or not match.get("me") or not match.get("them"):
        return match
    starting, opp, ahead = league["starting"], match["opp"], match["ahead"]
    days = [parse_day(d) for d, _, _ in match["me"]["by_day"]]
    first = calendar.first_tip(calendar.today)
    add_days = [d for d in days if d > calendar.today or (d == calendar.today and not (first and calendar.now >= first))]
    pool = [p for p in free_agents(players, instant_only=True) if not p["ros"]["out"]]

    def view(tid, rosters, score, lineups=None):
        """rosters: each day's players (today's: those ESPN has on the team today)."""
        locked = {} if ahead else {e["id"]: e["slot"] for e in roster(league, tid, include_ir=False, today=True)}
        if lineups is None:
            lineups = [day_lineup(r, d, players, starting, calendar, locked if d == calendar.today else {})
                       for d, r in zip(days, rosters)]
        by = defaultdict(lambda: [0.0, 0.0, 0])
        for d, r in zip(days, rosters):
            _, _, bp = project_days(r, [d], players, starting, calendar)
            for pid, (st, pts) in bp.items():
                by[pid][0] += st
                by[pid][1] += pts
                by[pid][2] += 1
        carry = sorted(([pid, round(st, 1), round(pts, 1), g] for pid, (st, pts, g) in by.items()), key=lambda r: -r[2])
        pts = sum(lu["points"] for lu in lineups)
        # a second read: the same expected starts at each player's points a game so far this season
        form = sum(st * (players[pid]["stats"]["season"][2] if (players[pid]["stats"].get("season") or [0])[0]
                         else players[pid]["ros"]["fppg"]) for pid, (st, _, _) in by.items())
        return {"lineups": lineups, "carry": carry, "points": round(pts, 1), "total": round((score or 0.0) + pts, 1),
                "form": round((score or 0.0) + form, 1),
                "starts": round(sum(lu["starts"] for lu in lineups), 1),
                "open": [round(len(starting) - lu["starts"], 1) for lu in lineups]}

    def base(tid):
        ids, swaps = held(league, players, tid)
        today_ids = [e["id"] for e in roster(league, tid, include_ir=False, today=True) if e["id"] in players]
        return ids, today_ids, swaps

    def as_held(ids, today_ids, swaps, skip=()):
        """Each day's roster: players in IR back on their projected return (`held`)."""
        return [held_on(today_ids if d == calendar.today and not ahead else ids, swaps, d, players, skip) for d in days]

    def swap(ids, drop, add):
        return [x for x in ids if x != drop] + ([add] if add else [])

    views, info = {}, {}
    for side, tid in (("me", me), ("them", opp)):
        ids, today_ids, swaps = base(tid)
        as_is = as_held(ids, today_ids, swaps)
        views[side] = {"as_is": view(tid, as_is, match[side]["score"])}
        doubt = []
        for pid in dict.fromkeys(ids + [s[1] for s in swaps]):
            p = players[pid]
            odds = [p["odds"][str(d)] for d, r in zip(days, as_is) if pid in r and str(d) in p["odds"]]
            if odds and (p["status"] != "ACTIVE" or (p.get("inj") or {}).get("status")):   # on the report, not the far-off discount
                doubt.append({"id": pid, "games": len(odds), "odds": round(sum(odds) / len(odds), 2),
                              "at_stake": round((len(odds) - sum(odds)) * p["ros"]["fppg"], 1)})
        doubt.sort(key=lambda r: -r["at_stake"])
        info[side] = {"doubt": doubt, "adds": (league["teams"][str(tid)].get("adds") or {}).get(str(match["period"]), 0),
                      "left": adds_left(league, calendar, tid, match["period"] - 1),
                      "ids": ids, "today": today_ids, "swaps": swaps, "as_is": as_is}

    # yours with the week plan, when it covers this matchup
    planned = None
    if plan and (plan.get("moves") or plan.get("activate")) and bool(plan.get("next_week")) == bool(ahead) \
            and [lu["date"] for lu in plan["lineups"]] == [str(d) for d in days]:
        ids, today_ids = info["me"]["ids"], info["me"]["today"]
        rosters = []
        for d in days:
            for a in plan.get("activate", []):
                if a["day"] == str(d):
                    ids, today_ids = swap(ids, a["drop"], a["id"]), swap(today_ids, a["drop"], a["id"])
            for m in plan["moves"]:
                if m["day"] == str(d):   # a stash goes to IR, out of the lineup
                    ids = swap(ids, m["drop"], m["id"] if m["kind"] == "add" else None)
            rosters.append(today_ids if d == calendar.today else ids)
        # the plan only activates players already back; anyone returning later comes in on his day
        skip = {a["id"] for a in plan.get("activate", [])}
        later = [held_on(r, info["me"]["swaps"], d, players, skip) for d, r in zip(days, rosters)]
        lineups = plan["lineups"]
        if later != rosters:
            rosters, lineups = later, None
        views["me"]["moves"] = view(me, rosters, match["me"]["score"], lineups)
        if lineups is None:
            for lu, pl in zip(views["me"]["moves"]["lineups"], plan["lineups"]):
                lu["moves"] = pl.get("moves", [])
        views["me"]["moves"]["activate"] = plan.get("activate", [])
        planned = views["me"]["moves"]["total"]
    elif ahead and plan and (plan.get("moves") or plan.get("activate")) and not plan.get("next_week"):
        ids = info["me"]["ids"]       # next week: your roster once this week's planned moves are made
        for a in plan.get("activate", []):
            ids = swap(ids, a["drop"], a["id"])
        for m in plan["moves"]:
            ids = swap(ids, m["drop"], m["id"] if m["kind"] == "add" else None)
        skip = {a["id"] for a in plan.get("activate", [])}
        views["me"]["moves"] = view(me, [held_on(ids, info["me"]["swaps"], d, players, skip) for d in days], match["me"]["score"])
        views["me"]["moves"]["activate"] = plan.get("activate", [])
        views["me"]["moves"]["carried"] = True
        planned = views["me"]["moves"]["total"]

    # theirs: anyone in IR back on his projected return (`held`), then the best free agent each day an
    # add counts, in place of their lowest-valued droppable player, on that day's simulated lineup, on
    # as many days as they have adds left this week (the days that gain most). A second stream the same
    # day is not counted.
    held_days = info["them"]["as_is"]
    act = [{"id": pid, "drop": out, "day": str(d)} for d, pid, out in info["them"]["swaps"] if d <= days[-1]] if days else []
    drop = weakest(players, [{"id": x} for x in held_days[-1]]) if held_days else None
    tops = {}
    for d, here in zip(days, held_days):
        if d not in add_days:
            continue
        cands = lambda r: [(x, players[x]["odds"].get(str(d), 0.0), game_pts(players[x], d), players[x]["slots"])
                           for x in r if players[x]["odds"].get(str(d), 0.0) > 0 and calendar.game_on(players[x]["team"], d)]
        base_pts, _ = lineup_day(cands(here), starting, str(d))
        best = sorted((p for p in pool if p["odds"].get(str(d))), key=lambda p: -p["odds"][str(d)] * game_pts(p, d))[:H2H_THREAT_POOL]
        top = (None, 0.0)
        for p in best:
            pts, _ = lineup_day(cands(swap(here, drop, p["id"])), starting, str(d))
            if pts - base_pts > top[1]:
                top = (p["id"], pts - base_pts)
        tops[d] = top
    if info["them"]["left"] is not None:
        spend = set(sorted((d for d in tops if tops[d][0]), key=lambda d: -tops[d][1])[:info["them"]["left"]])
        tops = {d: (t if d in spend else (None, 0.0)) for d, t in tops.items()}
    threat, rosters = [], []
    for d, here in zip(days, held_days):
        top = tops.get(d)
        if top is not None:
            threat.append([str(d), top[0], round(top[1], 1)])
        rosters.append(swap(here, drop, top[0]) if top and top[0] else here)
    views["them"]["moves"] = view(opp, rosters, match["them"]["score"])
    views["them"]["moves"]["activate"] = act
    views["them"]["moves"]["streams"] = {t[0]: {"id": t[1], "drop": drop, "gain": t[2]} for t in threat if t[1]}

    # their moves: the league feed (judged) and anything newer in the transactions
    since = calendar.now - H2H_MOVES_DAYS * 86400
    feed = []
    for mv in (moves or {}).get("list", []):
        side = next((s for s in mv["sides"] if s["team"] == opp), None)
        if side and mv["at"] >= since:
            feed.append({"at": mv["at"], "kind": mv["kind"], "got": side["got"], "gave": side["gave"],
                         "gain": side["gain"], "per_week": side["per_week"], "value": side["value"]})
    seen = {(f["at"], tuple(f["got"])) for f in feed}
    for t in txs:
        if t["team"] == opp and t["at"] >= since and (t["at"], tuple(t["adds"])) not in seen and (t["adds"] or t["drops"]):
            feed.append({"at": t["at"], "kind": (t["type"] or "").lower(), "got": t["adds"], "gave": t["drops"],
                         "gain": None, "per_week": None, "value": None})
    feed.sort(key=lambda f: -f["at"])

    reach = round(views["them"]["moves"]["total"] - views["them"]["as_is"]["total"], 1)
    h = {"views": views, "doubt": {s: info[s]["doubt"] for s in info}, "adds": {s: info[s]["adds"] for s in info},
         "left": {s: info[s]["left"] for s in info},
         "threat": threat, "reach": reach, "their_moves": feed, "planned": planned}
    h["calls"] = h2h_calls(players, match, h, calendar, views["me"]["as_is"]["total"], views["them"]["as_is"]["total"],
                           planned, plan if planned is not None and not views["me"]["moves"].get("carried") else None)
    match["h2h"] = h
    return match


def h2h_calls(players, match, h, calendar, me_pts, them_pts, planned, plan=None):
    """The calls a matchup suggests, each with an urgency (URGENCY), a deadline when there is one and
    the reason. Judgment on top of the numbers: the toss-up band (H2H_CLOSE) is a guess."""
    calls = []
    margin = (planned if planned is not None else me_pts) - them_pts
    band = H2H_CLOSE * max(them_pts, 1.0)
    reach = h["reach"]
    what = "with your suggested moves" if planned is not None else "as the rosters stand"
    days_word = "next week" if match["ahead"] else "this week"
    if margin > band + reach:
        calls.append({"urgency": "optional", "title": "Comfortable: protect the season, not this week",
                      "why": "You lead by %d %s, more than the toss-up band (%d) plus all they could stream (%d). "
                             "Skip adds that cost rest-of-season value just for %s's games." % (margin, what, band, reach, days_word)})
    elif margin < -(band + reach):
        calls.append({"urgency": "optional", "title": "Long shot: chase upside, not floor",
                      "why": "You trail by %d %s, beyond the toss-up band (%d). Safe streams won't close it; "
                             "upside adds (the hunches) might, and they hold value if they hit." % (-margin, what, band)})
    else:
        calls.append({"urgency": "soon", "title": "Toss-up: every start counts %s" % days_word,
                      "why": "The margin %s is %+d, inside the toss-up band (±%d) once their streaming (up to %d) is counted. "
                             "Make each planned add before its tip-off and recheck injury news before each lock." % (what, margin, band, reach)})
    # the same rosters at this season's points a game so far: a slow start the projections still discount
    mine_v = h["views"]["me"].get("moves") or h["views"]["me"]["as_is"]
    form = mine_v["form"] - h["views"]["them"]["as_is"]["form"]
    if form < -band and calls[0]["title"].split(":")[0] != "Long shot":
        costly = [m for m in (plan or {}).get("moves", []) if m["kind"] == "add" and m.get("ros_cost", 0) > -1]
        calls[0] = {"urgency": "optional", "title": "Underdog on current form: don't spend season value on this week",
                    "why": "The projections call it %+d, but at this season's points a game so far it is %+d (you %d, them %d). "
                           "That is 2-3 games a player, noisy, yet it is how this week has looked. Make the moves that hold value over the season%s." % (
                               margin, form, mine_v["form"], h["views"]["them"]["as_is"]["form"],
                               "; skip %s, which only gains this week" % ", ".join("%s %s" % (parse_day(m["day"]).strftime("%a"), name(players, m["id"])) for m in costly) if costly else "")}
    # a planned add who is also their best stream: free agents go to whoever adds first
    theirs = {t[1]: t[0] for t in h["threat"] if t[1] and t[2] >= 5}
    for m in (plan or {}).get("moves", []):
        if m["kind"] == "add" and m["id"] in theirs:
            calls.append({"urgency": "now" if m["by"] and m["by"] - calendar.now <= 86400 else "soon", "by": m["by"],
                          "title": "Race: %s is their best stream too" % name(players, m["id"]),
                          "why": "Your plan adds him for %s; he is also the most they could gain on %s. A free agent goes to whoever adds first, and taking him also keeps him off their lineup." % (
                              parse_day(m["day"]).strftime("%a"), parse_day(theirs[m["id"]]).strftime("%a"))})
            if not match.get("ahead") and (m.get("when") or {}).get("wait"):
                race_first(m, calendar)    # no waiting on news for him (the to-dos are built after this)
    # thin days: where your lineup has the most empty starts compared with theirs
    mine = h["views"]["me"].get("moves") or h["views"]["me"]["as_is"]
    gaps = [(d["date"], mine["open"][i], h["views"]["them"]["as_is"]["open"][i]) for i, d in enumerate(mine["lineups"])]
    thin = [g for g in gaps if g[1] - g[2] >= 2]
    if thin:
        lab = ", ".join("%s (%.0f empty vs %.0f)" % (parse_day(d).strftime("%a"), a, b) for d, a, b in thin)
        calls.append({"urgency": "fyi", "title": "Your thin days: %s" % lab,
                      "why": "Expected empty starting slots, you vs them. A streamer with a game on those days fills a start they already have; the week plan aims its adds at them."})
    crunch = [(d["date"], d["crunch"]) for d in mine["lineups"] if d["crunch"] >= 10]
    if crunch:
        calls.append({"urgency": "fyi", "title": "Benched points: %s" % ", ".join("%s %.0f" % (parse_day(d).strftime("%a"), c) for d, c in crunch),
                      "why": "More of your players play those days than you have slots. Don't add anyone who only plays then."})
    if reach >= 10 and h["threat"]:
        best = max(h["threat"], key=lambda t: t[2])
        act = h["views"]["them"].get("moves", {}).get("activate") or []
        calls.append({"urgency": "fyi", "title": "Their reach with moves: up to +%d" % reach,
                      "why": "%sIf they spend %s on the best free agent of the day, on the days that gain most (%d made this week). Their best day: %s, %s (+%d)." % (
                          "".join("%s comes back from their IR %s (counted either way). " % (name(players, x["id"]), parse_day(x["day"]).strftime("%a") if x.get("day") else "") for x in act),
                          "every day an add still counts" if (h.get("left") or {}).get("them") is None
                          else "the %s they have left" % plural(h["left"]["them"], "add"),
                          h["adds"]["them"], parse_day(best[0]).strftime("%a"), name(players, best[1]) if best[1] else "nobody", best[2])})
    for r in h["doubt"]["them"][:2]:
        if r["at_stake"] >= 10:
            calls.append({"urgency": "fyi", "title": "Watch %s (theirs): %d game%s at %d%%" % (
                              name(players, r["id"]), r["games"], "" if r["games"] == 1 else "s", round(100 * r["odds"])),
                          "why": "If he sits every game, about %d expected points come off their total; if he plays them all, about %d more go on." % (
                              r["games"] * r["odds"] * players[r["id"]]["ros"]["fppg"], r["at_stake"])})
    # today, live: the score against what the lineups were projected at tip-off, and what is still in
    # play; added last but shown first (the calls above read and replace calls[0])
    lm, lt = (match.get("me") or {}).get("live"), (match.get("them") or {}).get("live")
    if lm and lt:
        def swing(L):
            rows = sorted((r for r in L["rows"] if r[4] == "post" and r[6]), key=lambda r: r[2] - r[6])
            out = []
            if rows and rows[0][2] - rows[0][6] <= -8:
                out.append("%s %d (projected %d)" % (name(players, rows[0][0]), rows[0][2], rows[0][6]))
            if rows and rows[-1][2] - rows[-1][6] >= 8:
                out.append("%s %d (projected %d)" % (name(players, rows[-1][0]), rows[-1][2], rows[-1][6]))
            return "; ".join(out)

        def in_play(L):
            rows = [r for r in L["rows"] if r[4] != "post"]
            return ", ".join("%s %d, about %d to come" % (name(players, r[0]), r[2], r[7]) for r in rows) or "nobody"
        lead = (match["me"]["score"] or 0) - (match["them"]["score"] or 0)
        done = all(r[4] == "post" for r in lm["rows"] + lt["rows"])
        calls.insert(0, {"urgency": "fyi", "title": "Live: %s %d%s" % ("up" if lead >= 0 else "down", abs(lead),
                                                                        ", today's games done" if done else ""),
                         "why": "Today you have %d from your starters (projected %d at tip-off), they have %d (projected %d). %s%s"
                                "Still playing: you %s; them %s." % (
                                    lm["today"], lm["expected"], lt["today"], lt["expected"],
                                    "Yours: %s. " % swing(lm) if swing(lm) else "", "Theirs: %s. " % swing(lt) if swing(lt) else "",
                                    in_play(lm), in_play(lt))})
    return calls


# ---------- league-wide injuries ----------

def injury_board(league, players, me, opp, calendar, beneficiaries=3):
    """Every injured player anyone holds or might add, and for longer absences the free agents on
    his NBA team at his positions, who stand to get his minutes."""
    rows = []
    for p in players.values():
        if p["status"] == "ACTIVE" and not (p.get("inj") and p["inj"].get("status") == "Out"):
            continue
        if p["owner"] == 0 and p["ros"]["value"] <= 0 and (p.get("own") or 0) < 3:
            continue
        row = {"id": p["id"], "who": "mine" if p["owner"] == me else "opp" if p["owner"] == opp
               else "fa" if p["owner"] == 0 else "league"}
        back = p["ros"]["back"]
        if p["ros"]["out"] and back and (calendar.today + timedelta(days=7)) <= parse_day(back):
            pos = set(p["pos"])
            mates = [q for q in free_agents(players) if q["team"] == p["team"] and q["id"] != p["id"]
                     and pos & set(q["pos"]) and not q["ros"]["out"]]
            mates.sort(key=lambda q: -q["ros"]["value"])
            row["beneficiaries"] = [q["id"] for q in mates[:beneficiaries]]
        rows.append(row)
    order = {"mine": 0, "opp": 1, "fa": 2, "league": 3}
    rows.sort(key=lambda r: (order[r["who"]], -players[r["id"]]["ros"]["value"]))
    return rows


# ---------- the action list ----------

def actions(league, players, me, calendar, ir, lineup, ups, stash_list, stream_list, waivers, plan=None, trades=None):
    """The few things worth doing, each with how urgent it is (URGENCY) and, when there is one, the
    deadline ("by", epoch seconds): most urgent first, then the nearest deadline. With a week plan,
    its next add is the stream to-do."""
    acts = list(ir)
    # the plan says when to activate a player back from IR: the day he is needed, not before
    for a in (plan or {}).get("activate", []):
        act = next((x for x in acts if x["kind"] == "ir_blocked" and x["player"] == a["id"]), None)
        if act and not a["day"]:
            act.update(urgency="optional", by=None,
                       why="The week plan leaves him in IR this week: activating him would cost a streaming "
                           "spot more than the adds it would allow. ESPN blocks every add and claim until he is out of IR.")
        elif act and a["day"] and parse_day(a["day"]) > calendar.today:
            day = parse_day(a["day"])
            plays = a["drop"] and [d for d in week_days(calendar) if d < day and str(d) in players[a["drop"]]["odds"]]
            act.update(urgency="soon", by=a["by"],
                       why="Every add and claim is blocked until he is out of IR, but nothing in the plan needs an add sooner. "
                           "The week scores best activating him %sbefore %s%s." % (
                               "after %s's %s game and " % (name(players, a["drop"]), plays[-1].strftime("%A")) if plays else "",
                               clock(a["by"]) if a["by"] else day.strftime("%a"),
                               "; until then %s keeps playing for you" % name(players, a["drop"]) if plays else ""))
    if lineup.get("state") == "season":
        tip = {r["id"]: r["tip"] for r in lineup["rows"] if r["tip"] and not r["locked"]}
        for w in lineup["warnings"]:
            acts.append({"kind": "lineup_warning", "urgency": "now", "by": tip.get(w["player"]),
                         "player": w["player"], "title": w["text"]})
        if lineup["start"]:
            moved = [tip[i] for i in lineup["start"] + lineup["sit"] if i in tip]
            acts.append({"kind": "lineup", "urgency": "now", "by": min(moved) if moved else None,
                         "title": "Fix today's lineup (+%.1f expected points)" % lineup["gain"],
                         "start": lineup["start"], "sit": lineup["sit"],
                         "why": "Each player locks at his game's tip-off."})
    if waivers.get("all_on_waivers"):
        acts.append({"kind": "waivers", "urgency": "fyi",
                     "title": "Every free agent is on waivers until %s" % waivers["clears_label"],
                     "detail": "Claims process then in waiver order; you are #%s of %d." % (waivers["my_rank"], league["size"])})
    if plan is not None:
        if any(x["kind"] == "add" for x in plan["moves"]):
            acts.append(plan_action(league, players, plan, calendar))
    elif stream_list["list"] and stream_list["list"][0].get("ok"):
        acts.append(stream_action(league, players, stream_list, calendar))
    if ups["list"] and ups["list"][0]["gain"] >= 25:
        acts.append(upgrade_action(players, ups, waivers))
    if stash_list["free_ir"] > 0 and stash_list["list"]:
        st = stash_action(league, players, me, stash_list, waivers, calendar)
        planned = next((m for m in (plan or {}).get("moves", []) if m["kind"] == "stash" and m["id"] == st["player"]), None)
        if planned and planned["by"]:
            if not st["by"] or planned["by"] < st["by"]:
                st["by"] = planned["by"]
            st["why"] += (" The week plan makes it %s, before that day's first tip-off; it uses one of the week's adds."
                          % parse_day(planned["day"]).strftime("%A"))
        acts.append(st)
    if trades and trades["list"] and trades["list"][0]["gain"] >= TRADE_ACTION_GAIN:
        acts.append(trade_action(league, players, trades))
    order = {u: i for i, u in enumerate(URGENCY)}
    acts.sort(key=lambda a: (order[a["urgency"]], a.get("by") or float("inf")))
    return acts


def _claim(p):
    """The waiver deadline if he can only be claimed, else None (he can be added outright)."""
    return p.get("waiver_until") if p["fa"] == "WAIVERS" else None


def _ahead(waivers):
    return max(0, (waivers.get("my_rank") or 1) - 1)


def season_note(players, m):
    """A stream's season-long side, shown but not counted (the spot streams)."""
    if m["drop"] is None or abs(m.get("season", 0.0)) < 1:
        return ""
    return " Over the season he is worth %.0f %s than %s (shown, not counted: the spot streams)." % (
        abs(m["season"]), "more" if m["season"] > 0 else "less", name(players, m["drop"]))


def pool_note(left, same_day=1, next_week=False):
    """What an add costs from the week's pool (adds_left: before the add; None, no limit)."""
    if left is None:
        return ""
    both = " The plan makes %d adds that day: an add to spare, after keeping one for each later day." % same_day if same_day > 1 else ""
    return " Uses 1 of your %d adds left %s week (any day, several a day if you like).%s" % (
        left, "next" if next_week else "this", both)


def add_urgency(start, by, calendar):
    """An add's urgency: now once its window is open (add_timing's "from") and its deadline is within a day."""
    return "now" if (not start or start <= calendar.now) and by and by - calendar.now <= 86400 else "soon"


def lines_note(players, pid, days):
    """DraftKings' number for his first game on `days` (YYYY-MM-DD) with a line, beside the HQ's own."""
    p = players.get(pid) or {}
    day = next((d for d in days if (p.get("lines") or {}).get(d)), None)
    if not day:
        return ""
    x = p["lines"][day]
    return " DraftKings' lines put his %s game at %.1f points (the HQ's own number %.1f)." % (
        parse_day(day).strftime("%a"), x["fp"], x["hq"])


def stream_action(league, players, stream_list, calendar):
    s = stream_list["list"][0]
    w = stream_list.get("when") or {}
    first = calendar.first_tip(parse_day(stream_list["days"][0]))
    why = w.get("why") or "Adds lock at the day's first tip-off%s, and the gain shrinks with each day you wait." % (
        " (%s)" % clock(first) if first else "")
    why += pool_note(stream_list.get("left"), next_week=parse_day(stream_list["days"][0]) > max(week_days(calendar), default=calendar.today))
    return {"kind": "stream", "urgency": add_urgency(w.get("from"), first, calendar), "from": w.get("from"), "by": first,
            "player": s["id"], "drop": s["drop"],
            "title": "Stream %s for %s (+%.0f points this week)" % (name(players, s["id"]), name(players, s["drop"]), s["gain"]),
            "detail": "%s left this week." % plural(s["games"], "game")
                      + (" Costs %.0f of rest-of-season value." % s["ros_cost"] if s["ros_cost"] >= 1 else "")
                      + season_note(players, s) + lines_note(players, s["id"], stream_list["days"]),
            "why": why}


def plan_action(league, players, plan, calendar):
    """The week plan's next add as a to-do; any later ones are listed in its detail."""
    adds = [x for x in plan["moves"] if x["kind"] == "add"]
    m, later = adds[0], adds[1:]
    day = parse_day(m["day"])
    first = m["by"]
    w = m.get("when") or {}
    why = w.get("why") or ("An add counts from the next day's first tip-off%s; after that it counts a day later and gains less. "
                           "When to make it (right after the day before's first tip-off, or in the hour before its own) "
                           "is set the day before, once that day's injury news is in." % (" (%s)" % clock(first) if first else ""))
    why += pool_note((plan.get("adds") or {}).get("left"), sum(x["day"] == m["day"] for x in adds), bool(plan.get("next_week")))
    first_up = "".join("First activate %s from IR%s: ESPN blocks the add until then. " % (
        name(players, a["id"]), " (drop %s)" % name(players, a["drop"]) if a["drop"] else "") for a in plan.get("activate", []))
    held_to = m.get("until") and m["until"] < plan["days"][-1]
    detail = first_up + "%s %s%s." % ("%+.0f points" % m["gain"],
        "while he holds the spot, through %s; then the plan streams it again" % parse_day(m["until"]).strftime("%A")
        if held_to else "over the rest of the week's lineups",
        " (%s expected to start)" % n1(m["starts"]) if m["games"] else "")
    if m["drop"] is None:
        detail += " It fills an open roster spot, so nothing is dropped."
    elif m["spot"]:
        detail += " %s holds %s." % (name(players, m["drop"]), "one of your streaming spots" if STREAM_SPOTS > 1 else "your streaming spot")
    if m["ros_cost"] >= 1:
        detail += " Costs %.0f of rest-of-season value." % m["ros_cost"]
    elif m["ros_cost"] <= -1:
        detail += " Credited %.0f for being worth more over the season." % -m["ros_cost"]
    detail += season_note(players, m) + lines_note(players, m["id"], [m["day"]])
    if later:
        detail += " Then: " + "; ".join("%s add %s for %s" % (parse_day(x["day"]).strftime("%a"), name(players, x["id"]),
                                                             name(players, x["drop"]) if x["drop"] else "the open spot")
                                        for x in later) + "."
    when = "today" if day == calendar.today else day.strftime("%a %b %-d")
    swap = "%s %s" % (name(players, m["id"]), "for %s" % name(players, m["drop"]) if m["drop"] else "into the open spot")
    start = w.get("from")
    if w.get("wait"):
        title = "Wait for %s's injury news, then add %s (%+.0f this week)" % (day.strftime("%a"), swap, m["gain"])
    elif start and start > calendar.now:
        title = "Add %s after %s's first tip-off, counting from %s (%+.0f this week)" % (
            swap, (day - timedelta(days=1)).strftime("%a"), when, m["gain"])
    else:
        title = "Add %s, counting from %s (%+.0f this week)" % (swap, when, m["gain"])
    return {"kind": "stream", "urgency": add_urgency(start, first, calendar), "from": start, "by": first,
            "player": m["id"], "drop": m["drop"], "title": title, "detail": detail, "why": why}


def trade_action(league, players, trades):
    t = trades["list"][0]
    other = league["teams"][str(t["team"])]
    weeks = max(1, trades["weeks_left"])
    names = lambda ids: " + ".join(name(players, x) for x in ids)
    deadline = (" The trade deadline is %s." % clock(trades["deadline"])) if trades.get("deadline") else ""
    return {"kind": "trade", "urgency": "optional", "by": None, "give": t["give"], "get": t["get"], "title": "Trade idea with %s: %s for %s (+%.0f season points)" % (
                other["abbrev"], names(t["give"]), names(t["get"]), t["gain"]),
            "detail": "About %+.0f points a week for you over the %s left. The pitch: %s" % (
                t["gain"] / weeks, plural(weeks, "week"), " ".join(a["text"] for a in t["args"])),
            "why": "No one is racing you for a trade, but every week you wait is a week of the gain gone.%s" % deadline}


def n1(x):
    return "%.1f" % x


def upgrade_action(players, ups, waivers):
    u = ups["list"][0]
    p = players[u["id"]]
    claim, hot = _claim(p), p["own_chg"] >= HOT_ADDS
    why = []
    if hot:
        why.append("He is being added fast across ESPN (%+.1f%% owned today) and will not last." % p["own_chg"])
    if claim:
        why.append("Claims process %s; %s claim before you." % (clock(claim), plural(_ahead(waivers), "team")))
    elif not hot:
        why.append("First come, first served, but no rush elsewhere (%+.1f%% owned today)." % p["own_chg"])
    if ups.get("open"):
        return {"kind": "upgrade", "urgency": "now" if hot else "soon", "by": claim, "player": u["id"], "drop": None,
                "title": "Upgrade: add %s into your open spot (+%.0f upside value)" % (p["name"], u["gain"]),
                "detail": "No drop needed. %s then becomes your streaming spot, so the gain is counted over him." % name(players, ups["drop"]),
                "why": " ".join(why)}
    return {"kind": "upgrade", "urgency": "now" if hot else "soon", "by": claim, "player": u["id"], "drop": ups["drop"],
            "title": "Upgrade: %s over %s (+%.0f upside value)" % (p["name"], name(players, ups["drop"]), u["gain"]),
            "why": " ".join(why)}


def stash_action(league, players, me, stash_list, waivers, calendar):
    """The best stash as a to-do. Holding him costs nothing while he is Out; the add needs a free
    roster spot, so with a full roster the streaming spot is dropped for him (a day of streaming
    lost) or, failing that, your weakest player (his value lost, less the best free agent's).
    Urgency: a claim has a deadline, and a player many ESPN leagues roster will interest this one
    too; filling your last IR slot is never more than optional unless he is worth twice the bar."""
    st = stash_list["list"][0]
    p = players[st["id"]]
    drop, refill, n = stash_list["drop"], stash_list.get("refill"), stash_list["free_ir"]
    value, claim = p["ros"]["value"], _claim(p)
    swap = 0.0
    if drop and not stash_list.get("drop_is_spot"):
        swap = max(0.0, players[drop]["ros"]["value"] - (players[refill]["ros"]["value"] if refill else 0.0))
    net = value - swap
    interest = p["own"] >= INTEREST_OWNED or p["own_chg"] >= INTEREST_ADDS
    bar = STASH_SOON_VALUE * (2 if n == 1 else 1)
    soon = net >= bar and (bool(claim and claim - calendar.now <= 2 * 86400) or interest)

    why = []
    if claim:
        why.append("Claims process %s, and %s claim before you; after that he is first come, first served."
                   % (clock(claim), plural(_ahead(waivers), "team")))
    why.append("%.0f%% owned across ESPN (%+.1f today)." % (p["own"], p["own_chg"]))
    if not soon:
        why.append("A modest gain, so no rush." if net < STASH_SOON_VALUE
                   else "It would fill your last IR slot, so only if you are sure." if n == 1
                   else "Few leagues want him, so he should still be there.")

    mine = [players[e["id"]] for e in roster(league, me) if e["id"] in players and e["id"] != p["id"]]
    like = min(mine, key=lambda q: abs(q["ros"]["value"] - value)) if mine else None
    back = parse_day(st["back"]).strftime("%b %-d") if st["back"] else "?"
    detail = ("Worth about %.0f over a waiver pickup once he is back%s; that already allows for a late return. "
              "He costs nothing while he sits in IR (%s free)." % (
                  value, " (close to %s's value to you)" % like["name"] if like else "", plural(n, "slot")))
    dname = name(players, drop) if drop else None
    if stash_list.get("open"):
        detail += " You have an open roster spot, so the add needs no drop."
    elif stash_list.get("drop_is_spot"):
        detail += (" ESPN needs a free roster spot for the add, so %s goes; he holds %s, which is "
                   "free again once the stash is in IR, so it costs a day of streaming." % (
                       dname, "one of your streaming spots" if STREAM_SPOTS > 1 else "your streaming spot"))
    elif drop:
        detail += " ESPN needs a free roster spot for the add, so %s goes: a gain of about +%.0f after losing him." % (dname, net)

    steps = []
    if net <= 0:
        steps.append("Not worth it: dropping %s for him costs more than he adds." % dname)
    elif claim:
        steps.append("Claim him before %s%s; the drop only happens if you win the claim." % (
            clock(claim), ", dropping %s" % dname if drop else ""))
    else:
        steps.append("Add him%s." % (", dropping %s" % dname if drop else " into your open roster spot"))
    steps.append("Once he is yours, move him to IR.")
    week = calendar.current_week() if week_limited(league) else None
    left = adds_left(league, calendar, me, week) if week is not None else None
    if left is not None:
        steps.append("He uses one of the week's adds (%d left)." % left)
    if net > 0:
        steps.append("The day after, stream the open spot again (the Week tab has the pick).")
    if n == 1:
        steps.append("This uses your last IR slot, leaving none for your own injuries.")
    return {"kind": "stash", "urgency": "soon" if soon else "optional", "by": claim if soon else None,
            "player": p["id"], "drop": drop, "title": "IR stash: %s (back %s)" % (p["name"], back),
            "detail": detail, "why": " ".join(why), "steps": steps, "net": round(net, 1)}


# ---------- how your players compare with their projections ----------

def team_games_played(calendar, team):
    return sum(1 for g in calendar.by_team.get(team, []) if g["date"] >= calendar.start and g["tip"] <= calendar.now)


def team_report(league, players, me, priors, calendar):
    """Your players against their preseason projections: this season's points per game and
    minutes next to the draft board's (the prior the values start from) and ESPN's, how far the
    model has moved toward the actual average, and flags when the gap is more than noise."""
    board = priors.get("players") or {}
    rows = []
    for e in roster(league, me):
        p = players.get(e["id"])
        if not p:
            continue
        b = board.get(str(p["id"])) or {}
        espn_proj = p["stats"].get("proj") or [None, None, None]
        season = p["stats"].get("season")
        gp = season[0] if season else 0
        row = {"id": p["id"], "slot": e["slot"], "gp": gp, "team_gp": team_games_played(calendar, p["team"]),
               "fppg": season[2] if gp else None, "mpg": season[1] if gp else None,
               "proj": p["ros"]["prior"], "proj_from": p["ros"]["prior_from"],
               "proj_mpg": b.get("mpg") or espn_proj[1], "espn": b.get("espn_fppg") or espn_proj[2],
               "now": p["ros"]["fppg"], "moved": round(1 - p["ros"]["prior_weight"], 2) if gp else 0.0,
               "gap": None, "flags": []}
        if gp:
            row["gap"] = round(row["fppg"] - row["proj"], 1)
            if gp >= HOT_GAMES and abs(row["gap"]) >= HOT_SHARE * row["proj"]:
                row["flags"].append("hot" if row["gap"] > 0 else "cold")
            if row["proj_mpg"] and gp >= ROLE_GAMES and abs(row["mpg"] - row["proj_mpg"]) >= ROLE_MINUTES:
                row["flags"].append("min_up" if row["mpg"] > row["proj_mpg"] else "min_down")
        rows.append(row)
    rows.sort(key=lambda r: -r["now"])

    played = [r for r in rows if r["gp"]]
    games = sum(r["gp"] for r in played)
    team = {"games": games, "team_games": sum(r["team_gp"] for r in rows)}
    if games:
        team["points"] = round(sum(r["gp"] * r["fppg"] for r in played))
        team["projected"] = round(sum(r["gp"] * r["proj"] for r in played))
        team["mpg"] = round(sum(r["gp"] * r["mpg"] for r in played) / games, 1)
        timed = [r for r in played if r["proj_mpg"]]
        if timed:
            team["proj_mpg"] = round(sum(r["gp"] * r["proj_mpg"] for r in timed) / sum(r["gp"] for r in timed), 1)
    return {"rows": rows, "team": team, "league": projection_check(players, board)}


def projection_check(players, board):
    """Which preseason projection is tracking better, over every rostered player the draft board
    valued who has played: the games-weighted average miss per game, and the average of actual
    minus projected (positive: players are beating it)."""
    n = games = 0
    miss = {"board": 0.0, "espn": 0.0}
    bias = {"board": 0.0, "espn": 0.0}
    for p in players.values():
        b = board.get(str(p["id"]))
        season = p["stats"].get("season")
        if not p["owner"] or not b or not b.get("espn_fppg") or not season or not season[0]:
            continue
        gp, actual = season[0], season[2]
        n, games = n + 1, games + gp
        for k, proj in (("board", b["fppg"]), ("espn", b["espn_fppg"])):
            miss[k] += gp * abs(actual - proj)
            bias[k] += gp * (actual - proj)
    out = {"players": n, "games": games}
    if games:
        for k in miss:
            out[k + "_miss"] = round(miss[k] / games, 1)
            out[k + "_bias"] = round(bias[k] / games, 1)
    return out
