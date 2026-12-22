"""Does a team's week land nearer its first-morning roster ("as they stand") or that roster with the best free agent
streamed every day it has an add for ("with best moves", advice.best_streams)? Every team, every finished full week
from week 2, on the values known the first morning (spots_replay.value_day), against the real final.

Results (2026-12-22, weeks 2-9, 96 team-weeks). The final less the Monday roster, and the mean miss each way (as is, best moves):
every team +69 (115, 99); 5 or more new players that week +127 (133, 81; n 37); 3 or 4 +51 (123, 113; n 20); 0 to 2 +23 (95, 110; n 39).
The best-moves gain itself averages +90. Players in IR on the Monday are left out of both, so some of each gain is their return, and
"new players" is counted after the fact: a team that streams all week, not one that said it would.

    python3 research/season_review/stream_ceiling.py
"""
import multiprocessing as mp
import sys
import time
from collections import defaultdict

import spots_replay as sr
from load import ABBR, IR, ME, WEEKS, day_of

sys.path.insert(0, ".")
from seasonkit import advice, model  # noqa: E402

BENCH = {12, IR}


def week(wi):
    sr.model = model
    a, end = WEEKS[wi]
    base, _, cal = sr.value_day(a)
    days, out = [day_of(x) for x in range(a, end + 1)], []
    taken = {pid for ros in sr.R[a].values() for pid in ros}
    pool = [p for pid, p in base.items() if pid not in taken and not p["ros"]["out"]]
    cap = sum(1 for d in days if cal.first_tip(d))
    for T in ABBR:
        held = [pid for pid, v in sr.R[a][T].items() if v[0] != IR and pid in base]
        tops, _ = advice.best_streams(base, sr.STARTING, cal, days, [held] * len(days), pool, cap)
        final = sum(v[1] for x in range(a, end + 1) for v in sr.R[x][T].values() if v[0] not in BENCH)
        new = sum(len(set(sr.R[x + 1][T]) - set(sr.R[x][T])) for x in range(a, end))
        out.append((wi, T, advice.project_days(held, days, base, sr.STARTING, cal)[0], sum(t[1] for t in tops.values()), final, new))
    return out


def main():
    t0 = time.time()
    full = [wi for wi, w in enumerate(WEEKS) if wi and w == sr.FULL_WEEKS[wi]]
    with mp.get_context("fork").Pool(max(2, min(8, mp.cpu_count() - 4))) as pool:
        rows = [r for w in pool.map(week, full, chunksize=1) for r in w]
    mean = lambda xs: sum(xs) / len(xs)

    def line(name, rs):
        by = defaultdict(list)
        for r in rs:
            by[r[0]].append(r[4] - r[2])
        wk = [mean(v) for v in by.values()]
        se = (sum((x - mean(wk)) ** 2 for x in wk) / (len(wk) - 1) / len(wk)) ** 0.5 if len(wk) > 1 else 0
        print("%-26s n %3d  final - as is %+6.1f (se by weeks %4.1f)  ceiling %+6.1f  final - ceiling %+6.1f  miss as is %4.0f, ceiling %4.0f  new players %.1f"
              % (name, len(rs), mean([r[4] - r[2] for r in rs]), se, mean([r[3] for r in rs]), mean([r[4] - r[2] - r[3] for r in rs]),
                 mean([abs(r[4] - r[2]) for r in rs]), mean([abs(r[4] - r[2] - r[3]) for r in rs]), mean([r[5] for r in rs])))
    print("%d team-weeks (%.0fs)" % (len(rows), time.time() - t0))
    line("every team", rows)
    line("the other eleven", [r for r in rows if r[1] != ME])
    line("0-2 new players", [r for r in rows if r[5] <= 2])
    line("3-4 new players", [r for r in rows if 3 <= r[5] <= 4])
    line("5+ new players", [r for r in rows if r[5] >= 5])
    for T in sorted(ABBR, key=lambda t: -mean([r[5] for r in rows if r[1] == t])):
        line("  " + ABBR[T], [r for r in rows if r[1] == T])


if __name__ == "__main__":
    main()
