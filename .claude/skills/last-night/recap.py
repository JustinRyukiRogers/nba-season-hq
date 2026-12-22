"""Facts for a "how was last night" recap, from site/data.json (run `python3 -m seasonkit refresh` first).

Usage: python3 .claude/skills/last-night/recap.py [YYYY-MM-DD]   (default: the night just played: the
HQ's yesterday, or its today when the refresh ran between midnight and 3 AM ET, before its day turned over)
"""
import json, sys, datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
d = json.loads((ROOT / "site/data.json").read_text())
P, LOG, cal, lg = d["players"], d["gamelog"], d["calendar"], d["league"]
me = lg["me"]
today = dt.date.fromisoformat(cal["today"])
# the HQ's day runs to 3 AM ET (seasonkit.model.hq_day): a refresh after midnight but before then is
# still on the night being played, so that night is today's
pulled_on = dt.datetime.fromtimestamp(d["generated"], ZoneInfo("America/New_York")).date()
night = (dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1
         else today if pulled_on > today else today - dt.timedelta(days=1))
dayn = (night - dt.date.fromisoformat(cal["start"])).days
name = lambda pid: (P.get(str(pid)) or {}).get("name", str(pid))
team_name = lambda t: lg["teams"][str(t)]["name"] if str(t) in lg["teams"] else str(t)


def game(pid):
    for r in LOG.get(str(pid), []):
        if r[0] == dayn:
            return r
    return None


def recent_avg(pid, n=5):
    rows = [r for r in LOG.get(str(pid), []) if r[0] < dayn][-n:]
    if not rows:
        return None, None
    return sum(r[1] for r in rows) / len(rows), sum(r[2] for r in rows) / len(rows)


def line(pid, slot="", exp=None):
    p, g = P.get(str(pid)) or {}, game(pid)
    if not g:
        return None
    fp, mins = g[1], g[2]
    avg_fp, avg_min = recent_avg(pid)
    ros = (p.get("ros") or {}).get("fppg")
    bits = [f"{slot:<3}{name(pid):<26}{p.get('team',''):<4} {fp:>5.0f} FP {mins:>4.0f} min"]
    if exp is not None:
        bits.append(f"exp {exp:.1f} ({fp - exp:+.0f})")
    if ros is not None:
        bits.append(f"ros {ros:.1f}")
    if avg_min is not None:
        bits.append(f"last5 {avg_fp:.1f} FP/{avg_min:.0f} min")
    if g[3] is not None and g[4] is not None:
        bits.append(f"shooting {g[3]:.0f} vs {g[4]:.0f} worth (luck {g[3] - g[4]:+.0f}); other {fp - g[3]:.0f} vs {g[5]:.0f}")
    if len(g) > 14 and g[12] is not None:
        tag = f"margin {g[12]:+.0f}"
        if g[13] and g[13] >= 4:
            tag += f", BLOWOUT {g[13]:.0f} garbage min, he played {g[14]:.0f}"
        bits.append(tag)
    return " | ".join(bits)


def night_report(side, team):
    past = next((x for x in d["matchup"]["past"][side] if x["date"] == night.isoformat()), None)
    print(f"\n== {team_name(team)} ({side}) on {night:%a %b %d} ==")
    if not past:
        print("  no finished-day record for that date in this matchup week")
        started = set()
    else:
        print(f"  actual {past['actual']:.0f} vs expected {past['expected']:.1f} ({past['actual'] - past['expected']:+.0f}); "
              f"{past['played']} played, {past['sat']} started but sat out")
        started = set()
        for slot, pid, exp, act, had, played in past["rows"]:
            if pid and had and not played:
                started.add(pid)
                print(f"  {slot:<3}{name(pid)}: sat out ({exp:.0f} a game, not counted in expected)")
            elif pid and had:
                started.add(pid)
                print("  " + (line(pid, slot, exp) or f"{slot:<3}{name(pid)}: {act:.0f} FP (no game log row)"))
    bench = [pid for pid, p in P.items() if p.get("owner") == team and int(pid) not in started and game(pid)]
    for pid in bench:
        print("  BENCH/IR " + line(pid))
    empty = [r[0] for r in (past or {}).get("rows", []) if not r[1]]
    if empty:
        print(f"  empty slots: {empty}")


m = d["matchup"]
print(f"Recap for {night} (data {d['generated_label']}); week {m['period']} {m['dates'][0]}..{m['dates'][1]}")
print(f"Score: you {m['me']['score']:.0f} - {m['them']['score']:.0f} {team_name(m['them']['team'])}; "
      f"projected {m['me']['projected']:.0f} - {m['them']['projected']:.0f}")
night_report("me", me)
night_report("them", m["them"]["team"])

print("\n== Free agents / waivers who stood out last night (FP >= 35 or minutes 8+ over last 5) ==")
rows = []
for pid, p in P.items():
    if p.get("owner") or not game(pid):
        continue
    g = game(pid)
    _, am = recent_avg(pid)
    if g[1] >= 35 or (am is not None and g[2] - am >= 8):
        rows.append((g[1], pid, am))
for fp, pid, am in sorted(rows, reverse=True)[:12]:
    p = P[pid]
    print(f"  {line(pid)} | {p.get('fa')} own {p.get('own')}% ({p.get('own_chg'):+.1f}) ros {p['ros']['fppg']:.1f} val {p['ros'].get('value', 0):.0f}")

print("\n== News since the night began (my players and opponent's) ==")
since = dt.datetime.combine(night, dt.time(16)).isoformat()  # ~noon ET in UTC
opp = m["them"]["team"]
for pid, p in P.items():
    if p.get("owner") not in (me, opp):
        continue
    for n in p.get("news") or []:
        if n.get("at", "") >= since and n.get("kind") != "note" or (n.get("at", "") >= since and p.get("owner") == me):
            who = "ME " if p["owner"] == me else "OPP"
            print(f"  [{who}] {p['name']}: {n.get('headline','')[:260]}")
            break

print("\n== Injury status now ==")
for i in d["injuries"]:
    if i["who"] in ("mine", "opp"):
        p = P[str(i["id"])]
        print(f"  [{i['who']}] {p['name']}: {p.get('status')} inj={json.dumps(p.get('inj'))[:200]} odds={p.get('odds')}")

print("\n== Rest of week, by day (points, expected starts) ==")
them = {x[0]: x for x in m["them"]["by_day"]}
for day, pts, st in m["me"]["by_day"]:
    t = them.get(day, [day, 0, 0])
    print(f"  {day}: you {pts:.0f} ({st}) vs them {t[1]:.0f} ({t[2]})")
for lu in d["plan"]["lineups"]:
    empty = [s[0] for s in lu["slots"] if not s[1]]
    low = [f"{s[0]} {name(s[1])} p={s[2]}" for s in lu["slots"] if s[1] and s[2] is not None and s[2] < 0.6]
    print(f"  plan {lu['date']}: {lu['points']:.0f} pts, {lu['games']} games, empty {empty}, doubtful starters {low}")

print("\n== HQ to-dos ==")
for a in d["actions"]:
    print(f"  [{a['urgency']}] {a['title']}" + (f" -- {a.get('why')}" if a.get("why") else ""))
WORDS = {"to_ir": "move to IR", "activate": "activate from IR", "stash": "add and stash in IR", "add": "add"}
print("\n== Moves in order, each with its window (lead the recap's advice with these labels) ==")
for t in d["plan"].get("timeline") or []:
    print(f"  [{t['label']}{', PROVISIONAL' if t['provisional'] else ''}] {WORDS[t['kind']]} {name(t['id'])}"
          + (f", drop {name(t['drop'])}" if t.get("drop") else "") + f"; counts from {t['day']}"
          + (f" (+{t['gain']:.0f} week)" if t.get("gain") is not None else "") + (" [look again in the hour before the lock]" if t.get("recheck") else ""))
    print(f"      {t['why']}")
if not d["plan"].get("timeline"):
    print("  none")
if d["plan"].get("stash_cost") is not None:
    print(f"  the IR stash costs this week {d['plan']['stash_cost']:.0f} points against the plan without it")
print(f"  plan {d['plan']['points']:.0f} points, no moves {d['plan']['points_now']:.0f}")

# The next add's evidence: the plan sets its window (advice.add_timing); check the doubtful starters it names
# against fresher news before passing it on. Later adds are provisional: their injury news is not in yet.
ET = ZoneInfo("America/New_York")
at = lambda ts: dt.datetime.fromtimestamp(ts, ET).strftime("%a %-I:%M %p ET") if ts else "none (no games that day)"
whose = lambda p: "yours" if p.get("owner") == me else "theirs" if p.get("owner") == m["them"]["team"] else "FA" if not p.get("owner") else "league"
st = d.get("streams") or {}
print("\n== Next add: the evidence behind its window ==")
pool = (d["plan"].get("adds") or {})
hh = m.get("h2h") or {}
if pool.get("left") is not None:
    print(f"  adds ({'next' if pool.get('next_week') else 'this'} week's pool of {pool['cap']}, any day, several a day): "
          f"you {pool['used']} used, {pool['left']} left"
          + (f"; them {hh['adds']['them']} used, {hh['left']['them']} left" if (hh.get("left") or {}).get("them") is not None else ""))
if not st.get("days"):
    print("  no add counts this week")
else:
    nxt = dt.date.fromisoformat(st["days"][0])
    # DraftKings' lines rebuilt into league points (seasonkit/props.py): posted the evening before a game;
    # streams count model.props_blend of them for a game that has them
    lines = lambda p, day: (p.get("lines") or {}).get(str(day))
    vs = lambda x: f"lines {x['fp']:.1f} vs HQ {x['hq']:.1f}" if x else "no lines yet"
    print(f"  the next add counts from {nxt:%a %b %d}. HQ's best adds for it: " + ", ".join(
        f"{name(r['id'])} ({P[str(r['id'])].get('team')}, {r['gain']:+.0f} week, {vs(lines(P[str(r['id'])], nxt))})" for r in st["list"][:4]))
    if (d.get("model") or {}).get("props_blend"):
        print(f"  lines posted (games with player lines): " + ", ".join(f"{k} {v[0]} of {v[1]}" for k, v in (d.get("lines") or {}).items())
              + f"; streams count {d['model']['props_blend']:.0%} the lines")
        fas = sorted(((p, lines(p, nxt)) for p in P.values() if p.get("fa") == "FREEAGENT" and not p.get("owner") and lines(p, nxt)),
                     key=lambda t: -t[1]["fp"])
        if fas:
            print(f"  free agents by the lines, {nxt:%a}: " + ", ".join(f"{p['name']} ({p['team']}) {vs(x)}" for p, x in fas[:6]))
    if st.get("blocked"):
        print(f"  ESPN refuses every add until {' and '.join(name(x) for x in st['blocked'])} is out of IR")
    w = st.get("when")
    if not st.get("plan"):
        print("  the week plan makes NO add that day: the list above ranks single adds; over the whole week, IR moves included, none pays")
    elif not w or w.get("provisional"):
        print(f"  the plan adds {name(st['plan']['id'])} that day; its window is provisional until the day before")
    else:
        pick = P[str(st["plan"]["id"])]
        print(f"  the plan's add that day: {pick['name']} for {name(st['plan'].get('drop'))} ({st['plan']['gain']:+.0f} week)")
        print(f"  windows: early {'now' if not w['early'] else 'right after ' + at(w['early'])}; late {at(w['late'])} until the lock at {at(w['by'])}")
        print(f"  HQ call: {'LATE' if w['wait'] else 'EARLY'} ({w.get('reason')}) - {w['why']}")
        print(f"  {pick['name']} himself: {pick.get('status')}, plays {round(100 * pick['odds'].get(st['days'][0], 0))}%"
              + (f", {pick['inj'].get('type')}: {pick['inj'].get('short', '')[:160]}" if pick.get("inj") else ""))
        print("  starters in doubt that day (check each against fresher news: shootaround, the injury report):")
        for x in w.get("doubt") or []:
            q = P[str(x["id"])]
            print(f"    {q['name']} ({q['team']}, {whose(q)}) {round(100 * x['odds'])}% to play, tips {at(x['tip'])}"
                  + (" - LATE: his call may come after adds lock" if x["late"] else "")
                  + (f"; free agents behind him: {', '.join(name(b) for b in x['fill'])} (up to {x['could']:.0f} that game)" if x["fill"]
                     else "; no free agent behind him"))
        if not w.get("doubt"):
            print("    none")

print("\n== Live analyst takes ==")
for t in d["takes"]:
    if t.get("until", "9999") >= today.isoformat():
        print(f"  ({t['stance']}) {t['on']} [until {t.get('until')}]: {t['text'][:300]}")
