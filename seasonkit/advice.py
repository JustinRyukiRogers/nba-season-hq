"""What to do with the roster: IR moves, today's lineup, pickups, stashes and streams, how urgent
each one is, and how your players are doing against their projections.

Everything here reads the normalized league and the valued players from build.py and returns
plain data for the page. Nothing writes to ESPN.
"""
import math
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
UPGRADE_SPOTS = 2         # a season-long add is measured against your weakest player outside both streaming spots
STREAM_DEFER = True       # no add that loses points over the rest of the week, however much season it adds
STREAM_MIN_GAIN = 5.0     # points before a streaming-spot add is worth the move
SPOT_VALUE_SHARE = 0.0    # share of the rest-of-season value change that counts when the spot turns over
STREAM_MAX_SEASON_LOSS = 100.0  # a player worth more than this over the rest of the season (~2 points a game) is never
                          # streamed, or dropped for an IR return or a stash. Until 2026-12-21 the cap (30) was on the
                          # loss against each pickup, so two adds could give up twice it (Reed, 125, for Johnson, 72,
                          # then Johnson for nobody much). plan_replay.py, weeks 2-9: this rule +6.2 a team-week over
                          # the old engine (se 5.2), the loss rule at 60 +6.3 (se 6.9) at slightly more season cost,
                          # a flat 60 -2.1 (se 8.7).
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

# When to make a stream (the user, 2026-12-01): right after the previous game day's first tip-off, when the
# add already counts from the stream's day and the player dropped keeps that night's game, or in the hour
# before the stream's day's first tip-off, once its injury news is in. The rule and its test: add_timing.
# The fill-in numbers come from the 2026-11-17 test (a bench player's first game with a starter newly out).
WAIT_MINUTES = 26.0        # a player in doubt who plays this much is a starter: his minutes go to someone
WAIT_ODDS = (0.15, 0.85)   # chance of playing that day that counts as in doubt (day-to-day 0.6, Questionable 0.5, back from Out ~0.7)
WAIT_TIP_GAP = 90 * 60     # ...when his game tips within this of the day's first tip: later calls often come after adds lock (assumed)
WAIT_LEAD = 3600           # the late window opens this long before the day's first tip-off
FILL_IN_MINUTES = 10.0     # a free agent at his position playing this much would take his minutes (the test's bench: 10-22)
FILL_IN_BUMP = 7.8         # points a fill-in gains that game: the test's big-hole case (one starter out: +3.6), so no wait is missed
STRONG_EDGE = 2.0          # points that day by which a pick beats the next option: he is added early (was 5 until 2026-12-21, see add_timing)
RECHECK_EDGE = 4.0         # points by which someone still free must beat him in the late window before a spare add swaps him
# Only a move counting from today or tomorrow gets a firm window. Injury news for later days changes too fast
# to call now (the user, 2026-12-01): theirs are shown as provisional and set the day before.
TIMING_DAYS = 1
# The week plan is searched as a whole (chain_plan): each day an add counts, every streaming spot is kept or
# handed to one of that day's CHAIN_CANDS best free agents, so a one-game pickup can make way for the next
# day's. Shipped 2026-12-01 beside a greedy plan that judged each add as if he was kept to the week's end
# (chain_replay.py: +14.9 points a team-week over it, se 6.1). Since 2026-12-21 it is the only plan and
# knows IR: Out players to a free slot, returns timed, no add while a player off his Out tag sits there (a
# plan worse than doing nothing had come up that day). Replayed on weeks 2-9, every team
# (research/season_review/plan_replay.py): +6.2 points a team-week over the engine before (se 5.2 counted by
# weeks: no worse, not proven better; the replay copies each team's real IR moves, so it does not score
# the IR part). A third streaming spot +4.4 (se 8.5) at more season cost; one spot -21.4 (se 4.5).
CHAIN_CANDS = 4
CHAIN_LONG = 0            # also try each day's best few for the rest of the week: +3.6 more in the replay, all from one week
CAP_SWAP = False          # also stream a player over the cap for one worth nearly as much (the rule tested against, see above)
CHAIN_BEAM = 300
STASH_FIRST = 1000.0      # times the days left when it is made: a stash worth making goes in as early as it can, whatever the week's points say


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


def ir_makeway(players, ids, day=None, exclude=()):
    """Who leaves the roster `ids` for a player coming off IR when no spot is open: a player tagged Out who
    still misses `day` (YYYY-MM-DD, or None for now) goes to IR in his place, free; else the lowest-valued
    player is dropped. -> (pid or None, whether he goes to IR). Until 2026-12-21 the lowest-valued player was
    dropped even with an Out player on the bench."""
    still = [x for x in ids if players[x]["status"] == "OUT" and x not in exclude
             and not any(o > 0 and (day is None or d <= day) for d, o in players[x]["odds"].items() if day)]
    if still:
        return max(still, key=lambda x: (players[x]["ros"]["absent"], -x)), True
    return weakest(players, [{"id": x} for x in ids], exclude=exclude), False


def activated(league, players, team_id, ids):
    """The roster `ids` (outside IR) once every player back from IR is activated, each into an open spot,
    else in place of an Out player (who goes to IR) or the lowest-valued one (ir_makeway).
    -> (ids, [{"id", "drop", "to_ir"}], open roster spots left)."""
    ids, acts, room = list(ids), [], open_room(league, ids)
    for pid in ir_returns(league, players, team_id):
        drop, ir = (None, False) if room > 0 else ir_makeway(players, ids, exclude=[a["id"] for a in acts])
        room -= drop is None
        acts.append({"id": pid, "drop": None if ir else drop, "to_ir": drop if ir else None})
        ids = [x for x in ids if x != drop] + [pid]
    return ids, acts, room


def ir_swaps(players, ids, in_ir, room):
    """The forced moves of a roster that is only held: each player in IR (in_ir) is activated on his
    projected return (the first day his odds are above 0), into an open roster spot (room of them), else in
    place of an Out player, who goes to IR and comes back the same way on his own return, else of the
    lowest-valued one (ir_makeway). -> [(day, pid in, pid out or None)]."""
    first = lambda pid: min((d for d, x in players[pid]["odds"].items() if x > 0), default=None)
    queue = sorted((first(pid), pid) for pid in in_ir if first(pid))
    now, swaps = list(ids), []
    while queue:
        day, pid = queue.pop(0)
        out, ir = (None, False) if room > 0 else ir_makeway(players, now, day, exclude=[x[1] for x in swaps])
        room -= out is None
        now = [x for x in now if x != out] + [pid]
        swaps.append((parse_day(day), pid, out))
        if ir and first(out):
            queue = sorted(queue + [(first(out), out)])
    return swaps


def held(league, players, team_id):
    """A team's roster if it is held with no moves but the forced ones (ir_swaps).
    -> (ids outside IR, [(day, pid in, pid out or None)])."""
    ids = [e["id"] for e in roster(league, team_id, include_ir=False) if e["id"] in players]
    in_ir = [e["id"] for e in roster(league, team_id) if e["slot"] == "IR" and e["id"] in players]
    return ids, ir_swaps(players, ids, in_ir, open_room(league, ids))


def held_on(ids, swaps, day, players, skip=()):
    """The roster `ids` on `day` with the swaps from `held` that have landed by then (skip: players
    already activated some other way). A swap whose player out is already gone takes the lowest-valued
    player instead."""
    cur, came = list(ids), set()
    for d, pid, drop in swaps:
        if d <= day and pid not in cur and pid not in skip:
            if drop is not None and drop not in cur:
                drop = weakest(players, [{"id": x} for x in cur], exclude=came)
            cur = [x for x in cur if x != drop] + [pid]
            came.add(pid)
    return cur


def project_held(ids, swaps, days, players, starting, calendar, **kw):
    """project_days for a roster that changes on the swap days (from `held`): the days split where a
    swap lands, each stretch projected with the roster of its first day."""
    total, per_day, by = 0.0, [], defaultdict(lambda: [0.0, 0.0])
    i, days = 0, list(days)
    while i < len(days):
        cur = held_on(ids, swaps, days[i], players)
        nxt = next((d for d, _, _ in swaps if d > days[i]), None)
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
            here = [x["id"] for x in active if x["id"] in players]
            who, to_ir = (None, False) if open_room(league, here) > 0 and league.get("slots") else ir_makeway(players, here)
            acts.append({"kind": "ir_blocked", "urgency": "now", "player": p["id"], "drop": None if to_ir else who,
                         "title": "%s is no longer Out, so ESPN blocks your adds" % p["name"],
                         "detail": "Activate him from IR before any pickup or claim. " + (
                             "Move %s, who is tagged Out, to IR first: that opens the roster spot, so nobody is dropped." % name(players, who) if to_ir
                             else "You have an open roster spot for him." if who is None
                             else "That needs a free roster spot: %s has the lowest value on your roster." % name(players, who)),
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
    streaming spots (a spot turns over to a new free agent most days, so a season-long pickup
    has to beat a player you would otherwise keep). UPGRADE_SPOTS: both streaming spots are skipped since
    2026-12-21; with one skipped the list measured pickups against the second streamer and called
    streamer-level players upgrades (Champagnie over Dort, Dec 2: 16 to 43 points worse that week)."""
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
    free_ir = max(0, free_ir - sum(1 for pid in active if players[pid]["status"] == "OUT"))    # ours go in first
    return {"free_ir": free_ir, "drop": drop, "open": room > 0, "drop_is_spot": drop in spot,
            "refill": healthy[0]["id"] if healthy else None,
            "list": [{"id": p["id"], "back": p["ros"]["back"], "games_after": p["ros"]["games"]} for p in rows[:top]]}


# ---------- this week: when you can make a move, what to add, each day's lineup ----------

def week_cap(league, calendar, week):
    """ESPN's add limit for matchup week `week` (0-based), None for no limit. With
    matchupLimitPerScoringPeriod ("per_day") the limit is per day of the matchup week, pooled: 1 a day
    makes 7 in a 7-day week, to use on any days, several on one day if you like. Found 2026-12-01 over
    the whole league's season: 54 times a team made 2-3 adds counting from the same day, and no team
    went past the week's days (7; 6 in the 6-day opening week). Days without a game do not count (found
    2026-12-21: over weeks 1-8 the most adds by any team were 6, 7, 6, 7, 7, 6, 7, 5, exactly the days with
    games each week)."""
    if not week_limited(league):
        return None
    lo, hi = calendar.weeks[week]
    span = [lo + timedelta(days=i) for i in range((hi - lo).days + 1)]
    days = sum(1 for d in span if calendar.first_tip(d)) or len(span)      # no schedule for it yet: every day
    return int(league["acq"]["limit"]) * (days if league["acq"].get("per_day") else 1)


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
                and not (spot and x is not None and held > STREAM_MAX_SEASON_LOSS)
            # a drop the plan may make beats one it may not, whatever the points: with two streaming spots
            # the cheaper drop can be past the season cap while the other is fine (2026-11-30)
            if c["id"] not in best or (row["ok"], row["net"]) > (best[c["id"]]["ok"], best[c["id"]]["net"]):
                best[c["id"]] = row
    return base, sorted(best.values(), key=lambda r: -r["net"])


def add_timing(players, calendar, day, pick, lead=None, spare=False):
    """When to make an add that counts from `day`: early or late (add_window). Tested 2026-12-21 on this
    season's 52 game days (research/season_review/add_timing_test.py), one-game streams on real points: a rival
    had taken the evening's best pick before the late window on 29 days, yet late still scored more (25.9 a
    pick against 23.2) because that day's injury report and closing lines pick better. Early paid only for a
    pick well clear of the next option. So:
      late   when he is in doubt himself, or leads the next option by less than STRONG_EDGE (losing him to a
             rival then costs little): 26.3 a pick; the old rule (wait only on a doubtful starter's news): 23.8;
      early  when he leads by STRONG_EDGE or more, or is the only add worth making;
      early, then a second look late ("recheck") when he does not lead but the week has an add to spare: swap
             him if someone still free is RECHECK_EDGE better by then (26.9; it took a second add on 6 of the 52 days).
    One season, a standard error of about 2.4 a pick: the order is suggestive, not settled.
    -> add_window's dict with "lead", "reason" (unsure, close, clear, only), "recheck", "doubt" and "watch".
    doubt: every starter in doubt on that day's teams, each with his chance of playing, his tip-off, whether
    that is too late for his call to come before adds lock ("late"), the free agents who would take his minutes
    ("fill") and the best one's points that game with the fill-in bump ("could"). watch: those decided in time
    with a free agent behind them: the news to look for."""
    ds, p = str(day), players[pick]
    by, pts = calendar.first_tip(day), game_pts(p, day)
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
    beat = [w for w in watch if w["could"] > pts]
    own = p["odds"].get(ds)
    w0, dname = add_window(calendar, day, "early"), day.strftime("%A")
    early, late = early_words(calendar, w0), late_words(day, w0)
    news = " Look for: %s." % "; ".join("%s (%s, %d%% to play), with %s behind him" % (
        name(players, w["id"]), players[w["id"]]["team"], round(100 * w["odds"]), " or ".join(name(players, b) for b in w["fill"]))
        for w in beat[:2]) if beat else ""
    counts = (" It counts from %s, and the player dropped keeps his %s game." % (dname, parse_day(w0["eve"]).strftime("%A"))
              if day > calendar.today and w0["eve"] else "")
    gap = "is level with the next option" if lead is not None and lead < 1 else "leads the next option by only %.0f" % (lead or 0)
    if own is not None and own < WAIT_ODDS[1]:
        slot, reason, again = "late", "unsure", False
        why = "%s is %d%% to play %s: wait for the call and add %s; if he sits, take the next option." % (p["name"], round(100 * own), dname, late)
    elif lead is None or lead >= STRONG_EDGE:
        slot, reason, again = "early", "only" if lead is None else "clear", False
        why = "%s: add him %s, before a rival can.%s" % (
            "%s is the only add worth making" % p["name"] if lead is None else "%s leads the next option by %.0f that day" % (p["name"], lead), early, counts)
    elif day == calendar.today and w0["late"] and calendar.now >= w0["late"]:
        slot, reason, again = "late", "close", False
        why = "%s %s, and this is the last hour before the lock: check the injury report, then add whoever leads.%s" % (p["name"], gap, news)
    elif spare:
        slot, reason, again = "early", "close", True
        why = ("%s %s, and you have an add to spare: take him %s, then look again %s and swap if someone still free is %.0f or more better that day.%s%s" % (
            p["name"], gap, early, late, RECHECK_EDGE, news, counts))
    else:
        slot, reason, again = "late", "close", False
        why = "%s %s, so a rival taking him costs little, and %s's injury report and lines pick better: add %s, whoever leads then.%s" % (
            p["name"], gap, dname, late, news)
    return dict(add_window(calendar, day, slot, why), lead=lead, reason=reason, recheck=again, doubt=doubts[:8], watch=watch[:3])


def race_first(m, calendar):
    """A planned add who is also the opponent's best stream is made early, unless the add itself hangs on
    news (he is in doubt, or it only covers one of ours who is)."""
    w, day = m["when"], parse_day(m["day"])
    if w.get("reason") in ("unsure", "covers", "claim", "ir"):
        return
    w.update(add_window(calendar, day, "early", "He is their best stream too, and a free agent goes to whoever adds first: add him %s rather than wait for %s's news." % (
        early_words(calendar, w), day.strftime("%A"))), race=True)


def streams(league, players, me, calendar, top=10):
    """Best adds for the next day an add still counts, judged on the rest of that matchup week as the
    streaming spot is, and when to make the best one (add_timing). left: the adds left in that week.
    blocked: players in IR who make ESPN refuse the add until they are activated (ir_blocks). This list ranks
    single adds against today's roster; the week plan decides (follow_plan puts its answer beside it)."""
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
    ir = ir_state(league, players, me, calendar)
    blocked = [pid for pid in ir["in"] if ir_blocks([pid], ir["lifts"], days[0], calendar) == "blocked"]
    return {"days": [str(d) for d in days], "base": round(base, 1), "spot": sorted(spot), "open": room,
            "list": [r for r in rows if r["gain"] > 0][:top], "when": when, "left": left, "blocked": blocked}


def follow_plan(stream_list, plan):
    """The Streams list beside the week plan: "plan" is the plan's add for the list's first day, None when the
    plan makes none that day. The list can rank an add the plan rejects (Bitadze, Dec 2: +9 alone, -38 once
    the IR player it needs activated took a spot), so its window is the plan's or nothing."""
    if not stream_list["days"]:
        return stream_list
    day = stream_list["days"][0]
    m = next((m for m in plan["moves"] if m["kind"] == "add" and m["day"] == day), None)
    stream_list["plan"] = {"id": m["id"], "drop": m["drop"], "gain": m["gain"]} if m else None
    stream_list["when"] = m.get("when") if m else None
    return stream_list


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


def plan_lineups(ids, today_ids, locked, days, acts, players, starting, calendar):
    """Each day's lineup with the planned moves made on their days (acts: [(day, kind, pid, drop)], see
    apply_act). Today's roster is ESPN's (today_ids, locked slots held) with anything counting from
    today. -> (lineups, points)."""
    lineups, total, now, today_plan = [], 0.0, set(ids), set(today_ids)
    for d in days:
        for ad, kind, pid, drop in acts:
            if ad == d:
                apply_act(now, kind, pid, drop)
                if d == calendar.today:
                    apply_act(today_plan, kind, pid, drop)
        day = day_lineup(sorted(today_plan if d == calendar.today else now), d, players, starting, calendar,
                         locked if d == calendar.today else {})
        day["moves"] = []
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
                apply_act(r, kind, pid, drop)
        key = (d, frozenset(r))
        if key not in memo:
            memo[key] = day_lineup(sorted(r), d, view, starting, calendar, (locked or {}) if d == calendar.today else {})["points"]
        total += memo[key]
    return total - (STREAM_MIN_GAIN * sum(1 for a in acts if a[1] in ("add", "stash")) if friction else 0.0)


def tag_lifts(p, calendar):
    """The day his Out tag is expected to come off, after which a player in IR blocks every add: today if
    it is off already, else the day after the last game he should miss (ESPN moved Ingram, Dec 3, and
    Giannis, Dec 8, to day-to-day the morning after the one game each sat out), or his return date when he
    misses none before it. Never sooner than tomorrow while the tag is on; past the season's end for a
    player who is done."""
    if p["status"] != "OUT":
        return calendar.today
    r = p["ros"]
    if r.get("season_over") or not r.get("back"):
        return calendar.end + timedelta(days=1)
    back = parse_day(r["back"])
    missed = [g["date"] for g in calendar.by_team.get(p["team"], []) if calendar.today <= g["date"] < back]
    return max(max(missed) + timedelta(days=1) if missed else back, calendar.today + timedelta(days=1))


def ir_state(league, players, team_id, calendar):
    """A team's injured reserve for the planner: {"slots", "in": ids in IR now, "lifts": {id: tag_lifts}}
    for everyone in IR or tagged Out (an Out player outside IR can go into a free slot)."""
    ent = [e for e in roster(league, team_id) if e["id"] in players]
    return {"slots": league["ir_slots"], "in": [e["id"] for e in ent if e["slot"] == "IR"],
            "lifts": {e["id"]: tag_lifts(players[e["id"]], calendar) for e in ent
                      if e["slot"] == "IR" or players[e["id"]]["status"] == "OUT"}}


def ir_blocks(in_ir, lifts, day, calendar):
    """Whether players in IR block an add that counts from `day`: "blocked" when one's Out tag is off by the
    evening before (the first moment the add could be made), "early" when it comes off overnight (only an
    add made the evening before goes through), else None."""
    eve = day if day <= calendar.today else day - timedelta(days=1)
    ds = [lifts[x] for x in in_ir if x in lifts]
    return "blocked" if any(x <= eve for x in ds) else "early" if any(x <= day for x in ds) else None


def apply_act(r, kind, pid, drop):
    """One planned move on a set of the players outside IR (in place)."""
    r.discard(drop)
    if kind in ("to_ir", "drop"):
        r.discard(pid)
    elif kind != "stash":            # a stash goes straight to IR
        r.add(pid)


def chain_plan(held, days, can_move, pool, pick, starting, calendar, left, open_spots=0, ir=None,
               locked=None, act_days=None, memo=None, stash=None, base=None):
    """The week's moves searched together, day by day, IR included. Each day, in order:
      IR      a player tagged Out may go into a free IR slot (opening his spot), and one whose tag is off
              (ir: ir_state) may be activated, into an open spot or for a streaming-spot player;
      stash   {"id", "day": first day it can count from, "lifts", "claim": won in that night's waiver run,
              so on that day or not at all}: made as early as it can be;
      adds    up to STREAM_SPOTS, each one of that day's best free agents (CHAIN_CANDS by that day's
              points, CHAIN_LONG more by the rest of the week's), into an open spot or for a
              streaming-spot player, within the week's adds (left). None while a player whose tag is off
              sits in IR (ir_blocks): ESPN refuses them.
    The streaming spots are the week's: the STREAM_SPOTS lowest-valued players at the start (base: the
    players at their season values) and whoever has replaced them. A starting player goes only if he is
    worth at most STREAM_MAX_SEASON_LOSS (for an IR return or a stash, the lowest-valued one goes when nobody
    is: makeway); a player added
    this week can always go. (Until 2026-12-21 the spots and the cap followed each pickup's upside
    value, so a pickup could turn into a keeper and pass the spot to a real one: Queta, Dec 1, 5, 6.)
    act_days: days a roster move can count from (can_move by default). Scored by plan_value on `pick`,
    less STREAM_MIN_GAIN an add; beam search, CHAIN_BEAM plans a day. -> (score, [(day, kind, pid, drop)])."""
    act_days = set(can_move) if act_days is None else set(act_days)
    memo = {} if memo is None else memo
    locked, base = locked or {}, base or pick
    ir = ir or {"slots": 0, "in": [], "lifts": {}}
    lifts = dict(ir["lifts"])
    if stash:
        lifts[stash["id"]] = stash["lifts"]
    cap = len(held) + open_spots
    budget = 99 if left is None else left
    value = lambda pid: base[pid]["ros"]["value"]
    back = [x for x in ir["in"] if lifts.get(x, days[-1]) <= days[-1]]
    spot0 = stream_spots(base, list(held) + back, open_spots)
    cands = {}
    for i, d in enumerate(days):
        if d in can_move:
            ds = str(d)
            playing = [p for p in pool if p["odds"].get(ds, 0.0) > 0 and calendar.game_on(p["team"], d)]
            top = sorted(playing, key=lambda p: (-p["odds"][ds] * game_pts(p, d), p["id"]))[:CHAIN_CANDS]
            if CHAIN_LONG:
                rest = lambda p: sum(p["odds"].get(str(x), 0.0) * game_pts(p, x) for x in days[i:])
                top += [p for p in sorted(playing, key=lambda p: (-rest(p), p["id"]))[:CHAIN_LONG] if p not in top]
            cands[d] = [p["id"] for p in top]

    def pts(d, r):
        key = (d, r)
        if key not in memo:
            memo[key] = day_lineup(sorted(r), d, pick, starting, calendar, locked if d == calendar.today else {})["points"]
        return memo[key]

    def spots(r, used):
        return sorted(x for x in r if (x in used or x in spot0) and pick[x].get("droppable", True))

    def fits(c, x, used):
        return x is None or x in used or value(x) <= STREAM_MAX_SEASON_LOSS or (CAP_SWAP and value(x) - value(c) <= STREAM_MAX_SEASON_LOSS)

    def makeway(r, used, keep=()):
        """Who may be dropped for an IR return or a stash: the streaming-spot players within the season cap,
        or the lowest-valued one when none is."""
        sl = [x for x in spots(r, used) if x not in keep]
        return [x for x in sl if x in used or value(x) <= STREAM_MAX_SEASON_LOSS] or sorted(sl, key=value)[:1]

    def ir_moves(r, inn, used, d):
        """Every way to use IR that day -> [(roster, in IR, moves)], doing nothing first."""
        out = [(r, inn, ())]
        if d not in act_days or not (inn or any(x in lifts for x in r)):
            return out
        eve = d if d <= calendar.today else d - timedelta(days=1)
        hurt = sorted(x for x in r if x in lifts and lifts[x] > eve)
        well = sorted(x for x in inn if lifts[x] <= d)
        for np in range(len(hurt) + 1):
            for put in combinations(hurt, np):
                for na in range(len(well) + 1):
                    for act in combinations(well, na):
                        if not put and not act or len(inn) - na + np > ir["slots"]:
                            continue
                        r1 = (r - set(put)) | set(act)
                        over = len(r1) - cap
                        mv = tuple((d, "to_ir", x, None) for x in put)
                        i1 = (inn - set(act)) | set(put)
                        for drops in combinations(makeway(r1, used, act) if over < 2 else [x for x in spots(r1, used) if x not in act], max(0, over)):
                            fill = (None,) * (na - len(drops)) + drops
                            if len(drops) > na:
                                continue
                            out.append((r1 - set(drops), i1, mv + tuple((d, "activate", y, x) for y, x in zip(act, fill))))
        return out

    def with_stash(st, d, r0, full):
        """The state after the IR stash is made on `d` (needs an add, a free IR slot, and ESPN taking adds). It is
        a season move, so the least season value on the streaming spots that day began with (r0) goes for it: a
        day's add or IR return can't use him up and leave a better player for the stash (Reed for Bassey, Dec 21),
        unless IR was full and somebody had to come off it first."""
        r, inn, done, a, used, mv = st
        if done or a <= 0 or len(inn) >= ir["slots"] or ir_blocks(inn, lifts, d, calendar) == "blocked":
            return []
        if len(r) < cap:
            goes = [None]
        else:
            goes = sorted(makeway(r0, used), key=value)[:1]
            if goes and goes[0] not in r:
                goes = sorted(makeway(r, used, {m[2] for m in mv if m[0] == d}), key=value)[:1] if full else []
        return [(r - {x}, inn | {stash["id"]}, True, a - 1, used, mv + ((d, "stash", stash["id"], x),))
                for x in goes]

    def with_adds(st, d, day_of):
        """Every way to make up to STREAM_SPOTS adds that count from `d` (day_of: only once the evening before is past)."""
        r, inn, done, a, used, mv = st
        block = ir_blocks(inn, lifts, d, calendar)
        if a <= 0 or block == "blocked" or (day_of and block):
            return []
        out = []
        sl = spots(r, used) + [None] * (cap - len(r))
        cs = [c for c in cands.get(d, []) if c not in r and c not in used]
        for x in dict.fromkeys(sl):
            for c in cs:
                if fits(c, x, used):
                    out.append(((r - {x}) | {c}, inn, done, a - 1, used | {c}, mv + ((d, "add", c, x),)))
        if a >= 2 and STREAM_SPOTS >= 2:
            for x1, x2 in combinations(sl, 2):
                for c1, c2 in combinations(cs, 2):
                    for y1, y2 in ((c1, c2), (c2, c1)):
                        if fits(y1, x1, used) and fits(y2, x2, used):
                            out.append(((r - {x1, x2}) | {y1, y2}, inn, done, a - 2, used | {y1, y2},
                                        mv + ((d, "add", y1, x1), (d, "add", y2, x2))))
                            break
        return out

    def stash_first(r0, in0, a0, used, d):
        """The stash made before that day's IR moves (a claim clears overnight): he goes to IR and the spot it
        opens takes a player coming off IR, so one drop does for both. Adds that don't need that spot come
        before it, so losing the claim doesn't cost them."""
        out, plain = [], (r0, in0, False, a0, used, ())
        for before in with_adds(plain, d, False) + [plain]:
            for r, inn, done, a, u, mv in with_stash(before, d, r0, False):
                for r1, i1, mv1 in ir_moves(r, inn, u, d):
                    if mv1 and stash["id"] in i1:
                        st = (r1, i1, True, a, u, mv + mv1)
                        out += [st] + ([] if before[5] else with_adds(st, d, bool(stash.get("claim"))))
        return out

    beam = [(0.0, frozenset(held), frozenset(ir["in"]), stash is None, budget, frozenset(), ())]
    for d in days:
        nxt = {}
        for score, r0, in0, done, a0, used, acts in beam:
            stashing = d in can_move and not done and (d == stash["day"] or (d > stash["day"] and not stash.get("claim")))
            first = stash_first(r0, in0, a0, used, d) if stashing else []
            for r, inn, mv in ir_moves(r0, in0, used, d):
                plain = (r, inn, done, a0, used, mv)
                outs = [plain]
                if not mv:
                    outs += first
                if d in can_move:
                    outs += with_adds(plain, d, False)
                    if stashing:
                        # a claim goes through overnight: an add made the evening before comes ahead of it, and
                        # one into the spot it opens has to wait for it
                        claim = stash.get("claim")
                        full = len(in0) >= ir["slots"]
                        stashed = with_stash(plain, d, r0, full)
                        if claim:
                            outs += [y for x in list(outs[1:]) for y in with_stash(x, d, r0, full)]
                        outs += stashed + [y for x in stashed for y in with_adds(x, d, claim)]
                for r2, i2, dn2, a2, u2, mv2 in outs:
                    # a hair for every player held, so a free activation is made at once and a drop as late as it can be
                    # (and one against leaving a player in IR once his tag is off)
                    v = score + pts(d, r2) - STREAM_MIN_GAIN * (a0 - a2) + 0.01 * len(r2) + (STASH_FIRST * (len(days) - days.index(d)) if dn2 and not done else 0.0)
                    v -= 0.01 * sum(1 for x in i2 if lifts.get(x, days[-1] + timedelta(days=1)) <= d)
                    key = (r2, i2, dn2, a2, u2)
                    if key not in nxt or v > nxt[key][0] + 1e-9:
                        nxt[key] = (v, r2, i2, dn2, a2, u2, acts + mv2)
        beam = sorted(nxt.values(), key=lambda b: -b[0])[:CHAIN_BEAM]
    best = max(beam, key=lambda b: b[0])
    acts = list(best[6])
    return plan_value(days, held, acts, pick, starting, calendar, locked, memo), acts


def week_plan(league, players, me, calendar, stash=None, pick=None):
    """The rest of this matchup week (the next one once this one is done for moves), day by day: who goes to
    IR, who comes off it, the adds worth making, and the lineup each day with the roster you will have then,
    searched together over the whole week (chain_plan). pick: the players as adds are chosen (stream_view);
    lineups and points use `players`. stash: {"id"} of an IR stash to make as soon as it can be: the plan is
    searched with and without it, and "stash_cost" is what it takes from the week's points (more than he is worth: not made). Every move
    carries "when" (add_timing, ir_timing); each add also "until", the last day the plan holds him, and his gain is
    what the week loses without that add. "acts": every move as [day, kind, id, drop], in order. adds: the pool
    for the week planned ("left" None: no limit). Re-planned on every refresh, and never worse on `pick` than
    making no move but the stash."""
    pick, starting = pick or players, league["starting"]
    empty = {"days": [], "moves": [], "activate": [], "to_ir": [], "acts": [], "lineups": [], "points": 0.0, "points_now": 0.0}
    days = week_days(calendar)
    if not days or calendar.today > calendar.end:
        return empty
    can_move = set(move_days(league, calendar, me))
    next_week = bool(can_move) and min(can_move) > days[-1]
    if next_week:                 # this week is done for moves: plan the next one
        days = sorted(can_move)
    week = calendar.week_of(days[0])
    cap = None if week is None else week_cap(league, calendar, week)
    left = adds_left(league, calendar, me, week)
    ids = [e["id"] for e in roster(league, me, include_ir=False) if e["id"] in players]
    locked = {e["id"]: e["slot"] for e in roster(league, me, include_ir=False, today=True)}
    today_ids = [pid for pid in locked if pid in players]
    room, ir = open_room(league, ids), ir_state(league, players, me, calendar)
    first_tip = calendar.first_tip(calendar.today)
    act_days = {d for d in days if calendar.first_tip(d) and (d > calendar.today or calendar.now < first_tip)}
    # today is ESPN's roster and fixed once its first game has tipped: the search starts after it
    search = days[1:] if days[0] == calendar.today and calendar.today not in act_days else days
    pool = [p for p in free_agents(pick, instant_only=True, mine=True) if not p["ros"]["out"]]
    memo, acts, cost = {}, [], None
    score = lambda a, view=pick, friction=True: plan_value(search, ids, a, view, starting, calendar, locked,
                                                           memo if view is pick else {}, friction)
    if search:
        find = lambda st: chain_plan(ids, search, can_move, pool, pick, starting, calendar, left, room, ir, locked,
                                     act_days, memo, st, players)
        value, acts = find(None)
        if stash and can_move:
            day, p = stash_day(players[stash["id"]], calendar, can_move), players[stash["id"]]
            with_it = find({"id": p["id"], "day": day, "lifts": tag_lifts(p, calendar), "claim": (_claim(p) or 0) > calendar.now}) if day else (0.0, [])
            if any(a[1] == "stash" for a in with_it[1]) and value - with_it[0] < p["ros"]["value"]:
                cost, acts = value - with_it[0], with_it[1]
                ir = dict(ir, lifts={**ir["lifts"], p["id"]: tag_lifts(p, calendar)})
    adds = [a for a in acts if a[1] == "add"]
    raw, moves = score(acts, friction=False) if acts else 0.0, []
    for a in acts:
        d, kind, c, x = a
        if kind not in ("add", "stash"):
            continue
        m = {"kind": kind, "id": c, "drop": x, "spot": kind == "add", "gain": 0.0, "ros_cost": 0.0, "season": 0.0, "net": 0.0,
             "games": 0, "starts": 0.0, "ok": True, "day": str(d), "by": calendar.first_tip(d)}
        if kind == "add":
            out = next((b[0] for b in acts if b[3] == c and b[0] > d), None)
            until = out - timedelta(days=1) if out else days[-1]
            rest = [(b[0], b[1], b[2], x if b[3] == c else b[3]) for b in acts if b is not a]
            gain = raw - score(rest, friction=False)
            m.update(gain=round(gain, 1), net=round(gain, 1), until=str(until),
                     season=round(players[c]["ros"]["value"] - (players[x]["ros"]["value"] if x is not None else 0.0), 1),
                     games=sum(1 for y in days if d <= y <= until and str(y) in players[c]["odds"]))
            if (d - calendar.today).days <= TIMING_DAYS:
                m["when"] = plan_add_timing(pick, calendar, a, acts, adds, pool, ids, ir, left, score)
            else:                 # later adds: a default window, set for good the day before
                m["when"] = add_window(calendar, d, "early", "Provisional: set the day before, once that day's injury news and lines are in.")
                m["when"]["provisional"] = True
        else:
            claim = _claim(players[c])
            claim = claim if claim and claim > calendar.now else None
            m["when"] = add_window(calendar, d, "early", "Move him to IR as soon as he is yours: that opens the spot.")
            if claim:
                m["when"].update(slot="claim", by=claim, why="Claims process %s. If you win him, move him to IR in the morning: that opens the spot." % clock(claim),
                                 **{"from": None})
        moves.append(m)
    lineups, total = plan_lineups(ids, today_ids, locked, days, acts, players, starting, calendar)
    for lu in lineups:
        lu["moves"] = [m for m in moves if m["day"] == lu["date"]]
    for m in moves:
        if m["kind"] == "add":
            m["starts"] = round(sum(r[2] or 0.0 for lu in lineups if m["day"] <= lu["date"] <= m["until"]
                                    for r in lu["slots"] if r[1] == m["id"]), 1)
    # the same days with no adds: only what a roster that is held has to do (`held`), as in the matchup and the week table
    back = [(max(d, days[0]), "activate", pid, x) for d, pid, x in held(league, players, me)[1] if d <= days[-1]]
    as_is, as_is_total = plan_lineups(ids, today_ids, locked, days, back, players, starting, calendar)
    side = lambda kind: [{"id": pid, "drop": x, "day": str(d), "by": calendar.first_tip(d),
                          "when": ir_timing(players, calendar, (d, k, pid, x), acts, moves, ir)} for d, k, pid, x in acts if k == kind]
    activate = side("activate")
    activate += [{"id": pid, "drop": None, "day": None, "by": None} for pid in ir_returns(league, players, me)
                 if pid not in {a["id"] for a in activate}]
    return {"days": [str(d) for d in days], "next_week": next_week, "moves": moves, "activate": activate, "to_ir": side("to_ir"),
            "acts": [[str(d), kind, pid, x] for d, kind, pid, x in acts], "lineups": lineups, "points": round(total, 1),
            "stash_cost": None if cost is None else round(cost, 1),
            "as_is": {"lineups": as_is, "points": round(as_is_total, 1), "activate": [[str(d), pid, x] for d, _, pid, x in back]}, "points_now": round(as_is_total, 1),
            "move_days": sorted(str(d) for d in can_move),
            "adds": {"left": left, "cap": cap, "used": None if cap is None else cap - left, "next_week": next_week},
            "spot": sorted(stream_spots(players, ids, room)), "open": room}


def stash_day(p, calendar, can_move):
    """The first day an IR stash can count from: the first add day, or for a player on waivers the day his
    claim goes through (the next one if that is after its first tip-off). None: not this week."""
    claim, first = _claim(p), min(can_move)
    if claim:
        day = datetime.fromtimestamp(claim, ET).date()
        tip = calendar.first_tip(day)
        first = max(first, day + timedelta(days=1) if tip and claim >= tip else day)
    return first if first <= max(can_move) else None


# ---------- when to make each move ----------
# Two moments are open for a move that counts from day D. "early": right after the first tip-off of the
# last day with games before D (rosters for that day are locked by then, so whoever is dropped keeps his
# game, and the move already counts from D). "late": the hour before D's own first tip-off, with D's
# injury report and closing lines in. Every planned move carries one of them (or "claim": before a waiver run).

def day_before(calendar, day):
    """The last day with games before `day` (Dec 23 for Dec 25, with none on the 24th), or None."""
    return next((d for d in (day - timedelta(days=k) for k in range(1, 9)) if calendar.first_tip(d)), None)


def add_window(calendar, day, slot, why=""):
    """{"slot": "early" or "late", "from" (None: open now), "by", "early", "late", "why"} for a move
    that counts from `day`."""
    by, eve = calendar.first_tip(day), day_before(calendar, day)
    prev = calendar.first_tip(eve) if eve and day > calendar.today else None
    opens = prev if prev and prev > calendar.now else None
    late = by - WAIT_LEAD if by else None
    return {"slot": slot, "wait": slot == "late", "from": late if slot == "late" else opens, "by": by, "early": opens, "late": late,
            "eve": str(eve) if eve else None, "why": why}


def early_words(calendar, w):
    """The early window in words."""
    return "right after %s's first tip-off (%s)" % (parse_day(w["eve"]).strftime("%A"), hour(w["early"])) if w["early"] else "now"


def late_words(day, w):
    return "in the hour before %s's first tip-off (%s)" % (day.strftime("%A"), hour(w["by"])) if w["by"] else "before %s's first game" % day.strftime("%A")


def plan_add_timing(pick, calendar, act, acts, adds, pool, ids, ir, left, score):
    """add_timing for one add of the week plan, with what only the plan knows: whether a player in IR
    whose tag comes off overnight would block the add by the morning (then it has to go early), whether it
    pays only if one of our own players in doubt sits (then it waits for his call: Giannis and Bitadze,
    Dec 10), and whether the week has an add to spare."""
    d, _, c, x = act
    ev = lambda q: pick[q]["odds"].get(str(d), 0.0) * game_pts(pick[q], d)
    others = [q["id"] for q in pool if q["id"] != c and q["id"] not in {a[2] for a in adds}]
    alt = max((ev(q) for q in others), default=None)
    spare = left is None or left > sum(1 for a in acts if a[1] in ("add", "stash"))
    w = add_timing(pick, calendar, d, c, round(ev(c) - alt, 1) if alt is not None else None, spare)
    inn, mine, eve = set(ir["in"]), set(ids), d if d <= calendar.today else d - timedelta(days=1)
    for a in acts[:acts.index(act)]:
        ad, kind, pid, drop = a
        if kind in ("to_ir", "stash"):
            inn.add(pid)
        elif ad < d or ir["lifts"].get(pid, d) <= eve:      # one whose tag comes off overnight may still be in IR that evening
            inn.discard(pid)
        if ad < d:
            apply_act(mine, kind, pid, drop)
    won = next((a for a in acts if a[0] == d and a[1] == "stash" and acts.index(a) < acts.index(act)), None)
    if won and (_claim(pick[won[2]]) or 0) > calendar.now:
        return dict(w, **add_window(calendar, d, "late", "%s, so not before that goes through (%s) and %s is in IR: add him %s." % (
            "He takes the spot the claim on %s opens" % name(pick, won[2]) if x is None else "The claim on %s comes first" % name(pick, won[2]),
            clock(_claim(pick[won[2]])), name(pick, won[2]), late_words(d, w))), reason="claim", recheck=False)
    if ir_blocks(inn, ir["lifts"], d, calendar) == "early":
        who = [pid for pid in inn if ir["lifts"].get(pid) == d]
        stay = [pid for pid in who if not any(a[0] == d and a[1] == "activate" and a[2] == pid for a in acts)]
        who = stay or who
        if stay or w["slot"] == "early":
            names = " and ".join(name(pick, pid) for pid in who)
            w = dict(w, **add_window(calendar, d, "early", "%s should lose his Out tag by %s morning, and ESPN then refuses every add while he sits in IR: "
                                     "add %s %s, before that." % (names, d.strftime("%A"), pick[c]["name"], early_words(calendar, w))), reason="ir", recheck=False)
            return w
    shaky = [pid for pid in mine if pid in pick and WAIT_ODDS[0] <= pick[pid]["odds"].get(str(d), 0.0) <= WAIT_ODDS[1] and pid != x]
    if shaky:
        sure = dict(pick)
        for pid in shaky:
            sure[pid] = dict(pick[pid], odds=dict(pick[pid]["odds"], **{str(d): NEAR_TERM_PLAY}))
        rest = [(b[0], b[1], b[2], x if b[3] == c else b[3]) for b in acts if b is not act]
        if score(acts, sure, False) - score(rest, sure, False) < STREAM_MIN_GAIN:
            names = " and ".join("%s (%d%% to play)" % (name(pick, pid), round(100 * pick[pid]["odds"][str(d)])) for pid in shaky[:2])
            w = dict(w, **add_window(calendar, d, "late", "It only pays if %s %s: wait for the call and add %s %s; if everyone plays, skip it." % (
                names, "sits" if len(shaky) == 1 else "sit", pick[c]["name"], late_words(d, w))), reason="covers", recheck=False)
    return w


def ir_timing(players, calendar, act, acts, moves, ir):
    """When to make a planned IR move. To IR: while the Out tag is on, so the evening before when it should
    come off overnight. Off IR: before the add it opens the way for (ESPN refuses adds until then), else
    late when he is in doubt that day (ruled out, he stays in IR and his spot is not spent), else early."""
    d, kind, pid, drop = act
    w = add_window(calendar, d, "early")
    who, dname = name(players, pid), d.strftime("%A")
    if kind == "to_ir":
        soon = ir["lifts"].get(pid) == d
        w["why"] = ("Free, uses no add, and opens his roster spot. ESPN takes him only while he is tagged Out%s." % (
            ", and the tag should come off by %s morning: do it %s" % (dname, early_words(calendar, w)) if soon else ""))
        w["must_early"] = soon
        inn = set(ir["in"])
        for ad, k, x, _ in acts:
            if ad < d:
                (inn.add if k in ("to_ir", "stash") else inn.discard)(x)
        swap = next((x for ad, k, x, _ in acts if ad == d and k == "activate" and x in inn), None)
        if swap and len(inn) >= ir["slots"]:
            w["why"] += " IR is full, so swap him straight into %s's slot." % name(players, swap)
        return w
    opens = [m for m in moves if m["day"] == str(d) and m["kind"] in ("add", "stash")]
    late = [m for m in opens if m["when"]["slot"] == "late"]
    eve = d if d <= calendar.today else d - timedelta(days=1)
    off = ir["lifts"].get(pid, d) <= eve        # his tag is off already: he blocks the evening's adds and a claim too
    inn = set(ir["in"])
    for ad, k, x, _ in acts:
        if (ad, k, x) == (d, kind, pid):
            break
        (inn.add if k in ("to_ir", "stash") else inn.discard)(x)
    stash = next((m for m in opens if m["kind"] == "stash"), None)
    full = stash and len(inn | {pid, stash["id"]}) > ir["slots"]
    odds = players[pid]["odds"].get(str(d))
    if stash and stash["id"] in inn and drop is None and not off:     # the stash comes first: he takes the spot it opens
        him, claim = name(players, stash["id"]), stash["when"]["slot"] == "claim"
        if late or (odds is not None and WAIT_ODDS[0] <= odds <= WAIT_ODDS[1]):
            w = add_window(calendar, d, "late")
        elif claim:
            w.update(slot="after", early=None, **{"from": stash["when"]["by"]})
        w["why"] = "He takes the spot %s opens, so %s goes to IR first%s." % (
            him, him, ". If you lose the claim, leave him there until he plays" if claim else "")
        if late:
            w["why"] += " Do it before the add of %s: ESPN refuses adds while a player off his Out tag sits in IR." % name(players, late[0]["id"])
    elif opens and (off or full or late):
        first = opens[0] if off or full else late[0]
        slot = "early" if len(opens) > len(late) and (off or full) else "late"
        w = add_window(calendar, d, slot)
        w["why"] = ("Do it first: ESPN refuses every add and claim, %s included, while a player who is no longer Out sits in IR." % name(players, first["id"]) if off
                    else "He makes room in IR for %s." % name(players, stash["id"]) if full
                    else "His Out tag should be off by then, and ESPN refuses every add, %s included, until he leaves IR. Do it just before that add%s." % (
                        name(players, first["id"]), "; if he is ruled out again, leave him in IR and keep %s" % name(players, drop) if drop else ""))
    elif odds is not None and WAIT_ODDS[0] <= odds <= WAIT_ODDS[1]:
        w = add_window(calendar, d, "late", "He is %d%% to play %s: activate him once he is cleared%s. If he is ruled out and tagged Out again, leave him in IR." % (
            round(100 * odds), dname, ", dropping %s then and not before" % name(players, drop) if drop else ""))
    elif odds is None:
        w["why"] = "He is off his Out tag, and ESPN refuses every add and claim until he leaves IR."
    else:
        w["why"] = "He should be back for %s's game." % dname
    return w


def when_label(w, day, calendar):
    """A move's window in a few words, the same on every surface."""
    day = parse_day(day) if isinstance(day, str) else day
    by = clock(w["by"]).replace(" ET", "") if w.get("by") else day.strftime("%a %b %-d")
    if w["slot"] == "claim":
        return "Claim now, before %s ET" % by
    if w["slot"] == "after":
        return "Once the claim clears (%s), before %s ET" % (clock(w["from"]).replace(" ET", ""), by)
    if w["slot"] == "late":
        if w["from"] and w["from"] <= calendar.now:
            return "Now, before %s ET, once the injury news is checked" % by
        return "Day of: %s %s, in the hour before the first tip" % (day.strftime("%a"), "%s to %s" % (hour(w["from"]).replace(" ET", ""), hour(w["by"])) if w["by"] else "")
    if w["early"]:
        return "Right after %s's first tip (%s)" % (parse_day(w["eve"]).strftime("%a"), hour(w["early"]))
    return "Now, before %s ET" % by


def timeline(plan, players, calendar):
    """Every planned move in the order to make them, each with its window: [{"kind", "id", "drop", "day" it
    counts from, "slot", "from", "by", "label", "why", "provisional", "gain", "recheck"}]. Built after h2h, which can move a window."""
    rows, order = [], {(day, kind, pid): i for i, (day, kind, pid, _) in enumerate(plan.get("acts", []))}     # as they were planned
    for kind, items in (("to_ir", plan.get("to_ir", [])), ("activate", plan["activate"]), (None, plan["moves"])):
        for m in items:
            w = m.get("when")
            if not w or not m["day"]:
                continue
            day = parse_day(m["day"])
            rows.append({"kind": kind or m["kind"], "id": m["id"], "drop": m.get("drop"), "day": m["day"], "slot": w["slot"],
                         "from": w["from"], "by": w["by"], "label": when_label(w, day, calendar), "why": w["why"],
                         "provisional": bool(w.get("provisional")) or (day - calendar.today).days > TIMING_DAYS,
                         "gain": m.get("gain") if kind is None and m["kind"] == "add" else None, "recheck": bool(w.get("recheck"))})
    rows.sort(key=lambda r: (max(r["from"] or 0, calendar.now), order.get((r["day"], r["kind"], r["id"]), 0)))
    return rows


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
    for pid in dict.fromkeys(list(ids) + [s[1] for s in swaps]):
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


def after_plan(league, players, me, plan):
    """Your roster once every move in the week plan is made, held from there. -> (ids, swaps) as `held`."""
    ids = {e["id"] for e in roster(league, me, include_ir=False) if e["id"] in players}
    in_ir = {e["id"] for e in roster(league, me) if e["slot"] == "IR" and e["id"] in players}
    for _, kind, pid, drop in (plan or {}).get("acts") or []:
        apply_act(ids, kind, pid, drop)
        (in_ir.add if kind in ("to_ir", "stash") else in_ir.discard)(pid)
    ids = sorted(ids)
    return ids, ir_swaps(players, ids, in_ir, open_room(league, ids))


def best_streams(players, starting, calendar, days, held_days, pool, left):
    """A held roster's streaming ceiling: the best free agent each day an add still counts, in place of its
    lowest-valued droppable player, on that day's simulated lineup, on as many days as there are adds left (the
    days that gain most; left None: no limit). One a day, and blind to the other teams wanting the same player.
    held_days: the roster each day. -> ({day: (id or None, points gained, starts gained)}, the player dropped)."""
    first = calendar.first_tip(calendar.today)
    drop = weakest(players, [{"id": x} for x in held_days[-1]]) if held_days else None
    tops = {}
    for d, here in zip(days, held_days):
        if d < calendar.today or (d == calendar.today and first and calendar.now >= first):
            continue
        day = str(d)
        cands = lambda r: [(x, players[x]["odds"].get(day, 0.0), game_pts(players[x], d), players[x]["slots"])
                           for x in r if players[x]["odds"].get(day, 0.0) > 0 and calendar.game_on(players[x]["team"], d)]
        base_pts, base_starts = lineup_day(cands(here), starting, day)
        best = sorted((p for p in pool if p["odds"].get(day) and p["id"] not in here), key=lambda p: -p["odds"][day] * game_pts(p, d))[:H2H_THREAT_POOL]
        top, rest = (None, 0.0, 0.0), [x for x in here if x != drop]
        for p in best:
            pts, starts = lineup_day(cands(rest + [p["id"]]), starting, day)
            if pts - base_pts > top[1]:
                top = (p["id"], pts - base_pts, sum(starts.values()) - sum(base_starts.values()))
        tops[d] = top
    if left is not None:
        spend = set(sorted((d for d in tops if tops[d][0]), key=lambda d: -tops[d][1])[:left])
        tops = {d: (t if d in spend else (None, 0.0, 0.0)) for d, t in tops.items()}
    return tops, drop


def week_outlook(league, players, calendar, past=None, weeks=WEEK_TABLE_WEEKS, me=None, plan=None, matches=()):
    """Every team's points and expected starts for this week and the next few, from its roster as it is
    (no moves but activating players in IR on their projected return, in place of the lowest-valued
    player when the roster is full: `held`), each week's best daily lineups as in `matchup`. This week adds the score so
    far (ESPN's live total), anyone still in today's games, and the starters who played on its finished
    days (past: build.past_days). -> {"weeks": [{period, dates}], "teams": {team id: [{period, opp,
    score, points, starts, made, games, moves}]}}; games = expected games played by the roster, starts = those
    that fit the lineup (this week: plus the starts already "made", which count as both). "moves": the same week
    with each team's best moves, {points, starts, adds}: its streaming ceiling (best_streams), for `me` the week plan
    for the week it covers and the ceiling on the roster it leaves (after_plan) for later ones. matches: your
    matchups with their h2h views (`h2h`), whose totals are used as they are, so the two pages can't disagree."""
    week = calendar.current_week()
    if week is None:
        return None
    span = [w for w in range(week, min(len(calendar.weeks), week + weeks))]
    out = {"weeks": [{"period": w + 1, "dates": [str(calendar.weeks[w][0]), str(calendar.weeks[w][1])]} for w in span],
           "teams": {}}
    pool = [p for p in free_agents(players, instant_only=True) if not p["ros"]["out"]]
    shown = {(m["period"], m[side]["team"]): m["h2h"]["views"][side] for m in matches if m and m.get("h2h") for side in ("me", "them")}
    for tid in league["teams"]:
        tid = int(tid)
        ids, swaps = held(league, players, tid)
        rows = []
        for w in span:
            lo, hi = calendar.weeks[w]
            days = calendar.days_left_in_week(w) if w == week else [lo + timedelta(days=i) for i in range((hi - lo).days + 1)]
            pts, per_day, _ = project_held(ids, swaps, days, players, league["starting"], calendar)
            starts = sum(n for _, _, n in per_day)
            on = lambda pid, d: pid in held_on(ids, swaps, d, players)
            games = sum(players[pid]["odds"].get(str(d), 0.0) for pid in dict.fromkeys(list(ids) + [s[1] for s in swaps]) for d in days
                        if on(pid, d) and (g := calendar.game_on(players[pid]["team"], d)) and g["tip"] > calendar.now)
            m = next((m for m in league["matchups"] if m["period"] == w + 1 and tid in (m["home"], m["away"])), None)
            opp = (m["away"] if m["home"] == tid else m["home"]) if m else None
            score, done, mids, mswaps = 0.0, 0, ids, swaps
            if tid == me and w > week:
                mids, mswaps = after_plan(league, players, me, plan)
            roster_on = [held_on(mids, mswaps, d, players) for d in days]
            tops, _ = best_streams(players, league["starting"], calendar, days, roster_on, pool, adds_left(league, calendar, tid, w))
            mpts, mst = pts, starts
            if tid == me and w > week:
                mpts, per_day, _ = project_held(mids, mswaps, days, players, league["starting"], calendar)
                mst = sum(n for _, _, n in per_day)
            extra = [sum(t[1] for t in tops.values()) + mpts - pts, sum(t[2] for t in tops.values()) + mst - starts]
            adds = sum(1 for t in tops.values() if t[0])
            if w == week and m:
                score = (m["home_pts"] if m["home"] == tid else m["away_pts"]) or 0.0
                live = live_today(league, players, tid, calendar)
                if live:
                    pts += live["left"]
                    starts += live["starts"]
                done = sum(x["played"] for x in (past or {}).get(tid, []))
                starts += done
                games += done + (live["starts"] if live else 0.0)
            row = {"period": w + 1, "opp": opp, "score": round(score, 1), "points": round(score + pts, 1),
                   "starts": round(starts, 1), "made": done, "games": round(games, 1),
                   "moves": {"points": round(score + pts + extra[0], 1), "starts": round(starts + extra[1], 1), "adds": adds}}
            v = shown.get((w + 1, tid))
            if v:
                best = v.get("stream") or v.get("moves") or v["as_is"]
                row.update(points=v["as_is"]["total"], starts=round(v["as_is"]["starts"] + done, 1))
                row["moves"] = {"points": best["total"], "starts": round(best["starts"] + done, 1), "adds": best.get("adds", 0)}
            rows.append(row)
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


# The site's win chance: a week's final margin lands about WIN_SPREAD * sqrt(both sides' projected points still to
# play) from the morning forecast. Fitted 2026-12-21 on 48 matchups, 336 mornings (research/season_review/win_odds.py):
# 3.08 to 3.31 leaving out each week in turn; favorites given 70-80% won 72%, 80-90% won 79%, 90-97% 78% (50
# mornings, few matchups: a little sure of itself there), over 97% all 72.
WIN_SPREAD = 3.2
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

    # yours with the week plan, when it covers this matchup: the plan handles every IR return itself
    planned = None
    has_plan = plan and plan.get("acts")
    if has_plan and bool(plan.get("next_week")) == bool(ahead) and [lu["date"] for lu in plan["lineups"]] == [str(d) for d in days]:
        ids, today_ids, rosters = set(info["me"]["ids"]), set(info["me"]["today"]), []
        for d in days:
            for day, kind, pid, drop in plan["acts"]:
                if day == str(d):
                    apply_act(ids, kind, pid, drop)
                    if d == calendar.today:
                        apply_act(today_ids, kind, pid, drop)
            rosters.append(sorted(today_ids if d == calendar.today and not ahead else ids))
        views["me"]["moves"] = view(me, rosters, match["me"]["score"], plan["lineups"])
        views["me"]["moves"]["activate"] = [a for a in plan["activate"] if a.get("day")]
        views["me"]["moves"]["adds"] = sum(1 for a in plan["acts"] if a[1] in ("add", "stash"))
        planned = views["me"]["moves"]["total"]
    elif ahead and has_plan and not plan.get("next_week"):
        ids, swaps = after_plan(league, players, me, plan)       # next week: your roster once this week's planned moves are made
        views["me"]["moves"] = view(me, [held_on(ids, swaps, d, players) for d in days], match["me"]["score"])
        views["me"]["moves"]["activate"] = [a for a in plan["activate"] if a.get("day")]
        views["me"]["moves"]["carried"] = True
        planned = views["me"]["moves"]["total"]
    if ahead and not (planned is not None and plan.get("next_week")):
        # next week isn't planned yet: what streaming it would be worth, worked out as theirs is
        ids, swaps = after_plan(league, players, me, plan)
        here = [held_on(ids, swaps, d, players) for d in days]
        mine, out = best_streams(players, starting, calendar, days, here, pool, info["me"]["left"])
        views["me"]["stream"] = view(me, [swap(r, out, mine[d][0]) if mine.get(d, (None,))[0] else r for d, r in zip(days, here)], match["me"]["score"])
        views["me"]["stream"]["adds"] = sum(1 for t in mine.values() if t[0])

    # theirs: anyone in IR back on his projected return (`held`), then their streaming ceiling (best_streams)
    held_days = info["them"]["as_is"]
    act = [{"id": pid, "drop": out, "day": str(d)} for d, pid, out in info["them"]["swaps"] if d <= days[-1]] if days else []
    tops, drop = best_streams(players, starting, calendar, days, held_days, pool, info["them"]["left"])
    threat, rosters = [], []
    for d, here in zip(days, held_days):
        top = tops.get(d)
        if top is not None:
            threat.append([str(d), top[0], round(top[1], 1)])
        rosters.append(swap(here, drop, top[0]) if top and top[0] else here)
    views["them"]["moves"] = view(opp, rosters, match["them"]["score"])
    views["them"]["moves"]["activate"] = act
    views["them"]["moves"]["adds"] = sum(1 for t in threat if t[1])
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


def week_left(match):
    """The share of both sides' projected points still to be played: 1 for a week not started. The toss-up band
    shrinks with its square root, as the spread of a sum of games does (2026-12-21: it stayed at 10% of
    the full total on the last day, when a 60-point lead with one day left is close to safe)."""
    sides = [match.get("me") or {}, match.get("them") or {}]
    total = sum(x.get("projected") or 0.0 for x in sides)
    return min(1.0, sum(x.get("remaining") or 0.0 for x in sides) / total) if total and not match.get("ahead") else 1.0


def win_chance(margin, left):
    """The chance a projected margin holds up with `left` points still to play, both sides together (WIN_SPREAD)."""
    if left < 1:
        return 1.0 if margin > 0 else 0.0 if margin < 0 else 0.5
    return 0.5 * (1 + math.erf(margin / (WIN_SPREAD * left ** 0.5) / 2 ** 0.5))


def h2h_calls(players, match, h, calendar, me_pts, them_pts, planned, plan=None):
    """The calls a matchup suggests, each with an urgency (URGENCY), a deadline when there is one and
    the reason. Judgment on top of the numbers: the toss-up band (H2H_CLOSE) is a guess."""
    calls = []
    margin = (planned if planned is not None else me_pts) - them_pts
    band = H2H_CLOSE * max(them_pts, 1.0) * week_left(match) ** 0.5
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
        p = win_chance(margin, sum((match.get(k) or {}).get("remaining", 0.0) for k in ("me", "them")))
        word = "Toss-up" if 0.35 <= p <= 0.65 else "Favored, not safe" if p > 0.5 else "Behind, within reach"
        calls.append({"urgency": "soon", "title": "%s: every start counts %s" % (word, days_word),
                      "why": "The margin %s is %+d, about %d%% to win, and inside the band where the week is still open (±%d) once their streaming (up to %d) is counted. "
                             "Make each planned add before its tip-off and recheck injury news before each lock." % (what, margin, round(100 * p), band, reach)})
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
    # the plan says when to make each IR move, and who makes way
    plan = plan or None
    into = {a["id"]: a for a in (plan or {}).get("to_ir", [])}
    for a in acts:
        a["now_label"] = None
        if a["kind"] == "to_ir" and a["player"] in into:
            t = into[a["player"]]
            a.update(by=t["by"], when=when_label(t["when"], t["day"], calendar), why=t["when"]["why"],
                     urgency="now" if t["when"]["early"] is None and t["by"] and t["by"] - calendar.now <= 86400 else "soon", **{"from": t["when"]["from"]})
    for a in (plan or {}).get("activate", []):
        act = next((x for x in acts if x["kind"] == "ir_blocked" and x["player"] == a["id"]), None)
        if act and not a["day"]:
            act.update(urgency="optional", by=None, when="Not this week",
                       why="The week plan leaves him in IR this week: activating him would cost a streaming "
                           "spot more than the adds it would allow. ESPN blocks every add and claim until he is out of IR.")
        elif a["day"]:
            w, puts = a["when"], [x["id"] for x in into.values() if x["day"] <= a["day"]]
            detail = ("Drop %s for him." % name(players, a["drop"]) if a["drop"]
                      else "%s to IR first: that opens the spot, so nobody is dropped." % " and ".join(name(players, x) for x in puts) if puts
                      else "He goes into the open roster spot.")
            due = not w["from"] or w["from"] <= calendar.now
            new = {"drop": a["drop"], "urgency": "now" if due and w["by"] and w["by"] - calendar.now <= 86400 else "soon", "from": w["from"], "by": w["by"],
                   "when": when_label(w, a["day"], calendar), "detail": detail, "why": w["why"]}
            if act:
                act.update(new, title="Activate %s from IR%s" % (name(players, a["id"]), "" if act["title"].startswith("Activate") else ": he is no longer Out, so ESPN blocks your adds"))
            elif (parse_day(a["day"]) - calendar.today).days <= TIMING_DAYS:
                acts.append(dict(new, kind="ir_blocked", player=a["id"], title="Activate %s from IR for %s" % (name(players, a["id"]), parse_day(a["day"]).strftime("%A"))))
    for a in acts:
        a.pop("now_label", None)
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
        acts.append(dict(upgrade_action(players, ups, waivers), when=move_when(players, calendar, ups["list"][0]["id"], ups["drop"])))
    if stash_list["free_ir"] > 0 and stash_list["list"]:
        st = stash_action(league, players, me, stash_list, waivers, calendar)
        planned = next((m for m in (plan or {}).get("moves", []) if m["kind"] == "stash" and m["id"] == st["player"]), None)
        if planned and planned["by"]:
            if not st["by"] or planned["by"] < st["by"]:
                st["by"] = planned["by"]
            st["drop"], st["when"] = planned["drop"], when_label(planned["when"], planned["day"], calendar)
            st["steps"][0] = "%s him%s." % ("Claim" if planned["when"]["slot"] == "claim" else "Add",
                                            ", dropping %s" % name(players, planned["drop"]) if planned["drop"] else " into your open roster spot")
            cost = (plan or {}).get("stash_cost")
            st["why"] += " It uses one of the week's adds%s." % (
                " and costs this week about %.0f points" % cost if cost and cost >= 1 else " and costs this week nothing" if cost is not None else "")
        acts.append(st)
    if trades and trades["list"] and trades["list"][0]["gain"] >= TRADE_ACTION_GAIN:
        acts.append(trade_action(league, players, trades))
    order, first = {u: i for i, u in enumerate(URGENCY)}, {"to_ir": 0, "ir_blocked": 1}     # IR moves open the way for adds
    acts.sort(key=lambda a: (order[a["urgency"]], a.get("by") or float("inf"), first.get(a["kind"], 2)))
    return acts


def move_when(players, calendar, pid, drop):
    """The window of an add outside the week plan, in words: a claim before the waiver run; an add now when
    the day's rosters are locked already, else right after the day's first tip-off if whoever goes plays today."""
    claim = _claim(players[pid])
    if claim:
        return "Claim now, before %s ET" % clock(claim).replace(" ET", "")
    tip = calendar.first_tip(calendar.today)
    if tip and tip > calendar.now:
        if drop and calendar.game_on(players[drop]["team"], calendar.today) and not calendar.game_on(players[pid]["team"], calendar.today):
            return "Right after today's first tip (%s): %s keeps tonight's game" % (hour(tip), name(players, drop))
        return "Now, before %s ET to count from today" % clock(tip).replace(" ET", "")
    return "Any time now: it counts from tomorrow"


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
    why = w.get("why") or "It counts from %s if made before that day's first tip-off%s." % (day.strftime("%A"), " (%s)" % clock(first) if first else "")
    why += pool_note((plan.get("adds") or {}).get("left"), sum(x["day"] == m["day"] for x in adds), bool(plan.get("next_week")))
    first_up = "".join("First move %s to IR. " % name(players, a["id"]) for a in plan.get("to_ir", []) if a["day"] <= m["day"])
    first_up += "".join("First activate %s from IR%s: ESPN blocks the add until then. " % (
        name(players, a["id"]), " (drop %s)" % name(players, a["drop"]) if a["drop"] else "")
        for a in plan.get("activate", []) if a["day"] and a["day"] <= m["day"])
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
    if w.get("wait") and start and start <= calendar.now:
        title = "Check the injury news, then add %s, counting from %s (%+.0f this week)" % (swap, when, m["gain"])
    elif w.get("wait"):
        title = "Day of: wait for %s's injury news, then add %s (%+.0f this week)" % (day.strftime("%a"), swap, m["gain"])
    elif start and start > calendar.now:
        title = "Add %s after %s's first tip-off, counting from %s (%+.0f this week)" % (
            swap, parse_day(w["eve"]).strftime("%a"), when, m["gain"])
    else:
        title = "Add %s, counting from %s (%+.0f this week)" % (swap, when, m["gain"])
    return {"kind": "stream", "urgency": add_urgency(start, first, calendar), "from": start, "by": first,
            "player": m["id"], "drop": m["drop"], "title": title, "detail": detail, "why": why,
            "when": when_label(w, m["day"], calendar) if w else None}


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
