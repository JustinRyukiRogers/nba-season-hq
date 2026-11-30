"""Ex-ante features for any (player, day): what a manager could know the morning of `day`."""
import bisect, json
from collections import defaultdict
from datetime import date, timedelta
from load import *

LOGS = logs()
BIO = bios()
SCHED = json.load(open(str(ROOT / "cache/schedule.json")))["data"]
from datetime import datetime, timezone
def et_day(tip):  # same convention as the box logs: UTC minus 6 hours
    return (datetime.fromtimestamp(tip, timezone.utc) - timedelta(hours=6)).date()
TEAM_GAMES = defaultdict(list)          # team -> sorted [date]
for g in SCHED:
    for t in (g["home"], g["away"]):
        TEAM_GAMES[t].append(et_day(g["tip"]))
for t in TEAM_GAMES:
    TEAM_GAMES[t] = sorted(set(TEAM_GAMES[t]))

# preseason projections (ESPN 102027) and position
raw = json.load(open(str(ROOT / "data/raw/espn_players.json")))
PRE, POSID = {}, {}
for e in list(raw.values())[0]:
    p = e["player"]
    POSID[p["id"]] = p.get("defaultPositionId")
    for s in p.get("stats") or []:
        if s.get("id") == "102027" and (s.get("stats") or {}).get("42"):
            gp = s["stats"]["42"]
            PRE[p["id"]] = {"fppg": (s.get("appliedTotal") or 0) / gp, "mpg": s["stats"].get("40", 0) / gp, "gp": gp}
    PRE.setdefault(p["id"], None)
priors = json.load(open(str(ROOT / "data/priors.json")))["players"]
BOARD = {int(k): v for k, v in priors.items()}
# last season
last = json.load(open(str(ROOT / "data/history/boxlogs_2026.json")))
LAST = {}
for pid, rows in last.items():
    rr = [r for r in rows if r[3] > 0]
    if rr:
        LAST[int(pid)] = {"gp": len(rr), "fppg": sum(r[4] for r in rr) / len(rr), "mpg": sum(r[3] for r in rr) / len(rr)}

GPOS = {"G": 1.5, "F": 3.5, "C": 5.0}
def posnum(pid):
    if POSID.get(pid):
        return float(POSID[pid])
    return GPOS.get((BIO.get(pid) or {}).get("pos"), 3.0)

DATES = {pid: [g["d"] for g in gl] for pid, gl in LOGS.items()}
BY_TEAM = defaultdict(set)
for pid, gl in LOGS.items():
    for g in gl:
        BY_TEAM[g["team"]].add(pid)

def past(pid, day):
    gl = LOGS.get(pid, [])
    i = bisect.bisect_left(DATES.get(pid, []), day)
    return [g for g in gl[:i] if g["min"] > 0]

def future(pid, day, days):
    gl = LOGS.get(pid, [])
    i = bisect.bisect_left(DATES.get(pid, []), day)
    end = day + timedelta(days=days)
    return [g for g in gl[i:] if g["d"] < end and g["min"] > 0]

def team_on(pid, day):
    p = past(pid, day)
    return p[-1]["team"] if p else None

def last_team_game(team, day):
    ds = TEAM_GAMES.get(team, [])
    i = bisect.bisect_left(ds, day)
    return ds[i - 1] if i else None

def next_team_game(team, day):
    ds = TEAM_GAMES.get(team, [])
    i = bisect.bisect_left(ds, day)
    return ds[i] if i < len(ds) else None

def regulars_out(pid, day, min_role=25.0):
    """Teammates averaging min_role+ minutes over their last 5 games (team's regulars) who missed the
    team's last game before `day` and its first game on/after `day` (the Out tag) -> [(pid, role min, pos gap)]."""
    team = team_on(pid, day)
    if not team:
        return []
    lg, ng = last_team_game(team, day), next_team_game(team, day)
    out = []
    for q in BY_TEAM[team]:
        if q == pid:
            continue
        qp = past(q, day)
        if len(qp) < 3 or qp[-1]["team"] != team:
            continue
        role = sum(g["min"] for g in qp[-5:]) / len(qp[-5:])
        if role < min_role:
            continue
        missed_last = lg is not None and qp[-1]["d"] < lg
        played_next = ng is not None and any(g["d"] == ng for g in LOGS[q])
        if missed_last and not played_next and (day - qp[-1]["d"]).days <= 45:
            out.append((q, round(role, 1), abs(posnum(q) - posnum(pid)), (day - qp[-1]["d"]).days))
    return out

def features(pid, day):
    p = past(pid, day)
    bio = BIO.get(pid) or {}
    pre = PRE.get(pid)
    b = BOARD.get(pid)
    f = {"pid": pid, "day": day, "gp": len(p), "age": bio.get("age"), "season_n": bio.get("season_n"),
         "pre_fppg": pre["fppg"] if pre else None, "pre_mpg": pre["mpg"] if pre else None,
         "board_fppg": b["fppg"] if b else None,
         "last_fppg": LAST.get(pid, {}).get("fppg"), "last_mpg": LAST.get(pid, {}).get("mpg")}
    if p:
        f["avg"] = sum(g["fp"] for g in p) / len(p)
        f["mpg"] = sum(g["min"] for g in p) / len(p)
        l3 = p[-3:]
        f["l3"] = sum(g["fp"] for g in l3) / len(l3)
        f["l3_min"] = sum(g["min"] for g in l3) / len(l3)
        early = p[:-3]
        base_min = (sum(g["min"] for g in early) / len(early)) if len(early) >= 3 else (pre["mpg"] if pre else (f["last_mpg"] or f["mpg"]))
        f["min_jump"] = f["l3_min"] - base_min if base_min else 0.0
        f["days_since"] = (day - p[-1]["d"]).days
    out = regulars_out(pid, day)
    f["reg_out"] = out
    f["opening"] = any(gap <= 1.0 for _, _, gap, _ in out)       # a regular at his position is Out
    f["young"] = (bio.get("season_n") or 9) <= 2
    return f

def outcome(pid, day):
    o = {}
    for n in (7, 14, 28):
        g = future(pid, day, n)
        o["n%d" % n] = len(g)
        o["fp%d" % n] = sum(x["fp"] for x in g)
        o["pg%d" % n] = (o["fp%d" % n] / len(g)) if g else None
        o["min%d" % n] = (sum(x["min"] for x in g) / len(g)) if g else None
    return o
