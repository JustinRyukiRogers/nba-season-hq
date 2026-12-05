"""Prop lines for streams (the user, 2026-12-04): "season averages lag ... Sportsbooks post points,
rebounds, assists, 3s lines for each player on game day; they have real money riding on being right, so
the lines pick up minutes changes, injuries and matchups fast. That's for cat leagues, and we're points,
so we'll have to recreate the aggregate."

Does a fantasy-points number rebuilt from DraftKings' lines for a game forecast that game better than
the HQ's stream number, and pick better streams?

Data: every game this season (props_pull.py: ESPN's archive of DraftKings lines, opening and closing,
with prices; index 0 of each pair is the over: when it was the favored side the over hit 58-64%).
The prop number for one game, in this league's scoring (PTS 1, REB 1, AST 2, 3PM 1, STL 4, BLK 4,
TO -2, FGM 2, FGA -1, FTM 1, FTA -1):
    each market's mean = line + its spread x the de-vigged over price's normal quantile + the market's
        line-to-mean gap (spread and gap fitted on the other half of the season)
    minutes the lines imply = (points + rebounds + assists from the lines) / his rate of the three a
        minute (this season so far, last season at half weight, 100 league-average minutes)
    missing markets (steals, blocks, turnovers almost always; 3s, rebounds or assists sometimes; a combo
        line fills a missing single) = his rate a minute x those minutes
    shooting (2 FGM - FGA + FTM - FTA) = his makes-minus-misses per point x the points mean
The HQ's number: model.value_player as the HQ runs it (minutes x rate, NEAR_PRIOR_GAMES, lean_recent)
at 10 AM ET on the game's day, on his games before that day, with that day's injury report roughly
known (spots_replay.py --report: a player who played was cleared, a regular who sat was listed Out).
"near" is its expected points a game, "near_up" the upside-leaning number streams are ranked on
(advice.stream_view).

Tests (paired on the same player-games; errors on games played):
  1. error: every player-game with a points line, and the waiver-level ones (free agents in this
     league that morning)
  2. picks: each day, this league's free agents that morning (not on waivers) whose team plays, with a
     points line: each number's best 1 and best 3 (ranked on the HQ's game odds x the number), their
     real points that day (0 for a game missed)
  3. blends: w x props + (1 - w) x the HQ's number
Open lines (the first posted, usually the morning of the game) and closing lines both; a stream decided in
the hour before the first tip-off sees something between the two.

Result (2026-12-04; Oct 20 - Dec 3: 4,839 player-games with a points line, 4,627 played, 1,253 of them
by free agents in this league that morning; 43 days of picks):
  1. error on free agents' games (HQ near: 9.68 points a game off):
        props open -0.42 (se 0.10), close -0.58 (se 0.10); every player -0.24 / -0.31 (se 0.05)
        Nov 15 on alone: open -0.50, close -0.59 (se 0.15)
        blends, open: w 0.25 -0.20, 0.5 -0.34, 0.75 -0.41, 0.9 -0.43, 1.0 -0.42
     The lines' implied minutes are no closer than the HQ's stream minutes (near / rate: 4.9 against 5.1
     minutes off a game for free agents): the gain is in points a minute (role, usage, matchup).
  2. picks, each day's best 3 free agents with a line (shipped near_up: 22.2 a pick):
        props open +3.25 (se 1.34), close +4.06 (se 1.21); blends w 0.6-0.9 +2.8 to +3.4, 0.5 +2.7
        open, by half: +2.4 (se 1.7) through Nov 14, +4.4 (se 2.1) from Nov 15
        best 1: open +4.1 (se 3.5), noisy
  coverage: the HQ's own best 3 free agents each day had a points line 78% of the time.
  timing (polled, Dec 4-5): lines post the evening before, roughly a day before tip. Dec 5's 7:30 PM ET game had
     none at 5:13 PM ET Dec 4 and 13 points lines by 6:23 PM; the 10 PM ET game had none at 7:53 PM and had
     them by 4:20 AM. An entry's lastUpdated is not when it posted: entries are re-stamped, and some stamps run
     hours ahead of the clock. Half the points lines moved between open and close.
Caveats: the HQ side is the replay's model (as spots_replay), without the live HQ's season notes, takes,
hunches or fill-in bump; both sides rank on the HQ's game odds. Through the week planner
(props_replay.py, Dec 5): +7.2 a team-week, too noisy to call. Shipped 2026-12-05 at 0.75 on the evidence
here (seasonkit/props.py, advice.PROPS_BLEND; market constants refitted on the whole season by props_fit.py).

    python3 research/season_review/props_test.py
"""
import json
import math
import pickle
import sys
from bisect import bisect_left
from collections import defaultdict
from datetime import date, datetime
from statistics import NormalDist

import spots_replay as S
from load import DATA, sp_of

from seasonkit import model  # noqa: E402

N01 = NormalDist()
KEYS = ["d", "gid", "team", "min", "fp", "pts", "fgm", "fga", "tpm", "tpa", "ftm", "fta", "reb", "ast", "stl", "blk", "to"]
SINGLE = ("pts", "reb", "ast", "tpm", "stl", "blk")
COMBO = {"pr": ("pts", "reb"), "pa": ("pts", "ast"), "ar": ("ast", "reb"), "pra": ("pts", "reb", "ast")}
RATE_KEYS = ("pts", "reb", "ast", "tpm", "stl", "blk", "to", "shoot")
PRIOR_MIN = 100.0          # league-average minutes behind every player's rates
LAST_W = 0.5               # last season's minutes count half
SPLIT = date(2026, 11, 15)  # fit on one half, score on the other (and the reverse)
CACHE = DATA / "props_hq.pkl"


def shoot(g):
    return 2 * g["fgm"] - g["fga"] + g["ftm"] - g["fta"]


def fp_of(g):
    return g["pts"] + g["reb"] + 2 * g["ast"] + g["tpm"] + 4 * g["stl"] + 4 * g["blk"] - 2 * g["to"] + shoot(g)


# ---- data --------------------------------------------------------------------------------------
LOGS = S.LOGS                                     # this season, {pid: [dict]} oldest first
BOX = {(g["gid"], pid): g for pid, gl in LOGS.items() for g in gl}
LASTBOX = json.load(open(S.ROOT / "data" / "history" / "boxlogs_2026.json"))
LAST_TOT = {}
for pid, rows in LASTBOX.items():
    tot = defaultdict(float)
    for r in rows:
        g = dict(zip(KEYS, r))
        if g["min"] > 0:
            tot["min"] += g["min"]
            for k in RATE_KEYS:
                tot[k] += shoot(g) if k == "shoot" else g[k]
    if tot:
        LAST_TOT[int(pid)] = tot
lg = defaultdict(float)
for gl in LOGS.values():
    for g in gl:
        if g["min"] > 0:
            lg["min"] += g["min"]
            for k in RATE_KEYS:
                lg[k] += shoot(g) if k == "shoot" else g[k]
LG = {k: lg[k] / lg["min"] for k in RATE_KEYS}
LG_SHOOT_PER_PT = lg["shoot"] / lg["pts"]
DATES = {pid: [g["d"] for g in gl] for pid, gl in LOGS.items()}


def rates(pid, d):
    """His rates a minute (and shooting per point) from games before day d."""
    i = bisect_left(DATES.get(pid, []), d)
    tot = defaultdict(float)
    for g in LOGS.get(pid, [])[:i]:
        if g["min"] > 0:
            tot["min"] += g["min"]
            for k in RATE_KEYS:
                tot[k] += shoot(g) if k == "shoot" else g[k]
    last = LAST_TOT.get(pid) or {}
    m = tot["min"] + LAST_W * last.get("min", 0.0) + PRIOR_MIN
    r = {k: (tot[k] + LAST_W * last.get(k, 0.0) + PRIOR_MIN * LG[k]) / m for k in RATE_KEYS}
    pts = tot["pts"] + LAST_W * last.get("pts", 0.0)
    r["shoot_pp"] = (tot["shoot"] + LAST_W * last.get("shoot", 0.0) + 100 * LG_SHOOT_PER_PT) / (pts + 100)
    return r


PROPS = json.load(open(DATA / "props.json"))
LINES = defaultdict(lambda: defaultdict(dict))     # (gid, pid) -> market -> idx -> (line, open, dec, open dec)
GAME_DAY = {}
for gid, ev in PROPS.items():
    GAME_DAY[gid] = date.fromisoformat(ev["date"])
    for pid, m, idx, line, ol, dec, od, _ in ev["props"]:
        LINES[(gid, pid)][m][idx] = (line, ol, dec, od)


def market(entries, which):
    """-> (line, de-vigged over probability) for 'close' or 'open', or None."""
    if 0 not in entries:
        return None
    j = 0 if which == "close" else 1
    line = entries[0][j]
    if line is None:
        return None
    p = 0.5
    if 1 in entries and entries[1][j] == line and entries[0][2 + j] and entries[1][2 + j]:
        a, b = 1 / entries[0][2 + j], 1 / entries[1][2 + j]
        p = a / (a + b)
    return line, min(0.97, max(0.03, p))


def actual(m, g):
    return sum(g[k] for k in COMBO[m]) if m in COMBO else g[m]


# ---- market spreads and gaps, fitted on one half of the season ----------------------------------
def fit_markets(days_in):
    """-> {market: (gap, sd_a, sd_b)}: mean of (x - line), and sd of (x - line) = a + b sqrt(line)."""
    rows = defaultdict(list)
    for (gid, pid), mk in LINES.items():
        if not days_in(GAME_DAY[gid]):
            continue
        g = BOX.get((gid, pid))
        if not g or g["min"] <= 0:
            continue
        for m, e in mk.items():
            x = market(e, "close")
            if x:
                rows[m].append((x[0], actual(m, g) - x[0]))
    fit = {}
    for m, r in rows.items():
        gap = sum(y for _, y in r) / len(r)
        # sd against sqrt(line): least squares on squared residuals by bins
        bins = defaultdict(list)
        for line, y in r:
            bins[round(math.sqrt(max(line, 0.25)) * 2) / 2].append(y - gap)
        pts = [(b, math.sqrt(sum(v * v for v in ys) / len(ys)), len(ys)) for b, ys in bins.items() if len(ys) >= 20]
        if len(pts) >= 2:
            W = sum(n for _, _, n in pts)
            mx = sum(b * n for b, _, n in pts) / W
            my = sum(s * n for _, s, n in pts) / W
            sxx = sum(n * (b - mx) ** 2 for b, _, n in pts)
            bb = sum(n * (b - mx) * (s - my) for b, s, n in pts) / sxx if sxx else 0.0
            fit[m] = (gap, my - bb * mx, bb)
        else:
            sd = math.sqrt(sum((y - gap) ** 2 for _, y in r) / len(r))
            fit[m] = (gap, sd, 0.0)
    return fit


FITS = {"a": fit_markets(lambda d: d >= SPLIT), "b": fit_markets(lambda d: d < SPLIT)}


def mean_of(m, line, p, d):
    fit = FITS["a" if d < SPLIT else "b"].get(m)          # fitted on the other half
    if not fit:
        return line
    gap, a, b = fit
    sd = max(0.3, a + b * math.sqrt(max(line, 0.25)))
    return max(0.0, line + gap + sd * N01.inv_cdf(p))


def prop_fp(gid, pid, d, which):
    """The prop number for one game, or None without a points line. -> (fp, implied minutes, markets)."""
    mk = LINES.get((gid, pid))
    if not mk or "pts" not in mk:
        return None
    mean = {}
    for m, e in mk.items():
        x = market(e, which)
        if x:
            mean[m] = mean_of(m, x[0], x[1], d)
    if "pts" not in mean:
        return None
    # a combo fills a missing single
    for m, parts in COMBO.items():
        if m in mean:
            miss = [k for k in parts if k not in mean]
            if len(miss) == 1:
                mean[miss[0]] = max(0.0, mean[m] - sum(mean[k] for k in parts if k != miss[0]))
    r = rates(pid, d)
    have = [k for k in ("pts", "reb", "ast") if k in mean]
    mins = sum(mean[k] for k in have) / sum(r[k] for k in have)
    for k in ("reb", "ast", "tpm", "stl", "blk"):
        if k not in mean:
            mean[k] = r[k] * mins
    to = r["to"] * mins
    fp = (mean["pts"] * (1 + r["shoot_pp"]) + mean["reb"] + 2 * mean["ast"] + mean["tpm"] + 4 * mean["stl"]
          + 4 * mean["blk"] - 2 * to)
    return fp, mins, sorted(mk)


# ---- the HQ's number at 10 AM ET each day ---------------------------------------------------------
def hq_day(sp):
    """{pid: (near, near_up, odds that day, mpg, rate)} for every player whose team plays on day sp."""
    d = S.day_of(sp)
    cal = model.Calendar(S.GAMES, S.PERIODS, S.FINAL, S.REGULAR,
                         now=int(datetime(d.year, d.month, d.day, 10, tzinfo=model.ET).timestamp()))
    out = {}
    for pid in S.U:
        team = S.team_on(pid, d)
        if team not in cal.by_team or not cal.game_on(team, d):
            continue
        past = [g for g in LOGS.get(pid, []) if g["d"] < d and g["min"] > 0]
        info, gp = S.INFO[pid], len(past)
        stats = {k: info[k] for k in ("proj", "last") if info[k]}
        if gp:
            stats["season"] = [gp, round(sum(g["min"] for g in past) / gp, 1), round(sum(g["fp"] for g in past) / gp, 1)]
        status, tags = S.status_on(team, past, d), {}
        # that day's injury report, roughly (as spots_replay --report)
        if any(g["d"] == d and g["min"] > 0 for g in LOGS.get(pid, [])):
            status = "ACTIVE"
        elif past and sum(g["min"] for g in past[-5:]) / len(past[-5:]) >= 15:
            tags[str(d)] = "Out"
        p = {"id": pid, "name": info["name"], "team": team, "pos": [], "slots": info["slots"], "owner": 0,
             "fa": "FREEAGENT", "status": status, "droppable": info["droppable"], "stats": stats,
             "tags": tags, "inj": None}
        model.value_player(p, S.PRIORS, {}, {}, cal, S.CAL_FIT, [(g["fp"], g["min"]) for g in past],
                           [g["d"] for g in past])
        out[pid] = (p["ros"]["near"], p["ros"]["near_up"], p["odds"].get(str(d), 0.0), p["ros"]["mpg"], p["ros"]["rate"])
    return out


def hq_all():
    if CACHE.exists():
        return pickle.load(open(CACHE, "rb"))
    days = sorted({sp_of(d) for d in GAME_DAY.values()})
    import multiprocessing as mp
    with mp.Pool() as pool:
        res = dict(zip(days, pool.map(hq_day, days)))
    pickle.dump(res, open(CACHE, "wb"))
    return res


# ---- tests ----------------------------------------------------------------------------------------
def mean_se(xs):
    n = len(xs)
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n > 1 else 0.0
    return m, sd / math.sqrt(n)


def main():
    HQ = hq_all()
    rows = []                                   # one per player-game with a points line
    for (gid, pid), mk in LINES.items():
        if "pts" not in mk:
            continue
        d = GAME_DAY[gid]
        sp = sp_of(d)
        h = HQ.get(sp, {}).get(pid)
        if not h:
            continue
        g = BOX.get((gid, pid))
        played = bool(g and g["min"] > 0)
        pc, po = prop_fp(gid, pid, d, "close"), prop_fp(gid, pid, d, "open")
        if not pc or not po:
            continue
        rostered = any(pid in ros for ros in S.R.get(sp, {}).values())
        fa = not rostered and pid not in S.WAIVED.get(sp, set())
        rows.append({"gid": gid, "pid": pid, "d": d, "sp": sp, "played": played, "fp": g["fp"] if played else 0.0,
                     "min": g["min"] if played else 0.0, "close": pc[0], "open": po[0], "mins_c": pc[1],
                     "near": h[0], "near_up": h[1], "odds": h[2], "hq_mpg": h[3], "fa": fa})
    played = [r for r in rows if r["played"]]
    print("player-games with a points line: %d, played %d (%.1f%% missed); free agents that morning %d" % (
        len(rows), len(played), 100 * (1 - len(played) / len(rows)), sum(r["fa"] for r in rows)))

    print("\n1. error on games played (fantasy points a game); paired difference against the HQ's near")
    for label, rs in (("all", played), ("free agents", [r for r in played if r["fa"]]),
                      ("free agents, 2nd half", [r for r in played if r["fa"] and r["d"] >= SPLIT])):
        print("  %s: %d games, mean %.1f" % (label, len(rs), sum(r["fp"] for r in rs) / len(rs)))
        base = [abs(r["fp"] - r["near"]) for r in rs]
        for name, f in (("HQ near", lambda r: r["near"]), ("HQ near_up", lambda r: r["near_up"]),
                        ("props close", lambda r: r["close"]), ("props open", lambda r: r["open"]),
                        ("50/50 close", lambda r: 0.5 * r["close"] + 0.5 * r["near"]),
                        ("50/50 open", lambda r: 0.5 * r["open"] + 0.5 * r["near"]),
                        ("75/25 open", lambda r: 0.75 * r["open"] + 0.25 * r["near"])):
            err = [abs(r["fp"] - f(r)) for r in rs]
            bias = sum(f(r) - r["fp"] for r in rs) / len(rs)
            rmse = math.sqrt(sum((r["fp"] - f(r)) ** 2 for r in rs) / len(rs))
            dm, dse = mean_se([e - b for e, b in zip(err, base)])
            print("    %-12s MAE %5.2f  RMSE %5.2f  bias %+5.2f   vs near %+.2f (se %.2f)" % (
                name, sum(err) / len(err), rmse, bias, dm, dse))

    print("\n   minutes: the lines' implied minutes against the HQ's minutes (games played)")
    for label, rs in (("all", played), ("free agents", [r for r in played if r["fa"]])):
        e1 = sum(abs(r["min"] - r["mins_c"]) for r in rs) / len(rs)
        e2 = sum(abs(r["min"] - (r["hq_mpg"] or 0)) for r in rs) / len(rs)
        print("    %-12s lines %.2f  HQ %.2f minutes off a game" % (label, e1, e2))

    print("\n2. picks: each day's best free agents with a points line, ranked on game odds x the number")
    by_day = defaultdict(list)
    for r in rows:
        if r["fa"] and r["odds"] > 0:
            by_day[r["sp"]].append(r)
    policies = (("HQ near_up (shipped)", lambda r: r["near_up"]), ("HQ near", lambda r: r["near"]),
                ("props close", lambda r: r["close"]), ("props open", lambda r: r["open"]),
                ("50/50 open", lambda r: 0.5 * r["open"] + 0.5 * r["near"]),
                ("50/50 open/near_up", lambda r: 0.5 * r["open"] + 0.5 * r["near_up"]),
                ("75/25 open", lambda r: 0.75 * r["open"] + 0.25 * r["near"]))
    for k in (1, 3):
        print("  best %d (%d days)" % (k, len(by_day)))
        base = {}
        for name, f in policies:
            got = {}
            for sp, rs in by_day.items():
                top = sorted(rs, key=lambda r: -r["odds"] * f(r))[:k]
                got[sp] = sum(r["fp"] for r in top) / len(top)
            if not base:
                base = got
            diff = [got[sp] - base[sp] for sp in by_day]
            dm, dse = mean_se(diff)
            print("    %-22s %.2f a pick   vs shipped %+.2f (se %.2f), better %d days, worse %d" % (
                name, sum(got.values()) / len(got), dm, dse, sum(x > 0 for x in diff), sum(x < 0 for x in diff)))

    # coverage: does the HQ's own best free agent have a line?
    cov = []
    for sp, hq in HQ.items():
        d = S.day_of(sp)
        fas = [(pid, v) for pid, v in hq.items()
               if not any(pid in ros for ros in S.R.get(sp, {}).values()) and pid not in S.WAIVED.get(sp, set()) and v[2] > 0]
        top = sorted(fas, key=lambda x: -x[1][2] * x[1][1])[:3]
        for pid, _ in top:
            gid = next((g["gid"] for g in LOGS.get(pid, []) if g["d"] == d), None)
            cov.append(bool(gid and "pts" in LINES.get((gid, pid), {})))
    print("\n  coverage: the HQ's best 3 free agents each day had a points line in %.0f%% of cases (%d)" % (
        100 * sum(cov) / len(cov), len(cov)))


if __name__ == "__main__":
    main()
