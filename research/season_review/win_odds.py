"""How far a matchup's final margin lands from the morning forecast, by how much is left to play: the spread
behind the site's win chance (advice.win_chance).

Every morning of every finished week from week 2, both sides of every matchup: points scored so far plus the best
lineups over the days left for the roster held that day (model values known that morning, spots_replay.value_day),
against the week's real final margin. The spread is sd = K * (both sides' projected points still to play) ** 0.5;
K is fitted by maximum likelihood on the other weeks each time (leave one week out).

Results (2026-12-21, weeks 2-9, 48 matchups, 336 mornings): K 3.22, 3.08 to 3.31 leaving out each week in turn; the final
margin misses the week's first forecast by 151 points (sd), the last day's by 54. On the weeks left out, favorites given 56%
won 51%, 65% 59%, 75% 72%, 86% 79%, 94% 78% (50 mornings of a few matchups), 99% all 72. Brier 0.166 against 0.250 for a
coin; first mornings alone 0.214. The mornings of one matchup move together, so the real sample is nearer 48.

    python3 research/season_review/win_odds.py
"""
import math
import multiprocessing as mp
import sys
import time
from collections import defaultdict

import spots_replay as sr
from load import ABBR, IR, SITE, WEEKS, day_of

sys.path.insert(0, ".")
from seasonkit import advice, model  # noqa: E402

BENCH = {12, IR}
phi = lambda z: 0.5 * (1 + math.erf(z / 2 ** 0.5))


def morning(task):
    wi, sp = task
    sr.REPORT, sr.model = True, model
    base, _, cal = sr.value_day(sp)
    a, end = WEEKS[wi]
    days, out = [day_of(x) for x in range(sp, end + 1)], {}
    for T in ABBR:
        held = [pid for pid, v in sr.R[sp][T].items() if v[0] != IR and pid in base]
        left = advice.project_days(held, days, base, sr.STARTING, cal)[0]
        done = sum(v[1] for x in range(a, sp) for v in sr.R[x][T].values() if v[0] not in BENCH)
        final = sum(v[1] for x in range(a, end + 1) for v in sr.R[x][T].values() if v[0] not in BENCH)
        out[T] = (done, left, final)
    return wi, sp, out


def main():
    t0 = time.time()
    full = [wi for wi, w in enumerate(WEEKS) if wi and w == sr.FULL_WEEKS[wi]]
    tasks = [(wi, sp) for wi in full for sp in range(WEEKS[wi][0], WEEKS[wi][1] + 1)]
    with mp.get_context("fork").Pool(max(2, min(8, mp.cpu_count() - 4))) as pool:
        days = pool.map(morning, tasks)
    games = defaultdict(list)
    for m in SITE["league"]["matchups"]:
        games[m["period"] - 1].append((m["home"], m["away"]))
    obs = []                                 # (week, days gone, forecast margin, points left, final margin)
    for wi, sp, t in days:
        for h, a in games[wi]:
            (d1, l1, f1), (d2, l2, f2) = t[h], t[a]
            if l1 + l2 > 20:
                obs.append((wi, sp - WEEKS[wi][0], d1 + l1 - d2 - l2, l1 + l2, f1 - f2))
    fit = lambda xs: (sum((f - m) ** 2 / r for _, _, m, r, f in xs) / len(xs)) ** 0.5
    print("%d matchups, %d mornings (%.0fs)" % (len({(o[0], o[4]) for o in obs}), len(obs), time.time() - t0))
    print("K %.2f; by week left out: %s" % (fit(obs), " ".join("%.2f" % fit([o for o in obs if o[0] != w]) for w in full)))
    for g in range(7):
        xs = [o for o in obs if o[1] == g]
        if xs:
            print("  day %d: left %5.0f  miss sd %4.0f  K %.2f  (n %d)" % (g + 1, sum(o[3] for o in xs) / len(xs),
                  (sum((o[4] - o[2]) ** 2 for o in xs) / len(xs)) ** 0.5, fit(xs), len(xs)))
    scored = []
    for w in full:
        k = fit([o for o in obs if o[0] != w])
        for o in obs:
            if o[0] == w:
                p = phi(o[2] / (k * o[3] ** 0.5))
                scored += [(max(p, 1 - p), (o[4] > 0) == (p >= 0.5), o[1])]
    print("the favorite's chance against how often he won (held-out weeks):")
    for lo, hi in ((0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 0.97), (0.97, 1.01)):
        xs = [s for s in scored if lo <= s[0] < hi]
        if xs:
            print("  %2d-%3d%%: said %3.0f%%, won %3.0f%% of %d" % (100 * lo, min(100, 100 * hi), 100 * sum(x[0] for x in xs) / len(xs), 100 * sum(x[1] for x in xs) / len(xs), len(xs)))
    br = lambda xs: sum((p - w) ** 2 for p, w, _ in xs) / len(xs)
    print("Brier %.3f (always 50%%: 0.250); day 1 only %.3f" % (br(scored), br([s for s in scored if s[2] == 0])))


if __name__ == "__main__":
    main()
