"""Four past seasons: does the HQ's minutes model under-project young players (or injury fill-ins)
over the next week and the rest of the season?"""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "data" / "history" / "season_2027"
import json, math, sys
from collections import defaultdict
from datetime import date
sys.path.insert(0, str(ROOT))
from draftkit.history import load_espn
from draftkit.espn import stat_split
from draftkit.config import GP

rows = json.load(open(str(ROOT / "data/history/minutes_backtest_rows.json")))
bios = json.load(open(sys.argv[1] if len(sys.argv) > 1 else str(HERE / "athletes.json")))

first = {}
for y in range(2018, 2027):
    for pid, pl in load_espn(y).items():
        s = stat_split(pl, "00%d" % y)
        if s and s.get(GP, 0) > 0:
            first.setdefault(str(pid), y)

def season_n(pid, y):
    b = bios.get(pid)
    if b and b.get("exp"):
        e = b["exp"]
        now = 1 if e.lower().startswith("rookie") else int("".join(c for c in e.split()[0] if c.isdigit()))
        return now - (2027 - y)
    f = first.get(pid)
    if f is None:
        return None
    if f == 2018:
        return max(5, y - 2018 + 1) if y - 2018 + 1 >= 5 else None
    return y - f + 1

def pred(r, km=4.0, hl=5.0, kr=400.0):
    past = r["past"]
    tail = past[-len(r["past_vac"]):] if r["past_vac"] else past[-12:]
    n = len(tail)
    ws = [0.5 ** ((n - 1 - j) / hl) for j in range(n)]
    recent = sum(w * m for w, (m, _) in zip(ws, tail)) / sum(ws)
    pm = r["pmpg"] or recent
    base = pm + n / (n + km) * (recent - pm)
    mins = max(0.0, min(40.0, base))
    tot_min = sum(m for m, _ in past); tot_pts = sum(f for _, f in past)
    prate = (r["pfppg"] / r["pmpg"]) if r["pfppg"] and r["pmpg"] else (tot_pts / tot_min if tot_min else 0.8)
    if r["pfppg"] and not r["board"]:
        prate *= 0.92
    rate = (prate * kr + tot_pts) / (kr + tot_min)
    return mins * rate

def group(sn):
    if sn is None: return None
    return {1: "rookie", 2: "2nd season", 3: "3rd season", 4: "4th season"}.get(sn, "5-7 seasons" if sn <= 7 else "8+ seasons")

for r in rows:
    r["p"] = pred(r)
    r["g"] = group(season_n(r["pid"], r["y"]))
    v = r["now"]
    r["open"] = (v[r["pos"]] if r["pos"] < len(v) else 0) >= 20
    m = int(r["day"][5:7])
    r["part"] = "Oct-Nov" if m in (10, 11) else ("Dec-Jan" if m in (12, 1) else "Feb+")

def summarize(label, sel):
    print("\n" + label)
    print("  %-14s %6s %5s | %6s %6s %6s | %6s %6s %6s | %8s" % ("group", "rows", "plyr", "pred", "week", "resid", "ros", "resid", "se", "ros>=p+5"))
    order = ["rookie", "2nd season", "3rd season", "4th season", "5-7 seasons", "8+ seasons", None]
    for g in order:
        s = [r for r in sel if r["g"] == g and r["week"] is not None]
        if not s: continue
        byp = defaultdict(list)
        for r in s: byp[(r["y"], r["pid"])].append(r["ros"] - r["p"])
        pm = [sum(v) / len(v) for v in byp.values()]
        mu = sum(pm) / len(pm)
        se = math.sqrt(sum((x - mu) ** 2 for x in pm) / max(1, len(pm) - 1)) / math.sqrt(len(pm))
        wk = sum((r["week"] - r["p"]) * r["nweek"] for r in s) / sum(r["nweek"] for r in s)
        ros = sum(r["ros"] - r["p"] for r in s) / len(s)
        print("  %-14s %6d %5d | %6.1f %6.1f %+6.2f | %6.1f %+6.2f %6.2f | %7.0f%%" % (g, len(s), len(byp), sum(r["p"] for r in s) / len(s),
              sum(r["week"] for r in s) / len(s), wk, sum(r["ros"] for r in s) / len(s), ros, se,
              100 * sum(1 for r in s if r["ros"] >= r["p"] + 5) / len(s)))

summarize("ALL relevant players, all checkpoints (4 seasons)", rows)
summarize("Waiver-level only (preseason projection under 24 or none)", [r for r in rows if (r["pfppg"] or 0) < 24])
summarize("Waiver-level, Oct-Nov checkpoints (like now)", [r for r in rows if (r["pfppg"] or 0) < 24 and r["part"] == "Oct-Nov"])
for y in (2022, 2024, 2025, 2026):
    summarize("Waiver-level, season %d" % y, [r for r in rows if (r["pfppg"] or 0) < 24 and r["y"] == y])

print("\nINJURY OPENING (20+ minutes open at his position now), waiver-level")
for label, sel in (("opening", [r for r in rows if r["open"] and (r["pfppg"] or 0) < 24]),
                   ("no opening", [r for r in rows if not r["open"] and (r["pfppg"] or 0) < 24])):
    s = [r for r in sel if r["week"] is not None]
    wk = sum((r["week"] - r["p"]) * r["nweek"] for r in s) / sum(r["nweek"] for r in s)
    ros = sum(r["ros"] - r["p"] for r in s) / len(s)
    print("  %-10s rows %6d  week resid %+5.2f  ros resid %+5.2f  week min %.1f" % (label, len(s), wk, ros, sum(r["week_min"] for r in s) / len(s)))
    for y in (2022, 2024, 2025, 2026):
        t = [r for r in s if r["y"] == y]
        print("     %d: rows %5d week %+5.2f ros %+5.2f" % (y, len(t), sum((r["week"] - r["p"]) * r["nweek"] for r in t) / sum(r["nweek"] for r in t), sum(r["ros"] - r["p"] for r in t) / len(t)))
