"""Shared loaders for the season review: every team's daily rosters and points, the league's
transactions, this season's game logs and player bios.

The data is this league's own (private), so it lives in data/history/season_2027/, which git
ignores: pull it with `python3 research/season_review/pull.py`. Nothing here goes in the public repo.
"""
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from draftkit.config import TEAMS  # noqa: E402

DATA = ROOT / "data" / "history" / "season_2027"
HERE = DATA                          # the scripts read and write their files here
RAW = DATA / "raw"
START = date(2026, 10, 20)           # scoring period 1
STARTING = {0, 1, 2, 3, 4, 5, 6, 11}   # PG SG SF PF C G F UT
SLOTS = [0, 1, 2, 3, 4, 5, 6, 11, 11, 11]
BENCH, IR = 12, 13
ROSTER_SPOTS = 13                    # 10 starters and 3 bench, outside IR


def day_of(sp):
    return START + timedelta(days=sp - 1)


def sp_of(d):
    return (d - START).days + 1


def _pulled():
    sps = [int(m.group(1)) for m in (re.match(r"box_(\d+)\.json$", p.name) for p in RAW.glob("box_*.json")) if m]
    return max(sps) if sps else 0


TODAY = datetime.now(ZoneInfo("America/New_York")).date()
LAST_PULLED = _pulled()                                  # the newest scoring day pulled (maybe in progress)
LAST_DONE = min(LAST_PULLED, sp_of(TODAY) - 1)           # the last finished scoring day


def _site():
    p = ROOT / "site" / "data.json"
    return json.loads(p.read_text()) if p.exists() else {}


SITE = _site()
ME = (SITE.get("league") or {}).get("me") or 3
ABBR = {int(k): v["abbrev"] for k, v in ((SITE.get("league") or {}).get("teams") or {}).items()}


def _weeks():
    """Matchup weeks as (first scoring period, last), cut at the last finished day."""
    raw = (SITE.get("calendar") or {}).get("weeks")
    if raw:
        out = [(sp_of(date.fromisoformat(a)), sp_of(date.fromisoformat(b))) for a, b in raw]
    else:                                    # fallback: the opening 6 days, then Monday to Sunday
        out, a = [(1, 6)], 7
        while a <= LAST_DONE:
            out.append((a, a + 6))
            a += 7
    return [(a, min(b, LAST_DONE)) for a, b in out if a <= LAST_DONE]


WEEKS = _weeks()


def week_of_sp(sp):
    return next((i for i, (a, b) in enumerate(WEEKS) if a <= sp <= b), None)


def rosters(last=None):
    """-> {sp: {team: {pid: [slot, pts, mins or None]}}}, names {pid: name}, pos {pid: default position id},
    proteam {pid: team}, elig {pid: eligible slot ids}"""
    out, names, pos, proteam, elig = {}, {}, {}, {}, {}
    for sp in range(1, (last or LAST_PULLED) + 1):
        d = json.load(open(RAW / ("box_%d.json" % sp)))
        day = {}
        for m in d["schedule"]:
            for side in ("home", "away"):
                s = m.get(side) or {}
                r = s.get("rosterForCurrentScoringPeriod")
                if not r:
                    continue
                team = {}
                for e in r.get("entries") or []:
                    pe = e.get("playerPoolEntry") or {}
                    pl = pe.get("player") or {}
                    pid = e["playerId"]
                    names[pid] = pl.get("fullName")
                    pos[pid] = pl.get("defaultPositionId")
                    proteam[pid] = TEAMS.get(pl.get("proTeamId"), "FA")
                    elig[pid] = pl.get("eligibleSlots")
                    line = next((x for x in pl.get("stats") or [] if x.get("scoringPeriodId") == sp and x.get("statSourceId") == 0), None)
                    mins = ((line or {}).get("stats") or {}).get("40") if line else None
                    team[pid] = [e.get("lineupSlotId"), pe.get("appliedStatTotal") or 0.0, mins]
                day[s["teamId"]] = team
        out[sp] = day
    return out, names, pos, proteam, elig


def transactions(kinds=("FREEAGENT", "WAIVER", "TRADE_ACCEPT")):
    """Executed moves, oldest first. ROSTER-type transactions carry standalone drops (pass
    kinds=None for every type)."""
    seen = {}
    for sp in range(0, LAST_PULLED + 1):
        p = RAW / ("tx_%d.json" % sp)
        if not p.exists():
            continue
        for t in json.load(open(p)).get("transactions") or []:
            if t.get("status") == "EXECUTED" and (kinds is None or t.get("type") in kinds):
                seen[t["id"]] = t
    out = []
    for t in seen.values():
        items = t.get("items") or []
        adds = [i["playerId"] for i in items if i["type"] == "ADD"]
        drops = [i["playerId"] for i in items if i["type"] == "DROP"]
        out.append({"id": t["id"], "team": t.get("teamId"), "type": t["type"], "sp": t.get("scoringPeriodId"),
                    "at": (t.get("processDate") or t.get("proposedDate") or 0) / 1000, "adds": adds, "drops": drops,
                    "to_slot": [i.get("toLineupSlotId") for i in items if i["type"] == "ADD"],
                    "moves": [(i["playerId"], i.get("fromLineupSlotId"), i.get("toLineupSlotId")) for i in items
                              if i["type"] == "LINEUP"]})
    return sorted(out, key=lambda t: t["at"])


def logs():
    """-> {pid: [{d: date, gid, team, min, fp, pts, ...}]}, every game this season, oldest first."""
    raw = json.load(open(DATA / "logs_2027.json"))
    keys = ["d", "gid", "team", "min", "fp", "pts", "fgm", "fga", "tpm", "tpa", "ftm", "fta", "reb", "ast", "stl", "blk", "to"]
    out = {}
    for pid, rows in raw.items():
        out[int(pid)] = [dict(zip(keys, r)) for r in rows]
        for g in out[int(pid)]:
            g["d"] = date.fromisoformat(g["d"])
    return out


def bios():
    """-> {pid: {name, age, exp, draft, pos, team, dob, season_n}}; season_n 1 = rookie, 2 = second season..."""
    raw = json.load(open(DATA / "athletes.json"))
    out = {}
    for pid, a in raw.items():
        exp = a.get("exp") or ""
        m = re.match(r"(\d+)", exp)
        yrs = 0 if exp.lower().startswith("rookie") else (int(m.group(1)) if m else None)   # "2nd Season" -> 2
        a["season_n"] = 1 if yrs == 0 else yrs
        out[int(pid)] = a
    return out


def best(players, count=False):
    """players: [(points, eligible slot ids)] -> the best legal lineup's points (or, count=True, how
    many slots it fills). Players who can start together form a transversal matroid, so taking the
    best player that still fits, in order, is optimal."""
    match = [None] * len(SLOTS)
    total, n = 0.0, 0
    for i in sorted(range(len(players)), key=lambda i: -players[i][0]):
        seen = set()

        def aug(p):
            for j, s in enumerate(SLOTS):
                if s in players[p][1] and j not in seen:
                    seen.add(j)
                    if match[j] is None or aug(match[j]):
                        match[j] = p
                        return True
            return False
        if aug(i):
            total += players[i][0]
            n += 1
    return n if count else total


def points_by_day(R, LOGS):
    """{sp: {pid: real fantasy points}} for every player who played: ESPN's own number where a fantasy
    team held him that day, the game log's otherwise."""
    fp = {}
    for pid, gl in LOGS.items():
        for g in gl:
            if g["min"] > 0:
                fp.setdefault(sp_of(g["d"]), {})[pid] = g["fp"]
    for sp in R:
        for t, ros in R[sp].items():
            for pid, (slot, p, mins) in ros.items():
                if mins:
                    fp.setdefault(sp, {})[pid] = p
    return fp
