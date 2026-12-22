"""Rest-of-season values and daily lineups.

    per game   expected minutes x points per minute. Minutes: the board's preseason minutes
               (data/priors.json) blended with his minutes this season, recent games weighted most;
               MINUTES_PRIOR_GAMES sets how fast. Points a minute: the board's preseason rate blended
               with this season's, RATE_PRIOR_MINUTES sets how fast. Fitted and tested on four past
               seasons (research/minutes_backtest.py); players with no preseason minutes keep the
               plain blend of points per game, PRIOR_GAMES
    games      the player's remaining team games in the fantasy season, each with the chance he
               plays it: none before an Out player's expected return, less for a day-to-day
               player's next game, his preseason durability otherwise
    value      points above a waiver pickup over the rest of the season, the draft board's formula
               (playoff weeks count 1.5x, a bust can be dropped). Games missed while Out are not
               charged, since an IR slot can hold him.
"""
import math
import random
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from draftkit import calibrate
from draftkit import season as fantasy_calendar
from draftkit.board import player_value
from draftkit.config import (LONG_ABSENCE_DAYS, LONG_ABSENCE_FACTOR, PLAYOFF_WEEK_WEIGHT, SHORT_ABSENCE_DAYS,
                             SHORT_ABSENCE_FACTOR)

ET = ZoneInfo("America/New_York")

# Weight of the preseason projection, counted in games of this season's play: after PRIOR_GAMES
# games, actual and preseason count equally. Now only for players with no preseason minutes, and
# for the uncertainty (sigma) of every player.
PRIOR_GAMES = 15.0
# The minutes model, fitted on 2021-22 and 2023-26 game logs (research/minutes_backtest.py): his own
# minutes take over fast (after 4 games they count as much as the preseason guess), the last 5
# games count twice the 5 before them, and points a minute need about 400 minutes to count half.
MINUTES_PRIOR_GAMES = 4.0
MINUTES_HALF_LIFE = 5.0      # games
MINUTES_RECENT = 12          # games of minutes looked at, short ones too (leaving out games cut short by an
                             # ejection or early exit was worse in every season: research/cut_short_games.py)
RATE_PRIOR_MINUTES = 400.0
# A player whose recent minutes run MINUTES_BUMP or more over the preseason guess (a new role, or
# covering for a teammate) gets his own minutes trusted twice as fast. Tested on the same four seasons
# (research/teammate_out_minutes.py, 2026-10-25): next week better in all four, rest of season in three,
# waiver picks +1.4 points a week each. Whether a teammate is out added nothing; drops keep the slow weight.
MINUTES_BUMP = 5.0
MINUTES_BUMP_PRIOR_GAMES = 2.0
# Streams only (the user, 2026-11-01: more weight on what is happening now): a near-term number with
# his own minutes trusted after 2 games for everyone, rises and drops alike. In the minutes backtest
# (research/minutes_backtest.py, 2026-10-25) km 2 picked better for the next week (97.9 points a week
# per waiver pick against 96.6) but was worse for the rest of the season, so values keep km 4.
NEAR_PRIOR_GAMES = 2.0
# Streams also lean on his last week's points a game (the user, 2026-12-01: "the weighting on the
# last 7-15 days for a streamer should be weighed higher than the season average"). The stream
# number's minutes already come mostly from his last games (above); points a minute are the season's.
# research/recent_form.py (four past seasons, each held out in turn): 10% on his points a game over
# the last 7 days cut next week's error for waiver-level players in all four (-0.017 to -0.034 points
# a game) and picked +1.3 points a week per pick (-0.0 to +3.6 by season). 25-50% made both worse (a
# week of shooting is mostly noise), as did points a minute pulled hard to the last 7-21 days, or a
# recency-weighted points-a-game average in place of the minutes model. Values keep the season view.
RECENT_FORM_DAYS = 7
RECENT_FORM_WEIGHT = 0.1
FALLBACK_PRIOR_GAMES = 6.0   # players the board never valued: their own games take over quickly
DEEP_BENCH = 12.0            # their per-game prior when ESPN does not project them
FALLBACK_LAST_GAMES = 30.0   # games of last season's average that count as much as DEEP_BENCH
# Share of games for a player with only last season to go on: the 50-game baseline blended with the
# share of his team's games he has played this season, this many team games counting as much as the
# baseline. Backtested 2026-11-05 on 2024-25 and 2025-26 (research/fallback_games.py; unprojected
# players who played last season, checkpoints 10-45 days in): never worse than the flat baseline,
# error cut by half or more for those averaging 15+. Last season's games instead of 50 did worse.
FALLBACK_SHARE_GAMES = 10.0
# Everyone with a preseason games projection: that projection's share blended with the share of his team's
# games he has played since his first one, the projection weighing as many team games as the games it
# projects (72 for a regular; 14 for a deep reserve, who moves fast once he plays every night). Until
# 2026-12-21 the projection never moved: Charles Bassey (GSW), a starter since mid-November, was
# still counted for 21% of his games and valued 0, first in line to be dropped. Backtested on four past
# seasons (research/games_share.py, players at 20+ minutes or 18+ points a game, checkpoints 20 to 100
# days in): squared error 0.0426 against 0.0441, as good or better in every season; projected under 55
# games (12 players) 0.057 against 0.099. A flat weight of 80 games did as well overall, worse on those.
# A player back from an absence that began before the season: ESPN's preseason games projection has
# already taken out the games he was expected to miss, so once he is back his remaining games get the
# after-layoff share (floored at 72, as while he was Out), not the raw projection a second time. Only
# for a player who missed his team's first LATE_RETURN_GAMES games and was projected under
# LATE_RETURN_GP. Tested 2026-11-30 on four past seasons (research/late_return_share.py): those players
# (n 17) played 62% of their team's later games; the raw projection gave 39%, the floor 77% (squared
# error 0.075 against 0.143; the raw share too low in every season). Players projected 60+, or back
# from a layoff that began in season, did better on the raw projection, so they keep it. (Ingram, Nov
# 29: counted for 49% of his remaining games and valued 95 at 32 a game, so the week plan streamed him.)
LATE_RETURN_GAMES = 10
LATE_RETURN_GP = 60.0
LIVE_LOG_LAG = 4 * 3600      # ESPN counts a game from tip-off, the game log only once it is over (~3.5 h later)
DTD_PLAY = 0.6               # chance a day-to-day player plays his next game
# A game the NBA's official injury report tags (it keeps apart what ESPN calls day-to-day): how often
# a tagged player played, two seasons of the 1 PM and 5 PM ET reports (research/injury_tags.py,
# 2026-10-28): Probable 93%, Questionable 50%, Doubtful 3%, Out 0%, the same in both seasons.
# Available is cleared to play: treated as untagged, and it overrides ESPN's day-to-day.
TAG_PLAY = {"Probable": 0.93, "Questionable": 0.5, "Doubtful": 0.03, "Out": 0.0}
# A healthy player's next few games: the season-long share above averages in injuries still to
# come, but in the coming week a player on no injury report rarely sits (rest days, a new knock).
NEAR_TERM_DAYS, NEAR_TERM_PLAY = 7, 0.93
OUT_NO_DATE_DAYS = 7         # an Out player with no expected return is assumed back after a week
REPLACEMENT_FA_RANK = 6      # replacement level: the 6th-best healthy free agent (the board's pad)
FULL_SEASON = 82
OUT_TAGS = {"OUT", "SUSPENSION", "INJURY_RESERVE"}
CAL_FLAGS = ("old", "young", "new_team", "inj_return", "rookie")
LINEUP_SAMPLES = 200         # simulated days of who-plays when more players have games than slots
# Ceiling: his big night, the 90th-percentile game. Across 2023-26 that is 1 + 2.9/sqrt(points a game)
# times his average for a typical player (1.68x at 20 a game, 1.41x at 45), and a player's own spread
# carries over (first third of a season against the rest: correlation 0.5, own spread best at half
# weight after ~25 games), so his own is blended in by games played (scratchpad test, 2026-10-25).
CEIL_SHAPE = 2.9
CEIL_PRIOR_GAMES = 20.0
ROLE_GAMES = 3               # his last few games' minutes: the role he has right now
# Risk appetite for pickups (the user, 2026-10-25: "I'd rather get someone that could drop 50 rather
# than someone who's guaranteed 15"). Adds, streams and the week plan pick on
#     fppg + UPSIDE_RISK x (upside - fppg),  upside = points a game at his last games' minutes (when
#     more than expected), scaled by how much spikier his games are than typical for that average
# A preference, not a better forecast: it gives up some expected points for upside. 0 turns it off.
UPSIDE_RISK = 0.5


def et_date(epoch_s):
    return datetime.fromtimestamp(epoch_s, ET).date()


# The HQ's day runs to 3 AM ET, not midnight, so a late game still going after midnight stays on its
# own night (live points, "today" on the matchup) until it ends (the user, 2026-12-02: Shannon's game
# was at halftime at 12:10 AM and the HQ showed his night as over). It turns over sooner only if ESPN
# has already moved its own scoring day on; ESPN was still on the night before at 2:45 AM on Oct 31
# and at 12:10 AM on Dec 2.
DAY_TURNS_AT = 3    # hour, ET


def hq_day(epoch_s, espn_day=None):
    """The HQ's day at a moment: the ET date, or the night before until DAY_TURNS_AT, unless ESPN's
    scoring day (espn_day) has already turned over to today's date."""
    t = datetime.fromtimestamp(epoch_s, ET)
    if espn_day == t.date():
        return espn_day
    return (t - timedelta(hours=DAY_TURNS_AT)).date()


def parse_day(s):
    return date(*map(int, s[:10].split("-")))


class Calendar:
    """The fantasy calendar from the NBA schedule: matchup weeks, each team's remaining games."""

    def __init__(self, games, periods, final_period, regular_weeks, now=None, espn_period=None):
        """espn_period: ESPN's current scoring period (1 = opening night), so the day can follow
        ESPN when it turns over before DAY_TURNS_AT (hq_day)."""
        self.now = int(now or time.time())
        self.by_team = defaultdict(list)
        for g in games:
            day = et_date(g["tip"])
            for team, opp, home in ((g["home"], g["away"], True), (g["away"], g["home"], False)):
                if team:
                    self.by_team[team].append({"id": g["id"], "tip": g["tip"], "date": day, "opp": opp,
                                               "home": home, "tbd": g.get("tbd", False)})
        dates = {t: sorted({str(x["date"]) for x in gs}) for t, gs in self.by_team.items()}
        self.weeks = fantasy_calendar.matchup_weeks(dates, periods, final_period)
        self.start, self.end = self.weeks[0][0], self.weeks[-1][1]
        self.today = hq_day(self.now, self.start + timedelta(days=espn_period - 1) if espn_period else None)
        self.regular = regular_weeks
        self.cup = fantasy_calendar.cup_week(dates, self.weeks)
        self.scheduled = {t: len(gs) for t, gs in self.by_team.items()}
        self.by_day = {(t, g["date"]): g for t, gs in self.by_team.items() for g in gs}
        self._tips = None

    def game_on(self, team, day):
        return self.by_day.get((team, day))

    def week_of(self, day):
        for i, (lo, hi) in enumerate(self.weeks):
            if lo <= day <= hi:
                return i
        return None

    def current_week(self):
        """Index of the matchup week in play (the first one before the season starts)."""
        if self.today < self.start:
            return 0
        return self.week_of(self.today)

    def weight(self, week):
        return 1.0 if week < self.regular else PLAYOFF_WEEK_WEIGHT

    def played(self, team):
        """A team's fantasy-season games already tipped off."""
        return [g for g in self.by_team.get(team, []) if g["tip"] <= self.now and g["date"] >= self.start]

    def remaining(self, team):
        """A team's games not yet tipped off, inside the fantasy season."""
        return [g for g in self.by_team.get(team, []) if g["tip"] > self.now and g["date"] <= self.end]

    def unscheduled(self, team):
        """NBA Cup knockout-round games every team plays but the schedule does not list yet; they
        fall in the Cup week. -> count still to come."""
        if self.cup is None or self.today > self.weeks[self.cup][1]:
            return 0
        return max(0, FULL_SEASON - self.scheduled.get(team, FULL_SEASON))

    def days_left_in_week(self, week=None):
        week = self.current_week() if week is None else week
        if week is None:
            return []
        lo, hi = self.weeks[week]
        d = max(lo, self.today)
        out = []
        while d <= hi:
            out.append(d)
            d += timedelta(days=1)
        return out

    def days_left(self):
        """Every day from today (or opening night) to the end of the fantasy season."""
        d, out = max(self.start, self.today), []
        while d <= self.end:
            out.append(d)
            d += timedelta(days=1)
        return out

    def first_tip(self, day):
        if self._tips is None:
            self._tips = {}
            for gs in self.by_team.values():
                for g in gs:
                    self._tips[g["date"]] = min(g["tip"], self._tips.get(g["date"], g["tip"]))
        return self._tips.get(day)


def durability(cal, espn_gp, flags, after_layoff=False):
    """Share of his team's games a player plays once available, the draft board's way: ESPN's
    games projection as calibrated on past seasons. After a layoff ESPN's total has usually netted
    the absence out already, so it is floored at 72 as on the board."""
    f = {k: (k in flags) for k in CAL_FLAGS}
    healthy = max(72.0, espn_gp) if after_layoff else espn_gp
    return max(0.15, min(0.92, calibrate.apply_games(cal, healthy, f) / 82.0))


def late_return(team, espn_gp, source, gp, games_played, game_days, calendar):
    """Whether a player's season began after his team's first LATE_RETURN_GAMES games, with a preseason
    games projection under LATE_RETURN_GP (see the constants). Needs his whole game log with dates: a
    log missing early games (fewer games logged than he has played) could look like a late start. The
    flat games guess for players with no projection is not a netted absence, so it never counts."""
    if source not in ("draft board", "ESPN projection") or espn_gp >= LATE_RETURN_GP or not gp or not game_days:
        return False
    now = getattr(calendar, "now", None)
    live = now and any(0 <= now - g.get("tip", 0) < LIVE_LOG_LAG for g in calendar.by_team.get(team, []))
    if None in game_days or len(game_days) != len(games_played or []) or len(game_days) < gp - (1 if live else 0):
        return False
    first = min(game_days)
    missed = sum(1 for g in calendar.by_team.get(team, []) if calendar.start <= g["date"] < first)
    return missed >= LATE_RETURN_GAMES


def share_so_far(base, espn_gp, team, gp, game_days, calendar):
    """His share of his team's remaining games: the preseason share (base) blended with the share he has
    played since his first game, the projection counting for espn_gp team games. game_days: the date of
    each game (None: counted from the team's first game)."""
    played = calendar.played(team) if team in calendar.by_team else []
    if game_days and None not in game_days:
        first = min(game_days)
        played = [g for g in played if g["date"] >= first]
    n = len(played)
    if not gp or not n:
        return base
    return (n * min(0.92, gp / n) + espn_gp * base) / (n + espn_gp)


def comeback(out_days):
    """Share of the games after an expected return that a player is really back for. Players on a
    long layoff come back later than announced more often than not (the draft board's factors).
    Held in an IR slot, a late return costs only those games: once back he plays at his usual rate,
    so this scales games, not the per-game bar."""
    if out_days is None:
        return 1.0
    return (LONG_ABSENCE_FACTOR if out_days >= LONG_ABSENCE_DAYS
            else SHORT_ABSENCE_FACTOR if out_days >= SHORT_ABSENCE_DAYS else 1.0)


def blend(prior, sigma, gp, actual, k):
    """Preseason projection and this season's average, weighted by games played."""
    if gp and actual is not None:
        w = gp / (gp + k)
        return prior + w * (actual - prior), sigma * math.sqrt(k / (k + gp))
    return prior, sigma


def typical_ceiling(fppg):
    """The 90th-percentile game over the average, for a typical player at this average."""
    return 1 + CEIL_SHAPE / math.sqrt(max(fppg, 5.0))


def ceiling(fppg, points):
    """His 90th-percentile game: the typical shape at his average, blended with his own games'."""
    ratio = typical_ceiling(fppg)
    if len(points) >= 2 and sum(points) > 0:
        xs = sorted(points)
        i = 0.9 * (len(xs) - 1)
        lo = int(i)
        own = (xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (i - lo)) / (sum(xs) / len(xs))
        ratio += len(xs) / (len(xs) + CEIL_PRIOR_GAMES) * (own - ratio)
    return fppg * ratio


def upside(r):
    """Points a game the pickup logic values him at under UPSIDE_RISK (see the constant)."""
    if r["fppg"] <= 0:
        return r["fppg"]
    up = r["role"] * (r["ceiling"] / r["fppg"]) / typical_ceiling(r["fppg"])
    return r["fppg"] + UPSIDE_RISK * (up - r["fppg"])


def minutes_rate(prior_mpg, prior_rate, games, season, k=None, capped=None):
    """Expected minutes and points a minute. games: [(fantasy points, minutes)] of his games this
    season, oldest first (may miss early ones); season: [games, minutes, points per game] totals.
    k: games of his own play that count as much as the preseason minutes (default: the shipped
    weights). capped: one flag per game in `games`, True for games played under a minutes limit (a
    season note's minutes_limit): they count for points a minute but not for minutes.
    -> (minutes, rate, minutes weight of his own play)."""
    gp = season[0] if season and season[0] else 0
    if capped and any(capped):
        free = [g for g, c in zip(games, capped) if not c]
        gp = len(free) + max(0, gp - len(games))   # games before the log began count as uncapped
        recent = free[-MINUTES_RECENT:]
        prior_only = not recent
    else:
        recent, prior_only = games[-MINUTES_RECENT:], False
    if prior_only:
        played = None
    elif recent:
        ws = [0.5 ** ((len(recent) - 1 - i) / MINUTES_HALF_LIFE) for i in range(len(recent))]
        played = sum(w * m for w, (_, m) in zip(ws, recent)) / sum(ws)
    elif gp:
        played = season[1]
    else:
        played = None
    tot_min = season[0] * season[1] if season and season[0] else sum(m for _, m in games)
    tot_pts = season[0] * season[2] if season and season[0] else sum(f for f, _ in games)
    rate = (prior_rate * RATE_PRIOR_MINUTES + tot_pts) / (RATE_PRIOR_MINUTES + tot_min)
    if played is None:
        return prior_mpg, (rate if tot_min else prior_rate), 0.0
    n = min(MINUTES_RECENT, max(gp, len(recent)))
    if k is None:
        k = MINUTES_BUMP_PRIOR_GAMES if played - prior_mpg >= MINUTES_BUMP else MINUTES_PRIOR_GAMES
    w = n / (n + k)
    mins = prior_mpg + w * (played - prior_mpg)
    return mins, rate, w


def limit_factor(note, mins, day):
    """Share of his usual points in a game on `day` (a date) under a season note's minutes_limit
    ({"mpg": cap, "until": "YYYY-MM-DD"}): cap / his expected minutes, at most 1; 1 after `until`."""
    lim = note.get("minutes_limit")
    if not lim or not mins or day > parse_day(lim["until"]):
        return 1.0
    return min(1.0, float(lim["mpg"]) / mins)


def game_pts(p, day):
    """Expected points if he plays on `day` (a date or YYYY-MM-DD): his points a game, cut on days
    under a minutes limit."""
    return p["ros"]["fppg"] * (p["ros"].get("limit") or {}).get(str(day), 1.0)


def absence(player, injury, note, today, season_end):
    """-> (out: bool, back: date or None, season_over: bool). An Out tag on either ESPN's fantasy
    player or the NBA injury report counts; the note's date beats ESPN's estimate."""
    tag = player.get("status")
    inj = injury or {}
    out = tag in OUT_TAGS or inj.get("status") == "Out" or inj.get("fantasy") in ("OUT", "OFS")
    if not out:
        return False, None, False
    back = note.get("out_until") or inj.get("return")
    back = parse_day(back) if back else today + timedelta(days=OUT_NO_DATE_DAYS)
    over = inj.get("fantasy") == "OFS" or back > season_end
    return True, back, over


def game_odds(player, games, injury, note, today, season_end, base_share, back_share, back_factor, first_day=None):
    """Chance he plays each remaining game. -> [(game, p, absent, games factor)]: absent marks games
    he misses while Out (an IR slot can cover those); the factor is the comeback discount on the
    games after an expected return."""
    out, back, over = absence(player, injury, note, today, season_end)
    first_day = first_day or today
    tags = player.get("tags") or {}
    first = str(games[0]["date"]) if games else None
    dtd = not out and player.get("status") == "DAY_TO_DAY" and tags.get(first) != "Available"
    rate = (note.get("games_rate") or 1.0)
    odds = []
    play = note.get("play") or {}   # a season note's own odds for a game (the user's call) beat everything
    for i, g in enumerate(games):
        tag = TAG_PLAY.get(tags.get(str(g["date"])))
        if str(g["date"]) in play:
            odds.append((g, float(play[str(g["date"])]), False, 1.0))
        elif tag is not None and not over:
            odds.append((g, tag * rate, out and g["date"] < back and not tag, 1.0))
        elif out and (over or g["date"] < back):
            odds.append((g, 0.0, True, 1.0))
        elif out:
            odds.append((g, back_share * rate * back_factor, False, back_factor))
        elif dtd and i == 0:
            odds.append((g, DTD_PLAY * rate, False, 1.0))
        elif (g["date"] - max(today, first_day)).days < NEAR_TERM_DAYS:
            odds.append((g, max(base_share, NEAR_TERM_PLAY) * rate, False, 1.0))
        else:
            odds.append((g, base_share * rate, False, 1.0))
    return odds


def best_lineup(cands, slots):
    """Highest-scoring legal lineup. cands: [(pid, points, eligible slot names)]; slots: the
    starting slot names, repeated per count. Players who can fill the slots form a matroid, so
    taking the best player that still fits, in order, is optimal. -> ({slot index: pid}, points)."""
    elig = {pid: set(e) for pid, _, e in cands}
    owner = {}

    def place(pid, seen):
        for i, s in enumerate(slots):
            if s in elig[pid] and i not in seen:
                seen.add(i)
                if i not in owner or place(owner[i], seen):
                    owner[i] = pid
                    return True
        return False

    total = 0.0
    for pid, pts, _ in sorted(cands, key=lambda c: -c[1]):
        if pts > 0 and place(pid, set()):
            total += pts
    return owner, total


def lean_recent(near, games_played, game_days, today):
    """The stream number moved RECENT_FORM_WEIGHT toward his points a game over the last
    RECENT_FORM_DAYS days (games he played); unchanged with no such game or no dates."""
    if not game_days or len(game_days) != len(games_played or []):
        return near
    form = [f for (f, m), d in zip(games_played, game_days) if m > 0 and d and (today - d).days <= RECENT_FORM_DAYS]
    return near + RECENT_FORM_WEIGHT * (sum(form) / len(form) - near) if form else near


def value_player(p, priors, injuries, notes, calendar, cal_fit, games_played=None, game_days=None):
    """Fill p["ros"] (and p["odds"], used for lineups) for one normalized player. games_played:
    [(fantasy points, minutes)] of his games this season, oldest first (the game log); game_days: the
    date of each (for a season note's minutes_limit and the late-return share, late_return)."""
    prior = priors["players"].get(str(p["id"]))
    note = notes.get(p["id"]) or {}
    lim = note.get("minutes_limit")
    capped = ([d <= parse_day(lim["until"]) for d in game_days]
              if lim and game_days and len(game_days) == len(games_played or []) else None)
    proj, season, last = p["stats"].get("proj"), p["stats"].get("season"), p["stats"].get("last")
    pmpg = None
    if prior:
        pfppg, sigma, k = prior["fppg"], prior["sigma"], PRIOR_GAMES
        espn_gp, flags, source = prior["espn_gp"], prior["flags"], "draft board"
        pmpg = prior.get("mpg")
    else:
        # the board never valued him: ESPN's projection scaled as the board scaled its fringe, else
        # last season's average pulled toward a deep-bench level by how many games it came from
        ratio = priors.get("fallback_ratio", 0.92)
        sigma, k, flags = priors.get("default_sigma", 5.4) * 1.2, FALLBACK_PRIOR_GAMES, []
        if proj and proj[0]:
            pfppg, espn_gp, source = ratio * proj[2], proj[0], "ESPN projection"
            pmpg = proj[1]
        elif last and last[0]:
            w = last[0] / (last[0] + FALLBACK_LAST_GAMES)
            pfppg, espn_gp, source = DEEP_BENCH + w * (ratio * last[2] - DEEP_BENCH), 50.0, "last season"
        else:
            pfppg, espn_gp, source = DEEP_BENCH, 40.0, "default"
    gp, actual = (season[0], season[2]) if season and season[0] else (0, None)
    fppg, sd = blend(pfppg, sigma, gp, actual, k)
    mins, rate, own_weight = None, None, (gp / (gp + k) if gp else 0.0)
    near = fppg
    if pmpg and pmpg > 0:
        mins, rate, own_weight = minutes_rate(pmpg, pfppg / pmpg, games_played or [], season, capped=capped)
        fppg = mins * rate
        near_mins = minutes_rate(pmpg, pfppg / pmpg, games_played or [], season, k=NEAR_PRIOR_GAMES, capped=capped)[0]
        near = near_mins * rate
    else:
        near_mins = mins
    near = lean_recent(near, games_played, game_days, calendar.today)
    fppg += note.get("fppg_delta") or 0.0
    near += note.get("fppg_delta") or 0.0
    free = [g for g, c in zip(games_played or [], capped or [False] * len(games_played or [])) if not c]
    recent = [m for _, m in free if m > 0][-ROLE_GAMES:]

    def role_at(pts, m):
        """Points a game at his last few games' minutes, when he has been playing more than m."""
        if m and rate and recent and sum(recent) / len(recent) > m:
            return pts + rate * (sum(recent) / len(recent) - m)
        return pts
    role = role_at(fppg, mins)

    games = calendar.remaining(p["team"]) if p["team"] in calendar.by_team else []
    out, back, over = absence(p, injuries.get(p["id"]), note, calendar.today, calendar.end)
    out_days = (back - calendar.today).days if out and back else None
    base_share = durability(cal_fit, espn_gp, flags,
                            after_layoff=late_return(p["team"], espn_gp, source, gp, games_played, game_days, calendar))
    if source == "last season" and gp:
        team_gp = len(calendar.played(p["team"])) if p["team"] in calendar.by_team else 0
        if team_gp:
            seen = min(0.92, gp / team_gp)
            base_share = (team_gp * seen + FALLBACK_SHARE_GAMES * base_share) / (team_gp + FALLBACK_SHARE_GAMES)
    elif source in ("draft board", "ESPN projection"):
        base_share = share_so_far(base_share, espn_gp, p["team"], gp, game_days, calendar)
    back_share = durability(cal_fit, espn_gp, flags, after_layoff=True) if out else base_share
    factor = comeback(out_days) if out else 1.0
    odds = game_odds(p, games, injuries.get(p["id"]), note, calendar.today, calendar.end, base_share, back_share, factor,
                     first_day=calendar.start)

    limit = {str(g["date"]): limit_factor(note, mins, g["date"]) for g, _, missed, _ in odds if not missed}
    limit = {d: round(x, 3) for d, x in limit.items() if x < 1.0}
    weighted = played = playoff = absent = team_w = cut = 0.0
    for g, prob, missed, gf in odds:
        week = calendar.week_of(g["date"])
        w = calendar.weight(week)
        if missed:
            absent += w
            continue
        team_w += w * gf
        lf = limit.get(str(g["date"]), 1.0)
        weighted += prob * w * lf       # a capped game counts as part of one in the season value
        played += prob
        cut += prob * (1 - lf)
        if week >= calendar.regular:
            playoff += prob
    extra = calendar.unscheduled(p["team"]) if not over else 0
    if extra and calendar.cup is not None:
        w = calendar.weight(calendar.cup)
        cup_back = not out or calendar.weeks[calendar.cup][0] >= back
        if cup_back:
            gf = factor if out else 1.0
            share = back_share if out else base_share
            team_w += extra * w * gf
            weighted += extra * w * share * gf
            played += extra * share * gf
        else:
            absent += extra * w

    p["odds"] = {str(g["date"]): round(prob, 3) for g, prob, _, _ in odds}
    p["ros"] = {"fppg": round(fppg, 2), "sigma": round(sd, 2), "prior": round(pfppg, 2), "prior_from": source,
                "prior_weight": round(1 - own_weight, 2),
                "mpg": round(mins, 1) if mins is not None else None,
                "rate": round(rate, 3) if rate is not None else None,
                "games": round(played, 1), "playoff_games": round(playoff, 1), "team_games": len(games) + extra,
                "absent": round(absent, 1), "share": round(weighted / team_w, 3) if team_w else 0.0,
                "_team_w": team_w, "out": out, "back": str(back) if out and back else None, "season_over": over,
                "points": round((played - cut) * fppg),
                "ceiling": round(ceiling(fppg, [f for f, m in free if m > 0]), 1), "role": round(role, 2)}
    if limit:
        p["ros"]["limit"] = limit        # {day: share of his points a game}, see game_pts
    p["ros"]["upside"] = round(upside(p["ros"]), 2)
    p["ros"]["near"] = round(near, 2)          # streams: see NEAR_PRIOR_GAMES, RECENT_FORM_WEIGHT
    p["ros"]["near_up"] = round(upside(dict(p["ros"], fppg=near, role=role_at(near, near_mins))), 2)
    return p


def finish_values(players, replacement):
    """Value every player against the replacement level, now that it is known."""
    for p in players:
        r = p["ros"]
        team_w = r.pop("_team_w")
        if team_w <= 0 or r["share"] < 0.05:
            r["value"], r["bar"], r["value_up"] = 0.0, None, 0.0
            continue
        value, bar = player_value(r["fppg"], r["sigma"], r["share"], team_w, replacement)
        r["value"], r["bar"] = round(value, 1), round(bar, 1)
        r["value_up"] = round(player_value(r["upside"], r["sigma"], r["share"], team_w, replacement)[0], 1)


def replacement_level(free_agents):
    """The ROS points per game of the REPLACEMENT_FA_RANK-th best free agent who is playing."""
    healthy = sorted((p["ros"]["fppg"] for p in free_agents if not p["ros"]["out"] and p["ros"]["games"] > 0),
                     reverse=True)
    if not healthy:
        return 20.0
    return healthy[min(len(healthy) - 1, REPLACEMENT_FA_RANK - 1)]


_draws = {}


def draws(day, pid, n):
    """n fixed uniform draws for one player on one day: the same on every refresh, and shared by
    every roster he is tried on, so comparing two rosters is not swamped by sampling noise."""
    key = (day, pid)
    u = _draws.get(key)
    if u is None or len(u) < n:
        rng = random.Random("%s:%s" % (day, pid))
        u = _draws[key] = [rng.random() for _ in range(n)]
    return u


@lru_cache(maxsize=200_000)
def fit(masks):
    """Which players start when taken best first: masks, each player's eligible slots as bits, in order of
    points. -> the positions in `masks` of those who fit together (best_lineup's choice, without the slots)."""
    owner, used, chosen = {}, 0, []

    def place(i, seen):
        nonlocal used
        free = masks[i] & ~used
        if free:
            bit = free & -free
            owner[bit] = i
            used |= bit
            return True, seen
        m = masks[i]
        while m & ~seen:
            bit = (m & ~seen) & -(m & ~seen)
            seen |= bit
            ok, seen = place(owner[bit], seen)
            if ok:
                owner[bit] = i
                return True, seen
        return False, seen
    for i, m in enumerate(masks):
        if m and place(i, 0)[0]:
            chosen.append(i)
    return tuple(chosen)


def lineup_day(cands, slots, day, samples=LINEUP_SAMPLES):
    """One day's starts. cands: [(pid, chance he plays, points per game, eligible slots)].
    The manager sets the lineup knowing who plays (lineups lock per game, after the injury news),
    so the day is simulated: who plays is drawn, the best lineup of those is started. With
    samples=0, the lineup is picked on expected points instead (quicker, for screening).
    -> (expected points, {pid: expected starts})."""
    if not cands:
        return 0.0, {}
    owner, _ = best_lineup([(c[0], 1.0, c[3]) for c in cands], slots)
    if len(owner) == len(cands):              # all of them fit: whoever plays starts
        return sum(c[1] * c[2] for c in cands), {c[0]: c[1] for c in cands}
    if not samples:
        owner, pts = best_lineup([(c[0], c[1] * c[2], c[3]) for c in cands], slots)
        on = set(owner.values())
        return pts, {c[0]: c[1] for c in cands if c[0] in on}
    order = sorted((c for c in cands if c[2] > 0), key=lambda c: -c[2])
    masks = [sum(1 << i for i, s in enumerate(slots) if s in c[3]) for c in order]
    on = [[x < c[1] for x in draws(day, c[0], samples)[:samples]] for c in order]
    total, starts = 0.0, defaultdict(float)
    for plays, n in Counter(zip(*on)).items():       # many draws leave the same players: each set is solved once
        here = [j for j, x in enumerate(plays) if x]
        for k in fit(tuple(masks[j] for j in here)):
            c = order[here[k]]
            total += n * c[2]
            starts[c[0]] += n
    return total / samples, {pid: n / samples for pid, n in starts.items()}


def project_days(pids, days, players, slots, calendar, now=None, samples=LINEUP_SAMPLES, weighted=False):
    """A roster's best daily lineups over `days`, counting only games not yet tipped off.
    -> (points, [(day, points, expected starts)], {pid: [expected starts, points from starts]}).
    weighted: playoff-week points count PLAYOFF_WEEK_WEIGHT times, as in the values."""
    now = now or calendar.now
    total, per_day, by_player = 0.0, [], defaultdict(lambda: [0.0, 0.0])
    for day in days:
        cands = []
        for pid in pids:
            p = players.get(pid)
            if not p:
                continue
            g = calendar.game_on(p["team"], day)
            if not g or g["tip"] <= now:
                continue
            prob = p["odds"].get(str(day), 0.0)
            if prob > 0:
                cands.append((pid, prob, game_pts(p, day), p["slots"]))
        pts, starts = lineup_day(cands, slots, str(day), samples)
        w = calendar.weight(calendar.week_of(day)) if weighted else 1.0
        total += w * pts
        fppg = {c[0]: c[2] for c in cands}
        for pid, s in starts.items():
            by_player[pid][0] += s
            by_player[pid][1] += s * fppg[pid]
        per_day.append((str(day), round(pts, 1), round(sum(starts.values()), 1)))
    return total, per_day, dict(by_player)
