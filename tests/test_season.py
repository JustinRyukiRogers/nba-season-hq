"""Checks on the in-season tools: lineups, IR rules, absences, and the encryption round trip.
Uses made-up leagues and players in the shapes build.py produces, so it runs without ESPN.

    python3 tests/test_season.py
"""
import json
import shutil
import subprocess
import sys
import tempfile
import types
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from seasonkit import advice, model, pull

STARTING = ["PG", "SG", "SF", "PF", "C", "G", "F", "UT", "UT", "UT"]


def player(pid, status="ACTIVE", value=100.0, out=False, back=None, absent=0.0, owner=3, slots=("UT",), team="BOS",
           fppg=30.0, season_over=False, fa="ONTEAM"):
    return {"id": pid, "name": "P%d" % pid, "status": status, "owner": owner, "fa": fa, "team": team, "pos": ["SF"],
            "slots": list(slots), "droppable": True, "odds": {},
            "ros": {"value": value, "out": out, "back": back, "absent": absent, "season_over": season_over,
                    "fppg": fppg, "games": 50.0}}


def league_with(entries, ir_slots=2):
    return {"size": 12, "ir_slots": ir_slots, "starting": STARTING,
            "teams": {"3": {"roster": [{"id": pid, "slot": slot} for pid, slot in entries]}}}


def test_best_lineup_is_optimal():
    # greedy-by-points alone would put A at PG and leave B nowhere; the matching moves A to G
    cands = [(1, 30.0, ["PG", "G", "UT"]), (2, 25.0, ["PG"]), (3, 20.0, ["C"]), (4, 5.0, ["C"])]
    owner, total = model.best_lineup(cands, ["PG", "G", "C"])
    assert total == 75.0 and set(owner.values()) == {1, 2, 3}, (owner, total)
    owner, total = model.best_lineup([(1, 10.0, ["C"]), (2, 0.0, ["PG"])], ["PG", "C"])
    assert set(owner.values()) == {1}, "a player expected to score nothing is not started"


def test_comeback_and_blend():
    assert model.comeback(None) == 1.0 and model.comeback(5) == 1.0
    assert model.comeback(20) == model.SHORT_ABSENCE_FACTOR and model.comeback(90) == model.LONG_ABSENCE_FACTOR
    assert model.blend(30.0, 5.0, 0, None, 15) == (30.0, 5.0)
    fppg, sd = model.blend(30.0, 5.0, 15, 40.0, 15)
    assert abs(fppg - 35.0) < 1e-9 and sd < 5.0, "after PRIOR_GAMES games the two count equally"


def test_minutes_rate():
    assert model.minutes_rate(25.0, 1.0, [], None) == (25.0, 1.0, 0.0), "no games: the preseason guess"
    games = [(15.0, 30.0)] * 4
    mins, rate, w = model.minutes_rate(40.0, 1.0, games, [4, 30.0, 15.0])
    assert abs(mins - 35.0) < 1e-9 and w == 0.5, "after MINUTES_PRIOR_GAMES games the two count equally"
    assert abs(rate - (400 + 60) / (400 + 120)) < 1e-9, "points a minute weigh 120 of his minutes against 400"
    mins, _, w = model.minutes_rate(20.0, 1.0, games, [4, 30.0, 15.0])
    assert abs(w - 4 / 6) < 1e-9 and abs(mins - (20 + 10 * 4 / 6)) < 1e-9, "a jump of MINUTES_BUMP or more is trusted faster"
    mins_new, _, _ = model.minutes_rate(20.0, 1.0, [(0, 10.0)] * 3 + [(0, 30.0)], [4, 15.0, 0.0])
    mins_old, _, _ = model.minutes_rate(20.0, 1.0, [(0, 30.0)] + [(0, 10.0)] * 3, [4, 15.0, 0.0])
    assert mins_new > mins_old, "recent games count more"



def test_minutes_limit():
    games = [(20.0, 24.0)] * 3
    mins, rate, w = model.minutes_rate(35.0, 1.0, games, [3, 24.0, 20.0], capped=[True] * 3)
    assert mins == 35.0 and w == 0.0, "games under a minutes cap don't move his minutes"
    assert abs(rate - (400 + 60) / (400 + 72)) < 1e-9, "but they count for points a minute"
    capped_mix = model.minutes_rate(35.0, 1.0, [(30.0, 34.0)] + games, [4, 26.5, 22.5], capped=[False] + [True] * 3)[0]
    assert abs(capped_mix - (35.0 + (34.0 - 35.0) / 5)) < 1e-9, "only his uncapped game counts: %s" % capped_mix
    note = {"minutes_limit": {"mpg": 24, "until": "2026-11-29"}}
    assert abs(model.limit_factor(note, 32.0, date(2026, 11, 29)) - 0.75) < 1e-9
    assert model.limit_factor(note, 32.0, date(2026, 11, 30)) == 1.0, "the cap ends after its date"
    assert model.limit_factor(note, 20.0, date(2026, 11, 25)) == 1.0, "a cap above his minutes changes nothing"
    p = player(1, fppg=40.0)
    p["ros"]["limit"] = {"2026-11-25": 0.6}
    assert abs(model.game_pts(p, date(2026, 11, 25)) - 24.0) < 1e-9 and model.game_pts(p, "2026-11-27") == 40.0

def test_absence():
    today, end = date(2026, 11, 1), date(2027, 3, 28)
    out, back, over = model.absence({"status": "OUT"}, None, {}, today, end)
    assert out and back == today + timedelta(days=model.OUT_NO_DATE_DAYS) and not over
    out, back, over = model.absence({"status": "ACTIVE"}, {"status": "Out", "return": "2026-12-01"}, {}, today, end)
    assert out and back == date(2026, 12, 1), "the injury report's Out counts before ESPN's fantasy tag catches up"
    assert model.absence({"status": "OUT"}, {"fantasy": "OFS", "return": "2027-07-01"}, {}, today, end)[2]
    out, back, _ = model.absence({"status": "OUT"}, {"return": "2026-11-20"}, {"out_until": "2026-12-15"}, today, end)
    assert back == date(2026, 12, 15), "a season note's date beats ESPN's estimate"
    assert model.absence({"status": "DAY_TO_DAY"}, None, {}, today, end) == (False, None, False)


def test_game_odds():
    today = date(2026, 11, 1)
    games = [{"date": today + timedelta(days=d)} for d in (1, 3, 10, 30)]
    odds = model.game_odds({"status": "OUT"}, games, {"return": "2026-11-05"}, {}, today, date(2027, 3, 28), 0.8, 0.85, 0.9)
    assert [o[2] for o in odds] == [True, True, False, False], "games before the return are absences"
    assert abs(odds[2][1] - 0.85 * 0.9) < 1e-9 and odds[2][3] == 0.9
    odds = model.game_odds({"status": "DAY_TO_DAY"}, games, None, {}, today, date(2027, 3, 28), 0.8, 0.8, 1.0)
    assert odds[0][1] == model.DTD_PLAY and odds[1][1] == model.NEAR_TERM_PLAY and odds[3][1] == 0.8
    # the official report's tag for a game beats ESPN's day-to-day, and a returning Out player's tag counts
    tags = {"2026-11-02": "Probable", "2026-11-04": "Doubtful"}
    odds = model.game_odds({"status": "DAY_TO_DAY", "tags": tags}, games, None, {}, today, date(2027, 3, 28), 0.8, 0.8, 1.0)
    assert odds[0][1] == model.TAG_PLAY["Probable"] and odds[1][1] == model.TAG_PLAY["Doubtful"]
    odds = model.game_odds({"status": "DAY_TO_DAY", "tags": {"2026-11-02": "Available"}}, games, None, {}, today,
                           date(2027, 3, 28), 0.8, 0.8, 1.0)
    assert odds[0][1] == model.NEAR_TERM_PLAY, "cleared on the official report while ESPN still says day-to-day"
    odds = model.game_odds({"status": "OUT", "tags": {"2026-11-02": "Questionable"}}, games, {"return": "2026-11-05"}, {},
                           today, date(2027, 3, 28), 0.8, 0.85, 0.9)
    assert odds[0][1] == 0.5 and not odds[0][2] and odds[1][2], "questionable to return: half a game, not an absence"
    odds = model.game_odds({"status": "DAY_TO_DAY"}, games, None, {"play": {"2026-11-02": 1.0}}, today,
                           date(2027, 3, 28), 0.8, 0.8, 1.0)
    assert odds[0][1] == 1.0 and odds[1][1] == model.NEAR_TERM_PLAY, "a note's play odds beat day-to-day"


def test_parse_report():
    text = ("10/28/2026   07:00 (ET)   CHA@DET   Detroit Pistons     Thompson, Ausar      Probable         Injury/Illness\n"
            "                                                         McConnell, T.J.      Out              Injury/Illness\n"
            "                                                         Udeh, Jr., Ernest    Out              G League - Two-Way\n"
            "10/29/2026   07:30 (ET)   GSW@MIN   Golden State        Lendeborg, Yaxel     Questionable\n")
    r = pull.parse_report(text)
    assert r == {"Ausar Thompson": {"2026-10-28": "Probable"}, "T.J. McConnell": {"2026-10-28": "Out"},
                 "Ernest Udeh Jr.": {"2026-10-28": "Out"}, "Yaxel Lendeborg": {"2026-10-29": "Questionable"}}


def test_ir_rules():
    players = {1: player(1, "DAY_TO_DAY"), 2: player(2, value=10.0), 3: player(3), 4: player(4, "OUT", out=True, back="2026-12-01", absent=20.0)}
    acts, free = advice.ir_actions(league_with([(1, "IR"), (2, "BE"), (3, "UT"), (4, "BE")]), players, 3)
    kinds = {a["kind"]: a for a in acts}
    assert kinds["ir_blocked"]["player"] == 1 and kinds["ir_blocked"]["drop"] is None and "Move P4" in kinds["ir_blocked"]["detail"], \
        "a healthy player in IR blocks adds; the Out player on the roster makes way for him: %s" % kinds["ir_blocked"]
    assert kinds["to_ir"]["player"] == 4 and free == 1
    acts, _ = advice.ir_actions(league_with([(1, "IR"), (2, "BE"), (3, "UT")]), players, 3)
    assert acts[0]["drop"] == 2, "nobody Out to move: the lowest-valued player is dropped"

    # IR full with Out players: the one due back soonest should give his slot up
    players = {1: player(1, "OUT", out=True, back="2026-11-03", absent=1.0), 2: player(2, "OUT", out=True, back="2027-01-01", absent=30.0),
               3: player(3, "OUT", out=True, back="2026-12-20", absent=25.0), 5: player(5)}
    acts, free = advice.ir_actions(league_with([(1, "IR"), (2, "IR"), (3, "BE"), (5, "UT")]), players, 3)
    assert free == 0 and acts[0]["kind"] == "ir_swap" and acts[0]["other"] == 1 and acts[0]["player"] == 3


def test_lineup_check():
    class Cal:
        pass
    cal = Cal()
    cal.today, cal.start, cal.end, cal.now = date(2026, 11, 2), date(2026, 10, 20), date(2027, 3, 28), 1000
    day = str(cal.today)
    cal.by_team = {"BOS": [{"date": cal.today, "tip": 5000, "opp": "NYK", "home": True}],
                   "MIA": [{"date": cal.today, "tip": 500, "opp": "ORL", "home": False}]}   # MIA tipped already
    players = {1: player(1, team="BOS"), 2: player(2, team="LAL"), 3: player(3, team="MIA"), 4: player(4, "OUT", team="BOS", out=True)}
    for pid in (1, 4):
        players[pid]["odds"] = {day: 0.93 if pid == 1 else 0.0}
    players[3]["odds"] = {day: 0.93}
    lg = league_with([(1, "BE"), (2, "UT"), (3, "BE"), (4, "UT")])
    res = advice.lineup_check(lg, players, 3, cal)
    assert res["start"] == [1], "the benched player with a game should start: %s" % res
    assert 3 not in res["start"], "a player whose game has tipped off is locked"
    assert any(w["player"] == 4 for w in res["warnings"]), "an Out starter with a game is flagged"


def test_urgency():
    class Cal:
        pass
    cal = Cal()
    cal.now, cal.today, cal.start = 1_000_000, date(2026, 10, 16), date(2026, 10, 20)
    lg = league_with([(1, "BE"), (2, "UT")])
    lg["acq"] = {"per_day": True}
    deadline = cal.now + 16 * 3600
    players = {1: player(1, value=120.0), 2: player(2, value=500.0),
               10: player(10, "OUT", value=130.0, out=True, back="2027-01-02", owner=0, fa="WAIVERS"),
               11: player(11, value=105.0, owner=0, fa="WAIVERS")}
    for pid, own, chg in ((10, 45.0, -0.7), (11, 30.0, 0.1)):
        players[pid].update(own=own, own_chg=chg, waiver_until=deadline)
    st = {"free_ir": 2, "drop": 1, "drop_is_spot": True, "refill": 11, "list": [{"id": 10, "back": "2027-01-02", "games_after": 15.8}]}
    a = advice.stash_action(lg, players, 3, st, {"my_rank": 8}, cal)
    assert a["urgency"] == "soon" and a["by"] == deadline, a
    assert "7 teams claim before you" in a["why"]
    assert "a day of streaming" in a["detail"], "dropping the streaming spot for a stash costs only a day of streaming"
    a = advice.stash_action(lg, players, 3, dict(st, free_ir=1), {"my_rank": 8}, cal)
    assert a["urgency"] == "optional", "filling the last IR slot needs a bigger gain to be urgent"

    waivers = {"all_on_waivers": True, "clears_label": "Sat", "my_rank": 8}
    acts = advice.actions(lg, players, 3, cal, [{"kind": "ir_blocked", "urgency": "now", "title": "x"}], {"state": "preseason"},
                          {"drop": 1, "list": []}, st, {"days": [], "list": []}, waivers)
    assert [x["urgency"] for x in acts] == ["now", "soon", "fyi"], "most urgent first"

    players[10].update(own=3.0, own_chg=0.0, fa="FREEAGENT", waiver_until=None)
    players[10]["ros"]["value"] = 40.0
    a = advice.stash_action(lg, players, 3, st, {"my_rank": 8}, cal)
    assert a["urgency"] == "optional" and a["by"] is None, "a small gain no one is chasing can wait"
    players[10]["ros"]["value"] = 10.0
    a = advice.stash_action(lg, players, 3, dict(st, drop_is_spot=False), {"my_rank": 8}, cal)
    assert a["net"] == 10.0 - (120.0 - 105.0) and "Not worth it" in a["steps"][0], "a real player dropped costs his value"

    lg["slots"] = {"BE": 1}
    st = advice.stash(lg, players, 3, 2)
    assert st["open"] and st["drop"] is None, "with an open roster spot the stash needs no drop"
    lg["starting"] = ["UT", "UT"]
    lg["teams"]["3"]["roster"].append({"id": 5, "slot": "BE"})
    players[5] = player(5, value=60.0)
    st = advice.stash(lg, players, 3, 2)
    assert not st["open"] and st["drop"] == 5 and st["drop_is_spot"], "a full roster drops the streaming spot"


def test_team_report():
    class Cal:
        pass
    cal = Cal()
    cal.start, cal.now = date(2026, 10, 20), 10_000
    cal.by_team = {"BOS": [{"date": cal.start + timedelta(days=i), "tip": 1000 * i} for i in range(12)]}   # 11 tipped off
    hot, cold, idle = player(1), player(2), player(3)
    hot["stats"], cold["stats"], idle["stats"] = {"season": [10, 36.0, 40.0]}, {"season": [4, 25.0, 20.0]}, {}
    for p, prior, weight in ((hot, 32.0, 0.6), (cold, 30.0, 0.79), (idle, 25.0, 1.0)):
        p["ros"].update(prior=prior, prior_from="draft board", prior_weight=weight)
    priors = {"players": {"1": {"fppg": 32.0, "mpg": 30.0, "espn_fppg": 38.0}, "2": {"fppg": 30.0, "mpg": 31.0, "espn_fppg": 28.0}}}
    rep = advice.team_report(league_with([(1, "UT"), (2, "BE"), (3, "BE")]), {1: hot, 2: cold, 3: idle}, 3, priors, cal)
    rows = {r["id"]: r for r in rep["rows"]}
    assert rows[1]["flags"] == ["hot", "min_up"], rows[1]
    assert rows[2]["flags"] == ["min_down"], "4 games is too few to call him cold, but 6 fewer minutes is a role change"
    assert rows[3]["gp"] == 0 and rows[3]["gap"] is None and rows[3]["team_gp"] == 11
    t = rep["team"]
    assert (t["games"], t["points"], t["projected"]) == (14, 480, 440), t
    chk = rep["league"]
    assert chk["players"] == 2 and abs(chk["board_miss"] - 120 / 14) < 0.06 and abs(chk["espn_miss"] - 52 / 14) < 0.06, chk


def test_recent_games_this_season_only():
    from draftkit.config import SEASON
    from seasonkit import build
    games = [{"seasonId": SEASON - 1, "statSourceId": 0, "statSplitTypeId": 5, "scoringPeriodId": 172, "appliedTotal": 21.0, "stats": {"40": 25}},
             {"seasonId": SEASON, "statSourceId": 0, "statSplitTypeId": 5, "scoringPeriodId": 2, "appliedTotal": 33.0, "stats": {"40": 31}}]
    entry = {"onTeamId": 3, "status": "ONTEAM", "player": {"id": 9, "fullName": "Test Player", "proTeamId": 2, "eligibleSlots": [], "stats": games}}
    assert build.normalize_player(entry, ["PG"], {})["recent"] == [[2, 33.0, 31]], "last season's final games are not this season's"


def test_gamelog():
    from draftkit.config import SEASON
    from seasonkit import build
    now = 1_800_000_000
    games = [{"id": 1, "tip": now - 86400}, {"id": 2, "tip": now - 3600}, {"id": 3, "tip": now - 2 * 86400}]
    g = lambda gid, fp, mins, season=SEASON: {"seasonId": season, "statSourceId": 0, "statSplitTypeId": 5,
                                             "externalId": str(gid), "appliedTotal": fp, "stats": {"40": mins} if mins else None}
    pool = [{"player": {"id": 9, "stats": [g(1, 30.0, 28), g(2, 4.0, 6), g(3, 0.0, 0), g(4, 50.0, 30, SEASON - 1)]}}]
    log = {"season": SEASON, "period": 0, "players": {"9": {"3": [12.0, 20.0]}}}
    build.update_gamelog(log, pool, games, now)
    assert log["players"] == {"9": {"1": [30.0, 28, 0, 0, 0, 0, 0, 0, 0]}}, \
        "finished games only: not one still being played, one he sat out, or last season's: %s" % log
    cal = type("C", (), {"start": model.et_date(now - 2 * 86400)})()
    assert build.page_gamelog(log, {9: {}}, games, cal)["9"][0][:3] == [1, 30.0, 28]


def test_shot_xfp():
    from draftkit.config import FGA, FGM, FTA, FTM, MIN, REB, TPA, TPM
    from seasonkit import build
    # default scoring: a made two is +3, a made three +5, a made free throw +1, any miss -1
    assert build.shooting_points(10, 5, 4, 2, 4, 3) == 2 * 5 + 2 + 3 + 2 * 5 - 10 + 2 + 3 - 4
    assert abs(build.expected_shot(0.5, 2) - 1.0) < 1e-9 and abs(build.expected_shot(0.5, 3) - 2.0) < 1e-9
    ids = {"last": "002026", "proj": "102027"}
    vet = {MIN: 2000, FGA: 1000, FGM: 500, TPA: 400, TPM: 160, FTA: 200, FTM: 160, REB: 400}
    rookie = {MIN: 100, FGA: 50, FGM: 20, TPA: 20, TPM: 6, FTA: 10, FTM: 7, REB: 30}
    pool = [{"player": {"id": 1, "stats": [{"id": "002026", "stats": vet}, {"id": "102027", "stats": {MIN: 9999}}]}},
            {"player": {"id": 2, "stats": [{"id": "002026", "stats": rookie}, {"id": "102027", "stats": rookie}]}}]
    own = build.own_rates(pool, ids)
    assert abs(own[1]["other_pm"] - 0.2) < 1e-9, "a veteran's own rate is last season's, not the projection"
    assert own[1]["p3"] < 0.4 + 1e-9 and own[2]["p3"] > 0.3, "make rates are pulled toward the league's"
    log = {"players": {"1": {"7": [40.0, 30, 10, 6, 4, 2, 2, 2, 3]}}}
    cal = type("C", (), {"start": model.et_date(1_800_000_000)})()
    # his team: 240 minutes, 90 FGA, 25 FTA, 14 turnovers = 115 plays, 23 a fifth of its minutes
    boxes = {"7": [[240.0, 90.0, 25.0, 14.0, [1, 5]], [240.0, 80.0, 20.0, 10.0, [6]]]}
    row = build.page_gamelog(log, {1: {}}, [{"id": 7, "tip": 1_800_000_000}], cal, own, boxes)["1"][0]
    assert row[:3] == [0, 40.0, 30] and row[3] == build.shooting_points(10, 6, 4, 2, 2, 2) and row[6:9] == [10, 4, 2]
    assert abs(row[5] - 6.0) < 0.05, "30 minutes at 0.2 other points a minute"
    assert row[9] == 2 * 6 + 2 + 2 and row[10] == round(10 + 0.44 * 2 + 3, 1)
    assert abs(row[11] - 30 * 115 / 48) < 0.05, "his team's plays while he was on: 30 of its 48 minutes a fifth"
    bare = build.page_gamelog(log, {1: {}}, [{"id": 7, "tip": 1_800_000_000}], cal)["1"][0]
    assert bare[4] is None and bare[11] is None, "no own rates or team box: those columns are empty, not left out"
    assert bare[12:] == [None, None, None], "no flow: margin and garbage time are empty"
    flows = {"7": {"gt": 12.0, "p": {"1": [-30.0, 5.2]}}}
    assert build.page_gamelog(log, {1: {}}, [{"id": 7, "tip": 1_800_000_000}], cal, flows=flows)["1"][0][12:] == [-30.0, 12.0, 5.2]
    assert abs(own[1]["plays_pm"] - (1000 + 0.44 * 200) / 2000) < 1e-9, "plays a minute: shots, free-throw trips, turnovers"


def test_game_flow():
    from seasonkit import pull

    def play(q, clock, home, away, who=(), sub=False):
        return {"period": {"number": q}, "clock": {"displayValue": clock}, "homeScore": home, "awayScore": away,
                "type": {"text": "Substitution" if sub else "Shot"}, "participants": [{"athlete": {"id": w}} for w in who]}
    box = {"players": [{"team": {"id": "1"}, "statistics": [{"labels": ["MIN"], "athletes": [
        {"athlete": {"id": "a"}, "stats": ["30"]}, {"athlete": {"id": "b"}, "stats": ["10"]}]}]},
        {"team": {"id": "2"}, "statistics": [{"labels": ["MIN"], "athletes": [{"athlete": {"id": "c"}, "stats": ["30"]}]}]}]}
    header = {"competitions": [{"competitors": [{"team": {"id": "1"}, "score": "120"}, {"team": {"id": "2"}, "score": "90"}]}]}
    plays = [play(3, "1:00", 80, 70), play(4, "11:00", 90, 70, ["a"]), play(4, "10:00", 92, 70),
             play(4, "8:00", 100, 75), play(4, "7:00", 102, 75, ["b", "a"], sub=True), play(4, "0:00", 120, 90)]
    f = pull.game_flow({"plays": plays, "boxscore": box, "header": header})
    # 20 up at 11:00 is short of 25; 22 at 10:00 too; 25 at 8:00 (20 needed) holds to the end: 8 minutes
    assert f["gt"] == 8.0, f
    assert f["p"]["a"] == [30.0, 1.0], "on from the start of the 4th, off at 7:00: 1 of the 8 minutes"
    assert f["p"]["b"] == [30.0, 7.0], "entered at 7:00 and stayed"
    assert f["p"]["c"][0] == -30.0
    ot = pull.game_flow({"plays": plays + [play(5, "4:00", 120, 90)], "boxscore": box, "header": header})
    assert ot["gt"] == 0, "no garbage time in an overtime game"


def test_takes():
    from seasonkit import build
    tmp = Path(tempfile.mkdtemp()) / "takes.json"
    tmp.write_text(json.dumps({"takes": [
        {"player": "Al One", "also": ["Bo Two", "Nobody"], "stance": "against", "text": "a", "written": "2026-10-25"},
        {"player": "Al One", "stance": "maybe", "text": "b", "written": "2026-10-20", "until": "2026-11-01"},
        {"player": "Bo Two", "stance": "for", "text": "stale", "written": "2026-10-01"},
        {"player": "Cy Gone", "stance": "for", "text": "c", "written": "2026-10-25"}]}))
    players = {1: {"name": "Al One"}, 2: {"name": "Bo Two"}}
    problems, old = [], build.TAKES
    build.TAKES = tmp
    try:
        takes = build.load_takes(players, date(2026, 10, 26), problems)
    finally:
        build.TAKES = old
    assert [t["text"] for t in takes] == ["a", "b"], "a take lapses after its end date (default a week)"
    assert takes[0]["pids"] == [1, 2] and takes[0]["until"] == "2026-11-01", "others it concerns come along"
    assert takes[1]["stance"] == "info", "an unknown stance is shown as a plain note"
    assert problems and "Cy Gone" in problems[0], "a take on no known player is reported, not dropped silently"


def test_depth_roles():
    from seasonkit import build
    mk = lambda pid, team, status="ACTIVE": {"id": pid, "name": "P%d" % pid, "team": team, "status": status}
    players = {1: mk(1, "ORL", "OUT"), 2: mk(2, "ORL"), 3: mk(3, "ORL"), 4: mk(4, "UTA")}
    charts = {"ORL": {"PF": [3, 2], "C": [1, 2, 3, 4]}}
    build.depth_roles(charts, players)
    assert players[2]["depth"] == {"pos": "C", "rank": 2, "now": 1, "out": ["P1"]}, "starts at C while the starter is out"
    assert players[3]["depth"]["pos"] == "PF" and players[3]["depth"]["now"] == 1, "his best listing wins"
    assert "depth" not in players[4], "a stale listing on another team is ignored"


def test_encryption_round_trip():
    node = shutil.which("node")
    if not node:
        print("skip  test_encryption_round_trip (no node)")
        return
    tmp = Path(tempfile.mkdtemp())
    src, enc = tmp / "in.json", tmp / "data.enc"
    src.write_text(json.dumps({"hello": "world", "n": list(range(100))}))
    env = {"SITE_PASSPHRASE": "a-test-passphrase", "PATH": "/usr/bin:/bin:/opt/homebrew/bin"}
    subprocess.run([node, str(ROOT / "seasonkit" / "crypt.mjs"), "encrypt", str(src), str(enc)], check=True, env=env,
                   capture_output=True)
    check = ("const fs=require('fs');const {hqDecrypt}=require(%r);const b=fs.readFileSync(%r);"
             "hqDecrypt(b.buffer.slice(b.byteOffset,b.byteOffset+b.length),'a-test-passphrase')"
             ".then(t=>{process.stdout.write(t)}).catch(e=>{console.error(e);process.exit(1)})"
             % (str(ROOT / "site" / "crypto.js"), str(enc)))
    out = subprocess.run([node, "-e", check], check=True, capture_output=True, text=True).stdout
    assert json.loads(out) == json.loads(src.read_text()), "the browser's decryption reads what the encrypter wrote"
    shutil.rmtree(tmp)


class FakeCal:
    """A small fantasy calendar: one matchup week of `days` days from `start`, games given per team."""

    def __init__(self, start, days, games, now=0):
        self.start, self.today, self.now = start, start, now
        self.end = start + timedelta(days=days - 1)
        self.weeks, self.regular = [(start, self.end)], 1
        self.by_team = {t: [{"date": start + timedelta(days=i), "tip": 10_000 + 86400 * i, "opp": "XXX", "home": True}
                            for i in idx] for t, idx in games.items()}

    def game_on(self, team, day):
        return next((g for g in self.by_team.get(team, []) if g["date"] == day), None)

    def week_of(self, day):
        return 0

    def weight(self, week):
        return 1.0

    def current_week(self):
        return 0

    def days_left_in_week(self, week=None):
        lo = max(self.start, self.today)
        return [lo + timedelta(days=i) for i in range((self.end - lo).days + 1)]

    def days_left(self):
        return self.days_left_in_week()

    def first_tip(self, day):
        tips = [g["tip"] for gs in self.by_team.values() for g in gs if g["date"] == day]
        return min(tips) if tips else None


def test_lineup_day():
    slots = ["PG", "C"]
    pts, starts = model.lineup_day([(1, 0.5, 30.0, ["PG"]), (2, 1.0, 20.0, ["C"])], slots, "2026-11-01")
    assert pts == 35.0 and starts == {1: 0.5, 2: 1.0}, "when everyone fits, whoever plays starts"
    # three point guards for one PG slot: the backup starts only when the first choice sits
    cands = [(1, 0.5, 30.0, ["PG"]), (2, 1.0, 20.0, ["PG"]), (3, 1.0, 10.0, ["PG"])]
    pts, starts = model.lineup_day(cands, ["PG"], "2026-11-01", samples=2000)
    assert abs(starts[1] - 0.5) < 0.04 and abs(starts[2] - 0.5) < 0.04 and 3 not in starts, starts
    assert abs(pts - 25.0) < 1.0, "a bench player fills in when the starter sits: %.1f" % pts
    ev, _ = model.lineup_day(cands, ["PG"], "2026-11-01", samples=0)
    assert ev == 20.0, "picked on expected points, the sure 20 beats a coin flip at 30, with no fill-in"
    again, _ = model.lineup_day(cands, ["PG"], "2026-11-01", samples=2000)
    assert again == pts, "the same draws on every run"


def test_week_plan_and_move_days():
    spots, advice.STREAM_SPOTS = advice.STREAM_SPOTS, 1     # the one-spot mechanics (two: test_two_streaming_spots)
    try:
        _week_plan_and_move_days()
    finally:
        advice.STREAM_SPOTS = spots


def test_two_streaming_spots():
    start = date(2026, 11, 2)
    cal = FakeCal(start, 4, {"BOS": [0, 1, 2, 3], "LAL": [1, 3], "MIA": [0], "NYK": [1, 2, 3]}, now=10_000 + 60)   # day 0 has tipped
    players = {3: player(3, team="BOS", value=900.0, fppg=40.0), 1: player(1, team="LAL", value=40.0, fppg=20.0),
               2: player(2, team="MIA", value=60.0, fppg=25.0),
               9: player(9, team="NYK", owner=0, fa="FREEAGENT", value=45.0, fppg=30.0)}
    for p in players.values():
        p["odds"] = {str(g["date"]): 1.0 for g in cal.by_team[p["team"]]}
    lg = league_with([(1, "UT"), (2, "UT"), (3, "UT")])
    lg["starting"], lg["acq"], lg["slots"] = ["UT", "UT", "UT"], {"limit": 1.0, "per_day": True}, {}
    lg["teams"]["3"]["adds"] = {}
    assert advice.STREAM_SPOTS == 2 and advice.stream_spots(players, [1, 2, 3]) == {1, 2}, "the two lowest-valued"
    moves = advice.week_plan(lg, players, 3, cal)["moves"]
    assert [(m["id"], m["drop"], m["gain"]) for m in moves] == [(9, 2, 90.0)], \
        "2 has no games left this week and 1 still has two, so the stream drops 2: %s" % moves
    players[2]["ros"]["value"] = 45.0 + advice.STREAM_MAX_SEASON_LOSS + 1
    moves = advice.week_plan(lg, players, 3, cal)["moves"]
    assert [(m["id"], m["drop"], m["gain"]) for m in moves] == [(9, 1, 50.0)], \
        "dropping 2 is now past the season cap, so the stream takes the other spot: %s" % moves
    players[1]["ros"]["value"] = 45.0 + advice.STREAM_MAX_SEASON_LOSS + 1
    assert not advice.week_plan(lg, players, 3, cal)["moves"], "both spots worth holding: no stream"
    assert advice.weakest(players, [{"id": 1}, {"id": 2}, {"id": 3}], exclude=advice.stream_spots(players, [1, 2, 3], n=advice.UPGRADE_SPOTS)) \
        == 3, "season-long adds measure against the weakest player outside both streaming spots"


def test_late_return():
    start = date(2026, 10, 20)
    cal = types.SimpleNamespace(start=start, by_team={"LAC": [{"date": start + timedelta(days=2 * i)} for i in range(40)]})
    days = [date(2026, 11, 23), date(2026, 11, 25), date(2026, 11, 27)]      # 17 team games in, as Ingram
    games = [(26.0, 22.0), (27.0, 18.0), (32.0, 28.0)]
    assert model.late_return("LAC", 55.0, "draft board", 3, games, days, cal)
    assert not model.late_return("LAC", 62.0, "draft board", 3, games, days, cal), "projected 60+: keeps the raw share"
    assert not model.late_return("LAC", 55.0, "draft board", 5, games, days, cal), "a log missing his early games"
    assert not model.late_return("LAC", 55.0, "draft board", 3, games, [start + timedelta(days=4)] + days[1:], cal), "on time"
    assert not model.late_return("LAC", 50.0, "last season", 3, games, days, cal), "the flat guess is no netted absence"
    assert not model.late_return("LAC", 55.0, "draft board", 3, games, None, cal), "no dates, no call"
    tip = 1_000_000
    live = types.SimpleNamespace(start=start, now=tip + 3600, by_team={"LAC": cal.by_team["LAC"] + [{"date": date(2027, 1, 20), "tip": tip}]})
    assert model.late_return("LAC", 55.0, "draft board", 4, games, days, live), "his fourth game is on now: counted by ESPN, not logged yet"
    live.now = tip + 5 * 3600
    assert not model.late_return("LAC", 55.0, "draft board", 4, games, days, live), "hours later it should be there"
    fit = json.loads((ROOT / "data" / "priors.json").read_text())["calibration"]   # as build.py reads it (CI has no data/calibration.json)
    assert model.durability(fit, 55.0, [], after_layoff=True) > model.durability(fit, 55.0, []) + 0.2, \
        "back from the layoff, he is counted at the 72-game floor"


def _week_plan_and_move_days():
    start = date(2026, 11, 2)
    cal = FakeCal(start, 4, {"BOS": [0, 1, 2, 3], "LAL": [1, 3], "MIA": [0, 2], "NYK": [1]}, now=10_000 + 60)   # day 0 has tipped
    players = {1: player(1, team="LAL", value=50.0, fppg=20.0), 2: player(2, team="MIA", value=300.0, fppg=40.0),
               9: player(9, team="BOS", owner=0, fa="FREEAGENT", value=45.0, fppg=30.0)}
    for p in players.values():
        p["odds"] = {str(g["date"]): 1.0 for g in cal.by_team[p["team"]]}
    lg = league_with([(1, "UT"), (2, "UT")])
    lg["starting"], lg["acq"] = ["UT", "UT"], {"limit": 1.0, "per_day": True}
    lg["teams"]["3"]["adds"] = {"1": 1}          # 3 of the week's 4 left for its 3 days: one a day
    assert advice.move_days(lg, cal, 3) == [start + timedelta(days=i) for i in (1, 2, 3)], "today's first game has tipped"
    plan = advice.week_plan(lg, players, 3, cal)
    m = plan["moves"][0]
    assert (m["id"], m["drop"], m["day"]) == (9, 1, str(start + timedelta(days=1))), m
    assert m["spot"] and m["ros_cost"] == 0.0 and m["net"] == 50.0 and m["season"] == -5.0, \
        "a stream is judged on the week alone; the season change is shown, not counted: %s" % m
    assert m["when"]["slot"] == "early" and m["when"]["reason"] == "only", "tomorrow's add has its window; the only one worth making goes early: %s" % m
    players[2]["ros"]["value"] = 30.0     # now 2 holds the streaming spot: the stream drops him, never 1
    moved = advice.week_plan(lg, players, 3, cal)["moves"]
    assert all(x["drop"] == 2 for x in moved), "a stream only ever replaces the streaming spot: %s" % moved
    players[2]["ros"]["value"] = 300.0
    # two adds: the first is worth more than the kept player, so the second stream drops that player instead
    players[8] = player(8, team="NYK", owner=0, fa="FREEAGENT", value=400.0, fppg=1.0)
    players[8]["odds"] = {str(g["date"]): 1.0 for g in cal.by_team["NYK"]}
    players[9]["ros"]["value"], players[1]["ros"]["value"] = 100.0, 50.0
    players[7] = player(7, team="BOS", owner=0, fa="FREEAGENT", value=10.0, fppg=35.0)
    players[7]["odds"] = {str(g["date"]): 1.0 for g in cal.by_team["BOS"]}
    two = advice.week_plan(lg, players, 3, cal)["moves"]
    assert len(two) < 2 or two[1]["drop"] != two[0]["id"] or players[two[0]["id"]]["ros"]["value"] <= 50.0, \
        "an add worth more than a kept player does not inherit the streaming spot: %s" % two
    del players[7], players[8]
    players[9]["ros"]["value"] = 45.0
    assert m["gain"] == 3 * 30.0 - 2 * 20.0, "judged on the rest of the week from the day it counts: %s" % m
    players[8] = dict(player(8, team="NYK", owner=0, fa="FREEAGENT", value=200.0, fppg=25.0), odds={str(start + timedelta(days=1)): 1.0})
    players[9]["owner"] = 5
    later = advice.week_plan(lg, players, 3, cal)
    assert not later["moves"], "worth more for the season, but he plays once and the drop plays twice: it waits: %s" % later["moves"]
    players[9]["owner"] = 0
    del players[8]
    day1 = plan["lineups"][1]
    assert {r[1] for r in day1["slots"]} == {9, None} and day1["idle"] == [2], day1
    assert plan["points"] == plan["points_now"] + 3 * 30.0 - 2 * 20.0
    lg["slots"] = {"BE": 1}
    open_plan = advice.week_plan(lg, players, 3, cal)
    assert open_plan["moves"][0]["drop"] is None and open_plan["open"] == 1, \
        "an empty roster spot is the streaming spot: fill it before dropping anyone"
    lg["slots"] = {}
    players[7] = player(7, "OUT", team="MIA", owner=0, fa="FREEAGENT", value=200.0, fppg=35.0, out=True, back="2027-01-10")
    plan = advice.week_plan(lg, players, 3, cal, stash={"id": 7})
    first, second = plan["moves"][:2]
    assert (first["kind"], first["day"], first["drop"]) == ("stash", str(start + timedelta(days=1)), 1), "the stash goes in at once: %s" % first
    assert (second["id"], second["drop"], second["day"]) == (9, None, first["day"]), \
        "he is in IR the moment he is added, so the spot is streamed the same day: %s" % second
    assert plan["stash_cost"] == advice.STREAM_MIN_GAIN, "all it takes from the week is an add: %s" % plan["stash_cost"]
    assert all(7 not in {r[1] for r in day["slots"]} for day in plan["lineups"]), "a stashed player sits in IR"
    assert [r["kind"] for r in advice.timeline(plan, players, cal)] == ["stash", "add"], "a free-agent stash has a window too, ahead of the add its spot takes"
    del players[7]
    lg["teams"]["3"]["adds"] = {"1": 1}
    players[1]["ros"]["out"] = True
    assert advice.stream_spots(players, [1, 2]) == {2}, "an Out player goes to IR, not the streaming spot"


def _et(day, h, mi=0):
    return int(datetime(day.year, day.month, day.day, h, mi, tzinfo=model.ET).timestamp())


def test_hq_day():
    """The HQ's day turns over at 3 AM ET, not midnight, so a game running past midnight stays on its
    night; it turns over sooner only once ESPN's own scoring day has."""
    tue, wed = date(2026, 12, 1), date(2026, 12, 2)
    assert model.hq_day(_et(tue, 23, 50)) == tue
    assert model.hq_day(_et(wed, 0, 10)) == tue, "a game still on at 12:10 AM is Tuesday's"
    assert model.hq_day(_et(wed, 2, 59)) == tue
    assert model.hq_day(_et(wed, 3)) == wed
    assert model.hq_day(_et(wed, 0, 10), espn_day=tue) == tue
    assert model.hq_day(_et(wed, 0, 10), espn_day=wed) == wed, "ESPN already on Wednesday: follow it"
    assert model.hq_day(_et(wed, 4), espn_day=tue) == wed, "ESPN still on Tuesday after 3 AM: build.py reads today's rosters by date"
    assert model.hq_day(_et(date(2026, 11, 1), 2, 30)) == date(2026, 10, 31), "clocks went back at 2 AM: 2:30 is still before 3"
    games = [{"id": i, "tip": _et(date(2026, 10, 20) + timedelta(days=i), 19), "home": "BOS", "away": "NYK"} for i in range(50)]
    cal = model.Calendar(games, 8, None, 6, now=_et(wed, 0, 10), espn_period=43)
    assert cal.start == date(2026, 10, 20) and cal.today == tue, "ESPN's period 43 is Tue Dec 1: %s" % cal.today
    assert model.Calendar(games, 8, None, 6, now=_et(wed, 0, 10), espn_period=44).today == wed
    assert model.Calendar(games, 8, None, 6, now=_et(wed, 0, 10)).today == tue


def test_recent_form_lean():
    """Streams lean 10% toward his last week's points a game (research/recent_form.py, 2026-12-01)."""
    today = date(2026, 12, 1)
    games = [(10.0, 20.0), (40.0, 30.0), (50.0, 32.0), (0.0, 0.0)]
    days = [today - timedelta(days=20), today - timedelta(days=6), today - timedelta(days=2), today - timedelta(days=1)]
    assert abs(model.lean_recent(30.0, games, days, today) - (30.0 + 0.1 * (45.0 - 30.0))) < 1e-9, \
        "the last 7 days' games he played (40 and 50; the night he sat is left out)"
    assert model.lean_recent(30.0, games, None, today) == 30.0, "no dates, no lean"
    assert model.lean_recent(30.0, games[:1], days[:1], today) == 30.0, "no game in the last week"


def test_weekly_add_pool():
    """ESPN's add limit is a weekly pool (found 2026-12-01 over the league's whole season): 1 per day of
    the matchup week, usable on any day, several the same day, each charged to the week it counts in
    (ESPN's own counter, teams[id].adds by matchup period)."""
    mon = date(2026, 11, 30)
    tue, wed, nxt = mon + timedelta(days=1), mon + timedelta(days=2), mon + timedelta(days=7)
    cal = FakeCal(mon, 7, {"BOS": list(range(7))})
    for g in cal.by_team["BOS"]:
        g["tip"] = _et(g["date"], 19)
    cal.weeks = [(mon, mon + timedelta(days=6)), (nxt, nxt + timedelta(days=6))]
    cal.today, cal.now = tue, _et(tue, 9)
    lg = {"acq": {"limit": 1.0, "per_day": True}, "teams": {"3": {"adds": {"1": 2}}, "5": {"adds": {}}}}
    assert advice.week_cap(lg, cal, 0) == 7 and advice.adds_left(lg, cal, 3, 0) == 5
    assert advice.move_days(lg, cal, 3)[0] == tue, \
        "two adds made Monday (one at night, counting from today): today's add is still open (it was not, under the old reading)"
    cal.now = _et(tue, 21)
    assert advice.move_days(lg, cal, 3)[0] == wed, "after today's lock, the next add counts from tomorrow"
    lg["teams"]["3"]["adds"] = {"1": 7}
    assert advice.move_days(lg, cal, 3) == [nxt + timedelta(days=i) for i in range(7)], \
        "the week's 7 used: the next add counts in next week's pool (made after Sunday's first tip-off)"
    cal.by_team["BOS"] = [g for g in cal.by_team["BOS"] if g["date"] != mon + timedelta(days=3)]
    assert advice.week_cap(lg, cal, 0) == 6, "a day without games adds nothing to the pool (Dec 24)"
    lg["teams"]["3"]["adds"] = {"1": 7, "2": 7}
    assert advice.move_days(lg, cal, 3) == [], "both pools used"
    assert advice.adds_left(lg, cal, 5, 0) == 6, "each team has its own"
    assert advice.week_cap({"acq": {"limit": 2, "per_day": False}}, cal, 0) == 2, "a plain weekly limit"
    assert advice.week_cap({"acq": {"limit": -1, "per_day": True}}, cal, 0) is None, "no limit"


def test_second_add_same_day():
    """Both streaming spots can turn over the same day when the week scores best that way."""
    start = date(2026, 11, 2)
    cal = FakeCal(start, 4, {"BOS": [0, 1, 2, 3], "LAL": [0], "NYK": [1, 2, 3], "MIA": [1, 2, 3]}, now=10_000 + 60)
    players = {3: player(3, team="BOS", value=900.0, fppg=40.0), 1: player(1, team="LAL", value=40.0, fppg=20.0),
               2: player(2, team="LAL", value=41.0, fppg=20.0),
               9: player(9, team="NYK", owner=0, fa="FREEAGENT", value=45.0, fppg=30.0),
               8: player(8, team="MIA", owner=0, fa="FREEAGENT", value=44.0, fppg=28.0)}
    for p in players.values():
        p["odds"] = {str(g["date"]): 1.0 for g in cal.by_team[p["team"]]}
    lg = league_with([(1, "UT"), (2, "UT"), (3, "UT")])
    lg["starting"], lg["acq"], lg["slots"] = ["UT", "UT", "UT"], {"limit": 1.0, "per_day": True}, {}
    day = lambda i: str(start + timedelta(days=i))
    lg["teams"]["3"]["adds"] = {"1": 1}          # 3 left for 3 days
    both = advice.week_plan(lg, players, 3, cal)
    assert both["adds"] == {"left": 3, "cap": 4, "used": 1, "next_week": False}, both["adds"]
    assert {(m["id"], m["day"]) for m in both["moves"]} == {(9, day(1)), (8, day(1))} and {m["drop"] for m in both["moves"]} == {1, 2}, both["moves"]
    act = advice.plan_action(lg, players, both, cal)
    assert "3 adds left this week" in act["why"] and "2 adds that day" in act["why"], act["why"]
    lg["teams"]["3"]["adds"] = {"1": 3}
    one = advice.week_plan(lg, players, 3, cal)["moves"]
    assert [(m["id"], m["day"]) for m in one] == [(9, day(1))], "one add left: the better one: %s" % one


def test_chain_of_one_game_streams():
    """Judged as if he were kept to the week's end, each pickup alone loses P1's last game; the whole-week
    search sees the next day's pickup taking the spot back (2026-12-01: Marshall's Friday game kept,
    Thursday to Sunday left empty)."""
    start = date(2026, 11, 2)
    cal = FakeCal(start, 4, {"BOS": [0, 1, 2, 3], "LAL": [0, 3], "NYK": [1], "MIA": [2], "CHI": [3]}, now=10_000 + 60)
    players = {3: player(3, team="BOS", value=900.0, fppg=40.0), 4: player(4, team="BOS", value=800.0, fppg=35.0),
               1: player(1, team="LAL", value=10.0, fppg=22.0),
               7: player(7, team="NYK", owner=0, fa="FREEAGENT", value=10.0, fppg=25.0),
               8: player(8, team="MIA", owner=0, fa="FREEAGENT", value=10.0, fppg=25.0),
               9: player(9, team="CHI", owner=0, fa="FREEAGENT", value=10.0, fppg=25.0)}
    for p in players.values():
        p["odds"] = {str(g["date"]): 1.0 for g in cal.by_team[p["team"]]}
    lg = league_with([(3, "UT"), (4, "UT"), (1, "UT")])
    lg["starting"], lg["acq"], lg["slots"] = ["UT", "UT", "UT"], {"limit": 1.0, "per_day": True}, {}
    lg["teams"]["3"]["adds"] = {}
    day = lambda i: str(start + timedelta(days=i))
    plan = advice.week_plan(lg, players, 3, cal)
    assert [(m["id"], m["drop"], m["day"], m["until"]) for m in plan["moves"]] == \
        [(7, 1, day(1), day(1)), (8, 7, day(2), day(2)), (9, 8, day(3), day(3))], plan["moves"]
    assert plan["points"] == plan["points_now"] + 3 * 25.0 - 22.0, plan["points"]
    act = advice.plan_action(lg, players, plan, cal)
    assert "while he holds the spot" in act["detail"], act["detail"]


def test_chain_times_an_ir_return():
    """A player back from IR blocks adds until he is activated; the whole-week search picks the day and
    the streaming spot he takes by what the week scores, not the lowest-valued player that day."""
    start = date(2026, 11, 2)
    cal = FakeCal(start, 4, {"BOS": [0, 1, 2, 3], "LAL": [1, 2, 3], "MIA": [1], "NYK": [3]}, now=10_000 + 60)
    players = {3: player(3, team="BOS", value=900.0, fppg=40.0), 1: player(1, team="LAL", value=10.0, fppg=20.0),
               2: player(2, team="MIA", value=20.0, fppg=20.0), 5: player(5, "DAY_TO_DAY", team="NYK", value=500.0, fppg=35.0)}
    for p in players.values():
        p["odds"] = {str(g["date"]): 1.0 for g in cal.by_team[p["team"]]}
    lg = league_with([(3, "UT"), (1, "UT"), (2, "UT"), (5, "IR")])
    lg["starting"], lg["acq"], lg["slots"] = ["UT", "UT", "UT"], {"limit": 1.0, "per_day": True}, {}
    lg["teams"]["3"]["adds"] = {}
    plan = advice.week_plan(lg, players, 3, cal)
    a = plan["activate"][0]
    assert a["id"] == 5 and a["drop"] == 2, "P2 has played his last game; P1 (worth less) still plays every day: %s" % a
    assert plan["as_is"]["activate"] == [[str(start + timedelta(days=3)), 5, 1]], "no adds: he still comes back, for the lowest-valued player"
    assert plan["points"] == plan["points_now"] + 20.0, "the plan is worth P1's last game, not the activation itself: %s" % plan["points"]


def ir_week(entries, players, teams, days=5, now=None, adds=None, ir_slots=2):
    """A week of 7 PM games from Monday Nov 30, on Monday morning: 3 starters' spots, `entries` on the roster."""
    mon = date(2026, 11, 30)
    cal = FakeCal(mon, days, teams)
    for gs in cal.by_team.values():
        for g in gs:
            g["tip"] = _et(g["date"], 19)
    cal.now = now or _et(mon, 9)
    for p in players.values():
        if not p["odds"]:
            back = p["ros"]["back"]
            p["odds"] = {str(g["date"]): 0.0 if p["ros"]["out"] and (not back or str(g["date"]) < back) else 1.0 for g in cal.by_team[p["team"]]}
    lg = league_with(entries, ir_slots)
    lg["starting"], lg["acq"], lg["slots"] = ["UT", "UT", "UT"], {"limit": 1.0, "per_day": True}, {}
    lg["teams"]["3"]["adds"] = adds or {}
    return lg, cal, lambda i: str(mon + timedelta(days=i))


def test_out_player_makes_way():
    """Dec 21: Queta off his Out tag in IR, Murphy tagged Out on the roster. Murphy goes to IR and Queta takes
    his spot, nobody dropped; the plan until then dropped a player and scored worse than doing nothing."""
    players = {3: player(3, team="BOS", value=900.0, fppg=40.0), 1: player(1, team="LAL", value=10.0, fppg=20.0),
               6: player(6, "OUT", team="MIA", value=400.0, fppg=33.0, out=True, back="2026-12-03"),
               5: player(5, "DAY_TO_DAY", team="NYK", value=150.0, fppg=27.0)}
    lg, cal, day = ir_week([(3, "UT"), (1, "UT"), (6, "UT"), (5, "IR")], players,
                           {"BOS": [0, 2, 4], "LAL": [0, 1, 2, 3, 4], "MIA": [0, 3], "NYK": [1, 2]})
    assert advice.tag_lifts(players[6], cal) == cal.today + timedelta(days=1), "the morning after the last game he misses"
    plan = advice.week_plan(lg, players, 3, cal)
    assert [(a["id"], a["day"]) for a in plan["to_ir"]] == [(6, day(0))], plan["to_ir"]
    assert (plan["activate"][0]["id"], plan["activate"][0]["drop"], plan["activate"][0]["day"]) == (5, None, day(0)), plan["activate"]
    assert plan["points"] >= plan["points_now"], "never worse than no move"
    acts, _ = advice.ir_actions(lg, players, 3)
    blocked = next(a for a in acts if a["kind"] == "ir_blocked")
    assert blocked["drop"] is None and "Move P6" in blocked["detail"], blocked
    rows = advice.timeline(plan, players, cal)
    assert [(r["kind"], r["id"]) for r in rows[:2]] == [("to_ir", 6), ("activate", 5)] and rows[0]["label"].startswith("Now, before Mon"), rows
    cal.now = _et(cal.today, 18, 10)             # the late window is open: the order still holds
    late = advice.week_plan(lg, players, 3, cal)
    assert [(r["kind"], r["id"]) for r in advice.timeline(late, players, cal)[:2]] == [("to_ir", 6), ("activate", 5)], late["acts"]
    cal.now = _et(cal.today, 9)
    # the broader projections: the same rule when a roster is only held
    ids, swaps = advice.held(lg, players, 3)
    assert swaps[0] == (cal.today + timedelta(days=1), 5, 6), "P6 is still Out on P5's first day back, so he goes to IR: %s" % swaps
    assert swaps[1][:2] == (cal.today + timedelta(days=3), 6) and swaps[1][2] == 1, "and comes back on his own return: %s" % swaps
    assert advice.held_on(ids, swaps, cal.today + timedelta(days=2), players) == [3, 1, 5]
    assert sorted(advice.held_on(ids, swaps, cal.today + timedelta(days=4), players)) == [3, 5, 6]


def test_tag_coming_off_blocks_adds():
    """An Out player in IR costs nothing until ESPN lifts his tag, the morning after his last missed game; then
    every add is refused. An add for that day has to be made the evening before."""
    players = {3: player(3, team="BOS", value=900.0, fppg=40.0), 1: player(1, team="LAL", value=10.0, fppg=5.0),
               2: player(2, team="LAL", value=900.0, fppg=30.0),
               6: player(6, "OUT", team="MIA", value=400.0, fppg=3.0, out=True, back="2026-12-03"),
               9: player(9, team="NYK", owner=0, fa="FREEAGENT", value=10.0, fppg=25.0)}
    lg, cal, day = ir_week([(3, "UT"), (1, "UT"), (2, "UT"), (6, "IR")], players,
                           {"BOS": [0, 1, 2, 3, 4], "LAL": [0], "MIA": [0, 3], "NYK": [1]})
    lifts = {6: cal.today + timedelta(days=1)}
    assert advice.ir_blocks([6], lifts, cal.today, cal) is None
    assert advice.ir_blocks([6], lifts, cal.today + timedelta(days=1), cal) == "early"
    assert advice.ir_blocks([6], lifts, cal.today + timedelta(days=2), cal) == "blocked"
    m = advice.week_plan(lg, players, 3, cal)["moves"][0]
    assert (m["id"], m["day"], m["when"]["slot"], m["when"]["reason"]) == (9, day(1), "early", "ir") and "Out tag" in m["when"]["why"], m


def test_claim_clears_overnight():
    """The spot an IR stash claimed off waivers opens is there only once the claim has gone through: no add
    the evening before can use it (Fox, Dec 21)."""
    players = {3: player(3, team="BOS", value=900.0, fppg=40.0), 1: player(1, team="LAL", value=10.0, fppg=20.0),
               2: player(2, team="BOS", value=800.0, fppg=30.0),
               7: player(7, "OUT", team="MIA", owner=0, fa="WAIVERS", value=220.0, fppg=33.0, out=True, back="2027-01-06"),
               9: player(9, team="NYK", owner=0, fa="FREEAGENT", value=10.0, fppg=25.0)}
    lg, cal, day = ir_week([(3, "UT"), (1, "UT"), (2, "UT")], players, {"BOS": [0, 1, 2, 3, 4], "LAL": [0], "MIA": [], "NYK": [1, 2]})
    players[7]["waiver_until"] = _et(cal.today + timedelta(days=1), 3)
    plan = advice.week_plan(lg, players, 3, cal, stash={"id": 7})
    stash, add = plan["moves"]
    assert (stash["kind"], stash["day"], stash["when"]["slot"]) == ("stash", day(1), "claim"), stash
    assert (add["id"], add["drop"], add["when"]["slot"], add["when"]["reason"]) == (9, None, "late", "claim"), add
    # a streamer worth keeping until Friday does not push the claim back: it clears on its own day or not at all
    players[1]["odds"] = {day(i): 1.0 for i in (0, 1, 2)}
    cal.by_team["LAL"] = [dict(cal.by_team["LAL"][0], date=cal.today + timedelta(days=i), tip=_et(cal.today + timedelta(days=i), 19)) for i in (0, 1, 2)]
    players[1]["ros"]["fppg"] = 35.0
    again = advice.week_plan(lg, players, 3, cal, stash={"id": 7})
    assert [(m["kind"], m["day"]) for m in again["moves"] if m["kind"] == "stash"] == [("stash", day(1))] and again["stash_cost"] > 5.0, \
        "it costs the week more, and says so: %s" % again["moves"]
    label = advice.when_label(stash["when"], stash["day"], cal)
    assert label == "Claim now, before Tue Dec 1, 3:00 AM ET", label


def test_stash_drops_the_least_season_value():
    """Dec 21: the plan dropped Reed (about 100 of season value) for Fox to save a few points this week, with Bassey (36) there."""
    players = {3: player(3, team="BOS", value=900.0, fppg=40.0), 1: player(1, team="LAL", value=36.0, fppg=27.0),
               2: player(2, team="LAL", value=95.0, fppg=20.0),
               7: player(7, "OUT", team="MIA", owner=0, fa="FREEAGENT", value=220.0, fppg=33.0, out=True, back="2027-01-06")}
    lg, cal, day = ir_week([(3, "UT"), (1, "UT"), (2, "UT")], players, {"BOS": [0, 1, 2], "LAL": [0, 1, 2], "MIA": []})
    stash = advice.week_plan(lg, players, 3, cal, stash={"id": 7})["moves"][0]
    assert (stash["kind"], stash["drop"]) == ("stash", 1), "the cheaper one over the season goes, though he scores more this week: %s" % stash
    # and neither an add nor an IR return that day uses him up first, leaving the better one for the claim
    # (Bassey went for Murphy or Kenrich Williams, then Reed for Fox): Fox goes to IR and Murphy takes his spot
    players[2]["ros"]["value"] = 120.0
    players[7].update(fa="WAIVERS", waiver_until=_et(cal.today + timedelta(days=1), 3))
    players[6] = player(6, "OUT", team="NYK", value=400.0, fppg=33.0, out=True, back="2026-12-02")
    players[9] = player(9, team="NYK", owner=0, fa="FREEAGENT", value=10.0, fppg=30.0)
    lg, cal, day = ir_week([(3, "UT"), (1, "UT"), (2, "UT"), (6, "IR")], players, {"BOS": [0, 1, 2], "LAL": [0, 1, 2], "MIA": [], "NYK": [0, 2, 3]})
    plan = advice.week_plan(lg, players, 3, cal, stash={"id": 7})
    assert [(m["drop"], m["when"]["slot"]) for m in plan["moves"] if m["kind"] == "stash"] == [(1, "claim")], plan["acts"]
    assert all(x != 2 for _, _, _, x in plan["acts"]), "a player over the season cap is not dropped: %s" % plan["acts"]
    back = plan["activate"][0]
    assert (back["id"], back["drop"]) == (6, None) and "takes the spot P7 opens" in back["when"]["why"], back
    rows = [r["kind"] for r in advice.timeline(plan, players, cal)]
    assert rows.index("stash") < rows.index("activate"), rows


def test_add_timing():
    """When to add (tested 2026-12-21, add_timing_test.py): right after the last game day's first tip-off
    when the pick is clear of the next option, else in the hour before the day's own, once its news is in."""
    mon = date(2026, 11, 30)
    tue, wed, thu, fri = (mon + timedelta(days=i) for i in (1, 2, 3, 4))
    cal = FakeCal(mon, 5, {"BOS": [0, 1, 2, 4], "MIA": [1, 2, 4], "LAL": [4]})     # no games Thursday
    for gs in cal.by_team.values():
        for g in gs:
            g["tip"] = _et(g["date"], 19)
    cal.by_team["LAL"][0]["tip"] = _et(fri, 22, 30)      # Friday's late game
    cal.today, cal.now = tue, _et(tue, 9)

    def guy(pid, team, fppg, mpg, owner=0, odds=1.0):
        p = player(pid, team=team, owner=owner, fa="FREEAGENT" if owner == 0 else "ONTEAM", fppg=fppg)
        p["ros"]["mpg"], p["odds"] = mpg, {str(g["date"]): odds for g in cal.by_team[team]}
        return p
    players = {1: guy(1, "MIA", 22.0, 28.0),             # the pick
               2: guy(2, "BOS", 16.0, 18.0),             # a free agent on the BOS bench, behind 3
               3: guy(3, "BOS", 40.0, 34.0, owner=4)}    # a BOS starter
    players[3]["odds"][str(wed)] = 0.5
    near = advice.STRONG_EDGE - 0.5
    w = advice.add_timing(players, cal, wed, 1, lead=near)
    assert w["slot"] == "late" and w["wait"] and (w["from"], w["by"]) == (_et(wed, 18), _et(wed, 19)), w
    assert (w["early"], w["late"]) == (_et(tue, 19), _et(wed, 18)), "both windows, for the daily recap: %s" % w
    assert [(x["id"], x["fill"]) for x in w["watch"]] == [(3, [2])] and "P3 (BOS, 50% to play" in w["why"], w
    assert advice.when_label(w, wed, cal) == "Day of: Wed 6:00 PM to 7:00 PM ET, in the hour before the first tip", advice.when_label(w, wed, cal)
    grab = advice.add_timing(players, cal, wed, 1, lead=8.0)
    assert grab["slot"] == "early" and grab["from"] == _et(tue, 19), "a pick who stands out goes right after Tuesday's tip: %s" % grab
    assert advice.when_label(grab, wed, cal) == "Right after Tue's first tip (7:00 PM ET)", advice.when_label(grab, wed, cal)
    spare = advice.add_timing(players, cal, wed, 1, lead=near, spare=True)
    assert spare["slot"] == "early" and spare["recheck"] and "look again" in spare["why"], "an add to spare: take him, then look again: %s" % spare
    assert advice.add_timing(players, cal, wed, 1)["reason"] == "only", "no other option: early"
    players[1]["odds"][str(wed)] = 0.5
    assert advice.add_timing(players, cal, wed, 1, lead=8.0, spare=True)["slot"] == "late", "the pick himself in doubt: wait for his call"
    players[1]["odds"][str(wed)] = 1.0
    off = advice.add_timing(players, cal, fri, 1, lead=8.0)
    assert off["from"] == _et(wed, 19) and "Wednesday's first tip-off" in off["why"], \
        "nothing on Thursday: Friday's add opens after Wednesday's first tip: %s" % off
    players.update({4: guy(4, "LAL", 40.0, 34.0, owner=4, odds=0.5), 5: guy(5, "LAL", 16.0, 18.0)})
    late = advice.add_timing(players, cal, fri, 1, lead=near)
    assert not late["watch"] and [(x["id"], x["late"]) for x in late["doubt"]] == [(4, True)], \
        "a call that comes after adds lock is no news to wait for, but the recap still sees him: %s" % late
    cal.now = _et(tue, 21)
    past = advice.add_timing(players, cal, wed, 1, lead=8.0)
    assert past["from"] is None and advice.when_label(past, wed, cal).startswith("Now, before Wed"), "past Tuesday's tip: add now"
    m = {"day": str(wed), "when": advice.add_timing(players, cal, wed, 1, lead=near)}
    advice.race_first(m, cal)
    assert m["when"]["slot"] == "early" and m["when"]["race"], "their best stream too: no waiting on news"
    m["when"] = dict(advice.add_timing(players, cal, wed, 1, lead=near), reason="covers")
    advice.race_first(m, cal)
    assert m["when"]["slot"] == "late", "an add that only covers our own doubtful starter still waits"


def test_add_that_covers_our_doubtful_starter():
    """An add worth making only if one of ours sits waits for his call (Bitadze behind Giannis, Dec 10)."""
    players = {3: player(3, "DAY_TO_DAY", team="BOS", value=900.0, fppg=40.0), 4: player(4, team="BOS", value=800.0, fppg=35.0),
               2: player(2, team="BOS", value=700.0, fppg=34.0), 1: player(1, team="LAL", value=10.0, fppg=20.0),
               9: player(9, team="NYK", owner=0, fa="FREEAGENT", value=10.0, fppg=25.0)}
    lg, cal, day = ir_week([(3, "UT"), (4, "UT"), (2, "UT"), (1, "BE")], players, {"BOS": [0, 1], "LAL": [0], "NYK": [1]}, days=2)
    lg["slots"] = {"BE": 1}
    for pid in (2, 4, 9):
        players[pid]["odds"][day(1)] = 0.93
    players[3]["odds"][day(1)] = 0.5
    m = advice.week_plan(lg, players, 3, cal)["moves"][0]
    assert m["id"] == 9 and m["when"]["slot"] == "late" and m["when"]["reason"] == "covers" and "P3 (50% to play)" in m["when"]["why"], m


def test_streams_list_follows_the_plan():
    st = {"days": ["2026-12-02"], "list": [{"id": 9}], "when": {"slot": "early"}}
    advice.follow_plan(st, {"moves": []})
    assert st["plan"] is None and st["when"] is None, "the plan makes no add that day: no window to act on"
    advice.follow_plan(st, {"moves": [{"kind": "add", "id": 8, "drop": 1, "gain": 12.0, "day": "2026-12-02", "when": {"slot": "late"}}]})
    assert st["plan"] == {"id": 8, "drop": 1, "gain": 12.0} and st["when"] == {"slot": "late"}, st


def test_games_share_so_far():
    """The preseason games projection moves with the share he has played since his first game."""
    start = date(2026, 10, 20)
    cal = types.SimpleNamespace(by_team={"GSW": []}, played=lambda team: [{"date": start + timedelta(days=2 * i)} for i in range(30)])
    low = model.share_so_far(0.2, 16.0, "GSW", 30, [start], cal)
    assert abs(low - (30 * 0.92 + 16 * 0.2) / 46) < 1e-9 and low > 0.6, "a deep reserve now playing nightly moves fast: %.2f" % low
    assert 0.85 < model.share_so_far(0.85, 70.0, "GSW", 30, [start], cal) < 0.88, "a regular barely moves"
    late = model.share_so_far(0.6, 50.0, "GSW", 10, [start + timedelta(days=40)], cal)
    assert late > 0.6, "counted from his own first game, not the team's: %.2f" % late
    assert model.share_so_far(0.2, 16.0, "GSW", 0, [], cal) == 0.2


def test_tomorrows_rosters():
    from seasonkit import build
    lg = {"teams": {"3": {"id": 3, "roster": [{"id": 1, "slot": "UT"}, {"id": 2, "slot": "BE"}]}}}
    nxt = [{"id": 3, "roster": {"entries": [{"playerId": 1, "lineupSlotId": 13}, {"playerId": 2, "lineupSlotId": 11},
                                            {"playerId": 5, "lineupSlotId": 12}]}}]
    build.roster_from_tomorrow(lg, nxt)
    t = lg["teams"]["3"]
    assert [(e["id"], e["slot"], e["today"]) for e in t["roster"]] == [(1, "IR", "UT"), (2, "BE", "BE"), (5, "BE", None)], \
        "an IR move or add made after today's lock counts from tomorrow; tomorrow's lineup slots are not: %s" % t["roster"]
    assert [e["slot"] for e in advice.roster(lg, 3, today=True)] == ["UT", "BE"], "today's lineup check keeps today's"
    assert [e["id"] for e in advice.roster(lg, 3, include_ir=False)] == [2, 5]


def test_moves_roll_into_next_week():
    start = date(2026, 11, 2)
    cal = FakeCal(start, 1, {"BOS": [0]}, now=10_000 + 60)        # the week's last day, after its first tip
    cal.weeks = [(start, start), (start + timedelta(days=1), start + timedelta(days=7))]
    lg = league_with([])
    lg["acq"] = {"limit": 1.0, "per_day": True}
    lg["teams"]["3"]["adds"] = {"2": 1}          # a pickup made after the lock already counts in next week's pool
    assert advice.move_days(lg, cal, 3) == [start + timedelta(days=i) for i in range(1, 8)], \
        "after the last day's lock, an add counts from next week's first day"
    assert advice.adds_left(lg, cal, 3, 1) == 6, "next week's pool: 7 days, one used"

def test_trade_helpers():
    players = {i: player(i, value=v) for i, v in ((1, 10.0), (2, 50.0), (3, 80.0), (8, 5.0))}
    val = lambda pid: players[pid]["ros"]["value"]
    assert advice.after_trade([1, 2, 3], [3], [10, 11], players | {10: player(10), 11: player(11)}, val, 8) == [2, 10, 11], \
        "two for one: the lowest-valued player you keep is dropped"
    assert advice.after_trade([1, 2, 3], [2, 3], [10], players | {10: player(10)}, val, 8) == [1, 10, 8], \
        "one for two: the best free agent fills the open spot"
    star, mid = player(20, fppg=55.0), player(21, fppg=34.0)
    star["stats"], mid["stats"] = {"proj": [70, 35, 60.0]}, {}
    star["ros"]["games"] = mid["ros"]["games"] = 60.0
    assert advice.espn_value(star, 25.0) == 35.0 * 60 and advice.espn_value(mid, 25.0) == 9.0 * 60, \
        "ESPN's per-game number when it has one, above a waiver pickup"
    assert advice.espn_value(star, 25.0) > 2 * advice.espn_value(mid, 25.0), "two middling players are not a star"


def test_trade_pitch():
    hot = player(1, fppg=30.0)
    hot["stats"] = {"season": [8, 34, 40.0], "last": [70, 34, 30.0]}
    assert advice.gut_per_game(hot) == 35.0, "this season's scoring shrunk halfway to last season's after 8 games"
    rookie = player(2)
    rookie["stats"] = {"season": [0, 0, 0], "proj": [70, 30, 22.0]}
    assert advice.gut_per_game(rookie) == 22.0, "no record: where he was drafted (ESPN's preseason number)"
    cold = player(3, fppg=40.0)
    cold["stats"] = {"season": [4, 30, 28.0]}
    hurt = player(4, fppg=32.0, out=True, back="2026-12-20")
    hurt["pos"], hot["pos"] = ["SG"], ["SG", "SF"]
    players = {1: hot, 3: cold, 4: hurt}
    cal = type("C", (), {"today": date(2026, 11, 1)})()
    kinds = [a["kind"] for a in advice.trade_args(players, [3, 4], [1], [3], 40.0, cal)]
    assert kinds == ["sell_high", "buy_low", "cover"], "hot player sent, cold one got, their SG out and yours plays SG: %s" % kinds
    assert [a["kind"] for a in advice.trade_args(players, [3], [1], [3], 0.0, cal)] == ["sell_high", "buy_low"], \
        "no lineup gain for them now: no cover argument"



def test_league_moves():
    start = date(2026, 11, 2)
    cal = FakeCal(start, 4, {"BOS": [0, 1, 2, 3], "MIA": [0, 1, 2, 3]}, now=0)
    players = {1: player(1, owner=7, fppg=20.0, value=40.0), 2: player(2, owner=5, team="MIA", fppg=40.0, value=300.0),
               6: player(6, owner=5, fppg=10.0, value=5.0), 8: player(8, owner=7, fppg=15.0, value=20.0),
               9: player(9, owner=0, fa="FREEAGENT", fppg=12.0, value=0.0)}
    for q in players.values():
        q["odds"] = {str(g["date"]): 1.0 for g in cal.by_team[q["team"]]}
        q["stats"] = {}
    lg = {"starting": ["UT"], "matchups": [{"period": 1, "home": 5, "away": 3}],
          "teams": {"3": {"roster": []}, "5": {"roster": [{"id": 2, "slot": "UT"}, {"id": 6, "slot": "BE"}]},
                    "7": {"roster": [{"id": 1, "slot": "UT"}, {"id": 8, "slot": "BE"}]}}}
    feed = [{"at": 0, "kind": "trade", "moves": [[2, 7, 5], [1, 5, None]]}]   # the feed left out who got player 1
    out = advice.league_moves(lg, players, 3, cal, feed)
    side = {x["team"]: x for x in out["list"][0]["sides"]}
    assert side[5]["got"] == [2] and side[5]["gave"] == [1] and side[7]["got"] == [1], "receiver filled from the other side"
    assert side[5]["gain"] == 4 * (40 - 20) and side[7]["gain"] == 4 * (20 - 40), \
        "the lineups now against the same rosters with the trade undone: %s" % side
    assert side[5]["value"] == 260 and side[5]["meets_me"] == 1 and side[7]["meets_me"] is None
    assert out["unmatched"] == [], "both players are on their new rosters"
    lg["teams"]["5"]["roster"] = [{"id": 6, "slot": "BE"}]
    players[2]["owner"] = 7
    assert advice.league_moves(lg, players, 3, cal, feed)["unmatched"] == [2], \
        "a fresh trade whose player is not on his new roster is flagged"
    lg["teams"]["5"]["roster"] = [{"id": 6, "slot": "BE"}, {"id": 9, "slot": "BE"}]
    players[9]["owner"] = 5
    add = advice.league_moves(lg, players, 3, cal, [{"at": 0, "kind": "add", "moves": [[9, 0, 5], [2, 5, 0]]}])
    side = add["list"][0]["sides"]
    assert [x["team"] for x in side] == [5] and side[0]["got"] == [9] and side[0]["gave"] == [2], "free agency is no side: %s" % side
    assert add["unmatched"] == [], "a dropped player may be anywhere"

def test_h2h_calls():
    players = {1: {"name": "A", "ros": {"fppg": 30.0}}, 2: {"name": "B", "ros": {"fppg": 20.0}}}
    lu = lambda date, starts, crunch=0.0: {"date": date, "starts": starts, "crunch": crunch}
    h = {"reach": 20.0, "threat": [["2026-10-27", 2, 20.0]], "adds": {"me": 0, "them": 1},
         "views": {"me": {"as_is": {"open": [1.0, 6.0], "form": 1000.0, "lineups": [lu("2026-10-26", 9.0), lu("2026-10-27", 4.0, 12.0)]}},
                   "them": {"as_is": {"open": [1.0, 2.0], "form": 1000.0}}},
         "doubt": {"them": [{"id": 1, "games": 3, "odds": 0.5, "at_stake": 45.0}]}}
    cal = types.SimpleNamespace(now=0)
    plan = {"moves": [{"kind": "add", "id": 2, "day": "2026-10-27", "by": 3600}]}
    titles = lambda calls: [c["title"] for c in calls]
    calls = advice.h2h_calls(players, {"ahead": 0}, h, cal, 1000.0, 1000.0, 1050.0, plan)
    assert calls[0]["title"].startswith("Favored") and calls[0]["urgency"] == "soon", "a lead the band still calls open is not a toss-up"
    assert abs(advice.win_chance(0.0, 900.0) - 0.5) < 1e-9 and advice.win_chance(-5.0, 0.0) == 0.0
    assert round(advice.win_chance(131.0, 2100.0), 2) == 0.81, "131 up with 2,100 still to play"
    assert any(t.startswith("Race: B") for t in titles(calls))             # their best stream is our planned add
    race = next(c for c in calls if c["title"].startswith("Race"))
    assert race["urgency"] == "now"                                          # its tip-off is within a day
    assert any(t.startswith("Your thin days: Tue") for t in titles(calls))   # 6 empty vs 2
    assert any(t.startswith("Benched points: Tue") for t in titles(calls))
    assert any(t.startswith("Watch A") for t in titles(calls))
    far = advice.h2h_calls(players, {"ahead": 1}, h, cal, 1300.0, 1000.0, None)
    assert far[0]["title"].startswith("Comfortable")                         # +300 beats band 100 + reach 20
    behind = advice.h2h_calls(players, {"ahead": 1}, h, cal, 800.0, 1000.0, None)
    assert behind[0]["title"].startswith("Long shot")
    done = {"ahead": 0, "me": {"projected": 1000.0, "remaining": 40.0}, "them": {"projected": 900.0, "remaining": 36.0}}
    assert abs(advice.week_left(done) - 0.04) < 1e-9 and advice.week_left({"ahead": 1, "me": done["me"], "them": done["them"]}) == 1.0
    assert advice.h2h_calls(players, done, h, cal, 1000.0, 900.0, None)[0]["title"].startswith("Comfortable"), \
        "100 up with 4% of the points left: the band shrinks with the week (it was still a toss-up at 10% of the total)"
    h["views"]["me"]["as_is"]["form"] = 850.0                                   # even on projections, far behind on form
    slow = advice.h2h_calls(players, {"ahead": 0}, h, cal, 1000.0, 1000.0, None)
    assert slow[0]["title"].startswith("Underdog on current form") and slow[0]["urgency"] == "optional"


def test_hunches():
    start = date(2026, 11, 2)
    day = start + timedelta(days=1)
    cal = FakeCal(start, 3, {"BOS": [1], "LAL": [1], "MIA": [0, 2]}, now=10_000 + 60)
    stamp = lambda days_ago: datetime.fromtimestamp(cal.now - days_ago * 86400, model.ET).strftime("%Y-%m-%dT%H:%MZ")
    players = {1: player(1, team="MIA", value=50.0, fppg=20.0), 2: player(2, team="MIA", value=300.0, fppg=40.0),
               10: player(10, team="BOS", owner=0, fa="FREEAGENT", value=20.0, fppg=22.0),   # minutes jump
               11: player(11, team="BOS", owner=0, fa="FREEAGENT", value=20.0, fppg=22.0),   # nothing new
               12: player(12, team="LAL", owner=0, fa="FREEAGENT", value=20.0, fppg=22.0),   # starter newly out
               20: player(20, team="LAL", owner=5, out=True, back=str(start + timedelta(days=9))),
               21: player(21, team="BOS", owner=5, out=True, back=str(day))}                 # back by that day
    players[10]["stats"], players[10]["recent"] = {"proj": [70, 20.0, 22.0]}, [[1, 35.0, 31], [0, 30.0, 29]]
    players[11]["stats"], players[11]["recent"] = {"proj": [70, 28.0, 22.0]}, [[1, 22.0, 29]]
    players[20]["stats"], players[20]["inj"] = {"proj": [70, 33.0, 40.0]}, {"type": "Knee", "updated": stamp(1)}
    players[21]["stats"], players[21]["inj"] = {"proj": [70, 33.0, 40.0]}, {"type": "Ankle", "updated": stamp(1)}
    for p in players.values():
        p["odds"], p["own_chg"] = {str(g["date"]): 1.0 for g in cal.by_team[p["team"]]}, 0.0
    lg = league_with([(1, "UT"), (2, "UT")])
    lg["starting"] = ["UT", "UT"]
    h = advice.hunches(lg, players, 3, cal, {"days": [str(day)], "list": [{"net": 25.0}]})
    signs = {r["id"]: r["signs"] for r in h["list"]}
    assert set(signs) == {10, 12}, "a minutes jump and a starter newly out are hunches; a teammate back that day is not: %s" % signs
    assert "30 min a game over his last 2 games" in signs[10][0] and "P20 (knee, out" in signs[12][0], signs
    r = next(r for r in h["list"] if r["id"] == 12)
    assert r["drop"] == 1 and r["net"] == 22.0 and r["season"] == -30.0 and r["vs_top"] == r["net"] - 25.0, r
    players[20]["inj"]["updated"] = stamp(advice.HUNCH_NEWS_DAYS + 1)
    assert {r["id"] for r in advice.hunches(lg, players, 3, cal, {"days": [str(day)], "list": []})["list"]} == {10}, \
        "an injury from last week is already in the projections"


def test_upgrades_skip_streaming_spots():
    players = {1: player(1, value=40.0), 4: player(4, value=60.0), 2: player(2, value=160.0), 3: player(3, value=900.0),
               9: player(9, value=120.0, owner=0, fa="WAIVERS")}
    lg = league_with([(1, "BE"), (4, "BE"), (2, "BE"), (3, "UT")])
    lg["starting"], lg["slots"] = ["UT"], {"BE": 3}
    ups = advice.upgrades(lg, players, 3)
    assert ups["drop"] == 2 and not ups["list"], "a free agent worth less than your weakest kept player is no upgrade: %s" % ups
    players[9]["ros"]["value"] = 160.0 + advice.KEEPER_MIN_GAIN - 1
    assert not advice.upgrades(lg, players, 3)["list"], "a season-long add has to clear the bar, not just edge past"
    players[9]["ros"]["value"] = 160.0 + advice.KEEPER_MIN_GAIN
    assert [r["id"] for r in advice.upgrades(lg, players, 3)["list"]] == [9]


def test_ceiling_and_upside():
    assert abs(model.ceiling(20.0, []) - 20.0 * (1 + 2.9 / 20 ** 0.5)) < 1e-9, "no games: the typical shape"
    steady, spiky = model.ceiling(20.0, [20.0] * 10), model.ceiling(20.0, [5.0, 35.0] * 5)
    assert steady < model.ceiling(20.0, []) < spiky, (steady, spiky)
    flat = {"fppg": 20.0, "role": 20.0, "ceiling": model.ceiling(20.0, [])}
    assert abs(model.upside(flat) - 20.0) < 1e-9, "same role, typical spread: no tilt"
    grown = dict(flat, role=26.0)
    assert abs(model.upside(grown) - (20.0 + model.UPSIDE_RISK * 6.0)) < 1e-9, "half the role gain"
    p = player(1)
    p["ros"].update(fppg=20.0, upside=23.0, value=100.0, value_up=140.0)
    v = advice.upside_view({1: p})[1]["ros"]
    assert (v["fppg"], v["value"]) == (23.0, 140.0) and p["ros"]["fppg"] == 20.0, "the view leaves the real numbers alone"
    p["ros"]["near_up"] = 26.0
    s = advice.stream_view({1: p})[1]["ros"]
    assert (s["fppg"], s["value"]) == (26.0, 140.0), "streams pick on the near-term number, values stay the season's"
    mins_slow = model.minutes_rate(20.0, 1.0, [(30.0, 30.0)] * 2, [2, 30.0, 30.0])[0]
    mins_fast = model.minutes_rate(20.0, 1.0, [(30.0, 30.0)] * 2, [2, 30.0, 30.0], k=model.NEAR_PRIOR_GAMES)[0]
    assert mins_fast >= mins_slow, (mins_slow, mins_fast)
    drop_slow = model.minutes_rate(30.0, 1.0, [(20.0, 20.0)] * 2, [2, 20.0, 20.0])[0]
    drop_fast = model.minutes_rate(30.0, 1.0, [(20.0, 20.0)] * 2, [2, 20.0, 20.0], k=model.NEAR_PRIOR_GAMES)[0]
    assert drop_fast < drop_slow, "the near-term number follows a drop in minutes faster too: %s" % ((drop_slow, drop_fast),)


def test_prop_lines_rebuild():
    from seasonkit import props
    from draftkit.config import MIN, PTS, REB
    assert props.market({0: (20.5, 1.9), 1: (20.5, 1.9)}) == (20.5, 0.5)
    line, p = props.market({0: (20.5, 1.8), 1: (20.5, 2.0)})
    assert abs(p - (1 / 1.8) / (1 / 1.8 + 1 / 2.0)) < 1e-9, "the over's price with the vig taken out"
    assert props.market({0: (20.5, 1.8), 1: (21.5, 2.0)}) == (20.5, 0.5), "an under at another line says nothing"
    assert props.market({1: (20.5, 1.9)}) is None and props.market({0: (None, 1.9)}) is None
    assert props.market({0: (20.5, 1.01), 1: (20.5, 100.0)})[1] == 0.97, "clamped"
    assert props.mean_of("pts", 20.5, 0.5, {}) == 20.5, "no fit: the line"
    assert abs(props.mean_of("pts", 16.0, 0.5, {"pts": [0.2, 2.0, 1.0]}) - 16.2) < 1e-9, "an even price: line plus the gap"
    assert props.mean_of("pts", 16.0, 0.6, {"pts": [0.2, 2.0, 1.0]}) > 16.2, "a favored over: above it"
    r = {"pts": 0.5, "reb": 0.2, "ast": 0.1, "tpm": 0.05, "stl": 0.03, "blk": 0.02, "to": 0.05, "shoot_pp": -0.1}
    even = lambda x: {0: (x, 1.9), 1: (x, 1.9)}
    fp, mins = props.game_points({"pts": even(20.0), "reb": even(6.0), "pra": even(30.0)}, r, {})
    # assists from the combo (30 - 20 - 6 = 4); minutes = 30 / 0.8; the rest at his rates a minute
    assert abs(mins - 37.5) < 1e-9, mins
    assert abs(fp - (20 * 0.9 + 6 + 2 * 4 + 37.5 * (0.05 + 4 * 0.03 + 4 * 0.02 - 2 * 0.05))) < 1e-9, fp
    assert props.game_points({"reb": even(6.0)}, r, {}) is None, "no points line, no number"
    lg = {"pts": 0.45, "reb": 0.2, "ast": 0.1, "tpm": 0.05, "stl": 0.03, "blk": 0.02, "to": 0.06, "shoot_pp": -0.05}
    q = props.player_rates({MIN: 900, PTS: 450, REB: 90}, {MIN: 2000, PTS: 800}, lg)
    assert abs(q["pts"] - (450 + 400 + 100 * 0.45) / 2000) < 1e-9, "this season, last at half, 100 league minutes"
    assert abs(q["reb"] - (90 + 100 * 0.2) / 2000) < 1e-9 and abs(q["ast"] - 10 / 2000) < 1e-9
    assert abs(q["shoot_pp"] - 100 * -0.05 / (450 + 400 + 100)) < 1e-9, "no shots logged: the league's share, thinned"
    # one cached game: a pool player with a points line is numbered on the game's ET date, others are not
    ids = {"season": "002027", "last": "002026"}
    stats = lambda pid: {"player": {"id": pid, "stats": [{"id": "002027", "stats": {MIN: 600, PTS: 300, REB: 120}}]}}
    tip = int(datetime(2026, 12, 6, 1, 0, tzinfo=model.ET).timestamp())     # 1 AM ET
    cache = {"9": {"at": 0, "tip": tip, "rows": [[1, "pts", 0, 14.5, 1.9], [1, "pts", 1, 14.5, 1.9],
                                                 [2, "reb", 0, 5.5, 1.9], [3, "pts", 0, 9.5, 1.9]]}}
    out = props.numbers(cache, [stats(1), stats(2)], ids, fit={})
    assert list(out) == [1] and list(out[1]) == ["2026-12-06"] and out[1]["2026-12-06"]["line"] == 14.5, out
    assert props.numbers(cache, [], ids, fit={}) == {}, "no pool, no rates"


def test_prop_lines_fetch():
    from seasonkit import props
    item = lambda aid, kind, line, price: {"type": {"name": kind}, "current": {"target": {"value": line}},
                                           "odds": {"decimal": {"value": price}},
                                           "athlete": {"$ref": "http://x/athletes/%d?lang=en" % aid}}
    pages = {1: {"pageCount": 2, "items": [item(7, "Total Points", "20.5", 1.87), item(7, "Points Milestones", 25, 3.0),
                                           {"type": {"name": "Total Points"}, "current": {"target": {"value": 9}}}]},
             2: {"pageCount": 2, "items": [item(7, "Total Points", 20.5, 1.95), item(8, "Total Points, Rebounds, and Assists", 30.5, None)]}}
    real = props.espn.http_get
    props.espn.http_get = lambda url, params, *a, **k: json.dumps(pages[params["page"]]).encode()
    try:
        rows = props.game_lines(401)
    finally:
        props.espn.http_get = real
    assert rows == [[7, "pts", 0, 20.5, 1.87], [7, "pts", 1, 20.5, 1.95], [8, "pra", 0, 30.5, None]], rows
    # which games are fetched: those tipping within AHEAD, again once MAX_AGE old, every time while they have no lines
    now = 1_000_000
    games = [{"id": 1, "tip": now + 3600}, {"id": 2, "tip": now + 7200}, {"id": 3, "tip": now + 3600},
             {"id": 4, "tip": now + props.AHEAD + 60}, {"id": 5, "tip": now - 600}]
    cache = {"1": {"at": now - 60, "tip": now + 3600, "rows": [[7, "pts", 0, 20.5, 1.9]]},
             "2": {"at": now - 60, "tip": now + 7200, "rows": []},
             "3": {"at": now - props.MAX_AGE, "tip": now + 3600, "rows": [[7, "pts", 0, 20.5, 1.9]]},
             "5": {"at": now - 900, "tip": now - 600, "rows": [[8, "pts", 0, 9.5, 1.9]]},
             "6": {"at": now - props.KEEP - 7200, "tip": now - props.KEEP - 60, "rows": [[9, "pts", 0, 9.5, 1.9]]}}
    asked = []
    real = props.game_lines
    props.game_lines = lambda gid: asked.append(gid) or (None if gid == 3 else [[gid, "pts", 0, 1.5, 1.9]])
    problems = []
    try:
        out = props.update(cache, games, now, problems)
    finally:
        props.game_lines = real
    assert sorted(asked) == [2, 3], asked
    assert out["2"]["rows"] == [[2, "pts", 0, 1.5, 1.9]] and out["2"]["at"] == now
    assert out["3"] == cache["3"] and len(problems) == 1, "a failed fetch keeps the last lines seen"
    assert "5" in out and "6" not in out, "a game's lines are kept for KEEP after its tip-off"


def test_stream_view_blends_lines():
    d1, d2, d3 = "2026-12-05", "2026-12-06", "2026-12-07"
    p = player(1)
    p["ros"].update(fppg=18.0, upside=19.0, near_up=20.0, value=50.0, value_up=60.0, limit={d1: 0.5})
    low = player(2)
    low["ros"].update(fppg=0.5, upside=0.5, near_up=0.5, value=0.0, value_up=0.0)
    lines = {1: {d1: {"fp": 30.0}, d2: {"fp": 12.0}}, 2: {d1: {"fp": 9.0}}, 3: {d1: {"fp": 9.0}}}
    view = advice.stream_view({1: p, 2: low}, lines)
    w = advice.PROPS_BLEND
    assert abs(model.game_pts(view[1], d1) - (w * 30.0 + (1 - w) * 10.0)) < 1e-9, "the lines and the HQ's number under his limit"
    assert abs(model.game_pts(view[1], d2) - (w * 12.0 + (1 - w) * 20.0)) < 1e-9
    assert model.game_pts(view[1], d3) == 20.0, "a game without a line keeps the HQ's number"
    assert p["ros"]["limit"] == {d1: 0.5} and model.game_pts(advice.stream_view({1: p})[1], d2) == 20.0, "the player's own numbers are untouched"
    assert "limit" not in view[2]["ros"], "no number of his own to blend with"


def test_locked_left():
    # a starter whose game has tipped: what is still to come, and whether he counts as a start
    out = player(1, status="OUT", out=True)
    assert advice.locked_left(out) == (0.0, 0.0), "ruled out, no live line: no start"
    assert advice.locked_left(player(2)) == (0.0, 1.0), "no live line: a full start, nothing more to add"
    dnp = dict(player(3), live={"pts": 0.0, "min": None, "state": "post", "left": 0.0})
    assert advice.locked_left(dnp) == (0.0, 0.0), "a finished game he never got into"
    mid = dict(player(4, fppg=30.0), live={"pts": 12.0, "min": 18.0, "state": "in", "left": 0.5})
    assert advice.locked_left(mid) == (15.0, 1.0), "half the game left: half his points a game to come"
    sat = dict(out, live={"pts": 0.0, "min": None, "state": "in", "left": 0.5})
    assert advice.locked_left(sat) == (0.0, 0.0), "ruled out and not on the floor"


def test_week_outlook():
    start = date(2026, 11, 2)
    cal = FakeCal(start, 4, {"BOS": [0, 1, 2, 3], "LAL": [1, 3]})
    players = {1: player(1, team="BOS", fppg=20.0), 2: player(2, team="LAL", fppg=40.0), 3: player(3, team="LAL", fppg=50.0)}
    for p in players.values():
        p["odds"] = {str(g["date"]): 1.0 for g in cal.by_team[p["team"]]}
    players[3]["odds"] = {}                     # in IR, not back this week
    lg = league_with([(1, "UT"), (2, "UT"), (3, "IR")])
    lg["starting"], lg["acq"] = ["UT", "UT"], {}
    lg["matchups"] = [{"period": 1, "home": 3, "away": 5, "home_pts": 100.0, "away_pts": 90.0}]
    t = advice.week_outlook(lg, players, cal, {3: [{"played": 2}, {"played": 1}]})
    w = t["teams"]["3"][0]
    assert w["opp"] == 5 and w["points"] == 100.0 + 4 * 20.0 + 2 * 40.0, "score so far plus the days left; IR still out: %s" % w
    assert w["starts"] == 6 + 3 and w["games"] == 6 + 3, "starts already made count as starts and games: %s" % w
    players[3]["odds"] = {str(cal.by_team["LAL"][-1]["date"]): 1.0}   # back for LAL's last game
    players[1]["ros"]["value"] = 10.0                                  # the one to drop for him
    w = advice.week_outlook(lg, players, cal)["teams"]["3"][0]
    assert w["points"] == 100.0 + 4 * 20.0 + 2 * 40.0 - 20.0 + 50.0, "an IR player counts from his return (starts over the 20): %s" % w
    assert w["games"] == 3 + 2 + 1, "activated in place of the lowest-valued player, not as an extra one: %s" % w
    assert advice.held(lg, players, 3)[1] == [(cal.by_team["LAL"][-1]["date"], 3, 1)]
    players[3]["odds"][str(cal.by_team["LAL"][0]["date"])] = 0.0        # a game he is listed out for
    assert advice.held(lg, players, 3)[1][0][0] == cal.by_team["LAL"][-1]["date"], "back on the first day his odds are above 0"
    lg["slots"] = {"BE": 1}
    assert advice.held(lg, players, 3)[1][0][2] is None, "an open roster spot: nobody dropped"
    assert len(t["weeks"]) == 1, "no weeks past the season"


def test_week_outlook_best_moves():
    """The week table's best moves: every team streams the best free agent on the days that help, within its adds;
    a matchup's own totals win where there is one, so the Dashboard and the League tab can't disagree."""
    start = date(2026, 11, 2)
    cal = FakeCal(start, 4, {"BOS": [0, 1, 2, 3], "LAL": [1, 3], "MIA": [0, 2]}, now=0)
    players = {1: player(1, team="LAL", value=50.0, fppg=30.0), 2: player(2, team="BOS", value=5.0, fppg=10.0), 9: player(9, team="MIA", owner=0, value=8.0, fppg=25.0, fa="FREEAGENT")}
    for p in players.values():
        p["odds"] = {str(g["date"]): 1.0 for g in cal.by_team[p["team"]]}
    lg = league_with([(1, "UT"), (2, "UT")])
    lg["starting"], lg["acq"] = ["UT", "UT"], {"limit": 7.0, "per_day": False}
    lg["matchups"] = [{"period": 1, "home": 3, "away": 5, "home_pts": 0.0, "away_pts": 0.0}]
    row = lambda **kw: advice.week_outlook(lg, players, cal, **kw)["teams"]["3"][0]
    r = row()
    assert r["points"] == 2 * 30.0 + 4 * 10.0 and r["moves"] == {"points": r["points"] + 2 * 15.0, "starts": r["starts"], "adds": 2}, r
    lg["teams"]["3"]["adds"] = {"1": 6}
    assert row()["moves"]["adds"] == 1, "only as many streams as it has adds left"
    view = lambda total: {"total": total, "starts": 5.0}
    m = {"period": 1, "me": {"team": 3}, "them": {"team": 5}, "h2h": {"views": {"me": {"as_is": view(101.0), "moves": view(140.0)}, "them": {"as_is": view(1.0)}}}}
    r = row(me=3, matches=(m, None), past={3: [{"played": 2}]})
    assert (r["points"], r["moves"]["points"], r["made"], r["starts"]) == (101.0, 140.0, 2, 7.0), r


def test_past_days_count_only_who_played():
    from seasonkit import build
    start = date(2026, 10, 20)
    cal = types.SimpleNamespace(start=start, today=date(2026, 10, 21), weeks=[(start, date(2026, 10, 25))],
                                current_week=lambda: 0, game_on=lambda team, day: None if team == "NYK" else {"tip": 0})
    def entry(pid, slot, pts, mins):
        stats = [{"scoringPeriodId": 1, "statSourceId": 1, "stats": {"40": 30.0}}]       # ESPN's projection: ignored
        if mins:
            stats.append({"scoringPeriodId": 1, "statSourceId": 0, "stats": {"40": mins}})
        return {"playerId": pid, "lineupSlotId": slot, "playerPoolEntry": {"appliedStatTotal": pts, "player": {"stats": stats}}}
    box = [{"matchupPeriodId": 1, "home": {"teamId": 3, "rosterForCurrentScoringPeriod": {"entries": [
        entry(1, 0, 35.0, 30.0), entry(2, 1, 0.0, 0), entry(3, 2, 20.0, 25.0), entry(4, 3, 0.0, 12.0), entry(5, 12, 50.0, 30.0)]}}}]
    players = {i: {"id": i, "team": t} for i, t in ((1, "BOS"), (2, "BOS"), (3, "NYK"), (4, "BOS"), (5, "BOS"))}
    keep = build.pull.boxscore, build.model.game_pts
    build.pull.boxscore, build.model.game_pts = (lambda cookies, sp: box), (lambda p, day: 30.0)
    try:
        x = build.past_days(None, {"starting": ["PG", "SG", "SF", "PF"], "teams": {"3": {}}}, players, cal, [])[3][0]
    finally:
        build.pull.boxscore, build.model.game_pts = keep
    assert x["actual"] == 55.0 and x["expected"] == 90.0, "full points a game for the three who played, none for who sat: %s" % x
    assert (x["starts"], x["played"], x["sat"]) == (4, 3, 1), "zero points in 12 minutes is a game; traded since is too: %s" % x


def test_rank_players():
    from seasonkit import build
    cal = types.SimpleNamespace(played=lambda team: [None] * 10)
    def p(pid, gp, fppg, ros_fppg, value):
        return {"id": pid, "team": "BOS", "stats": {"season": [gp, 30.0, fppg]} if gp else {},
                "ros": {"fppg": ros_fppg, "value": value, "season_over": False}}
    players = {1: p(1, 10, 40.0, 42.0, 900.0), 2: p(2, 3, 60.0, 45.0, 500.0), 3: p(3, 8, 30.0, 30.0, 1000.0), 4: p(4, 0, 0, 50.0, 10.0)}
    build.rank_players(players, cal)
    r = {pid: q["rank"] for pid, q in players.items()}
    assert [r[i]["total"] for i in (1, 3, 2, 4)] == [1, 2, 3, None], "total points so far: %s" % r
    assert r[2]["pg"] is None and r[1]["pg"] == 1 and r[3]["pg"] == 2, "3 of 10 games is short of the 60% line: %s" % r
    assert r[4]["ros_pg"] == 1 and r[3]["ros"] == 1 and r[2]["ros"] == 3, "rest of season ranks everyone: %s" % r


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok  ", name)
