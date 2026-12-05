"""The market constants behind the HQ's live prop number (seasonkit/props.py), fitted on every finished
game of this season: for each DraftKings market, the mean of (result - closing line) and the spread of
(result - line) as a + b sqrt(line). props_test.py fits the same way on each half of the season to score
the other. The file holds only figures from public lines and box scores, so it is committed.

    python3 research/season_review/props_fit.py      # after props_pull.py; -> data/props_fit.json
"""
import json
import re
from collections import Counter

import props_test as T
from load import ROOT


def main():
    fit = T.fit_markets(lambda d: True)
    n = Counter()
    for (gid, pid), mk in T.LINES.items():
        g = T.BOX.get((gid, pid))
        if g and g["min"] > 0:
            n.update(m for m, e in mk.items() if T.market(e, "close"))
    out = {"through": str(max(T.GAME_DAY.values())), "games": len({gid for gid, _ in T.LINES}),
           "markets": {m: [round(x, 4) for x in fit[m]] for m in sorted(fit)},
           "player_games": {m: n[m] for m in sorted(fit)}}
    path = ROOT / "data" / "props_fit.json"
    text = json.dumps(out, indent=1)
    path.write_text(re.sub(r"\[\s+([^\]]*?)\s+\]", lambda x: "[" + " ".join(x.group(1).split()) + "]", text) + "\n")
    print("fitted %d markets on %d games through %s -> %s" % (len(fit), out["games"], out["through"], path))
    for m in sorted(fit):
        gap, a, b = fit[m]
        print("  %-4s %5d player-games  gap %+.2f  spread %.2f + %.2f sqrt(line)" % (m, n[m], gap, a, b))


if __name__ == "__main__":
    main()
