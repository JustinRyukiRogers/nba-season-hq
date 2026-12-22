"""When to make a one-game stream: right after the previous day's first tip-off, or in the hour before the
day's own, once its injury news and closing lines are in. (advice.add_timing decides this for every add.)

Each game day from week 2 on is one independent test. "Early" takes the best free agent by what was known the
evening before: status from the logs, opening DraftKings lines. "Late" takes the best by that day's injury
report (roughly: advice as spots_replay --report) and the closing lines, among those still free: a player some team
really added between the previous day's first tip-off and an hour before the day's own is gone. Points are real; a
pick who sat scores 0. "hedge" takes the early pick, then swaps him in the late window when someone still free beats
him by DELTA on the late numbers (one more add).

Results (2026-12-21, 52 days): early 23.2 points a pick, late 25.9 (difference +2.7, se 2.4). A rival had added the
evening's best pick by the late window on 29 days. The rule then in the engine (wait only for a doubtful starter's news, or
under a 5-point lead) 23.8; early when he leads by 2+, else late 26.3; early with a late swap at +4 26.9 (+3.7 against early, se
1.7; 6 swaps). The thresholds were picked on these same days, so expect less.

    python3 research/season_review/add_timing_test.py
"""
import multiprocessing as mp
from collections import Counter

import props_test as T
import spots_replay as sr
from feat import et_day
from load import LAST_DONE, WEEKS, day_of, transactions

from seasonkit import advice, model

BLEND = advice.PROPS_BLEND
POS = {"PG", "SG", "SF", "PF", "C"}
GID, FIRST = {}, {}
for g in sr.GAMES:
    for t in (g["home"], g["away"]):
        GID[(t, et_day(g["tip"]))] = str(g["id"])
    d = model.et_date(g["tip"])
    FIRST[d] = min(FIRST.get(d, 9e18), g["tip"])
ADDS = [(t["at"], pid) for t in transactions(kinds=("FREEAGENT", "WAIVER")) for pid in t["adds"]]
DELTAS = (2, 4, 6)


def lined(p, d, which):
    x, gid = model.game_pts(p, d), GID.get((p["team"], d))
    po = T.prop_fp(gid, p["id"], d, which) if gid else None
    return BLEND * po[0] + (1 - BLEND) * x if po else x


def one(sp):
    d = day_of(sp)
    prev = max((x for x in FIRST if x < d), default=None)
    if d not in FIRST or prev is None:
        return None
    held = {pid for ros in sr.R[sp - 1].values() for pid in ros}
    views = {}
    for which, report in (("open", False), ("close", True)):
        sr.REPORT = report
        base, view, cal = sr.value_day(sp)
        for p in view.values():
            p["pos"] = [s for s in p["slots"] if s in POS]
            if p["id"] in held:
                p["owner"], p["fa"] = 1, "ONTEAM"
        views[which] = view
    gone = {pid for at, pid in ADDS if FIRST[prev] <= at < FIRST[d] - 3600}
    pool = [pid for pid, p in views["open"].items() if pid not in held and pid not in sr.WAIVED[sp] and cal.game_on(p["team"], d)]

    def ranked(which):
        rows = []
        for pid in pool:
            p = views[which].get(pid)
            odds = p["odds"].get(str(d), 0.0) if p and not p["ros"]["out"] else 0.0
            if odds > 0:
                rows.append((odds * lined(p, d, which), pid))
        return sorted(rows, reverse=True)
    early, late_all = ranked("open"), ranked("close")
    late = [x for x in late_all if x[1] not in gone]
    if len(early) < 2 or not late:
        return None
    fp = sr.FP.get(sp, {})
    pick, lead = early[0][1], early[0][0] - early[1][0]
    now = dict((pid, x) for x, pid in late_all).get(pick, 0.0)
    for x, pid in early:               # add_timing reads game_pts: put the lines in, as the live stream view has them
        r = views["open"][pid]["ros"]
        r["limit"] = dict(r.get("limit") or {}, **{str(d): lined(views["open"][pid], d, "open") / max(r["fppg"], 1.0)})
    w = advice.add_timing(views["open"], cal, d, pick, round(lead, 1))
    out = {"sp": sp, "early": fp.get(pick, 0.0), "late": fp.get(late[0][1], 0.0), "lead": lead, "gone": pick in gone,
           "sat": pick not in fp, "wait": w["wait"], "watch": bool(w["watch"]), "gone3": sum(pid in gone for _, pid in early[:3])}
    for k in DELTAS:
        swap = late[0][0] - now >= k and late[0][1] != pick
        out["hedge%d" % k], out["swap%d" % k] = (out["late"] if swap else out["early"]), swap
    return out


def stat(v):
    m = sum(v) / len(v)
    return "%+.1f (se %.1f)" % (m, (sum((x - m) ** 2 for x in v) / max(1, len(v) - 1)) ** 0.5 / len(v) ** 0.5)


def main():
    with mp.get_context("fork").Pool(6) as pool:
        rows = [r for r in pool.map(one, range(WEEKS[1][0], LAST_DONE + 1)) if r]
    n = len(rows)
    mean = lambda f: sum(map(f, rows)) / n
    rule = lambda r: r["late"] if r["wait"] else r["early"]
    print("%d days. A rival had added the evening's best pick before the late window on %d; %d of the 3 best (%d%%)" % (
        n, sum(r["gone"] for r in rows), sum(r["gone3"] for r in rows), 100 * sum(r["gone3"] for r in rows) / (3 * n)))
    print("points a pick: early %.1f, late %.1f, the current rule %.1f (waits %d days)" % (
        mean(lambda r: r["early"]), mean(lambda r: r["late"]), mean(rule), sum(r["wait"] for r in rows)))
    for edge in (0, 1, 2, 3, 5):
        print("  early when he leads by %d+, else late: %.1f (early on %d days)" % (
            edge, mean(lambda r: r["early"] if r["lead"] >= edge else r["late"]), sum(r["lead"] >= edge for r in rows)))
    for k in DELTAS:
        print("  hedge, swap at +%d: %.1f, against early %s; %d swaps" % (
            k, mean(lambda r: r["hedge%d" % k]), stat([r["hedge%d" % k] - r["early"] for r in rows]), sum(r["swap%d" % k] for r in rows)))
    for label, keep in (("all", lambda r: True), ("rule says wait", lambda r: r["wait"]), ("rule says early", lambda r: not r["wait"]),
                        ("lead 2+", lambda r: r["lead"] >= 2), ("lead under 2", lambda r: r["lead"] < 2),
                        ("under 2, a starter in doubt", lambda r: r["lead"] < 2 and r["watch"]),
                        ("under 2, nobody in doubt", lambda r: r["lead"] < 2 and not r["watch"])):
        rr = [r for r in rows if keep(r)]
        if len(rr) > 3:
            print("  %-28s n %2d  late minus early %s; gone %d, sat %d" % (
                label, len(rr), stat([r["late"] - r["early"] for r in rr]), sum(r["gone"] for r in rr), sum(r["sat"] for r in rr)))


if __name__ == "__main__":
    main()
