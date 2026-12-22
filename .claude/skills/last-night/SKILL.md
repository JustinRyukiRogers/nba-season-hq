---
name: last-night
description: Morning-after recap of the user's fantasy night - the score swing, standouts and underperformers (with why - minutes, blowouts, overtime, shooting luck), the opponent's night, takeaways (signal vs noise), what to watch and do for the rest of the matchup week, and every planned move in order with when to make it (right after tonight's first tip, or in the hour before tomorrow's). Use when the user says "how was last night", "how did we do last night", "recap", or asks for a game-day review.
---

# How was last night

## 1. Refresh and gather

```
python3 -m seasonkit refresh                          # ~10 s
python3 .claude/skills/last-night/recap.py [YYYY-MM-DD]   # default: the night just played (the HQ's day turns over at 3 AM ET)
```

`recap.py` prints the matchup score and projection, every player who played last night for both sides
(started, bench or IR), each with FP vs the HQ's expected number, minutes vs his last 5, shooting
points vs what his attempts were worth (luck), other stats vs his rate, and the team margin/blowout
flag. Then free agents who stood out, fresh news, injury status, rest-of-week points by day, the plan's
lineups (empty slots, doubtful starters), HQ to-dos, every planned move in order with its window (IR moves
included), both sides' adds used and left in the week's pool, the evidence behind the next add's window
(both windows' times, every starter in doubt that day with the free agents behind him), and live analyst takes.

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
   **Moves, in order, each with its window.** The user should never have to ask "right after tip-off or the
   next day?" (said again 2026-12-21). Copy recap.py's "Moves in order" list: every add, drop, claim,
   IR placement and activation, with its label and clock time, then one line of why. The labels:
   - **Now, before <day, time>**: open now.
   - **Right after <day>'s first tip (<time>)**: the move already counts for the next game day, and whoever is
     dropped keeps that night's game. With no games the day before, it is the last game day's tip (Dec 23 for Dec 25).
   - **Day of: <day> <time> to <time>**: the hour before that day's first tip, once its injury report is in.
   - **Claim now, before <time>**: a waiver run; the drop only happens if the claim wins.
   - **Once the claim clears (<time>), before <lock>**: a player coming off IR into the spot the claim opens.
   Moves counting from today or tomorrow are firm; later ones print as PROVISIONAL: say so, and set them in
   the recap the day before.

   How the plan picks a window (advice.add_timing, tested 2026-12-21 on 52 game days, one season, so suggestive):
   early when the pick is 2+ points clear of the next option or is the opponent's best stream too; late when it is
   close or he is in doubt himself; early plus a second look in the late window ("look again") when it is close and
   the week has an add to spare. Overruled when an Out tag comes off overnight (the add must go in the evening
   before: ESPN refuses every add while a player off his Out tag sits in IR), when the add takes a spot a claim opens
   (not before the claim clears), and when it only pays if one of the user's own doubtful starters sits (wait for the call).

   Before passing on the next add's window, check the "Next add" evidence against fresher news (WebSearch:
   shootaround, the injury report, beat writers): each starter listed in doubt, and the pick himself. Those marked LATE
   tip too long after the lock for a game-day call. If the news changes the call, say what changed and give the new
   window. Lines post the evening before; a starter with no points line when his teammates have one is usually out or doubtful.

   **IR.** An Out player on the roster goes to a free IR slot (free, no add), and makes way for anyone coming off IR
   before a player is dropped. Tags lift the morning after the last missed game. If a player due back is ruled
   out again, leave him in IR and keep whoever was to be dropped. An IR stash's cost to this week is printed: give it
   beside his season value.

   Adds are a weekly pool: one for each day of the week **with games** (6 in a week with an off day), usable on any day,
   several on one day, each charged to the week it counts in (one made after Sunday's first tip uses next week's).
   Say how many are left after the moves. Spare adds are free: use them.

Be candid about the user's own players. Keep it tight: tables for player lines, short paragraphs for
reasons.
