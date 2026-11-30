"""Share of games for a player back from a layoff that began before the season (2026-11-29).

ESPN's preseason games projection nets out an absence known in the preseason (Ingram: Achilles
surgery in May, ESPN 55 games). The HQ floors it at 72 (model.durability after_layoff) only while
the player is still Out; once he is back, his remaining games use the raw projection again, so he is
charged for the absence a second time. On Nov 29 that put Ingram (32.2 a game, 3 games back) at 49%
of his remaining games, value 106, and the week plan streamed him away.

Test on four past seasons (ESPN preseason projections + game logs): players projected for games who
missed their team's first LATE+ games, checked a week after their first game. The target is the share
of the team's later games they played. Compared: the raw projection (shipped), the after-layoff floor,
and for contrast the same two for players who missed 10+ games in a row later in the season (an
absence ESPN did not foresee).

Result (2026-11-29), share of the team's later games:
  late debut (missed the first 10+), n 82: actual 0.630; raw mse 0.0891, floored 0.0864
    projected under 60 games, n 17: actual 0.622; raw 0.394 (mse 0.1426), floored 0.765 (mse 0.0748);
    raw under in every season (actual 0.87/0.60/0.60/0.56 against 0.27/0.46/0.48/0.18)
    projected 60+, n 65: raw better (0.0751 against 0.0894)
  later layoff of 10+ games, n 210: raw better (0.0740 against 0.0892)
  rule "floored at 72 for a late debut projected under 60": mse 0.0750, better than raw in 3 of 4
  seasons (2022 0.029 vs 0.082, 2025 0.067 vs 0.074, 2026 0.084 vs 0.097; 2024 0.112 vs 0.108).
On Nov 29 the rule moves Ingram from 26.8 to 40.4 games (value 95 -> 335), and the week plan stops
streaming him away. Shipped 2026-11-30 as model.LATE_RETURN_GAMES 10 and LATE_RETURN_GP 60.

    python3 research/late_return_share.py
"""
import json
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from draftkit import calibrate  # noqa: E402
from draftkit.config import GP, HISTORY  # noqa: E402
from draftkit.espn import stat_split  # noqa: E402
from draftkit.history import load_espn  # noqa: E402
import seasonkit.model as M  # noqa: E402

CAL = calibrate.load()
LATE = 10            # team games missed before his first game
CHECK = 7            # days after his first game (Ingram: 6 days, 3 games)


def season(year):
    logs = json.loads((HISTORY / ("gamelogs_%d.json" % year)).read_text())
    games = {pid: [(date.fromisoformat(r[0]), r[2], r[3]) for r in rows if r[3] > 0] for pid, rows in logs.items()}
    games = {pid: sorted(g) for pid, g in games.items() if g}
    team_days = defaultdict(set)
    for g in games.values():
        for day, team, _ in g:
            team_days[team].add(day)
    team_days = {t: sorted(v) for t, v in team_days.items()}
    proj = {}
    for pid, pl in load_espn(year).items():
        pr = stat_split(pl, "10%d" % year)
        if pr and pr.get(GP, 0) > 0:
            proj[str(pid)] = pr[GP]
    return games, team_days, proj


rows = defaultdict(list)
for year in (2022, 2024, 2025, 2026):
    games, team_days, proj = season(year)
    start = min(min(x) for x in team_days.values())
    for pid, g in games.items():
        if pid not in proj or len(g) < 10:
            continue
        debut, team = g[0][0], g[0][1]
        tg = team_days.get(team, [])
        missed = sum(1 for x in tg if x < debut)
        cases = []
        if missed >= LATE:
            cases.append(("late debut", debut))
        elif missed <= 2:
            cases.append(("on time", start + timedelta(days=30)))
            # a later layoff: 10+ team games in a row without him, after he had played
            for (a, ta, _), (b, tb, _) in zip(g, g[1:]):
                if ta == tb and sum(1 for x in team_days.get(ta, []) if a < x < b) >= 10:
                    cases.append(("in-season layoff", b))
                    break
        for kind, back in cases:
            cut = back + timedelta(days=CHECK)
            later = [x for x in team_days.get(g[-1][1], []) if x >= cut]
            if len(later) < 15:
                continue
            played = sum(1 for x in g if x[0] >= cut)
            y = min(1.0, played / len(later))
            rows[kind].append((y, M.durability(CAL, proj[pid], []), M.durability(CAL, proj[pid], [], after_layoff=True),
                               proj[pid], year))

print("share of the team's later games played, a week after he is back (checkpoint for 'on time': day 30)")
print("%-18s %4s %7s | %-22s | %-22s" % ("", "n", "actual", "raw ESPN games (now)", "floored at 72 (layoff)"))
for kind in ("late debut", "in-season layoff", "on time"):
    rr = rows[kind]
    if not rr:
        continue
    act = sum(r[0] for r in rr) / len(rr)
    out = []
    for i in (1, 2):
        mean = sum(r[i] for r in rr) / len(rr)
        mse = sum((r[i] - r[0]) ** 2 for r in rr) / len(rr)
        out.append("mean %.3f, mse %.4f" % (mean, mse))
    print("%-18s %4d %7.3f | %-22s | %-22s" % (kind, len(rr), act, out[0], out[1]))
    if kind == "late debut":
        for yr in sorted({r[4] for r in rr}):
            sub = [r for r in rr if r[4] == yr]
            print("   %d: n %2d actual %.3f | raw mse %.4f | floored mse %.4f" % (
                yr, len(sub), sum(r[0] for r in sub) / len(sub), sum((r[1] - r[0]) ** 2 for r in sub) / len(sub),
                sum((r[2] - r[0]) ** 2 for r in sub) / len(sub)))
        lo = [r for r in rr if r[3] < 60]
        if lo:
            print("   projected under 60 games: n %d actual %.3f | raw %.3f (mse %.4f) | floored %.3f (mse %.4f)" % (
                len(lo), sum(r[0] for r in lo) / len(lo), sum(r[1] for r in lo) / len(lo),
                sum((r[1] - r[0]) ** 2 for r in lo) / len(lo), sum(r[2] for r in lo) / len(lo),
                sum((r[2] - r[0]) ** 2 for r in lo) / len(lo)))
