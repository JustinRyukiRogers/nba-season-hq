"""Share of his team's later games a healthy player plays: ESPN's preseason games projection alone (what
the HQ used for everyone with a projection), or blended with the share he has played this season.

Why: a player ESPN projected for few games who became a regular never moved. On Dec 21 2026 Charles
Bassey had started since mid-November and played every Warriors game in the log, and the HQ still counted
him for 21% of the rest: value 0, first in line to be dropped (found Dec 6).

Test: four past seasons (ESPN preseason projections and game logs). Checkpoints 20 to 100 days in; every
player with a projection who played one of his team's last two games (so not Out). Target: the share of
the team's later games he played. "seen" is his share of the team's games so far (capped at 0.92), "since
debut" leaves out the games before his first. Each blend: (n x seen + k x projection) / (n + k), n the team games
seen. One season held out at a time picks k on the other three.

Results (2026-12-21, 4,403 checkpoints of players at 20+ minutes or 18+ points a game; squared error):
projection alone 0.0441; blended with the share since his first game at a flat k of 80, 0.0427; with k = the
games he is projected for, 0.0426, at or under the projection's in every season (2022 0.0421 / 0.0422, 2024 0.0418 /
0.0449, 2025 0.0436 / 0.0451, 2026 0.0428 / 0.0437) with nothing fitted. The gain is largest where the flaw was:
projected under 55 games, 0.0575 against 0.0993 (34 checkpoints, 12 players; a flat 80: 0.0688). A debut 10+
games late: no gain (0.0679 against 0.0666, 94 checkpoints). Shipped: k = projected games (model.share_so_far).

    python3 research/games_share.py
"""
import bisect
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from draftkit import calibrate  # noqa: E402
from draftkit.config import GP  # noqa: E402
from draftkit.espn import stat_split  # noqa: E402
from draftkit.history import load_espn  # noqa: E402
import seasonkit.model as M  # noqa: E402

CAL = calibrate.load()
YEARS = (2022, 2024, 2025, 2026)
CHECKS = (20, 30, 45, 62, 80, 100)
KS = (10, 20, 30, 40, 60, 80, 120, 200)


def season(year):
    from minutes_backtest import Season
    S = Season(year)
    gp = {}
    for pid, pl in load_espn(year).items():
        pr = stat_split(pl, "10%d" % year)
        if pr and pr.get(GP, 0) > 0:
            gp[str(pid)] = pr[GP]
    rows = []
    for days in CHECKS:
        cut = S.start + timedelta(days=days)
        for pid, g in S.games.items():
            if pid not in gp:
                continue
            i = bisect.bisect_left(S.dates[pid], cut)
            before = g[:i]
            if len(before) < 5:
                continue
            team = before[-1][2]
            tg = [x[0] for x in S.team_games[team]]
            j = bisect.bisect_left(tg, cut)
            seen_g, later = tg[:j], tg[j:]
            if len(later) < 15 or len(seen_g) < 5 or before[-1][0] < seen_g[-2]:
                continue
            on_team = [x for x in before if x[2] == team]
            if len(on_team) < 5 or len(on_team) < len(before):     # traded: his share of this team's games is not his health
                continue
            y = min(1.0, len(g[i:]) / len(later))
            debut = before[0][0]
            missed = sum(1 for x in seen_g if x < debut)
            since = [x for x in seen_g if x >= debut]
            r10 = seen_g[-10:]
            rows.append({"y": y, "gp": gp[pid], "n": len(seen_g), "seen": len(before) / len(seen_g),
                         "since": len(before) / len(since), "ns": len(since), "missed": missed,
                         "r10": sum(1 for x in before if x[0] >= r10[0]) / len(r10),
                         "mpg": sum(x[3] for x in before[-5:]) / len(before[-5:]),
                         "fp": sum(x[4] for x in before) / len(before), "year": year, "days": days})
    return rows


def base(r):
    late = r["missed"] >= M.LATE_RETURN_GAMES and r["gp"] < M.LATE_RETURN_GP
    return M.durability(CAL, r["gp"], [], after_layoff=late)


def blend(k, seen="seen", n="n"):
    return lambda r: (r[n] * min(0.92, r[seen]) + k * base(r)) / (r[n] + k)


def shipped(r):
    """model.share_so_far: the projection counts for as many team games as the games it projects."""
    return (r["ns"] * min(0.92, r["since"]) + r["gp"] * base(r)) / (r["ns"] + r["gp"])


def mse(rows, f):
    return sum((f(r) - r["y"]) ** 2 for r in rows) / len(rows)


def main():
    with ProcessPoolExecutor(4) as ex:
        rows = [r for rr in ex.map(season, YEARS) for r in rr]
    print("player-checkpoints: %d" % len(rows))
    slices = [("everyone", lambda r: True),
              ("plays 20+ min now", lambda r: r["mpg"] >= 20),
              ("20+ min, projected under 55 games", lambda r: r["mpg"] >= 20 and r["gp"] < 55),
              ("20+ min, projected 70+", lambda r: r["mpg"] >= 20 and r["gp"] >= 70),
              ("waiver level: 18-28 FP a game", lambda r: 18 <= r["fp"] < 28),
              ("28+ FP a game", lambda r: r["fp"] >= 28),
              ("missed 25%+ so far, 20+ min", lambda r: r["mpg"] >= 20 and r["seen"] <= 0.75)]
    for label, keep in slices:
        rr = [r for r in rows if keep(r)]
        print("\n%s (n %d): actual %.3f, projection says %.3f, seen %.3f" % (
            label, len(rr), sum(r["y"] for r in rr) / len(rr), sum(map(base, rr)) / len(rr), sum(r["seen"] for r in rr) / len(rr)))
        print("   mse: projection %.4f | " % mse(rr, base) + " ".join("k%d %.4f" % (k, mse(rr, blend(k))) for k in KS))
        print("   since debut:             " + " ".join("k%d %.4f" % (k, mse(rr, blend(k, "since", "ns"))) for k in KS))
    print("\nheld out, players at 20+ min or 18+ FP (k fitted on the other three seasons):")
    rel = [r for r in rows if r["mpg"] >= 20 or r["fp"] >= 18]
    for seen, n in (("seen", "n"), ("since", "ns")):
        for yr in YEARS:
            tr, te = [r for r in rel if r["year"] != yr], [r for r in rel if r["year"] == yr]
            k = min(KS, key=lambda k: mse(tr, blend(k, seen, n)))
            print("   %-6s %d: k %3d  mse %.4f  against projection %.4f  (n %d)" % (seen, yr, k, mse(te, blend(k, seen, n)), mse(te, base), len(te)))
    print("\nshipped rule, k = games projected, since debut (nothing fitted), against the projection alone:")
    for label, keep in ([("all", lambda r: True)] + [(str(y), lambda r, y=y: r["year"] == y) for y in YEARS]
                        + [("projected under 55", lambda r: r["gp"] < 55), ("projected 55-72", lambda r: 55 <= r["gp"] < 72),
                           ("projected 72+", lambda r: r["gp"] >= 72), ("debut 10+ games late", lambda r: r["missed"] >= 10)]):
        rr = [r for r in rel if keep(r)]
        print("   %-22s n %4d  mse %.4f against %.4f (flat k 80: %.4f)" % (label, len(rr), mse(rr, shipped), mse(rr, base), mse(rr, blend(80, "since", "ns"))))


if __name__ == "__main__":
    main()
