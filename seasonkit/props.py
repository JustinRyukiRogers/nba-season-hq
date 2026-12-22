"""DraftKings' player prop lines, rebuilt into this league's points, for streams.

ESPN's core API carries DraftKings' player props for every NBA game, free and without a login: points,
rebounds, assists, 3s and their combos for about 15 players a game (steals and blocks for a few), two
entries per player and market (the over first, then the under), each with a line and a decimal price.
DraftKings posts a game's lines the evening before, roughly a day ahead (later tip-offs later), and
moves them through game day. A star with no points line is usually out or doubtful.

One game's number, in the league's scoring (research/season_review/props_test.py):
    each market's mean = line + gap + spread x the normal quantile of the over's de-vigged price
        (gap, and spread as a + b sqrt(line), per market: data/props_fit.json, from props_fit.py)
    a combo line fills a missing single (points + rebounds less points, say)
    minutes the lines imply = (points + rebounds + assists from the lines) / his rate of the three a
        minute (this season, last season at half weight, PRIOR_MIN league-average minutes)
    markets without a line (turnovers always, steals and blocks mostly) = his rate a minute x those minutes
    shot makes and misses = his shooting points per point scored x the points mean
On this season's games (Oct 20 - Dec 3) it forecast free agents' games better than the HQ's stream
number (error 0.42 lower on opening lines, 0.58 on closing; se 0.10) and picked better streams (each
day's best 3 free agents +3.3 points a pick, se 1.3). The gain is points a minute (role, usage,
matchup), not minutes. advice.stream_view blends it into streams (PROPS_BLEND).
"""
import json
import math
import urllib.error
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from statistics import NormalDist

from draftkit import espn
from draftkit.config import (AST, BLK, DATA, DEFAULT_SCORING, FGA, FGM, FTA, FTM, MIN, PTS, REB, STL, TO, TPA, TPM,
                             read_json)

from . import model

URL = ("https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/%s/competitions/%s"
       "/odds/100/propBets")         # 100: DraftKings
MARKETS = {"Total Points": "pts", "Total Rebounds": "reb", "Total Assists": "ast", "Total 3-Point Field Goals": "tpm",
           "Total Steals": "stl", "Total Blocks": "blk", "Total Points and Rebounds": "pr",
           "Total Points and Assists": "pa", "Total Assists and Rebounds": "ar",
           "Total Points, Rebounds, and Assists": "pra"}
COMBO = {"pr": ("pts", "reb"), "pa": ("pts", "ast"), "ar": ("ast", "reb"), "pra": ("pts", "reb", "ast")}
STAT = {"pts": PTS, "reb": REB, "ast": AST, "tpm": TPM, "stl": STL, "blk": BLK, "to": TO}
SHOTS = (FGM, FGA, FTM, FTA, TPA)
FIT = DATA / "props_fit.json"
PRIOR_MIN = 100.0          # league-average minutes behind a player's rates a minute
PRIOR_PTS = 100.0          # league-average points behind his shooting points per point
LAST_W = 0.5               # last season counts half
LEAGUE_MIN = 20000.0       # this season's pool minutes before its own league rates replace last season's
AHEAD = 36 * 3600          # games tipping within this are looked up
MAX_AGE = 30 * 60          # a game's lines are fetched again after this (they move through game day)
KEEP = 36 * 3600           # a game's last lines are kept this long after tip-off
WORKERS = 6
TIMEOUT = 10               # seconds a request may take; a game that fails keeps its last lines until the next refresh
N01 = NormalDist()


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def game_lines(gid):
    """One game's player props -> [[athlete id, market, entry (0 over, 1 under), line, decimal price]]."""
    rows, seen, page, pages = [], defaultdict(int), 1, 1
    while page <= pages:
        data = json.loads(espn.http_get(URL % (gid, gid), {"lang": "en", "region": "us", "limit": 1000, "page": page},
                                        {"Accept": "application/json"}, timeout=TIMEOUT, retries=0))
        pages = data.get("pageCount") or 1
        for it in data.get("items") or []:
            m = MARKETS.get((it.get("type") or {}).get("name"))
            ref = (it.get("athlete") or {}).get("$ref") or ""
            if not m or "/athletes/" not in ref:
                continue
            aid = int(ref.split("/athletes/")[1].split("?")[0])
            rows.append([aid, m, seen[(aid, m)], _num(((it.get("current") or {}).get("target") or {}).get("value")),
                         _num(((it.get("odds") or {}).get("decimal") or {}).get("value"))])
            seen[(aid, m)] += 1
        page += 1
    return rows


def update(cache, games, now, problems):
    """Fetch the lines of games tipping in the next AHEAD seconds: again once MAX_AGE old, or every
    refresh while a game has none. A game keeps the last lines seen before its tip-off for KEEP.
    cache: {game id: {"at", "tip", "rows"}} (cache/props.json). -> the cache to save."""
    keep = {gid: c for gid, c in cache.items() if c["tip"] > now - KEEP}
    todo = [g for g in games if now < g["tip"] <= now + AHEAD
            and (not (keep.get(str(g["id"])) or {}).get("rows") or now - keep[str(g["id"])]["at"] >= MAX_AGE)]

    def fetch(g):
        try:
            return game_lines(g["id"])
        except urllib.error.HTTPError as err:
            return [] if err.code == 404 else None      # 404: not posted yet (they come the evening before)
        except Exception:
            return None

    with ThreadPoolExecutor(WORKERS) as ex:
        got = list(ex.map(fetch, todo))
    failed = 0
    for g, rows in zip(todo, got):
        if rows is None:
            failed += 1
        else:
            keep[str(g["id"])] = {"at": now, "tip": g["tip"], "rows": rows}
    if failed:
        problems.append("prop lines failed for %d of %d games; their streams use the last lines seen, or the HQ's number alone"
                        % (failed, len(todo)))
    return keep


# ---------- rates ----------

def _shoot(t, scoring):
    return sum(scoring.get(k, 0) * (t.get(k) or 0) for k in SHOTS)


def totals(raw_pool, ids):
    """{player id: (this season's totals, last season's)} by ESPN stat id, from the pool pull."""
    out = {}
    for entry in raw_pool:
        pl = entry["player"]
        split = {x.get("id"): x.get("stats") or {} for x in pl.get("stats") or []}
        out[pl["id"]] = (split.get(ids["season"]) or {}, split.get(ids["last"]) or {})
    return out


def league_rates(tot, scoring=DEFAULT_SCORING):
    """The pool's rates a minute and shooting points per point: this season's, or last season's while
    this one is young. None without any minutes."""
    def rates(side):
        s = defaultdict(float)
        for both in tot.values():
            t = both[side]
            for k, sid in STAT.items():
                s[k] += t.get(sid) or 0
            s["min"] += t.get(MIN) or 0
            s["shoot"] += _shoot(t, scoring)
        return s
    s = rates(0)
    if s["min"] < LEAGUE_MIN:
        s = max(s, rates(1), key=lambda x: x["min"])
    if not s["min"] or not s["pts"]:
        return None
    out = {k: s[k] / s["min"] for k in STAT}
    out["shoot_pp"] = s["shoot"] / s["pts"]
    return out


def player_rates(season, last, lg, scoring=DEFAULT_SCORING):
    """His rates a minute (STAT keys) and shooting points per point, this season's and last season's
    totals pulled toward the league's."""
    mins = (season.get(MIN) or 0) + LAST_W * (last.get(MIN) or 0) + PRIOR_MIN
    r = {k: ((season.get(sid) or 0) + LAST_W * (last.get(sid) or 0) + PRIOR_MIN * lg[k]) / mins for k, sid in STAT.items()}
    pts = (season.get(PTS) or 0) + LAST_W * (last.get(PTS) or 0)
    r["shoot_pp"] = ((_shoot(season, scoring) + LAST_W * _shoot(last, scoring) + PRIOR_PTS * lg["shoot_pp"])
                     / (pts + PRIOR_PTS))
    return r


# ---------- one game's number ----------

def market(entries):
    """A market's entries {0: (line, price) of the over, 1: the under's} -> (line, the over's de-vigged
    chance), or None without an over line."""
    over, under = entries.get(0), entries.get(1)
    if not over or over[0] is None:
        return None
    p = 0.5
    if under and under[0] == over[0] and over[1] and under[1]:
        a, b = 1 / over[1], 1 / under[1]
        p = a / (a + b)
    return over[0], min(0.97, max(0.03, p))


def mean_of(m, line, p, fit):
    f = fit.get(m)
    if not f:
        return line
    gap, a, b = f
    sd = max(0.3, a + b * math.sqrt(max(line, 0.25)))
    return max(0.0, line + gap + sd * N01.inv_cdf(p))


def game_points(markets, r, fit, scoring=DEFAULT_SCORING):
    """One player's game: markets {market: {entry: (line, price)}}, r his player_rates. -> (fantasy
    points, minutes the lines imply), or None without a points line."""
    mean = {}
    for m, e in markets.items():
        x = market(e)
        if x:
            mean[m] = mean_of(m, x[0], x[1], fit)
    if "pts" not in mean:
        return None
    for m, parts in COMBO.items():
        if m in mean:
            miss = [k for k in parts if k not in mean]
            if len(miss) == 1:
                mean[miss[0]] = max(0.0, mean[m] - sum(mean[k] for k in parts if k != miss[0]))
    have = [k for k in ("pts", "reb", "ast") if k in mean]
    mins = sum(mean[k] for k in have) / sum(r[k] for k in have)
    for k in STAT:
        if k not in mean:
            mean[k] = r[k] * mins
    fp = mean["pts"] * r["shoot_pp"] + sum(scoring.get(sid, 0) * mean[k] for k, sid in STAT.items())
    return fp, mins


def numbers(cache, raw_pool, ids, fit=None, scoring=DEFAULT_SCORING):
    """{player id: {"YYYY-MM-DD": {"fp": the lines' number, "min": minutes they imply, "line": his points
    line}}} for every pool player with a points line in a cached game, keyed by the game's ET date."""
    fit = fit if fit is not None else (read_json(FIT) or {}).get("markets") or {}
    tot = totals(raw_pool, ids)
    lg = league_rates(tot, scoring)
    out = defaultdict(dict)
    if lg is None:
        return {}
    for c in cache.values():
        day = str(model.et_date(c["tip"]))
        by = defaultdict(lambda: defaultdict(dict))
        for aid, m, idx, line, price in c["rows"]:
            by[aid][m][idx] = (line, price)
        for aid, markets in by.items():
            if aid not in tot or "pts" not in markets:
                continue
            x = game_points(markets, player_rates(*tot[aid], lg, scoring), fit, scoring)
            if x:
                out[aid][day] = {"fp": round(x[0], 1), "min": round(x[1], 1), "line": markets["pts"][0][0]}
    return dict(out)
