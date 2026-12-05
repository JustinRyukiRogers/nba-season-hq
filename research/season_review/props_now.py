"""A day's prop numbers next to the HQ's, for a stream decision (props_test.py: on this season's games
the lines' number forecast free agents' games better than the HQ's and picked better streams).

Fetches DraftKings' current lines for the day's games from ESPN (no login), rebuilds each player's
fantasy points in this league's scoring the way props_test.py does, and lists them against the HQ's
number for that day (site/data.json: the stream view's points a game x his game odds), free agents and
our players first. DraftKings posts each game's lines the evening before, roughly a day before tip
(later tips later), and moves them through game day; a day with no lines yet prints nothing.

    python3 research/season_review/props_now.py [YYYY-MM-DD]     # default: tomorrow (ET)
"""
import json
import sys
from datetime import date, datetime, timedelta

import props_pull as PP
import props_test as T
from load import ROOT

from seasonkit import model  # noqa: E402


def main():
    day = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else datetime.now(model.ET).date() + timedelta(days=1)
    site = json.load(open(ROOT / "site" / "data.json"))
    P, me = site["players"], site["league"]["me"]
    sb = PP.get(PP.SITE % day.strftime("%Y%m%d")) or {}
    rows = []
    for e in sb.get("events", []):
        gid = e["id"]
        T.GAME_DAY[gid] = day
        for pid, m, idx, line, ol, dec, od, _ in PP.event_props(gid):
            T.LINES[(gid, pid)][m][idx] = (line, ol, dec, od)
        for (g, pid), mk in list(T.LINES.items()):
            if g != gid or "pts" not in mk:
                continue
            x = T.prop_fp(gid, pid, day, "close")
            if not x:
                continue
            p = P.get(str(pid)) or {}
            odds = (p.get("odds") or {}).get(str(day), 0.0)
            ros = p.get("ros") or {}
            hq = ros.get("near_up") or ros.get("near")
            who = "ME" if p.get("owner") == me else "FA" if p.get("fa") in ("FREEAGENT", "WAIVERS") else (
                "T%s" % p.get("owner") if p.get("owner") else "?")
            rows.append((who, p.get("name") or str(pid), p.get("team") or "", mk["pts"][0][0], x[0], x[1],
                         hq, odds, p.get("own")))
    if not rows:
        print("%s: no player lines posted yet" % day)
        return
    print("%s: %d players with a points line (DraftKings via ESPN, as of now)" % (day, len(rows)))
    print("  props = fantasy points rebuilt from the lines; HQ = stream number (near_up); odds = HQ's game odds")
    for group in ("ME", "FA"):
        sel = sorted((r for r in rows if r[0] == group), key=lambda r: -r[4])
        print("\n  %s" % ("your players" if group == "ME" else "free agents / waivers"))
        for who, name, team, line, fp, mins, hq, odds, own in sel[:25 if group == "FA" else 13]:
            print("    %-24s %-4s pts line %4.1f  props %5.1f (%4.1f min)  HQ %5s  odds %.2f  own %s" % (
                name, team, line, fp, mins, "%.1f" % hq if hq else "-", odds or 0, own))


if __name__ == "__main__":
    main()
