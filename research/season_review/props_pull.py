"""Pull this season's DraftKings player prop lines from ESPN's public API (no login) into
data/history/season_2027/props.json, for research/season_review/props_test.py.

ESPN's core API carries DraftKings (casino 100) props for every NBA game and keeps them after the game:
each player's points, rebounds, assists, 3s and combos (steals and blocks for a few), two entries per
player and market (over and under, unlabeled), each with the opening and current (closing, for a
finished game) line and price. Alternate-line ladders ("Milestones") are dropped once a game is over.

    props.json  {event id: {"date": "YYYY-MM-DD" (ET), "tip": unix, "teams": [away, home],
                            "props": [[athlete id, market, entry index, line, open line, decimal price,
                                       open decimal price, last updated], ...]}}

    python3 research/season_review/props_pull.py [first YYYY-MM-DD] [last YYYY-MM-DD]
"""
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from load import DATA

OUT = DATA / "props.json"
UA = {"User-Agent": "Mozilla/5.0"}
SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=%s"
CORE = ("https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/%s/competitions/%s"
        "/odds/100/propBets?lang=en&region=us&limit=1000&page=%d")
MARKETS = {"Total Points": "pts", "Total Rebounds": "reb", "Total Assists": "ast", "Total 3-Point Field Goals": "tpm",
           "Total Steals": "stl", "Total Blocks": "blk", "Total Points and Rebounds": "pr",
           "Total Points and Assists": "pa", "Total Assists and Rebounds": "ar",
           "Total Points, Rebounds, and Assists": "pra"}


def get(url, tries=4):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.loads(r.read())
        except Exception:
            if k == tries - 1:
                return None
            time.sleep(1.5 * (k + 1))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def event_props(eid):
    rows, page, pages = [], 1, 1
    seen = {}
    while page <= pages:
        j = get(CORE % (eid, eid, page))
        if not j:
            break
        pages = j.get("pageCount") or 1
        for it in j.get("items", []):
            m = MARKETS.get((it.get("type") or {}).get("name"))
            if not m or "athlete" not in it:
                continue
            aid = int(it["athlete"]["$ref"].split("/athletes/")[1].split("?")[0])
            k = (aid, m)
            idx = seen.get(k, 0)
            seen[k] = idx + 1
            o = it.get("odds") or {}
            dec = o.get("decimal") or {}
            rows.append([aid, m, idx, num(((it.get("current") or {}).get("target") or {}).get("value")),
                         num(((it.get("open") or {}).get("target") or {}).get("value")),
                         num(dec.get("value")), num(dec.get("open")), it.get("lastUpdated")])
        page += 1
    return rows


def main():
    first = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 10, 21)
    last = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date.today() - timedelta(days=1)
    have = json.loads(OUT.read_text()) if OUT.exists() else {}
    events = []
    d = first
    while d <= last:
        sb = get(SITE % d.strftime("%Y%m%d")) or {}
        for e in sb.get("events", []):
            c = e["competitions"][0]
            if (c.get("status") or {}).get("type", {}).get("completed") is False and d < last:
                continue
            teams = {x["homeAway"]: x["team"]["abbreviation"] for x in c["competitors"]}
            tip = int(datetime.fromisoformat(e["date"].replace("Z", "+00:00")).timestamp())
            events.append((e["id"], str(d), tip, [teams.get("away"), teams.get("home")]))
        d += timedelta(days=1)
    todo = [ev for ev in events if ev[0] not in have or not have[ev[0]]["props"]]
    print("%d games %s..%s, %d to fetch" % (len(events), first, last, len(todo)))
    with ThreadPoolExecutor(6) as ex:
        for ev, rows in zip(todo, ex.map(lambda ev: event_props(ev[0]), todo)):
            have[ev[0]] = {"date": ev[1], "tip": ev[2], "teams": ev[3], "props": rows}
    OUT.write_text(json.dumps(have, separators=(",", ":")))
    n = sum(1 for v in have.values() if v["props"])
    print("saved %d games (%d with props), %d prop entries -> %s" % (
        len(have), n, sum(len(v["props"]) for v in have.values()), OUT))


if __name__ == "__main__":
    main()
