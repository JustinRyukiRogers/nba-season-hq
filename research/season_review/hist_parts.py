"""Four past seasons: the experience residual by part of the season. Nov 29: from February young
players beat even the next-week projection (rookie +1.28, second year +1.22, third +1.86, veterans
about 0); in Oct-Nov rookies come in 1.62 under it."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "data" / "history" / "season_2027"
import sys
sys.argv = [sys.argv[0], str(HERE / "athletes.json")]
exec(open(Path(__file__).with_name("hist_young.py")).read().split("summarize(\"ALL")[0])
for part in ("Oct-Nov", "Dec-Jan", "Feb+"):
    summarize("All relevant players, checkpoints in %s" % part, [r for r in rows if r["part"] == part])
