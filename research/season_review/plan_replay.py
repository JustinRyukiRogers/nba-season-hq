"""Variants of the week planner replayed on this season's real days, every team's roster, on the same
team-weeks. The replay is chain_replay.py's (its docstring has the rules: rosters from the real one each
week, 10 AM ET values from what was known then, the team's real IR moves copied, free agents nobody
really held that day, best lineups on real points); this file only runs more planners through it. Every
morning uses --report's rough injury report, and that day's opening prop lines, as the live HQ does.

Each arm is (engine, settings, games share). "old" is the engine as shipped 2026-12-16 (commit 96b748a),
read from a copy: OLD=<dir holding seasonkit_old/>.

season: what the players dropped went on to do, points over a waiver pickup (REPL a game) in the 28 days after,
a team-week: the cost of the week's gain.

Results (2026-12-21, weeks 2-9, 96 team-weeks; points a team-week against "shipped", se counted by weeks):
  new60 +6.3 (6.9)   new100 +5.9 (5.7)   new150 +4.8 (5.8)   newinf +5.7 (5.2)   new30 -0.9 (6.5)
  long2 +9.9 (9.0, all from one week)   spots3 +4.4 (8.5, more season cost)   spots1 -21.4 (4.5)
  gain0 -2.3, gain2 -0.9, gain8 -2.9 (6-7)   cands6 +1.3 (9.3)   old+share +3.7 (5.0)   oldchain -3.2 (2.7)
  strict60 -2.1 (8.7)   strict100 +6.2 (5.2, season cost 16.2 against new60's 18.3)
"strict": nobody worth more than the cap is streamed; the others let a player over it go for one worth nearly as much, which two adds in
a row could use twice. Only the one-spot arm is clearly different. strict100 shipped: no worse here, and it handles IR, which this replay cannot score (each team's
real IR moves are copied into every arm).

    OLD=/path python3 research/season_review/plan_replay.py arm [arm ...]     # ARMS below; "list" prints them
"""
import multiprocessing as mp
import os
import sys
import time
from collections import defaultdict
from datetime import timedelta

import chain_replay as C
import props_test as PT
import spots_replay as sr
from feat import et_day
from load import ABBR, IR, LAST_DONE, ME, ROSTER_SPOTS, WEEKS, day_of

sys.path.insert(0, os.environ.get("OLD", "."))
from seasonkit import advice as new, model as new_model  # noqa: E402
try:
    from seasonkit_old import advice as old, model as old_model
    old.lineup_day = old_model.lineup_day = new_model.lineup_day      # the same numbers, solved faster (2026-12-21)
except ImportError:
    old = old_model = None

REPL = 22.3
DEFAULTS = {k: getattr(new, k) for k in ("STREAM_SPOTS", "STREAM_MIN_GAIN", "STREAM_MAX_SEASON_LOSS", "CHAIN_CANDS",
                                         "CHAIN_LONG", "CHAIN_BEAM", "CAP_SWAP")}
ARMS = {
    "shipped": ("old", {}, "old"),
    "oldchain": ("oldchain", {}, "old"),
    "old+share": ("old", {}, "new"),
    "new30": ("new", {"STREAM_MAX_SEASON_LOSS": 30.0}, "new"),
    "new60": ("new", {"STREAM_MAX_SEASON_LOSS": 60.0}, "new"),
    "new100": ("new", {"STREAM_MAX_SEASON_LOSS": 100.0}, "new"),
    "new150": ("new", {"STREAM_MAX_SEASON_LOSS": 150.0}, "new"),
    "newinf": ("new", {"STREAM_MAX_SEASON_LOSS": 1e9}, "new"),
    "strict60": ("new", {"STREAM_MAX_SEASON_LOSS": 60.0, "CAP_SWAP": False}, "new"),
    "strict100": ("new", {"STREAM_MAX_SEASON_LOSS": 100.0, "CAP_SWAP": False}, "new"),
    "gain0": ("new", {"STREAM_MAX_SEASON_LOSS": 60.0, "STREAM_MIN_GAIN": 0.0}, "new"),
    "gain2": ("new", {"STREAM_MAX_SEASON_LOSS": 60.0, "STREAM_MIN_GAIN": 2.0}, "new"),
    "gain8": ("new", {"STREAM_MAX_SEASON_LOSS": 60.0, "STREAM_MIN_GAIN": 8.0}, "new"),
    "long2": ("new", {"STREAM_MAX_SEASON_LOSS": 60.0, "CHAIN_LONG": 2}, "new"),
    "cands6": ("new", {"STREAM_MAX_SEASON_LOSS": 60.0, "CHAIN_CANDS": 6}, "new"),
    "spots1": ("new", {"STREAM_MAX_SEASON_LOSS": 60.0, "STREAM_SPOTS": 1}, "new"),
    "spots3": ("new", {"STREAM_MAX_SEASON_LOSS": 60.0, "STREAM_SPOTS": 3}, "new"),
    "spots3c": ("new", {"STREAM_MAX_SEASON_LOSS": 150.0, "STREAM_SPOTS": 3}, "new"),
}
for _name, (_engine, _set, _) in ARMS.items():      # the arms run before the strict cap came in used the loss-per-pickup rule
    if _engine == "new" and not _name.startswith("strict"):
        _set.setdefault("CAP_SWAP", True)
GID = {(t, et_day(g["tip"])): str(g["id"]) for g in sr.GAMES for t in (g["home"], g["away"])}
VALUES = {}


def with_lines(sp, pick, blend=0.75):
    """The stream view with that morning's opening lines on that day's games (advice.stream_view)."""
    d, out = day_of(sp), dict(pick)
    for pid, p in pick.items():
        r, gid = p["ros"], GID.get((p["team"], d))
        if gid and r["fppg"] >= 1.0:
            po = PT.prop_fp(gid, pid, d, "open")
            if po:
                lim = dict(r.get("limit") or {})
                lim[str(d)] = (blend * po[0] + (1 - blend) * r["fppg"] * lim.get(str(d), 1.0)) / r["fppg"]
                out[pid] = dict(p, ros=dict(r, limit=lim))
    return out


def value(task):
    share, sp = task
    sr.REPORT = True
    sr.model = new_model if share == "new" else old_model or new_model
    base, pick, cal = sr.value_day(sp)
    return share, sp, base, with_lines(sp, pick), cal


def adds(engine, held, room, pool, base, pick, cal, days, left):
    if left <= 0:
        return []
    if engine == "hold":
        return []
    if engine == "new":
        _, acts = new.chain_plan(held, days, set(days), pool, pick, sr.STARTING, cal, left, room, base=base)
    else:
        c, acts = old.chain_plan(held, days, set(days), pool, pick, sr.STARTING, cal, left, room)
        if engine == "old":
            C.advice = old
            g = C.greedy_week(held, room, pool, pick, cal, days, left)
            if c <= old.plan_value(days, held, g, pick, sr.STARTING, cal) + 0.5:
                acts = g
    return [(pid, x) for d, kind, pid, x in acts if kind == "add" and d == days[0]]


def after(pid, sp, days=28):
    """Real points over a waiver pickup in the `days` after scoring day sp."""
    return sum(f - REPL for x in range(sp, min(sp + days, LAST_DONE + 1)) for f in [sr.FP.get(x, {}).get(pid)] if f is not None)


def week(T, engine, vals, a, b, end):
    start = sr.R[a - 1][T]
    active = [pid for pid, v in start.items() if v[0] != IR]
    ir = [pid for pid, v in start.items() if v[0] == IR]
    own = set(start)
    waived, total, n, cost, left = {}, 0.0, 0, 0.0, sum(1 for x in range(a, end + 1) if day_of(x) in GAMEDAYS)
    for sp in range(a, b + 1):
        base, pick, cal = vals[sp]
        prev, cur = sr.R[sp - 1][T], sr.R[sp][T]
        for pid, v in cur.items():
            was = prev.get(pid)
            if was and was[0] != IR and v[0] == IR and pid in active:
                active.remove(pid)
                ir.append(pid)
        for pid, v in cur.items():
            was = prev.get(pid)
            if was and was[0] == IR and v[0] != IR and pid in ir:
                ir.remove(pid)
                if len(active) >= ROSTER_SPOTS:
                    drop = new.weakest(base, [{"id": x} for x in active])
                    if drop is not None:
                        active.remove(drop)
                        waived[drop] = sp + 1
                        cost += after(drop, sp) if drop in own else 0.0
                active.append(pid)
        held = [pid for pid in active if pid in pick]
        taken = sr.TAKEN[sp].get(T, set())
        pool = [p for pid, p in pick.items() if pid not in taken and pid not in active and pid not in ir
                and pid not in sr.WAIVED[sp] and waived.get(pid, 0) < sp and not p["ros"]["out"]]
        days = [day_of(x) for x in range(sp, end + 1)]
        for pid, drop in adds(engine, held, max(0, ROSTER_SPOTS - len(active)), pool, base, pick, cal, days, left):
            if drop is not None:
                active.remove(drop)
                waived[drop] = sp + 1
                cost += after(drop, sp) if drop in own else 0.0
            active.append(pid)
            n += 1
            left -= 1
        total += sr.score(active, sp)
    return total, n, cost


GAMEDAYS = {et_day(g["tip"]) for g in sr.GAMES}


def run(task):
    arm, T = task
    engine, params, share = ARMS[arm] if arm != "hold" else ("hold", {}, "new")
    for k, v in {**DEFAULTS, **params}.items():
        setattr(new, k, v)
    return arm, T, {wi: week(T, engine, VALUES[share], a, b, sr.FULL_WEEKS[wi][1]) for wi, (a, b) in enumerate(WEEKS) if wi}


def se(xs):
    m = sum(xs) / len(xs)
    return m, (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5 / len(xs) ** 0.5


def main():
    arms = sys.argv[1:]
    if not arms or arms == ["list"]:
        print("\n".join("%-12s %s" % kv for kv in ARMS.items()))
        return
    t0, ctx, procs = time.time(), mp.get_context("fork"), max(2, min(8, mp.cpu_count() - 4))
    shares = {ARMS[a][2] for a in arms} | {"new"}
    with ctx.Pool(procs) as pool:
        for share, sp, base, pick, cal in pool.imap_unordered(value, [(s, sp) for s in shares for sp in range(WEEKS[1][0], LAST_DONE + 1)]):
            VALUES.setdefault(share, {})[sp] = (base, pick, cal)
    t1 = time.time()
    res = defaultdict(dict)
    with ctx.Pool(procs) as pool:
        for arm, T, out in pool.imap_unordered(run, [(a, T) for a in ["hold"] + arms for T in sorted(ABBR)]):
            res[arm][T] = out
    weeks = sorted(next(iter(res["hold"].values())))
    teams = sorted(ABBR)
    print("weeks 2-%d, %d team-weeks; values %.0fs, replay %.0fs" % (weeks[-1] + 1, len(weeks) * len(teams), t1 - t0, time.time() - t1))
    print("%-10s %8s %6s %8s %7s | %-22s | by week against %s" % ("arm", "over hold", "adds", "season", "us", "against " + arms[0] + " (se by week)", arms[0]))
    ref = arms[0]
    for arm in arms:
        over = [res[arm][T][w][0] - res["hold"][T][w][0] for T in teams for w in weeks]
        n = sum(res[arm][T][w][1] for T in teams for w in weeks) / len(over)
        cost = sum(res[arm][T][w][2] - res["hold"][T][w][2] for T in teams for w in weeks) / len(over)
        us = sum(res[arm][ME][w][0] - res["hold"][ME][w][0] for w in weeks) / len(weeks)
        wk = [sum(res[arm][T][w][0] - res[ref][T][w][0] for T in teams) / len(teams) for w in weeks]
        m, s = se(wk)
        print("%-10s %+8.1f %6.2f %+8.1f %+7.1f | %+6.1f (se %4.1f)         | %s" % (arm, sum(over) / len(over), n, cost, us, m, s, " ".join("%+.0f" % x for x in wk)))


if __name__ == "__main__":
    main()
