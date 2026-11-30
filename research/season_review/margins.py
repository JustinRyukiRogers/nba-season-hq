"""Our weekly results and the league's weekly margins. Nov 29: median margin 92 over weeks 1-5; 53%
of matchups decided by under 100."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "data" / "history" / "season_2027"
import json
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from load import ME, WEEKS
d = json.load(open(ROOT / "site" / "data.json"))
L = d["league"]; T = L["teams"]
for m in L["matchups"]:
    if m["period"] <= len(WEEKS) and ME in (m["home"], m["away"]):
        me_home = m["home"] == ME
        mine, theirs = (m["home_pts"], m["away_pts"]) if me_home else (m["away_pts"], m["home_pts"])
        opp = m["away"] if me_home else m["home"]
        print("week %d vs %-5s %7.1f - %7.1f  margin %+6.1f  %s" % (m["period"], T[str(opp)]["abbrev"], mine or 0, theirs or 0, (mine or 0) - (theirs or 0), m["winner"]))
# league-wide weekly margins
import statistics
margins = [abs((m["home_pts"] or 0) - (m["away_pts"] or 0)) for m in L["matchups"] if m.get("winner") not in (None, "UNDECIDED")]
print("league median weekly margin (finished weeks): %.0f; share under 100: %.0f%%" % (statistics.median(margins), 100 * sum(1 for x in margins if x < 100) / len(margins)))
