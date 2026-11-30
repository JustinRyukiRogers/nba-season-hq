"""Pull this season's league data for the season review into data/history/season_2027/ (git ignores
it: it is this league's private data).

    raw/box_<sp>.json   ESPN mBoxscore for each scoring day: every team's lineup slots and each
                        player's points that day (rosterForCurrentScoringPeriod)
    raw/tx_<sp>.json    ESPN mTransactions2 for each scoring day (sp 0 = preseason)
    logs_2027.json      full 2026-27 game logs (ESPN's public athlete gamelog) of everyone who has
                        played or been rostered: {pid: [[date, game id, team, min, fpts, pts, fgm, fga,
                        tpm, tpa, ftm, fta, reb, ast, stl, blk, to], ...]}
    athletes.json       age, experience ("Rookie", "2nd Season"...), draft, position

Finished days are pulled once; the last day pulled is pulled again (it may have been in progress),
and the game logs are refetched for everyone (about 500 requests).

    python3 research/season_review/pull.py            # everything up to today
    python3 research/season_review/pull.py --no-logs  # league files only

Then, in order (each prints its own table; the docstrings give the Nov 29 results):
    stints.py, ledger.py, pool.py       roster stints, the pickup ledger, the daily free-agent pool
    decomp.py, week_moves.py, add_net.py, add_net_by_team.py, stream_hold.py, starts_adds.py,
    empty_slots.py, margins.py, core_spots.py, our_moves.py, top_pickups.py, claim_speed.py
    pool_types.py (then pool_picks.py, pool_absence.py), types_by_team.py
    hist_young.py, hist_exp_test.py, hist_bins.py, hist_parts.py, hist_long_out.py (then
    hist_long_out_picks.py): the same questions on four past seasons
    spots_replay.py                     the HQ's streams with one or two streaming spots, replayed
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from load import DATA, LAST_PULLED, RAW, ROOT, TODAY, sp_of

sys.path.insert(0, str(ROOT / "research"))
from draftkit import espn  # noqa: E402
from draftkit.config import load_env  # noqa: E402
from fetch_boxlogs import one as boxlog_one  # noqa: E402
from fetch_gamelogs import get  # noqa: E402

RAW.mkdir(parents=True, exist_ok=True)
cookies = load_env()
now_sp = sp_of(TODAY)
fresh_from = max(1, LAST_PULLED)          # the last day pulled may have been in progress


def pull(view, sp, name, again):
    p = RAW / ("%s_%d.json" % (name, sp))
    if p.exists() and not again:
        return sp, "cached"
    d = espn.get_json(espn.league_url(), {"view": view, "scoringPeriodId": sp}, cookies=cookies, timeout=90)
    p.write_text(json.dumps(d))
    return sp, "pulled"


with ThreadPoolExecutor(4) as ex:
    done = list(ex.map(lambda sp: pull("mTransactions2", sp, "tx", sp >= fresh_from), range(0, now_sp + 1)))
    done += list(ex.map(lambda sp: pull("mBoxscore", sp, "box", sp >= fresh_from), range(1, now_sp + 1)))
print("league files: %d pulled, %d cached (through scoring day %d)" % (
    sum(r[1] == "pulled" for r in done), sum(r[1] == "cached" for r in done), now_sp))

if "--no-logs" in sys.argv:
    sys.exit()

ids = set()
boxes = ROOT / "cache" / "boxes.json"           # the HQ's game boxes: everyone who has played
if boxes.exists():
    for gid, box in json.load(open(boxes))["games"].items():
        for t in box:
            ids.update(t[4])
for sp in range(1, now_sp + 1):
    d = json.load(open(RAW / ("box_%d.json" % sp)))
    for m in d["schedule"]:
        for side in ("home", "away"):
            for e in ((m.get(side) or {}).get("rosterForCurrentScoringPeriod") or {}).get("entries") or []:
                ids.add(e["playerId"])
logs_p, info_p = DATA / "logs_2027.json", DATA / "athletes.json"
logs = json.loads(logs_p.read_text()) if logs_p.exists() else {}
info = json.loads(info_p.read_text()) if info_p.exists() else {}


def one(pid):
    out = [pid, boxlog_one(pid, 2027)[1], None]
    if str(pid) not in info:
        d = get("https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/%d" % pid)
        a = (d or {}).get("athlete") or {}
        out[2] = {"name": a.get("displayName"), "age": a.get("age"), "exp": a.get("displayExperience"),
                  "draft": a.get("displayDraft"), "pos": (a.get("position") or {}).get("abbreviation"),
                  "team": ((a.get("team") or {}).get("abbreviation")), "dob": a.get("displayDOB")}
    return out


with ThreadPoolExecutor(8) as ex:
    for pid, lg, inf in ex.map(one, sorted(ids)):
        if lg:                        # a failed fetch keeps what was there
            logs[str(pid)] = lg
        if inf is not None:
            info[str(pid)] = inf
logs_p.write_text(json.dumps(logs, separators=(",", ":")))
info_p.write_text(json.dumps(info, separators=(",", ":")))
print("logs: %d players, %d games; bios %d" % (len(logs), sum(len(v) for v in logs.values()), len(info)))
