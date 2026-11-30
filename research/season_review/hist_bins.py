"""Four past seasons: the experience residual within projection bins. Nov 29: years 1-3 run +0.6 to
+1.7 a game over the HQ's rest-of-season projection; years 8+ -0.38 to -1.65 (stars projected 32+
-1.65)."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "data" / "history" / "season_2027"
import sys
from collections import defaultdict
sys.argv = [sys.argv[0], str(HERE / "athletes.json")]
exec(open(Path(__file__).with_name("hist_young.py")).read().split("def summarize")[0])
bins = [(0, 18), (18, 24), (24, 32), (32, 99)]
groups = [("yr 1-3", lambda g: g in ("rookie", "2nd season", "3rd season")), ("yr 4-7", lambda g: g in ("4th season", "5-7 seasons")), ("yr 8+", lambda g: g == "8+ seasons")]
print("rest-of-season residual (actual - HQ model) by projected level and experience, 4 seasons")
print("%-10s" % "proj" + "".join("%22s" % n for n, _ in groups))
for lo, hi in bins:
    cells = []
    for n, f in groups:
        s = [r for r in rows if lo <= r["p"] < hi and f(r["g"])]
        cells.append("%+6.2f (n %5d, %3d pl)" % (sum(r["ros"] - r["p"] for r in s) / len(s), len(s), len({(r["y"], r["pid"]) for r in s})) if s else "-")
    print("%-10s" % ("%d-%d" % (lo, hi)) + "".join("%22s" % c for c in cells))
