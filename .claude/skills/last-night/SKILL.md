---
name: last-night
description: Morning-after recap of the user's fantasy night - the score swing, standouts and underperformers (with why - minutes, blowouts, overtime, shooting luck), the opponent's night, takeaways (signal vs noise), what to watch and do for the rest of the matchup week, and when to make the next stream (right after tonight's first tip, or wait for tomorrow's injury news). Use when the user says "how was last night", "how did we do last night", "recap", or asks for a game-day review.
---

# How was last night

## 1. Refresh and gather

```
python3 -m seasonkit refresh                          # ~10 s
python3 .claude/skills/last-night/recap.py [YYYY-MM-DD]   # default: yesterday (ET)
```

`recap.py` prints the matchup score and projection, every player who played last night for both sides
(started, bench or IR), each with FP vs the HQ's expected number, minutes vs his last 5, shooting
points vs what his attempts were worth (luck), other stats vs his rate, and the team margin/blowout
flag. Then free agents who stood out, fresh news, injury status, rest-of-week points by day, the plan's
lineups (empty slots, doubtful starters), HQ to-dos, planned moves, the next add's window (the HQ's
call, both windows' times, and every starter in doubt that day with the free agents behind him), and
live analyst takes.

Look up anything the numbers raise: a teammate who returned or sat (game log of that teammate), an
overtime game (minutes inflated), a role change. Use WebSearch for news fresher than the refresh when a
decision rides on it.

## 2. Answer in this shape (always the same sections)

1. **The night** - your points vs expected, theirs vs expected, the swing, the score and projection now.
2. **Standouts** - who beat expectation and *why*: real (minutes up, role change) or noise (overtime,
   shooting luck, steals/blocks spikes, garbage time).
3. **Underperformers** - same treatment. Note benched points left on the table and empty slots.
4. **Opponent** - their night, who hurt or helped them, their injuries.
5. **Takeaways** - what changes a view (a role that shrank or grew, a take the night confirmed or
   broke). One game is weak evidence; say how strong it is. Don't move a tested number on one game.
6. **Rest of week** - points by day vs them, where they are favored, empty slots, who is
   questionable. Then the moves, each with urgency (now/soon/optional), deadline and why
   ([[recommendations-need-urgency]]), the week and season numbers both. Check that HQ to-dos and live
   takes don't contradict each other or last night's news; if a take is now stale or wrong, say so and
   offer to update it (judgement-call skill's step 3).
   **Next add: when to make it.** Decide it here every morning, for the next add only (the one counting
   from tomorrow, or today if today's add is still open). Injury news changes too fast to set windows for
   the whole week; the day before is when the hints come (the user, 2026-12-01). Later adds get no window
   yet: say each is set in that day-before recap. The two windows:
   - **Early: right after today's first tip-off.** The add counts from tomorrow, and the player dropped
     keeps tonight's game.
   - **Wait: the hour before tomorrow's first tip-off.** Use it when a starter on tomorrow's teams is
     questionable and a free agent behind him could top the pick (if he sits, his minutes may go to someone
     open), or when the pick himself is questionable.

   A pick who clearly beats the field (5+ points over the next option), or is the opponent's best stream
   too, goes early anyway; so does one with nothing to wait on.

   Start from recap.py's "Next add" section: the HQ's call and both windows' times. Then check each
   starter it lists as in doubt against fresher news (WebSearch: shootaround, the injury report, beat
   writers). Those marked LATE tip too long after the lock for a game-day call, but a ruling the day
   before still counts. Then give the add as a move with its urgency, the window's times and why.

   An add made after a day's first tip uses up the next day's add, so make one add a night.

Be candid about the user's own players. Keep it tight: tables for player lines, short paragraphs for
reasons.
