'use strict';
// Season HQ: renders the refresh's data (site/data.json, encrypted as data.enc when hosted) in eight
// tabs. Plain DOM, no framework. Everything shown comes from ESPN via seasonkit/build.py.

const S = {
  data: null, key: null, tab: 'home', wtab: 'adds', rtab: 'values', ttab: 'ideas', ptab: 'adds', lu: 'mine', ltab: 'standings', mkind: 'all', pos: '', instant: false, q: '', who: 'all',
  prev: null, changes: [],
  st: { range: 'week', who: 'mine', per: 'game', view: 'min', onTeam: true, sort: 'fp', dir: -1, from: '', to: '' },
};
const TZ = 'America/New_York';
const IS_LOCAL = ['localhost', '127.0.0.1'].includes(location.hostname);
const SLOT_ORDER = ['PG', 'SG', 'SF', 'PF', 'C', 'G', 'F', 'UT', 'BE', 'IR'];
const $ = (sel, el = document) => el.querySelector(sel);

// ---------- storage (best effort: private windows can refuse it) ----------
function getItem(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function setItem(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* ignore */ } }

// ---------- to-dos hidden for the day (this browser only; back the next day if still there) ----------
function actKey(a) {
  return [a.kind, a.player, a.drop, a.other, a.give, a.get, a.start, a.sit].map(x => [].concat(x ?? '').join('+')).join('|');
}
function hiddenActs() {
  try { return JSON.parse(getItem('hq.hidden') || '{}'); } catch (e) { return {}; }
}
function setHidden(key, on) {
  const today = S.data.calendar.today, h = hiddenActs();
  for (const k of Object.keys(h)) if (h[k] !== today) delete h[k];
  if (on) h[key] = today; else if (key) delete h[key]; else for (const k of Object.keys(h)) delete h[k];
  setItem('hq.hidden', Object.keys(h).length ? JSON.stringify(h) : null);
}
function visibleActs() {
  const today = S.data.calendar.today, h = hiddenActs();
  return S.data.actions.filter(a => h[actKey(a)] !== today);
}
function getJSON(k) { try { return JSON.parse(getItem(k) || 'null'); } catch (e) { return null; } }

// ---------- formatting ----------
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function n0(x) { return x == null ? '–' : Math.round(x).toLocaleString('en-US'); }
function n1(x) { return x == null ? '–' : (Math.round(x * 10) / 10).toFixed(1); }
function signed(x) { return x == null ? '–' : (x > 0.5 ? '+' : x < -0.5 ? '−' : '') + n0(Math.abs(x)); }
function signed1(x) { return x == null ? '–' : (x > 0.05 ? '+' : x < -0.05 ? '−' : '') + Math.abs(x).toFixed(1); }
function isoDate(iso) { const [y, m, d] = iso.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d, 12)); }
function dayLabel(iso) { return isoDate(iso).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC' }); }
function dayShort(iso) { return isoDate(iso).toLocaleDateString('en-US', { weekday: 'short', month: 'numeric', day: 'numeric', timeZone: 'UTC' }); }
function timeLabel(ts) { return new Date(ts * 1000).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', timeZone: TZ }); }
function whenLabel(ts) { return new Date(ts * 1000).toLocaleString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit', timeZone: TZ }); }
function cap(s) { return s ? s[0].toUpperCase() + s.slice(1) : s; }
// when to make a planned move: the engine's own words (advice.when_label, the plan's timeline), so the page,
// the to-dos and the recap never disagree
const KIND = { to_ir: 'Move to IR', activate: 'Activate', stash: 'Add, then IR', add: 'Add' };
function moveWhen(m) {
  const t = (S.data.plan.timeline || []).find(x => x.id === m.id && x.day === m.day && x.kind === (m.kind || 'activate'));
  return t ? t.label + (t.provisional ? ' (provisional)' : '') : m.by ? `before ${whenLabel(m.by)}` : 'before the first game';
}
// an action's time chip: its window in words, else its deadline
function windowLabel(a) {
  if (a.when) return ' · ' + a.when;
  if (a.from && a.by && a.from > Date.now() / 1000) return ' · ' + whenLabel(a.from) + ' – ' + whenLabel(a.by);
  return a.by ? ' · by ' + whenLabel(a.by) : '';
}
function windowLine(a) {
  const w = windowLabel(a).replace(/^ · /, '');
  return w ? `<div class="mwin">${esc(cap(w))}</div>` : '';
}
// every planned move in the order to make them, grouped by window
function timelinePanel(W) {
  const T = (W && W.timeline) || [];
  if (!T.length) return '';
  const groups = [];
  for (const t of T) {
    const last = groups[groups.length - 1];
    if (last && last.label === t.label && last.prov === t.provisional) last.rows.push(t);
    else groups.push({ label: t.label, prov: t.provisional, rows: [t] });
  }
  return `<div class="panel mvs"><h3>Your moves, in order <a href="#" data-goto="week">Week plan →</a></h3>
    <p class="cap">When to make each one. Two moments count: right after a day's first tip (whoever you drop keeps that night's game, and the add already counts for the next game day), or the hour before the day's own first tip, with its injury news in.</p>
    ${groups.map(g => `<div class="mvs-g${g.prov ? ' prov' : ''}"><div class="mvs-w">${esc(g.label)}${g.prov ? ' <span class="chip">provisional</span>' : ''}</div>
      ${g.rows.map(t => `<details class="mvs-m"><summary><b>${KIND[t.kind]}</b> ${pill(t.id)}${t.drop ? ` <span class="muted">drop</span> ${pill(t.drop)}` : ''}
        <span class="muted small">counts ${esc(dayShort(t.day))}${t.gain != null ? ` · ${signed(t.gain)}` : ''}${t.recheck ? ' · look again before the lock' : ''}</span></summary><div class="small muted">${esc(t.why)}</div></details>`).join('')}</div>`).join('')}</div>`;
}
function ago(ts) {
  const s = Date.now() / 1000 - ts;
  if (s < 90) return 'just now';
  if (s < 3600) return Math.round(s / 60) + ' min ago';
  if (s < 2 * 86400) return Math.round(s / 3600) + ' h ago';
  return Math.round(s / 86400) + ' days ago';
}
function plural(n, w) { return n + ' ' + w + (n === 1 ? '' : 's'); }

// ---------- data helpers ----------
function P(id) { return S.data.players[String(id)]; }
function team(tid) { return S.data.league.teams[String(tid)]; }
function me() { return S.data.league.me; }
function abbr(tid) { return tid ? ((team(tid) || {}).abbrev || '?') : 'FA'; }
function myRoster() { return team(me()).roster; }
function bySlot(a, b) { return SLOT_ORDER.indexOf(a.slot) - SLOT_ORDER.indexOf(b.slot); }

function statusChip(p) {
  const inj = p.inj || {};
  if (inj.fantasy === 'OFS') return '<span class="chip out" title="Out for the season">OFS</span>';
  if (p.status === 'OUT') return '<span class="chip out">OUT</span>';
  if (p.status === 'SUSPENSION') return '<span class="chip out">SUSP</span>';
  if (p.status === 'DAY_TO_DAY') return '<span class="chip dtd">DTD</span>';
  if (inj.status === 'Out') return '<span class="chip out" title="Out on the injury report; ESPN fantasy has not tagged him yet, so he is not IR-eligible">OUT*</span>';
  return '';
}
function faChip(p) {
  if (p.owner || S.data.waivers.all_on_waivers) return '';   // the banner says it once instead
  if (p.fa === 'WAIVERS') {
    const t = p.waiver_until ? whenLabel(p.waiver_until) : '';
    return `<span class="chip wv" title="On waivers: claims process ${esc(t)}">W ${esc(t)}</span>`;
  }
  return '';
}
function meta(p) { return esc(p.team) + ' · ' + esc(p.pos.join('/') || '–') + depthLabel(p) + rankLabel(p); }
// where he stands in the pool: points so far, and value from here (RANK_TAG_MAX and better)
function rankLabel(p) {
  const k = p.rank;
  if (!k) return '';
  const bits = [k.total && k.total <= RANK_TAG_MAX ? '#' + k.total + ' so far' : '', k.ros && k.ros <= RANK_TAG_MAX ? '#' + k.ros + ' ROS' : ''].filter(Boolean);
  return bits.length ? ` · <span class="rk" title="${esc(rankTip(p))}">${bits.join(' · ')}</span>` : '';
}
function rankTip(p) {
  const k = p.rank;
  return `#${k.total || '–'} in total points so far, #${k.pg || '–'} per game so far${k.pg ? '' : ` (${k.gp} of ${k.team_gp || 0} games; needs 60% to rank)`}; `
    + `#${k.ros_pg || '–'} in projected points a game and #${k.ros || '–'} in value for the rest of the season`;
}
// his place on ESPN's depth chart (p.depth), counting past teammates who are Out
function depthLabel(p) {
  const dp = p.depth;
  if (!dp) return '';
  const ord = n => n + (n % 100 >= 11 && n % 100 <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th');
  const what = dp.now === 1 ? 'starting ' + dp.pos : ord(dp.now) + ' string ' + dp.pos;
  const why = dp.out.length ? ` (${dp.out.join(', ')} out)` : '';
  return ` · <span class="depth d${Math.min(dp.now, 4)}" title="ESPN depth chart: listed ${ord(dp.rank)} at ${esc(dp.pos)}">${esc(what + why)}</span>`;
}
const RANK_TAG_MAX = 150;
// DraftKings' player lines for his game on one of `days`, rebuilt into this league's points (seasonkit/props.py),
// beside the HQ's own stream number for that game; streams count PROPS_BLEND of the lines
function linesFor(p, days) {
  const day = (days || []).find(x => p && p.lines && p.lines[x]);
  return day ? { day, ...p.lines[day] } : null;
}
function linesNote(p, days) {
  const L = linesFor(p, days);
  return L ? ` · <span title="DraftKings' lines for his ${esc(dayShort(L.day))} game (points ${n1(L.line)}), rebuilt into this league's scoring, against the HQ's own number; streams count ${Math.round(100 * linesBlend())}% the lines">${esc(dayShort(L.day))}: lines ${n1(L.fp)}, HQ ${n1(L.hq)}</span>` : '';
}
function linesBlend() { return (S.data.model || {}).props_blend || 0; }
function linesPosted() {
  const L = S.data.lines || {};
  return Object.entries(L).map(([d, [n, of]]) => `${dayShort(d)} ${n} of ${of}`).join(', ');
}
function nextGame(p) {
  const g = (p.next || [])[0];
  if (!g) return 'no games this week';
  const [d, opp, home, tip] = g;
  return `${dayShort(d)} ${home ? 'vs' : '@'} ${opp} ${timeLabel(tip)}`;
}
function ownerLabel(p) {
  if (!p.owner) return 'free agent';
  if (p.owner === me()) return 'yours';
  return abbr(p.owner);
}
function isNew(p) {
  const since = S.prev && S.prev.at;
  return !!(since && (p.news || []).some(n => Date.parse(n.at) / 1000 > since));
}

function row(p, nums, opts = {}) {
  if (!p) return '';
  const cls = 'row' + (p.owner === me() && !opts.plain ? ' mine' : '') + (opts.cls ? ' ' + opts.cls : '');
  const tk = takesFor([p.id])[0];
  const badge = (opts.badge || '') + (isNew(p) ? ' <span class="chip new" title="News since you last looked">NEW</span>' : '')
    + (tk ? ` <span class="chip take ${tk.stance}" title="Analyst take (${STANCE[tk.stance]}): ${esc(clip(tk.text, 160))}">TAKE</span>` : '');
  const left = `<div class="who faced">${face(p.id, 'm')}<div class="who-t"><div class="nm">${opts.prefix || ''}${esc(p.name)} ${statusChip(p)} ${faChip(p)}${badge}</div>`
    + `<div class="meta">${opts.meta || meta(p)}</div></div></div>`;
  const right = `<div class="nums">${nums.map(([label, value, c, optional]) =>
    `<div class="num${optional ? ' opt' : ''}"><b class="${c || ''}">${value}</b><span>${label}</span></div>`).join('')}</div>`;
  return `<div class="${cls}" data-pid="${p.id}">${left}${right}${opts.note ? `<div class="note">${opts.note}</div>` : ''}</div>`;
}

function injuryNote(p, long) {
  const i = p.inj;
  const bits = [];
  if (i) {
    const what = [i.side, i.type, i.detail].filter(Boolean).join(' ');
    if (what) bits.push(esc(what));
  }
  if (p.ros.out && p.ros.back) bits.push(p.ros.season_over ? 'out for the season' : 'back ~' + dayLabel(p.ros.back));
  if (i && i.short) bits.push(esc(long ? i.short : clip(i.short, 140)));
  return bits.join(' · ');
}
function clip(s, n) { return s.length > n ? s.slice(0, n - 1) + '…' : s; }

// ---------- rendering ----------
function render() {
  const d = S.data;
  $('#title').textContent = d.league.name + ' · ' + abbr(me());
  freshness();
  const urgent = visibleActs().some(a => urgencyOf(a) === 'now');
  if (!PAGES[S.tab]) S.tab = 'home';
  for (const b of document.querySelectorAll('#tabs button')) {
    b.classList.toggle('on', b.dataset.tab === S.tab);
    b.setAttribute('aria-selected', b.dataset.tab === S.tab);
    if (b.dataset.tab === 'home') b.innerHTML = 'Dashboard' + (urgent ? '<span class="dot" title="Something needs doing"></span>' : '');
  }
  $('#view').classList.toggle('wide', S.tab === 'home' || (S.tab === 'players' && S.ptab === 'stats'));
  $('#view').innerHTML = PAGES[S.tab]();
  if (S.shown !== S.tab) {      // the panels slide in when a page opens, not on every refresh
    S.shown = S.tab;
    $('#view').classList.remove('enter');
    void $('#view').offsetWidth;
    $('#view').classList.add('enter');
  }
  const w = S.tab === 'home' && h2hWhich();
  if (w && w.final && w.me.score > w.them.score) celebrate(w.period);
}

// The data status in the header: when ESPN was last pulled and when the next pull is due. The refresh
// workflow pulls every PULL_EVERY minutes (a cron-job.org timer starts it); the page loads each new
// pull by itself, checking every minute once one is due.
const PULL_EVERY = 20;
const PULL_LATE = 40;           // minutes without a pull before the timer looks down
function pullState() {
  const g = S.data.generated, mins = (Date.now() / 1000 - g) / 60;
  return { g, mins, next: g + PULL_EVERY * 60, state: mins < PULL_EVERY + 2 ? 'ok' : mins < PULL_LATE ? 'due' : 'late' };
}
function freshness() {
  const { g, mins, next, state } = pullState();
  const el = $('#fresh');
  el.className = 'fresh ' + state + (el.classList.contains('flash') ? ' flash' : '');
  el.style.setProperty('--fill', Math.min(1, mins / PULL_EVERY));
  el.querySelector('.fresh-text').textContent = state === 'ok' ? 'Live · pulled ' + timeLabel(g) + ' · next ~' + timeLabel(next)
    : state === 'due' ? 'Pull due · watching for it'
    : 'No pull since ' + timeLabel(g) + ' (' + ago(g) + ')';
}
function freshFlash() {
  const el = $('#fresh');
  el.classList.remove('flash');
  void el.offsetWidth;
  el.classList.add('flash');
  setTimeout(() => el.classList.remove('flash'), 2500);
}
async function freshDetails() {
  await refresh(false);
  if (!S.data) return;
  const { g, next, state } = pullState();
  const last = 'Last pull from ESPN ' + timeLabel(g) + ' (' + ago(g) + ').';
  if (state === 'ok') toast('good', 'Up to date', last + ' The next is due around ' + timeLabel(next) + '; the page loads it by itself.');
  else if (state === 'due') toast('', 'A pull is due', last + ' Pulls usually land within a few minutes of the due time; the page is checking every minute.');
  else toast('bad', 'Pulls have stopped', last + ' Pulls should come every ' + PULL_EVERY + ' minutes, so the cron-job.org timer or GitHub Actions may be down. Check the timer and the Actions tab of the repo.', 9000);
}

// ----- pages: a dashboard, then a detail page per area with its own sub-views -----
const PAGES = {
  home: () => viewDashboard(),
  team: () => subnav('rtab', [['values', 'Values'], ['form', 'Form'], ['vs', 'Actual vs projected'], ['inj', 'Injuries'], ['news', 'News']])
    + ({ values: viewValues, form: viewForm, vs: viewVsProjection, inj: viewMyInjuries, news: viewTeamNews }[S.rtab] || viewValues)(),
  week: () => viewWeekPage(),
  players: () => subnav('ptab', [['adds', 'Waivers'], ['stats', 'Stats']]) + (S.ptab === 'stats' ? viewStats() : viewWaivers()),
  trades: () => viewTrades(),
  league: () => subnav('ltab', [['standings', 'Standings and moves'], ['injuries', 'Injuries']]) + (S.ltab === 'injuries' ? viewInjuries() : viewLeague()),
};
const OLD_TABS = { today: 'home', roster: 'team', injuries: 'league', waivers: 'players', stats: 'players' };
function subnav(key, items) {
  if (!items.some(([k]) => k === S[key])) S[key] = items[0][0];
  return `<div class="toolbar subnav"><div class="seg">${items.map(([k, l]) =>
    `<button data-sub="${key}:${k}" class="${S[key] === k ? 'on' : ''}">${l}</button>`).join('')}</div></div>`;
}
function go(target) {          // "page" or "page:sub-view"
  const [page, sub] = target.split(':');
  S.tab = page;
  const key = { team: 'rtab', players: 'ptab', league: 'ltab', trades: 'ttab' }[page];
  if (key && sub) S[key] = sub;
  setItem('hq.tab', S.tab);
  render();
  window.scrollTo(0, 0);
}

// ----- Dashboard -----
function viewDashboard() {
  const d = S.data, cal = d.calendar, left = [], right = [];
  const top = [];
  if (d.problems && d.problems.length) top.push(`<div class="banner warn small">${d.problems.map(esc).join('<br>')}</div>`);
  if (cal.today < cal.start) top.push(`<div class="banner">The season starts <b>${dayLabel(cal.start)}</b>. Lineup checks begin that day.</div>`);
  top.push(nextUp(), h2hHero(), statRow());
  if (S.changes.length) {
    left.push(`<div class="panel"><h3>Since you last looked <span class="sub">${S.prev ? 'data from ' + esc(whenLabel(S.prev.at)) : ''}</span></h3>`
      + S.changes.map(c => `<div class="small">${c}</div>`).join('') + '</div>');
  }
  left.push(timelinePanel(d.plan));
  left.push('<h2 style="margin-top:0">To do</h2>');
  const acts = visibleActs(), hidden = d.actions.length - acts.length;
  if (!acts.length) left.push(`<div class="card muted">${hidden ? 'Nothing else needs doing today.' : 'Nothing needs doing right now.'}</div>`);
  for (const a of acts) left.push(actionCard(a));
  if (hidden) left.push(`<p class="small muted">${plural(hidden, 'to-do')} hidden until tomorrow. <a href="#" data-unhide="1">Show</a></p>`);
  if (acts.length) left.push(`<p class="small muted">${URGENCY.now}: it costs points or blocks you today. ${URGENCY.soon}: it has a deadline, or someone may get there first.
    ${URGENCY.optional}: a small gain, or no one is racing you.</p>`);
  const takes = d.takes || [];
  if (takes.length) {
    left.push(`<h2>Analyst takes <span class="sub">judgment calls the numbers can't see; they never change the numbers</span></h2>`);
    for (const t of takes) left.push(`<details class="card take-sum"><summary><span class="tk ${t.stance}">${STANCE[t.stance]}</span> <b>${esc(t.on || P(t.pids[0]).name)}</b>
      <span class="muted small">until ${esc(dayShort(t.until))}</span></summary><div class="who" style="margin-top:8px">${t.pids.map(id => pill(id)).join(' ')}</div>${takeBlock(t)}</details>`);
  }
  right.push(seasonPanel(), rollingPanel(), nextDayPanel(), weekPanel(), movesPanel(), standingsPanel());
  return top.join('') + `<div class="dash"><div>${left.join('')}</div><div>${right.join('')}</div></div>`;
}

// ----- the head-to-head: the dashboard's centerpiece -----
// This week's matchup, or next week's (S.hw); the default turns to next week with two days or fewer left.
function h2hWhich() {
  const d = S.data, cur = d.matchup, nxt = d.next_matchup;
  const ok = m => m && m.me && m.them && m.h2h;
  if (S.hw === 'last' && d.last_matchup) return d.last_matchup;
  if (S.hw === 'next' && ok(nxt)) return nxt;
  if (S.hw === 'this' && ok(cur)) return cur;
  if (ok(cur) && (cur.me.by_day.length > 2 || !ok(nxt))) return cur;
  return ok(nxt) ? nxt : null;
}
function wkday(iso) { return isoDate(iso).toLocaleDateString('en-US', { weekday: 'short', timeZone: 'UTC' }); }
// Which view of each side is shown (S.hv): 'as_is' (the roster as it is) or 'moves' (yours: the
// suggested moves; theirs: the best free agent streamed each day), or, for a week not planned yet,
// 'stream' (yours worked out as theirs is). Both as_is views bring players in IR back when expected.
function h2hViews(H) {
  const want = { me: getItem('hq.hv.me') || 'moves', them: getItem('hq.hv.them') || 'as_is' };
  const pick = side => [want[side], want[side] === 'stream' ? 'moves' : '', 'as_is'].find(k => H.views[side][k]);
  return { me: pick('me'), them: pick('them') };
}
// Last week (kept to the end of the new week's first day), this week, next week.
function h2hToggle(m) {
  const d = S.data, ok = x => x && x.h2h;
  const b = [];
  if (d.last_matchup) b.push(`<button data-hw="last" class="${m.final ? 'on' : ''}">Last week · ${esc(abbr(d.last_matchup.opp))}</button>`);
  if (ok(d.matchup)) b.push(`<button data-hw="this" class="${!m.final && !m.ahead ? 'on' : ''}">This week · ${esc(abbr(d.matchup.opp))}</button>`);
  if (ok(d.next_matchup)) b.push(`<button data-hw="next" class="${m.ahead ? 'on' : ''}">Next week · ${esc(abbr(d.next_matchup.opp))}</button>`);
  return b.length > 1 ? `<div class="seg h2h-seg">${b.join('')}</div>` : '';
}
// The week just ended: the final score and each finished day, lineups as started.
function h2hLastHero(m) {
  const opp = team(m.opp), mine = team(me());
  const margin = m.me.score - m.them.score;
  const past = m.past.me.map((a, i) => [a, m.past.them[i]]).filter(([a, b]) => b && a.date === b.date);
  if (!S.hd || !past.some(([a]) => a.date === S.hd)) S.hd = past.length ? past[past.length - 1][0].date : null;
  const sum = (side, k) => past.reduce((t, x) => t + x[side === 'me' ? 0 : 1][k], 0);
  const side = (cls, t, score) => `<div class="h2h-side ${cls}">
      <div class="h2h-abbr">${esc(t.abbrev)}${cls === 'me' ? ' <span>you</span>' : ''}</div>
      <div class="h2h-name">${esc(t.name)}</div>
      <div class="h2h-big">${n0(score)}</div>
      <div class="h2h-sub">final · starters expected ${n0(sum(cls, 'expected'))}</div></div>`;
  const total = Math.max(1, m.me.score + m.them.score), share = 100 * m.me.score / total;
  const top = Math.max(1, ...past.flatMap(([a, b]) => [a.actual, a.expected, b.actual, b.expected]));
  const h = x => (42 * x / top).toFixed(0);
  const vsExp = x => `<b class="${x.actual - x.expected >= 0.5 ? 'pos' : x.actual - x.expected <= -0.5 ? 'neg' : ''}">${signed(x.actual - x.expected)}</b>`;
  const strip = past.map(([a, b]) => {
    const diff = a.actual - b.actual, none = !a.starts && !b.starts;
    return `<button class="h2h-day past${a.date === S.hd ? ' on' : ''}" data-hd="${a.date}"
        data-tip="${esc(dayLabel(a.date))}, final: you ${n0(a.actual)} (expected ${n0(a.expected)}), ${esc(opp.abbrev)} ${n0(b.actual)} (expected ${n0(b.expected)})">
      <span class="dn">${wkday(a.date)} <em>final</em></span>
      <span class="db"><i class="me" style="height:${h(a.actual)}px"></i>${a.expected ? `<b class="exp" style="bottom:${h(a.expected)}px"></b>` : ''}</span>
      <span class="db down"><i class="them" style="height:${h(b.actual)}px"></i>${b.expected ? `<b class="exp" style="top:${h(b.expected)}px"></b>` : ''}</span>
      <span class="dd ${diff >= 0.5 ? 'up' : diff <= -0.5 ? 'down' : ''}">${none ? '–' : signed(diff)}</span>
      <span class="ds">${none ? 'no games' : `${vsExp(a)} v ${vsExp(b)}`}</span></button>`;
  }).join('');
  return `<section class="h2h"><div class="h2h-top"><div class="h2h-kicker">Week ${m.period} · final · ${esc(dayLabel(m.dates[0]))} – ${esc(dayLabel(m.dates[1]))}</div>${h2hToggle(m)}</div>
    <div class="h2h-board">${side('me', mine, m.me.score)}
      <div class="h2h-mid"><div class="h2h-margin ${margin >= 0 ? 'up' : 'down'}">${margin > 0 ? 'Won by' : margin < 0 ? 'Lost by' : 'Tied'} ${margin ? n0(Math.abs(margin)) : ''}</div>
        <div class="h2h-mcap">starters vs expected: you ${signed(sum('me', 'actual') - sum('me', 'expected'))}, ${esc(opp.abbrev)} ${signed(sum('them', 'actual') - sum('them', 'expected'))}</div></div>
      ${side('them', opp, m.them.score)}</div>
    <div class="h2h-tug"><i class="me" style="width:${share.toFixed(1)}%"></i><i class="them"></i><b style="left:50%"></b></div>
    <div class="h2h-days" role="tablist" aria-label="Days">${strip}</div>
    <p class="cap h2h-days-cap">Last week stays here until the end of the new week's first day. The line marks what each side's starters who played were expected to score.</p>
    <div class="h2h-body"><div>${h2hPastDay(m, past.find(([a]) => a.date === S.hd))}</div><div>${raceChart(m, { lineups: [] }, { lineups: [] })}${bestGames(m)}</div></div></section>`;
}
function h2hHero() {
  const m = h2hWhich();
  if (!m) return '';
  if (m.final) return h2hLastHero(m);
  const d = S.data, H = m.h2h, opp = team(m.opp), mine = team(me());
  const which = h2hViews(H), A = H.views.me[which.me], B = H.views.them[which.them];
  const rec = t => t.record ? `${t.record.w}–${t.record.l}${t.record.t ? '–' + t.record.t : ''}` : '';
  const margin = A.total - B.total, win = winChance(margin, A.points + B.points);
  const chanceTip = `${pct(win)} to win: the ${n0(Math.abs(margin))}-point projected ${margin >= 0 ? 'lead' : 'deficit'} against how far final margins landed from forecasts like this in weeks 2 to 9. Then, favorites given 75% won 72%, and those given 86% won 79%.`;
  const live = !m.ahead && (m.me.score || m.them.score);
  const toggle = h2hToggle(m);
  const LABEL = { me: { as_is: 'My lineup', moves: H.views.me.stream ? 'After moves' : 'Suggested moves', stream: 'If I stream' }, them: { as_is: 'Their lineup', moves: 'If they stream' } };
  const made = side => !m.ahead && m.past ? m.past[side].reduce((t, x) => t + (x.played || 0), 0) : 0;
  const vseg = side => H.views[side].moves || H.views[side].stream
    ? `<div class="seg vseg ${side}">${Object.keys(LABEL[side]).filter(k => H.views[side][k]).map(k => `<button data-hv="${side}:${k}" class="${which[side] === k ? 'on' : ''}">${LABEL[side][k]}</button>`).join('')}</div>`
    : `<div class="vseg-none">${side === 'me' ? 'no suggested moves' : ''}</div>`;
  const side = (cls, t, score, V) => `<div class="h2h-side ${cls}">
      <div class="h2h-abbr">${esc(t.abbrev)}${cls === 'me' ? ' <span>you</span>' : ''}</div>
      <div class="h2h-name">${esc(t.name)} · ${rec(t)}</div>${formPills(t.id)}
      ${vseg(cls)}
      <div class="h2h-big">${n0(V.total)}</div>
      <div class="h2h-sub">${live ? `${n0(score)} so far + ${n0(V.points)} to come` : 'projected'} · ${made(cls) ? `${made(cls)} starts made, <b>${n1(V.starts)}</b> to come` : `<b>${n1(V.starts)}</b> expected starts`}</div>
      ${m[cls] && m[cls].live ? `<div class="h2h-live" data-tip="Today's starters already in their games: points so far, against what they were projected at tip-off">today <b>${n0(m[cls].live.today)}</b>${m[cls].live.left >= 0.5 ? ` +${n0(m[cls].live.left)} to come` : ''} · projected ${n0(m[cls].live.expected)}</div>` : ''}
      <div class="h2h-form" data-tip="The same expected starts at each player's points a game so far this season (2-3 games each: noisy). The projections blend that with preseason numbers.">at this season's pace <b>${n0(V.form)}</b></div></div>`;
  const how = `${which.me === 'stream' ? 'your best streams' : which.me === 'moves' ? (H.views.me.moves.carried ? 'your roster after this week\'s moves' : 'your suggested moves') : 'your lineup as is'}
    vs ${which.them === 'moves' ? 'their best streams' : 'theirs as is'}`;
  const head = `<div class="h2h-top"><div class="h2h-kicker">Week ${m.period}${m.playoffs ? ' · playoffs' : ''} · ${esc(dayLabel(m.dates[0]))} – ${esc(dayLabel(m.dates[1]))}</div>${toggle}</div>
    <div class="h2h-board">${side('me', mine, m.me.score, A)}
      <div class="h2h-mid" data-tip="${esc(chanceTip)}"><div class="h2h-chance ${win >= 0.5 ? 'up' : 'down'}">${pct(win)}</div><div class="h2h-cl">to win</div>
        <div class="h2h-margin ${margin >= 0 ? 'up' : 'down'}">${margin >= 0 ? 'Up' : 'Down'} ${n0(Math.abs(margin))}</div>
        <div class="h2h-mcap">${how}</div></div>
      ${side('them', opp, m.them.score, B)}</div>
    <div class="h2h-tug" data-tip="${esc(chanceTip)}">
      <i class="me" style="width:${(100 * win).toFixed(1)}%"></i><i class="them"></i><b style="left:50%"></b></div>`;

  // day strip: mirrored bars, you up in blue, them down in red
  const days = A.lineups.map((a, i) => [a, B.lineups[i]]);
  // this week's finished days: what each side's starters scored, and were expected to
  const past = !m.ahead && m.past ? m.past.me.map((a, i) => [a, m.past.them[i]]).filter(([a, b]) => b && a.date === b.date) : [];
  const dates = [...past.map(([a]) => a.date), ...days.map(([a]) => a.date)];
  if (!S.hd || !dates.includes(S.hd)) S.hd = days.length ? days[0][0].date : past.length ? past[past.length - 1][0].date : null;
  // today, once games are under way: the points scored so far plus what is still expected
  const dayPts = (lu, side) => lu.date === d.calendar.today && !m.ahead && m[side].live ? m[side].live.today + lu.points : lu.points;
  const top = Math.max(1, ...days.flatMap(([a, b]) => [dayPts(a, 'me'), dayPts(b, 'them')]),
    ...past.flatMap(([a, b]) => [a.actual, a.expected, b.actual, b.expected]));
  const h = x => (42 * x / top).toFixed(0);
  const vsExp = x => `<b class="${x.actual - x.expected >= 0.5 ? 'pos' : x.actual - x.expected <= -0.5 ? 'neg' : ''}">${signed(x.actual - x.expected)}</b>`;
  const pastStrip = past.map(([a, b]) => {
    const diff = a.actual - b.actual, none = !a.starts && !b.starts;
    return `<button class="h2h-day past${a.date === S.hd ? ' on' : ''}" data-hd="${a.date}"
        data-tip="${esc(dayLabel(a.date))}, final: you ${n0(a.actual)} (expected ${n0(a.expected)} from ${a.played} starts), ${esc(opp.abbrev)} ${n0(b.actual)} (expected ${n0(b.expected)} from ${b.played})">
      <span class="dn">${wkday(a.date)} <em>final</em></span>
      <span class="db"><i class="me" style="height:${h(a.actual)}px"></i>${a.expected ? `<b class="exp" style="bottom:${h(a.expected)}px"></b>` : ''}</span>
      <span class="db down"><i class="them" style="height:${h(b.actual)}px"></i>${b.expected ? `<b class="exp" style="top:${h(b.expected)}px"></b>` : ''}</span>
      <span class="dd ${diff >= 0.5 ? 'up' : diff <= -0.5 ? 'down' : ''}">${none ? '–' : signed(diff)}</span>
      <span class="ds">${none ? 'no games' : `${vsExp(a)} v ${vsExp(b)}`}</span></button>`;
  }).join('');
  const strip = pastStrip + days.map(([a, b]) => {
    const x = dayPts(a, 'me'), y = dayPts(b, 'them'), diff = x - y;
    return `<button class="h2h-day${a.date === S.hd ? ' on' : ''}" data-hd="${a.date}"
        data-tip="${esc(dayLabel(a.date))}: you ${n0(x)} from ${n1(a.starts)} starts, ${esc(opp.abbrev)} ${n0(y)} from ${n1(b.starts)}">
      <span class="dn">${wkday(a.date)}${a.date === d.calendar.today ? ' <em>today</em>' : ''}</span>
      <span class="db"><i class="me" style="height:${(42 * x / top).toFixed(0)}px"></i></span>
      <span class="db down"><i class="them" style="height:${(42 * y / top).toFixed(0)}px"></i></span>
      <span class="dd ${diff >= 0.5 ? 'up' : diff <= -0.5 ? 'down' : ''}">${signed(diff)}</span>
      <span class="ds">${n1(a.starts)} v ${n1(b.starts)}</span></button>`;
  }).join('');

  return `<section class="h2h">${head}
    <div class="h2h-days" role="tablist" aria-label="Days">${strip}</div>
    ${past.length ? '<p class="cap h2h-days-cap">Finished days show what each lineup scored; the line marks what the starters who played were expected to score, and below, each side against that.</p>' : ''}
    <div class="h2h-body"><div>${past.some(([a]) => a.date === S.hd) ? h2hPastDay(m, past.find(([a]) => a.date === S.hd)) : h2hFaceoff(m, days.find(([a]) => a.date === S.hd), A, B)}</div>
      <div>${raceChart(m, A, B)}${h2hCalls(m)}${h2hMoves(m)}</div></div>
    ${h2hCarry(m, A, B)}</section>`;
}
// A finished day: the lineups each side started, slot by slot, what each starter scored against what he
// was expected to (his points a game, on today's numbers). Starters who sat are listed below, not counted.
function h2hPastDay(m, pair) {
  if (!pair) return '';
  const [a, b] = pair, opp = team(m.opp);
  const cell = (r, side) => {
    if (!r || !r[1]) return `<div class="fo-cell ${side} empty">${r && !r[1] ? 'not in the player pool' : 'empty'}</div>`;
    const [, pid, exp, act, game, played] = r, p = P(pid), off = act - exp;
    return `<div class="fo-cell ${side}" data-pid="${pid}">${face(pid, 'm')}<div class="fo-nm">${esc(p.name)}</div>
      <div class="fo-meta">${esc(p.team)} · ${played ? `expected ${n1(exp)}` : game ? 'did not play' : 'no game'}</div>
      <div class="fo-pts">${played ? `${n0(act)} <small class="${off >= 0.5 ? 'pos' : off <= -0.5 ? 'neg' : 'muted'}">${signed(off)}</small>` : '<span class="muted">–</span>'}</div></div>`;
  };
  const rows = a.rows.map((r, i) => {
    const t = b.rows[i], x = r[3], y = t ? t[3] : 0;
    return `<div class="fo-row ${x > y + 0.5 ? 'win' : y > x + 0.5 ? 'lose' : ''}">${cell(r, 'me')}<div class="fo-slot">${esc(r[0])}</div>${cell(t, 'them')}</div>`;
  }).join('');
  const head = x => `${n0(x.actual)} <small>expected ${n0(x.expected)} · ${x.played} played</small>`;
  const sat = x => x.rows.filter(r => r[1] && r[4] && !r[5]).map(r => `${esc(P(r[1]).name)} (${n0(r[2])} a game)`).join(', ');
  const out = [['You', sat(a)], [esc(opp.abbrev), sat(b)]].filter(([, s]) => s).map(([t, s]) => `${t}: ${s}`).join(' · ');
  return `<div class="fo-head"><span class="me">You · ${head(a)}</span>
      <span class="fo-title">${esc(dayLabel(a.date))} · final</span>
      <span class="them">${esc(opp.abbrev)} · ${head(b)}</span></div>
    <div class="fo">${rows}</div>
    ${out ? `<p class="cap" style="margin-top:8px"><b>Started but sat out</b>, not counted in expected: ${out}</p>` : ''}
    <p class="cap" style="margin-top:8px">The lineups as started that day (ESPN's box score). Expected is each starter who played at his points a game
      on today's numbers, so that day's own game is already in it a little. Bench points don't count and aren't shown.</p>`;
}
// One day's best lineups, slot by slot: yours on the left, theirs on the right.
function h2hFaceoff(m, pair, A, B) {
  if (!pair) return '';
  const [a, b] = pair, opp = team(m.opp);
  const game = (pid, date) => {
    const g = (P(pid).next || []).find(x => x[0] === date);
    return g ? `${g[2] ? 'vs' : '@'} ${esc(g[1])} ${timeLabel(g[3])}` : '';
  };
  // today's starters already in their games: points so far, minutes, the game clock
  const today = a.date === S.data.calendar.today;
  const liveOf = side => Object.fromEntries(((today && m[side].live && m[side].live.rows) || []).map(r => [r[0], r]));
  const LV = { me: liveOf('me'), them: liveOf('them') };
  const liveMeta = l => l[4] === 'post' ? (l[3] ? `${esc(l[5] || 'Final')} · ${n0(l[3])} min` : 'did not play')
    : l[4] === 'in' ? `${esc(l[5] || 'in play')} · ${l[3] ? n0(l[3]) + ' min' : 'not in yet'}` : 'tipping off';
  const cellPts = (r, side) => { const l = r[4] && LV[side][r[1]]; return l ? l[2] + l[7] : (r[3] || 0); };
  const cell = (r, side) => {
    const [, pid, prob, pts, locked] = r;
    if (!pid) return `<div class="fo-cell ${side} empty">empty</div>`;
    const p = P(pid), l = locked && LV[side][pid];
    const odds = prob != null && prob < 0.9 && (p.status !== 'ACTIVE' || (p.inj && p.inj.status)) ? ` <span class="fo-odds" title="Chance he plays">${Math.round(prob * 100)}%</span>` : '';
    const shown = l ? `${n0(l[2])}${l[7] >= 0.5 ? `<small class="fo-left" title="About ${n0(l[7])} more expected from the rest of his game">+${n0(l[7])}</small>` : ''}`
      : locked ? '<span class="muted">live</span>' : n1(pts);
    const vs = l && l[6] ? ` <span class="${l[2] + l[7] >= l[6] ? 'pos' : 'down'}" title="Projected at tip-off">/ ${n0(l[6])}</span>` : '';
    return `<div class="fo-cell ${side}${l ? ' live' : ''}" data-pid="${pid}">${face(pid, 'm')}<div class="fo-nm">${esc(p.name)} ${statusChip(p)}${odds}</div>
      <div class="fo-meta">${esc(p.team)} · ${l ? liveMeta(l) + vs : locked ? 'locked in' : game(pid, a.date)}</div>
      <div class="fo-pts">${shown}</div></div>`;
  };
  const rows = a.slots.map((r, i) => {
    const t = b.slots[i] || [r[0]], x = cellPts(r, 'me'), y = cellPts(t, 'them');
    return `<div class="fo-row ${x > y + 0.5 ? 'win' : y > x + 0.5 ? 'lose' : ''}">${cell(r, 'me')}<div class="fo-slot">${esc(r[0])}</div>${cell(t, 'them')}</div>`;
  }).join('');
  const bench = (lu) => {
    const out = lu.bench.map(([pid, prob]) => `<span class="pill" data-pid="${pid}">${esc(P(pid).name)} <span class="muted">${Math.round(prob * 100)}%</span></span>`);
    return out.length ? out.join('') : '<span class="muted small">nobody</span>';
  };
  // the moves behind each side's view, on this day
  const notes = [];
  const first = A.lineups[0] && A.lineups[0].date === a.date;
  for (const x of (A.activate || []).filter(x => x.day ? x.day === a.date : first)) notes.push(`<div class="fo-note me"><span class="urg now">Activate</span> ${pill(x.id)} from IR${x.drop ? ` for ${pill(x.drop)}` : ''}</div>`);
  for (const x of (a.moves || [])) notes.push(`<div class="fo-note me"><span class="urg soon">${x.kind === 'stash' ? 'Stash' : 'Add'}</span> ${pill(x.id)}${x.kind === 'stash' ? ' to IR' : ''} for ${x.drop ? pill(x.drop) : 'the open spot'}</div>`);
  for (const x of (B.activate || []).filter(x => x.day ? (x.day === a.date || (first && x.day < a.date)) : first)) notes.push(`<div class="fo-note them"><span class="urg fyi">They activate</span> ${pill(x.id)} from IR${x.drop ? ` for ${pill(x.drop)}` : ''}</div>`);
  const st = B.streams && B.streams[a.date];
  if (st) notes.push(`<div class="fo-note them"><span class="urg fyi">They could add</span> ${pill(st.id)} for ${pill(st.drop)} <span class="muted">+${n0(st.gain)}</span></div>`);
  const LM = today && m.me.live, LT = today && m.them.live;
  const head = (L, pts) => L ? `${n0(L.today)}${L.left >= 0.5 ? `<small>+${n0(L.left)}</small>` : ''}` : n0(pts);
  return `<div class="fo-head"><span class="me">You · ${head(LM, a.points)} <small>${n1(a.starts)} starts</small></span>
      <span class="fo-title">${esc(dayLabel(a.date))} · ${LM || LT ? 'live' : 'best lineups'}</span>
      <span class="them">${esc(opp.abbrev)} · ${head(LT, b.points)} <small>${n1(b.starts)} starts</small></span></div>
    <div class="fo">${rows}</div>
    ${notes.length ? `<div class="fo-notes">${notes.join('')}</div>` : ''}
    <div class="fo-bench"><div><span class="lbl">Your bench with a game</span>${bench(a)}</div><div class="r"><span class="lbl">Theirs</span>${bench(b)}</div></div>
    <p class="cap" style="margin-top:8px">${LM || LT ? 'Players in their games show points so far, the rest of the game expected at his points a game (+), and his projection at tip-off. ' : ''}Points are expected (chance he plays × points a game). Slots pair up by position only; the day is won on the totals.${a.crunch >= 1 ? ` You leave about ${n0(a.crunch)} on your bench this day.` : ''}</p>`;
}
// The calls: the matchup's own, after the to-dos that move this matchup's points.
function h2hCalls(m) {
  const d = S.data, W = d.plan;
  const kinds = new Set(['lineup', 'lineup_warning', 'ir_blocked', 'stream']);
  const acts = (!m.ahead || (W && W.next_week)) ? visibleActs().filter(a => kinds.has(a.kind)) : [];
  const item = c => {
    const u = urgencyOf(c);
    return `<details class="call ${u}"><summary><span class="urg ${u}">${URGENCY[u]}</span>${esc(c.title)}${windowLine(c)}</summary>
      ${c.detail ? `<div class="d">${esc(c.detail)}</div>` : ''}${c.why ? `<div class="d">${esc(c.why)}</div>` : ''}</details>`;
  };
  return `<div class="h2h-h">The calls</div>${acts.map(item).join('')}${m.h2h.calls.map(item).join('')}
    <p class="cap">The band where a week counts as open (10% of their total) is a judgment call; the win chance is measured. "Reach" is the most they gain adding the best free agent every day.</p>`;
}
function h2hMoves(m) {
  const H = m.h2h, opp = team(m.opp);
  const all = H.their_moves.map(f => {
    const ins = f.got.map(id => `<span class="mv in" data-pid="${id}">+ ${esc(P(id) ? P(id).name : id)}</span>`).join('');
    const outs = f.gave.map(id => `<span class="mv out" data-pid="${id}">− ${esc(P(id) ? P(id).name : id)}</span>`).join('');
    const g = f.per_week != null ? `<span class="${f.per_week >= 0 ? 'pos' : 'neg'}" title="Change in their simulated lineup points a week, rest of season">${signed(f.per_week)}/wk</span>` : '';
    return `<div class="tl"><span class="tl-when">${esc(whenLabel(f.at))}<br><span class="muted">${esc(f.kind)}</span></span><span class="tl-what">${ins}${outs}</span>${g}</div>`;
  });
  const KEEP = 3;
  const rows = all.slice(0, KEEP).join('') + (all.length > KEEP ? `<details class="more"><summary>${plural(all.length - KEEP, 'earlier move')}</summary>${all.slice(KEEP).join('')}</details>` : '');
  const left = s => H.left && H.left[s] != null ? `, ${H.left[s]} left` : '';
  return `<div class="h2h-h">${esc(opp.abbrev)}'s recent moves <span class="muted">· ${plural(H.adds.them, 'add')} this week${left('them')} (you ${H.adds.me}${left('me')})</span></div>
    ${rows || '<p class="muted small">No moves in the last 10 days.</p>'}
    ${H.doubt.them.length ? `<div class="h2h-h">Their question marks</div>${H.doubt.them.map(r => `<span class="pill" data-pid="${r.id}">${esc(P(r.id).name)} ${statusChip(P(r.id))} <span class="muted">${r.games}g · ${Math.round(r.odds * 100)}%</span></span>`).join('')}` : ''}`;
}
// Who carries each side's week: expected points from starts, ranked, mirrored.
function h2hCarry(m, A, B) {
  const opp = team(m.opp), a = A.carry, b = B.carry;
  const n = Math.max(a.length, b.length);
  if (!n) return '';
  const top = Math.max(1, ...a.map(r => r[2]), ...b.map(r => r[2]));
  const half = (r, side) => {
    if (!r) return `<div class="cy ${side}"></div>`;
    const [pid, starts, pts, games] = r, p = P(pid);
    return `<div class="cy ${side}" data-pid="${pid}" data-tip="${esc(p.name)}: ${n0(pts)} expected points from ${n1(starts)} starts (${games} games)">
      <span class="cy-nm">${face(pid, 's')}${esc(p.name)} ${statusChip(p)}</span><span class="cy-v">${n0(pts)}</span>
      <span class="cy-track"><i style="width:${(100 * pts / top).toFixed(1)}%"></i></span></div>`;
  };
  let rows = '';
  for (let i = 0; i < n; i++) rows += `<div class="cy-row">${half(a[i], 'me')}<span class="cy-rank">${i + 1}</span>${half(b[i], 'them')}</div>`;
  return `<div class="h2h-h" style="margin-top:14px">Who carries the week <span class="muted">· expected points from starts over the days left, best lineup each day</span></div>
    <div class="cy-head"><span>You</span><span>${esc(opp.abbrev)}</span></div><div class="carry">${rows}</div>`;
}

function stat(goto, k, v, s, cls = '') {
  return `<button class="stat" data-goto="${goto}"><div class="k">${k}</div><div class="v ${cls}">${v}</div><div class="s">${s}</div></button>`;
}
function statRow() {
  const d = S.data, m = d.matchup, L = d.lineup, W = d.plan, U = d.upgrades, M = d.league_moves;
  const tiles = [];
  if (m && m.me && m.them && !m.h2h) {   // the head-to-head above shows it otherwise
    const ahead = m.me.projected - m.them.projected;
    tiles.push(stat('week', `Week ${m.period} vs ${esc(abbr(m.opp))}`, `${n0(m.me.score)}–${n0(m.them.score)}`,
      `projected ${n0(m.me.projected)}–${n0(m.them.projected)} (${signed(ahead)})`, ahead >= 0 ? 'pos' : 'neg'));
  }
  if (L && L.state === 'season') {
    tiles.push(stat('week', "Today's lineup", L.gain >= 0.5 ? `${signed1(L.gain)} to gain` : 'Set', `${plural(L.with_games, 'player')} with a game`, L.gain >= 0.5 ? 'neg' : ''));
  }
  const star = weekStar();
  if (star) tiles.unshift(`<button class="stat star" data-pid="${star.id}">${face(star.id, 'l')}<div><div class="k">Best game ${star.when}</div>
    <div class="v">${esc(lastName(P(star.id)))} ${n0(star.pts)}</div><div class="s">${esc(dayLabel(star.day))}${star.live ? ', still playing' : ''}</div></div></button>`);
  if (!((W && W.timeline) || []).length) tiles.push(stat('week', W && W.next_week ? 'Next move (next week)' : 'Next move', 'None', 'no move worth making'));   // else the strip on top has it
  const up = U && U.list[0];
  tiles.push(stat('players:adds', 'Best season-long add', up ? signed(up.gain) : '–', up ? esc(P(up.id).name) + (U.open ? ', no drop' : ' over ' + esc(P(U.drop).name)) : 'none beats your roster'));
  const mine = myRoster().map(e => P(e.id)).filter(Boolean);
  const out = mine.filter(p => p.status === 'OUT'), dtd = mine.filter(p => p.status === 'DAY_TO_DAY');
  tiles.push(stat('team:inj', 'Your injuries', `${out.length} out · ${dtd.length} DTD`, [...out, ...dtd].map(p => esc(lastName(p))).join(', ') || 'everyone healthy'));
  if (M) {
    const recent = M.list.filter(t => t.at >= Date.now() / 1000 - 3 * 86400);
    const trades = M.list.filter(t => t.kind === 'trade').length;
    const last = M.list[0], ls = last && last.sides[0];
    tiles.push(stat('trades:league', 'League moves, 3 days', `${recent.length}${trades ? ` · ${trades} trade${trades > 1 ? 's' : ''}` : ''}`,
      ls ? `${esc(abbr(ls.team))} ${ls.got.length ? 'added ' + esc(P(ls.got[0]).name) : 'dropped ' + esc(P(ls.gave[0]).name)}` : 'none yet'));
  }
  return `<div class="stat-row">${tiles.join('')}</div>`;
}

function matchupPanel() {
  const m = S.data.matchup;
  if (!m || !m.me || !m.them) return '';
  const opp = team(m.opp);
  return `<div class="panel"><h3>Week ${m.period} vs ${esc(opp.abbrev)} <a href="#" data-goto="week">This week →</a></h3>
    <p class="cap">${dayLabel(m.dates[0])} – ${dayLabel(m.dates[1])}${m.playoffs ? ' · playoffs' : ''}. ${esc(opp.name)}. Expected starts left: ${n0(m.me.starts)} for you, ${n0(m.them.starts)} for them.</p>
    ${Charts.race([{ label: abbr(me()) + ' (you)', done: m.me.score, rest: m.me.remaining, cls: 'mine' }, { label: opp.abbrev, done: m.them.score, rest: m.them.remaining }])}</div>`;
}
// Next week's matchup, projected from both rosters as they stand (neither side's future adds counted).
function nextMatchupPanel() {
  const m = S.data.next_matchup;
  if (!m || !m.me || !m.them) return '';
  const opp = team(m.opp), W = S.data.plan;
  const ahead = m.me.projected - m.them.projected;
  const planned = W && W.next_week && W.moves.length ? W.points : null;
  const rows = [
    { label: abbr(me()) + ' (you)', value: m.me.projected, cls: 'mine',
      tip: `You: ${n0(m.me.projected)} expected points from ${n1(m.me.starts)} expected starts, roster as it is` },
    { label: opp.abbrev, value: m.them.projected, cls: 'dim',
      tip: `${opp.abbrev} (${opp.name}): ${n0(m.them.projected)} expected points from ${n1(m.them.starts)} expected starts, roster as it is` },
  ];
  const days = m.me.by_day.map(([d, a], i) => {
    const b = (m.them.by_day[i] || [])[1] || 0;
    return `<td class="r ${a >= b ? 'pos' : 'neg'}" data-tip="${esc(dayLabel(d))}: you ${n0(a)}, ${esc(opp.abbrev)} ${n0(b)}">${signed(a - b)}</td>`;
  }).join('');
  const heads = m.me.by_day.map(([d]) => `<th class="r">${isoDate(d).toLocaleDateString('en-US', { weekday: 'short', timeZone: 'UTC' })}</th>`).join('');
  return `<div class="panel"><h3>Next: week ${m.period} vs ${esc(opp.abbrev)}</h3>
    <p class="cap">${dayLabel(m.dates[0])} – ${dayLabel(m.dates[1])}${m.playoffs ? ' · playoffs' : ''}. ${esc(opp.name)}.
      Both rosters as they are now, best lineup each day; nobody's future pickups counted.
      You're projected to <b class="${ahead >= 0 ? 'pos' : 'neg'}">${ahead >= 0 ? 'win' : 'lose'} by ${n0(Math.abs(ahead))}</b>${planned != null ? `; the suggested moves would make yours ${n0(planned)} (${signed(planned - m.me.projected)})` : ''}.</p>
    ${Charts.hbars(rows, { labelWidth: 90, max: Math.max(m.me.projected, m.them.projected) })}
    <div class="scroll-x"><table class="tbl small" style="margin-top:8px"><thead><tr><th>You vs them</th>${heads}</tr></thead><tbody><tr><td class="muted">by day</td>${days}</tr></tbody></table></div></div>`;
}
// The week's lineups as your roster stands (S.lu 'mine') or with the suggested adds ('plan').
function weekLineups(W) {
  const mine = S.lu !== 'plan' && W.as_is;
  return mine ? { lineups: W.as_is.lineups, points: W.as_is.points, mine: true } : { lineups: W.lineups, points: W.points, mine: false };
}
function luToggle(W) {
  if (!W.as_is || !(W.acts || W.moves).length) return '';
  return `<div class="seg small lu">${[['mine', 'My lineup'], ['plan', 'With suggested moves']].map(([k, l]) =>
    `<button data-lu="${k}" class="${(S.lu === 'plan') === (k === 'plan') ? 'on' : ''}">${l}</button>`).join('')}</div>`;
}
function luCaption(W) {
  const V = weekLineups(W);
  if (!W.as_is || !(W.acts || W.moves).length) return `Expected points from your best daily lineups: ${n0(V.points)} in all.`;
  const gain = W.points - W.as_is.points;
  return V.mine
    ? `No adds${backText(W)}, best lineup each day: ${n0(V.points)} expected points. The suggested moves would make it ${n0(W.points)} (${signed(gain)}).`
    : `With the suggested moves${W.moves.length ? ` (${W.moves.map(m => esc(P(m.id).name)).join(', ')})` : ''}: ${n0(V.points)} expected points, ${signed(gain)} over making no adds.`;
}
// Who comes off IR even with no adds, and when ("My lineup" everywhere on the site).
function backText(W) {
  const back = (W.as_is && W.as_is.activate) || [];
  return back.length ? `, just ${back.map(([day, pid, out]) => `${esc(P(pid).name)} off IR ${wkday(day)}${out ? ` for ${esc(P(out).name)}` : ''}`).join(', ')}` : '';
}
function dayCols(W) {
  return Charts.columns(weekLineups(W).lineups.map(x => ({
    label: isoDate(x.date).toLocaleDateString('en-US', { weekday: 'short', timeZone: 'UTC' }),
    sub: x.bench.length ? `${x.games - x.bench.length} of ${x.games} start` : plural(x.games, 'game'), value: x.points,
    tip: `${dayLabel(x.date)}: ${n0(x.points)} expected points, ${n1(x.starts)} expected starts of ${x.games} games`
      + (x.crunch >= 1 ? ` · ${n0(x.crunch)} lost to full slots${x.bench.length ? ' (left out: ' + x.bench.map(b => P(b[0]).name).join(', ') + ')' : ''}` : '')
      + (x.moves.length ? ' · add ' + x.moves.map(m => P(m.id).name).join(', ') : ''),
  })));
}
function weekPanel() {
  const W = S.data.plan;
  if (!W || !W.lineups || !W.lineups.length) return '';
  return `<div class="panel"><h3>${W.next_week ? 'Next week, day by day' : 'Rest of the week, day by day'} <a href="#" data-goto="week">Plan →</a></h3>
    ${luToggle(W)}<p class="cap">${luCaption(W)}</p>${dayCols(W)}</div>`;
}
// The next day's lineup: who starts where, who is left out with a game, and what the full slots cost.
function nextDayPanel() {
  const W = S.data.plan;
  if (!W || !W.lineups || !W.lineups.length) return '';
  const V = weekLineups(W), today = S.data.calendar.today;
  const day = V.lineups.find(x => x.date > today) || V.lineups[0];
  const filled = day.slots.filter(r => r[1]), empty = day.slots.length - filled.length;
  const slotRows = filled.map(([slot, id, prob, pts, locked]) => `<div class="lu-row" data-pid="${id}"><span class="chip slot">${esc(slot)}</span>
    <span class="nm">${esc(P(id).name)} ${statusChip(P(id))}</span><span class="muted small">${esc(gameOn(P(id), day.date))}</span><span class="r">${locked ? 'locked' : n1(pts)}</span></div>`).join('');
  const out = day.bench.filter(b => b[1] > 0).map(([id, prob, start]) => `<div class="lu-row out" data-pid="${id}"><span class="chip slot">OUT</span>
    <span class="nm">${esc(P(id).name)}</span><span class="muted small">${esc(gameOn(P(id), day.date))} · starts only if a starter sits (${Math.round(100 * start)}%)</span>
    <span class="r">${n1(prob * P(id).ros.fppg * ((P(id).ros.limit || {})[day.date] || 1))}</span></div>`).join('');
  const moves = day.moves.map(m => `add ${esc(P(m.id).name)}${m.drop ? ' for ' + esc(P(m.drop).name) : ''}`).join(', ');
  const verdict = day.bench.length
    ? `<b>${plural(day.games, 'player')} have a game, but only ${day.games - day.bench.length} can start</b>${empty ? `: ${plural(empty, 'slot')} can't be filled by position` : ': more games than slots'}.
       Leave out ${day.bench.map(b => esc(P(b[0]).name)).join(', ')}: the lowest expected points among those who can't fit.
       The full slots cost about <b>${n0(day.crunch)}</b> points (less than his full projection, since he still fills in if a starter sits).`
    : `Everyone with a game fits in the lineup${empty ? ` (${plural(empty, 'slot')} empty: not enough games)` : ''}.`;
  return `<div class="panel"><h3>${esc(dayLabel(day.date))}: ${V.mine ? 'your lineup' : 'with suggested moves'} <a href="#" data-goto="week">Every day →</a></h3>
    ${luToggle(W)}<p class="cap">${verdict}${moves ? ` With the suggested moves (${moves}): ${n0(W.lineups.find(x => x.date === day.date).points)} points against ${n0(W.as_is.lineups.find(x => x.date === day.date).points)} as is.` : ''}</p>
    <div class="lu">${slotRows}${out}</div>
    <p class="small muted" style="margin-top:6px">${n0(day.points)} expected points. ${day.idle.length ? 'No game: ' + day.idle.map(id => esc(P(id).name)).join(', ').replace(/\.?$/, '.') : ''}</p></div>`;
}
function vsRows(limit) {
  const R = S.data.team_report;
  if (!R) return [];
  return R.rows.filter(r => r.gp && P(r.id)).map(r => ({
    label: P(r.id).name, value: r.fppg - r.proj, text: signed1(r.fppg - r.proj), pid: r.id,
    tip: `${P(r.id).name}: ${n1(r.fppg)} a game over ${plural(r.gp, 'game')} against ${n1(r.proj)} projected (${signed1(r.fppg - r.proj)}); ${n1(r.mpg)} min against ${n1(r.proj_mpg)}`,
  })).sort((a, b) => b.value - a.value).slice(0, limit);
}
function vsPanel() {
  const rows = vsRows(14);
  if (!rows.length) return '';
  return `<div class="panel"><h3>Your players against projection <a href="#" data-goto="team:vs">Details →</a></h3>
    <p class="cap">Fantasy points a game so far, minus the preseason projection. Small samples swing a lot.</p>${Charts.hbars(rows, { diverging: true, labelWidth: 140 })}</div>`;
}
function standingsRows() {
  const teams = Object.values(S.data.league.teams).filter(t => t.outlook);
  const scored = [...teams].sort((a, b) => b.record.pf - a.record.pf).map(t => t.id);
  return teams.sort((a, b) => b.outlook.per_week - a.outlook.per_week).map((t, i) => ({
    label: `${t.abbrev} · ${t.record.w}-${t.record.l}`, value: t.outlook.per_week, text: n0(t.outlook.per_week), cls: t.id === me() ? 'mine' : 'dim',
    tip: `${t.abbrev} (${t.name}): about ${n0(t.outlook.per_week)} points a week from here if the roster stays as is, ${ordinal(i + 1)} in the league. `
      + `So far: ${t.record.w}-${t.record.l}, ${n0(t.record.pf)} points scored this season (${ordinal(scored.indexOf(t.id) + 1)}).`,
  }));
}
function ordinal(n) { return n + (['th', 'st', 'nd', 'rd'][(n % 100 - 20) % 10] || ['th', 'st', 'nd', 'rd'][n % 100] || 'th'); }
function standingsPanel() {
  const rows = standingsRows();
  if (!rows.length) return '';
  const rank = rows.findIndex(r => r.cls === 'mine') + 1;
  return `<div class="panel"><h3>Roster strength <a href="#" data-goto="league">League →</a></h3>
    <p class="cap">How many points a week each team should score from here if nobody makes another move (its best lineup every day, injuries counted).
      Next to each team: its win-loss record. You rank ${ordinal(rank)} of ${rows.length}.</p>
    ${Charts.hbars(rows, { labelWidth: 110, max: Math.max(...rows.map(r => r.value)) })}</div>`;
}
function movesPanel() {
  const M = S.data.league_moves;
  if (!M || !M.list.length) return '';
  const who = ids => ids.map(id => P(id) ? pill(id) : '').join(' ');
  const lines = M.list.slice(0, 8).flatMap(t => t.sides.filter(sd => sd.got.length || sd.gave.length).map(sd => {
    const verb = t.kind === 'trade' ? 'traded for' : sd.got.length ? (t.kind === 'waiver' ? 'claimed' : 'added') : 'dropped';
    const tk = takesFor([...sd.got, ...sd.gave]);
    return `<div class="mv${sd.team === me() ? ' mine' : ''}"><div class="small"><span class="muted">${esc(whenLabel(t.at))}</span> · <b>${esc(abbr(sd.team))}</b> ${verb}
      ${sd.gain != null ? `<span class="muted" data-tip="Change in that team's expected lineup points over the rest of the season">· lineup ${signed(sd.gain)}</span>` : ''}
      ${tk.length ? tk.map(x => `<span class="tk ${x.stance}">${STANCE[x.stance]}</span>`).join(' ') : ''}</div>
      <div class="who">${who(sd.got.length ? sd.got : sd.gave)}${sd.got.length && sd.gave.length && t.kind !== 'trade' ? ` <span class="muted small">for</span> ${who(sd.gave)}` : ''}${t.kind === 'trade' && sd.gave.length ? ` <span class="muted small">gave</span> ${who(sd.gave)}` : ''}</div></div>`;
  })).join('');
  return `<div class="panel"><h3>League moves <a href="#" data-goto="trades:league">All moves →</a></h3>
    <p class="cap">Click a player for his card. Analyst calls on these moves show as tags; the reasoning is on the Trades tab.</p>${lines}</div>`;
}

// what the week plan makes of the streams list's day: the list ranks single adds, the plan decides
function streamCall(st) {
  const day = dayShort(st.days[0]), blocked = (st.blocked || []).map(id => esc(P(id).name)).join(', ');
  const note = blocked ? ` ESPN refuses every add until ${blocked} is out of IR.` : '';
  if (!st.plan) return `<div class="card act optional"><div class="why"><b>The week plan makes no add for ${esc(day)}.</b> The list below ranks each add on its own; over the whole week, IR moves included, none of them pays.${note}</div></div>`;
  const m = { kind: 'add', id: st.plan.id, day: st.days[0], by: st.when && st.when.by };
  return `<div class="card act ${st.when && st.when.wait ? 'soon' : 'now'}"><div class="t">${esc(moveWhen(m))}: add ${esc(P(st.plan.id).name)}${st.plan.drop ? `, drop ${esc(P(st.plan.drop).name)}` : ''}</div>
    <div class="why">The week plan's add for ${esc(day)} (${signed(st.plan.gain)}). ${st.when ? esc(st.when.why) : ''}${note}</div></div>`;
}

// ----- This week -----
function viewWeekPage() {
  const W = S.data.plan, out = [];
  if (W && W.next_week) out.push(`<div class="banner small">This matchup week is done for adds (rosters lock at the day's first tip), so this plans <b>next week</b>.
    Today's lineup is below; anything you add now counts from ${esc(dayLabel(W.days[0]))}.</div>`);
  if (W && W.lineups && W.lineups.length) out.push(`<div class="panel"><h3>${W.next_week ? 'Next week' : 'Rest of the week'}: expected points a day</h3>
    ${luToggle(W)}<p class="cap">${luCaption(W)} Each day's lineup is listed below.</p>${dayCols(W)}</div>`);
  out.push(timelinePanel(W), matchupPanel(), nextMatchupPanel(), lineupCard(), viewWeek());
  return out.join('');
}
function viewMyInjuries() {
  const rows = S.data.injuries.filter(r => r.who === 'mine').map(r => {
    const p = P(r.id);
    const ben = (r.beneficiaries || []).map(id => esc(P(id).name)).join(', ');
    const note = [injuryNote(p), ben ? `<span class="muted">On waivers at his positions:</span> ${ben}` : ''].filter(Boolean).join('<br>');
    return row(p, [['back', p.ros.out ? (p.ros.season_over ? 'season' : p.ros.back ? dayShort(p.ros.back) : '?') : '–'], ['value', n0(p.ros.value)]],
      { meta: meta(p) + ' · ' + esc(ownerLabel(p)), note });
  }).join('');
  return `<p class="lead small">Your players on ESPN's injury report. The whole league's is under League.</p>
    <div class="rows">${rows || '<div class="empty">No one on your roster is hurt.</div>'}</div>`;
}

// ----- Today (the old first tab; its pieces now live on the dashboard and This week) -----
function viewToday() {
  const d = S.data, cal = d.calendar, out = [];
  if (d.problems && d.problems.length) out.push(`<div class="banner warn small">${d.problems.map(esc).join('<br>')}</div>`);
  if (cal.today < cal.start) {
    out.push(`<div class="banner">The season starts <b>${dayLabel(cal.start)}</b>. Lineup checks begin that day.</div>`);
  }
  if (S.changes.length) {
    out.push(`<h2>Since you last looked <span class="sub">${S.prev ? 'data from ' + esc(whenLabel(S.prev.at)) : ''}</span></h2>`
      + `<div class="card">${S.changes.map(c => `<div>${c}</div>`).join('')}</div>`);
  }
  out.push('<h2>To do</h2>');
  const acts = visibleActs(), hidden = d.actions.length - acts.length;
  if (!acts.length) out.push(`<div class="card muted">${hidden ? 'Nothing else needs doing today.' : 'Nothing needs doing right now.'}</div>`);
  for (const a of acts) out.push(actionCard(a));
  if (hidden) out.push(`<p class="small muted">${plural(hidden, 'to-do')} hidden until tomorrow. <a href="#" data-unhide="1">Show</a></p>`);
  if (acts.length) {
    out.push(`<p class="small muted">${URGENCY.now}: it costs points or blocks you today. ${URGENCY.soon}: it has a deadline, or someone may get there first.
      ${URGENCY.optional}: a small gain, or no one is racing you.</p>`);
  }
  const takes = d.takes || [];
  if (takes.length) {
    out.push(`<h2>Analyst takes <span class="sub">judgment calls the numbers can't see; they never change the numbers</span></h2>`);
    for (const t of takes) out.push(`<div class="card"><div class="who">${t.pids.map(id => pill(id)).join(' ')}</div>${takeBlock(t)}</div>`);
  }
  out.push(matchupCard());
  out.push(lineupCard());
  return out.join('');
}

const PILL_LABELS = {
  ir_blocked: ['activate', 'drop'], to_ir: ['to IR'], ir_swap: ['to IR'], stream: ['add', 'drop'],
  upgrade: ['add', 'drop'], stash: ['add', 'drop if needed'],
};
const URGENCY = { now: 'Do now', soon: 'Soon', optional: 'Optional', fyi: 'FYI' };
const WHY = { now: 'Why now', soon: 'Why soon', optional: 'Why it can wait', fyi: 'Note' };
function urgencyOf(a) {
  // data from before urgency levels existed carried an importance level instead
  return a.urgency || { critical: 'now', high: 'now', medium: 'soon', low: 'optional', info: 'fyi' }[a.level] || 'fyi';
}
function actionCard(a) {
  const u = urgencyOf(a);
  const [l1, l2] = PILL_LABELS[a.kind] || ['', 'drop'];
  const pills = [];
  if (a.player) pills.push(pill(a.player, l1));
  if (a.other) pills.push(pill(a.other, 'activate'));
  if (a.drop) pills.push(pill(a.drop, l2));
  for (const id of a.start || []) pills.push(pill(id, 'start'));
  for (const id of a.sit || []) pills.push(pill(id, 'bench'));
  for (const id of a.give || []) pills.push(pill(id, 'give'));
  for (const id of a.get || []) pills.push(pill(id, 'get'));
  const chip = `<span class="urg ${u}">${URGENCY[u]}</span>`;
  const x = `<button class="dismiss" data-dismiss="${esc(actKey(a))}" title="Done or not doing it: hide until tomorrow" aria-label="Hide until tomorrow">×</button>`;
  return `<div class="card act ${u}">${x}<div class="t">${chip}${esc(a.title)}</div>${windowLine(a)}`
    + (a.detail ? `<div class="d">${esc(a.detail)}</div>` : '')
    + (a.steps && a.steps.length ? `<ol class="steps">${a.steps.map(x => `<li>${esc(x)}</li>`).join('')}</ol>` : '')
    + (pills.length ? `<div class="who">${pills.join('')}</div>` : '')
    + (a.why ? `<div class="why"><b>${WHY[u]}:</b> ${esc(a.why)}</div>` : '')
    + takesFor([a.player, a.other, a.drop, ...(a.start || []), ...(a.sit || []), ...(a.give || []), ...(a.get || [])]).map(takeBlock).join('')
    + '</div>';
}
function pill(id, label) {
  const p = P(id);
  if (!p) return '';
  return `<span class="pill" data-pid="${p.id}">${face(p.id, 's')}${label ? `<span class="lbl">${esc(label)}</span>` : ''}${esc(p.name)} ${statusChip(p)}</span>`;
}

// ---------- analyst takes: judgment calls shown beside the numbers (data/takes.json), never part of them ----------
const STANCE = { for: 'For', against: 'Against', caution: 'Caution', info: 'Note' };
function takesFor(ids) {
  const want = new Set(ids.filter(x => x != null).map(String));
  return (S.data.takes || []).filter(t => t.pids.some(id => want.has(String(id))));
}
function takeBlock(t) {
  return `<div class="take"><span class="tk ${t.stance}">Analyst · ${STANCE[t.stance]}</span>${t.on ? `<b>${esc(t.on)}.</b> ` : ''}${esc(t.text)}`
    + ` <span class="when">Written ${esc(dayShort(t.written))}, until ${esc(dayShort(t.until))}</span></div>`;
}

function matchupCard() {
  const m = S.data.matchup;
  if (!m || !m.me || !m.them) return '';
  const opp = team(m.opp);
  const total = (m.me.projected + m.them.projected) || 1;
  const days = m.me.by_day.map((r, i) => {
    const t = m.them.by_day[i] || [r[0], 0, 0];
    return `<tr><td>${dayShort(r[0])}</td><td class="r">${n0(r[2])}</td><td class="r">${n0(r[1])}</td><td class="r">${n0(t[2])}</td><td class="r">${n0(t[1])}</td></tr>`;
  }).join('');
  return `<h2>Week ${m.period} <span class="sub">${dayLabel(m.dates[0])} – ${dayLabel(m.dates[1])}${m.playoffs ? ' · playoffs' : ''}</span></h2>
  <div class="card">
    <div class="vs">
      <div class="side"><div class="tm">${esc(abbr(me()))}</div><div class="sc">${n0(m.me.score)}</div><div class="pj">projected ${n0(m.me.projected)}</div></div>
      <div class="mid">vs</div>
      <div class="side"><div class="tm">${esc(opp.abbrev)}</div><div class="sc">${n0(m.them.score)}</div><div class="pj">projected ${n0(m.them.projected)}</div></div>
    </div>
    <div class="bar-split"><i class="a" style="width:${(100 * m.me.projected / total).toFixed(1)}%"></i><i class="b" style="width:${(100 * m.them.projected / total).toFixed(1)}%"></i></div>
    <div class="small muted">${esc(opp.name)}. Expected starts left: ${n0(m.me.starts)} for you, ${n0(m.them.starts)} for them.
      Projected from each side's best daily lineups from here on, with only starters scoring: who plays is simulated, and a bench player
      fills in when a starter sits. Your adds for the week are in the <a href="#" data-goto="week">Week</a> tab.</div>
    ${days ? `<div class="scroll-x"><table class="tbl" style="margin-top:8px"><thead><tr><th>Day</th><th class="r">Your starts</th><th class="r">Points</th><th class="r">Their starts</th><th class="r">Points</th></tr></thead><tbody>${days}</tbody></table></div>` : ''}
  </div>`;
}

function lineupCard() {
  const L = S.data.lineup;
  if (!L || L.state !== 'season') return '';
  const start = new Set(L.start), sit = new Set(L.sit);
  const rows = [...L.rows].sort(bySlot).map(r => {
    const p = P(r.id);
    const game = r.tip ? `${r.home ? 'vs' : '@'} ${r.opp} ${timeLabel(r.tip)}${r.locked ? ' · locked' : ''}` : 'no game';
    const flag = start.has(r.id) ? ' <span class="chip new">START</span>' : sit.has(r.id) ? ' <span class="chip">BENCH</span>' : '';
    return row(p, [['exp pts', r.tip && !r.locked ? n1(r.pts) : '–']],
      { prefix: `<span class="chip slot">${esc(r.slot)}</span> `, meta: esc(game), badge: flag, plain: true });
  }).join('');
  const verdict = L.gain >= 0.5 ? `yours ${n1(L.current)}, best ${n1(L.best)}` : 'yours is already the best';
  return `<h2>Today's lineup <span class="sub">${plural(L.with_games, 'player')} with a game · ${verdict}</span></h2>
    <div class="rows">${rows}</div>
    <p class="small muted">As ESPN had it at the last refresh. Lineups lock at each game's tip-off; check ESPN before you rely on this.</p>`;
}

// ----- Week: when to move, what to add, each day's lineup -----
function gameOn(p, day) {
  const g = (p.next || []).find(x => x[0] === day);
  return g ? `${g[2] ? 'vs' : '@'} ${g[1]} ${timeLabel(g[3])}` : '';
}

// the plan's IR moves that count from a day
function irMoves(W, date) {
  return [...(W.to_ir || []).map(x => ({ ...x, kind: 'to_ir' })), ...(W.activate || []).map(x => ({ ...x, kind: 'activate' }))].filter(x => x.day === date)
    .map(x => `<div class="small"><b>${esc(moveWhen(x))}:</b> ${x.kind === 'to_ir' ? `move ${esc(P(x.id).name)} to IR` : `activate ${esc(P(x.id).name)}${x.drop ? ', drop ' + esc(P(x.drop).name) : ''}`}</div>`).join('');
}

// adds left in the week's pool (the week planned: next week's once this one is done for moves)
function addsTile(W) {
  const a = W.adds || {};
  const wk = a.next_week ? 'next week' : 'this week';
  if (a.left == null) return `<div class="tile"><b>${W.move_days.length}</b><span>${W.move_days.length === 1 ? 'day' : 'days'} left on which an add still counts ${wk} (no add limit)</span></div>`;
  return `<div class="tile"><b>${a.left} of ${a.cap}</b><span>adds left ${wk} (${a.used} used); any day, several a day if you like</span></div>`;
}

function viewWeek() {
  const d = S.data, W = d.plan;
  if (!W) return '<div class="empty">This view fills in after the next refresh.</div>';
  if (!W.days.length) return '<div class="empty">No days left in this matchup week.</div>';
  const out = [];
  const games = W.lineups.reduce((a, x) => a + x.games, 0), starts = W.lineups.reduce((a, x) => a + x.starts, 0);
  const gain = W.points - W.points_now;
  out.push(`<div class="tiles">
    <div class="tile"><b>${n0(W.points)}</b><span>points from your starters over the rest of the week${W.moves.length ? ` with the adds below (${signed(gain)})` : ''}</span></div>
    <div class="tile"><b>${n0(starts)} of ${games}</b><span>expected starts of your players' games left; the rest sit on the bench</span></div>
    ${addsTile(W)}
  </div>`);

  out.push('<h2>Adds this week</h2>');
  if (W.moves.length) {
    for (const m of W.moves) {
      const p = P(m.id);
      if (m.kind === 'stash') {
        out.push(`<div class="card act soon">
          <div class="t">${esc(moveWhen(m))}: add ${esc(p.name)} and move him to IR${m.drop ? `, dropping ${esc(P(m.drop).name)}` : ''}</div>
          <div class="d">A season-long hold. It uses one of the week's adds${W.stash_cost >= 1 ? ` and costs this week about ${n0(W.stash_cost)} points` : ''}.</div>
          <div class="who">${pill(m.id, 'add, then IR')}${m.drop ? pill(m.drop, 'drop') : ''}</div></div>`);
        continue;
      }
      out.push(`<div class="card act ${m === W.moves[0] && m.by && m.by - Date.now() / 1000 <= 86400 ? 'now' : 'soon'}">
        <div class="t">${esc(moveWhen(m))}: add ${esc(p.name)} for ${esc(dayLabel(m.day))}, ${m.drop ? 'drop ' + esc(P(m.drop).name) : 'into the open spot'}</div>
        <div class="d">${signed(m.gain)} points ${m.until && m.until < W.days[W.days.length - 1] ? `while he holds the spot, through ${esc(dayLabel(m.until))}` : "over the rest of the week's lineups"}${m.ros_cost >= 1 ? `, less ${n0(m.ros_cost)} of rest-of-season value given up` : ''}${m.spot ? ' · streaming spot' : ''}${m.drop && Math.abs(m.season || 0) >= 1 ? ` · season ${signed(m.season)} vs ${esc(P(m.drop).name)} (not counted)` : ''}${linesNote(p, [m.day])}.</div>
        ${m.when ? `<div class="why"><b>When:</b> ${esc(m.when.why)}</div>` : ''}
        <div class="who">${pill(m.id, 'add')}${m.drop ? pill(m.drop, 'drop') : ''}</div></div>`);
    }
  } else {
    const s = d.streams && d.streams.list[0];
    out.push(`<div class="card muted">No add is worth making for the rest of this week.</div>`);
  }
  const spots = [...(W.spot || []).map(id => esc(P(id).name)), ...(W.open ? ['an empty roster spot'] : [])];
  out.push(`<p class="small muted"><b>Streaming spots${spots.length ? ': ' + spots.join(', ') : ''}.</b> Your two lowest-valued healthy players' roster spots go to a new
    free agent when one adds most to the rest of the week's lineups, each add dropping whichever of the two costs the week less (a move that loses points this week waits). Streams never drop a player you keep; season-long adds are a separate list.
    Replayed on this season's real days (weeks 2-9, every team's roster), two spots beat one by about 28 points a week.
    Adds are a weekly pool: one for each day of the week with games, to use on any days, several on one day if you like.
    The plan is searched over the whole week, IR included: a player tagged Out goes to a free IR slot, one off his Out tag comes back into an open spot
    or for whichever streaming spot costs the week least, and no add is planned while ESPN would refuse it. Every add has to gain 5 points or more.
    <b>When.</b> A pick clear of the next option by 2+ points goes in right after the last game day's first tip (whoever you drop keeps that night's game).
    A close one waits for the hour before the day's own first tip, or, with an add to spare, goes in early and gets a second look then: over this season's 52 game
    days the late pick scored 25.9 and the early one 23.2, though a rival had taken the evening's favourite on 29 of them. Only moves counting from today or tomorrow are firm; later ones are provisional
    and set the day before. Re-planned on every refresh.
    ${linesBlend() ? `A game with DraftKings player lines (posted the evening before) counts ${Math.round(100 * linesBlend())}% the lines' number, rebuilt into this league's scoring, and ${Math.round(100 * (1 - linesBlend()))}% the HQ's own, in picking streams only (posted so far: ${esc(linesPosted())} games).` : ''}</p>`);

  const V = weekLineups(W);
  out.push(`<h2>Day by day: ${V.mine ? 'your roster as it is' : 'with the suggested adds'}</h2>${luToggle(W)}`);
  for (const day of V.lineups) {
    const moves = day.moves.map(m => `<div class="small"><b>${esc(moveWhen(m))}:</b> add ${esc(P(m.id).name)}${
      m.kind === 'stash' ? ' and move him to IR' + (m.drop ? `, dropping ${esc(P(m.drop).name)}` : '') : m.drop ? ', drop ' + esc(P(m.drop).name) : ' into the open spot'}</div>`).join('');
    const filled = day.slots.filter(r => r[1]);
    const empty = day.slots.length - filled.length;
    const rows = filled.map(([slot, id, prob, pts, locked]) => {
      const p = P(id);
      return row(p, [['plays', locked ? '–' : Math.round(100 * prob) + '%', '', true], ['exp pts', locked ? 'locked' : n1(pts)]],
        { prefix: `<span class="chip slot">${esc(slot)}</span> `, meta: esc(gameOn(p, day.date) || (locked ? 'playing' : '')), plain: true });
    }).join('');
    const bench = day.bench.map(([id, prob, start]) => {
      const p = P(id);
      return row(p, [['plays', Math.round(100 * prob) + '%', '', true], ['starts', Math.round(100 * start) + '%']],
        { prefix: '<span class="chip slot">BE</span> ', meta: esc(gameOn(p, day.date)) + (prob ? ' · starts only if a starter sits' : ''), plain: true, cls: 'benched' });
    }).join('');
    const idle = day.idle.map(id => esc(P(id).name)).join(', ');
    out.push(`<h2>${esc(dayLabel(day.date))} <span class="sub">${day.bench.length ? `${day.games - day.bench.length} of ${day.games} games can start` : plural(day.games, 'game')} · ${n0(day.points)} expected points${day.date === d.calendar.today ? ' · today' : ''}</span></h2>
      ${V.mine ? '' : irMoves(W, day.date)}${moves}<div class="rows">${rows}${bench}</div>
      <p class="small muted">${empty ? `${plural(empty, 'slot')} empty (no one eligible). ` : ''}${day.crunch >= 1 ? `Full slots cost about ${n0(day.crunch)} points. ` : ''}${idle ? 'No game: ' + idle.replace(/\.?$/, '.') : ''}</p>`);
  }
  out.push(`<p class="small muted">Each day's lineup is the best on expected points with ${V.mine ? 'your roster as it is now' : 'the roster you will have that day, adds included'}.
    <b>Plays</b>: his chance of playing. <b>Starts</b>, for bench players: how often he gets into the lineup when you swap in for a starter who sits.
    Expected points simulate who plays, so they allow for those swaps.</p>`);
  return out.join('');
}

// ----- Trades: ideas for you, and the league's trades judged -----
function viewTrades() {
  const seg = [['ideas', 'Ideas for you'], ['league', 'League moves']]
    .map(([k, l]) => `<button data-ttab="${k}" class="${S.ttab === k ? 'on' : ''}">${l}</button>`).join('');
  return `<div class="toolbar"><div class="seg">${seg}</div></div>${S.ttab === 'league' ? viewLeagueMoves() : viewTradeIdeas()}`;
}

// The league's moves (d.league_moves: trades, waiver claims, pickups, drops), judged on today's numbers. Per team in a
// move: what it got and gave, the change in its simulated daily lineups (its roster now against the same roster with
// the move undone; simulated for trades and the latest moves only), value on the dashboard's numbers and ESPN's,
// each player's games since, and where each player is now. Rosters are re-read from ESPN every refresh.
const MOVE_KIND = { trade: 'Trade', waiver: 'Claim', add: 'Pickup', drop: 'Drop' };
function sinceMove(id, at) {
  const day = dayIndex(etIso(at)) + 1;
  const gs = ((S.data.gamelog || {})[String(id)] || []).filter(g => g[0] >= day);
  const fp = gs.reduce((a, g) => a + g[1], 0), min = gs.reduce((a, g) => a + g[2], 0);
  return { n: gs.length, fppg: gs.length ? fp / gs.length : null, mpg: gs.length ? min / gs.length : null };
}
function sinceText(id, at) {
  const s = sinceMove(id, at);
  return s.n ? `${plural(s.n, 'game')} since: ${n1(s.fppg)} a game in ${n0(s.mpg)} min` : 'no games since';
}
function gainCell(x) { return x == null ? '<span class="muted">–</span>' : `<span class="${x > 0 ? 'pos' : x < 0 ? 'neg' : ''}">${signed(x)}</span>`; }
function factoredBanner(L) {
  const moved = L.list.flatMap(t => t.moves).filter(m => m.to);
  const onNew = moved.filter(m => m.now === m.to).length;
  if (L.unmatched.length) return `<div class="banner warn small"><b>Not factored in yet:</b> ${L.unmatched.map(id => esc(P(id).name)).join(', ')}
    ${L.unmatched.length === 1 ? 'is' : 'are'} not on the new roster in ESPN's data. Recommendations use the rosters as ESPN shows them, so they catch up when ESPN does.</div>`;
  return `<div class="banner small"><b>Factored in.</b> Every recommendation (waivers, streams, the week plan, trade ideas, matchup projections, the
    standings outlook) reads every roster fresh from ESPN on each refresh, including moves made after today's lock, which count from tomorrow.
    ${moved.length ? `Of the ${moved.length} players picked up or traded below, ${onNew} are still on the team that got them${onNew < moved.length ? '; the rest have moved again (shown as "now")' : ''}.` : ''}
    Last checked ${esc(S.data.generated_label)}.</div>`;
}
function viewLeagueMoves() {
  const d = S.data, L = d.league_moves;
  if (!L) return '<div class="empty">This view fills in after the next refresh.</div>';
  const kinds = [['all', 'All'], ['trade', 'Trades'], ['pickup', 'Claims and pickups']]
    .map(([k, l]) => `<button data-mkind="${k}" class="${S.mkind === k ? 'on' : ''}">${l}</button>`).join('');
  const shown = L.list.filter(t => S.mkind === 'all' || (S.mkind === 'trade' ? t.kind === 'trade' : t.kind !== 'trade'));
  const out = [factoredBanner(L)];
  const net = {};
  for (const t of L.list) for (const sd of t.sides) net[sd.team] = (net[sd.team] || 0) + sd.value;
  const netRows = Object.entries(net).map(([tid, v]) => ({ label: abbr(Number(tid)), value: v, text: signed(v), cls: Number(tid) === me() ? 'mine' : '',
    tip: `${abbr(Number(tid))}: ${signed(v)} rest-of-season value from its ${L.list.filter(t => t.sides.some(sd => sd.team === Number(tid))).length} moves listed here` }))
    .sort((a, b) => b.value - a.value);
  if (netRows.length) out.push(`<div class="panel"><h3>Value added through moves, by team</h3><p class="cap">Rest-of-season value of players got minus players given up,
    summed over the moves below, on today's numbers (value is floored at a waiver pickup, so swapping fringe players shows as about zero).</p>
    ${Charts.hbars(netRows, { diverging: true, labelWidth: 80 })}</div>`);
  out.push(`<div class="toolbar"><div class="seg">${kinds}</div></div>`);
  const trades = shown.filter(t => t.kind === 'trade'), others = shown.filter(t => t.kind !== 'trade');
  if (!shown.length) out.push(`<div class="card muted">${S.mkind === 'trade' ? 'No trades in the league yet this season.' : 'No moves yet.'}</div>`);
  for (const t of trades) out.push(tradeCard(t));
  if (others.length) {
    const rows = others.map(t => t.sides.map(sd => {
      const tk = takesFor([...sd.got, ...sd.gave]);
      const who = ids => ids.map(id => `<span class="pill" data-pid="${id}">${esc(P(id).name)} ${statusChip(P(id))}</span>`).join(' ') || '<span class="muted">–</span>';
      const got = sd.got.map(id => { const sm = sinceMove(id, t.at); return sm.n ? `${n1(sm.fppg)} <span class="muted">(${sm.n})</span>` : '<span class="muted">–</span>'; }).join(', ') || '–';
      return `<tr class="${sd.team === me() ? 'mine' : ''}"><td class="muted">${esc(whenLabel(t.at))}</td><td><b>${esc(abbr(sd.team))}</b></td>
        <td><span class="chip">${MOVE_KIND[t.kind]}</span>${tk.length ? ' <span class="chip take" title="Analyst take on a player here">TAKE</span>' : ''}</td>
        <td>${who(sd.got)}</td><td>${who(sd.gave)}</td><td class="r">${got}</td>
        <td class="r">${gainCell(sd.gain)}</td><td class="r">${signed(sd.value)}</td><td class="r">${signed(sd.espn)}</td></tr>`;
    }).join('')).join('');
    out.push(`<div class="card scroll-x"><table class="tbl"><thead><tr><th>When</th><th>Team</th><th></th><th>Added</th><th>Dropped</th>
      <th class="r" title="Fantasy points a game since the move (games)">Since</th><th class="r" title="Season lineup points: roster now against the same roster with the move undone">Lineup</th>
      <th class="r">Value</th><th class="r">ESPN</th></tr></thead><tbody>${rows}</tbody></table></div>`);
  }
  out.push(`<p class="small muted"><b>Lineup</b>: the change in that team's best daily lineups over the rest of the season (playoff weeks 1.5×),
    its roster now against the same roster with the move undone, simulated as on the Week tab; later moves stay in both, so it is what the move
    is worth to them today (simulated for trades and the latest 30 other moves). <b>Value</b>: points above a waiver pickup for the players
    who moved; <b>ESPN</b>: the same on ESPN's projections. <b>Since</b>: fantasy points a game for the player added since the move.
    Analyst takes on any player in a move show under a trade, or as TAKE on its row (open the player).</p>`);
  return out.join('');
}
function tradeCard(t) {
  const ids = t.moves.map(m => m.id);
  const sides = t.sides.map(sd => {
    const tm = team(sd.team);
    const where = id => { const m = t.moves.find(x => x.id === id); return m && m.now !== m.to ? ` <span class="muted small">(now ${esc(abbr(m.now))})</span>` : ''; };
    const lines = id => `<div class="small muted" style="margin:2px 0 6px">${esc(P(id).name)}: ${n1(P(id).ros.fppg)} a game for the rest of the season, value ${n0(P(id).ros.value)}; ${sinceText(id, t.at)}${where(id)}</div>`;
    return `<div class="card${sd.team === me() ? ' mine' : ''}" style="margin:8px 0 0">
      <div class="t"><b>${esc(tm.abbrev)}</b> <span class="muted">${esc(tm.name)}</span>${sd.meets_me ? ` <span class="chip">plays you week ${sd.meets_me}</span>` : ''}</div>
      <div class="who" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">${sd.got.map(id => pill(id, 'got')).join('')}${sd.gave.map(id => pill(id, 'gave')).join('')}</div>
      ${[...sd.got, ...sd.gave].map(lines).join('')}
      <div class="tiles">
        <div class="tile"><b class="${sd.gain > 0 ? 'pos' : sd.gain < 0 ? 'down' : ''}">${signed(sd.gain)}</b><span>season lineup points, about ${signed(sd.per_week)} a week</span></div>
        <div class="tile"><b>${signed(sd.value)}</b><span>value on the dashboard's numbers</span></div>
        <div class="tile"><b>${signed(sd.espn)}</b><span>on ESPN's projections</span></div>
      </div></div>`;
  }).join('');
  const best = [...t.sides].sort((a, b) => b.gain - a.gain);
  const verdict = best.length < 2 ? '' : Math.max(...best.map(x => Math.abs(x.gain))) < 50 ? 'About even on the dashboard\'s numbers.'
    : `${esc(abbr(best[0].team))} comes out ahead on the dashboard's numbers: ${best.map(x => `${esc(abbr(x.team))} ${signed(x.gain)}`).join(', ')} season lineup points.`;
  return `<div class="card"><div class="t"><span class="chip">Trade</span> <b>${esc(t.sides.map(sd => abbr(sd.team)).join(' ⇄ '))}</b> <span class="muted">${esc(whenLabel(t.at))}</span></div>
    <p class="small" style="margin:6px 0 0">${verdict}</p>${sides}${takesFor(ids).map(takeBlock).join('')}</div>`;
}

// Each idea carries why the other manager might say yes (t.args): kinds below. He is assumed to judge on what he sees
// (this season's scoring against last season's), and on holes in his lineup now, not on ESPN's projections.
const PITCH = { sell_high: ['Sell high', 'up'], buy_low: ['Buy low', 'up'], cover: ['Injury cover', ''], depth: ['Depth', ''], fair: ['Fair on looks', 'muted'] };
function viewTradeIdeas() {
  const d = S.data, T = d.trades;
  if (!T) return '<div class="empty">This view fills in after the next refresh.</div>';
  const out = [`<p class="lead small">Trades that add to your daily lineups over the rest of the season (playoff weeks count 1.5×) and that give the
    other manager a reason to say yes. He isn't assumed to go by ESPN's projections. He sees <b>this season's scoring against last season's</b>
    (a player out for weeks counts for less), and <b>holes in his lineup right now</b>. Each idea says which lever it pulls: selling high on a hot start,
    buying low on a slow one or an injury, covering a starter he has out, or depth.</p>`];
  out.push(`<div class="banner warn small">How managers here judge trades is a guess, not tested: there is no record of what they accept.
    Read the pitch, then judge the manager. Your gain uses the dashboard's numbers, which are tested on past seasons.</div>`);
  if (!T.list.length) {
    out.push('<div class="card muted">No trade found that helps you and gives the other team a reason to say yes.</div>');
    return out.join('');
  }
  const weeks = Math.max(1, T.weeks_left);
  for (const t of T.list) {
    const other = team(t.team);
    const pills = [...t.give.map(id => pill(id, 'give')), ...t.get.map(id => pill(id, 'get'))];
    if (t.my_drop) pills.push(pill(t.my_drop, 'then drop'));
    if (t.my_add) pills.push(pill(t.my_add, 'then add'));
    const chips = [...new Set((t.args || []).map(a => a.kind))].map(k => `<span class="chip ${(PITCH[k] || [])[1] || ''}">${esc((PITCH[k] || [k])[0])}</span>`).join(' ');
    const pitch = (t.args || []).map(a => `<li>${esc(a.text)}</li>`).join('');
    out.push(`<div class="card">
      <div class="t"><b>${esc(other.abbrev)}</b> <span class="muted">${esc(other.name)}</span> ${chips}</div>
      <div class="who" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">${pills.join('')}</div>
      <ul class="small" style="margin:8px 0 0;padding-left:18px">${pitch}</ul>
      <div class="tiles">
        <div class="tile"><b class="pos">${signed(t.gain)}</b><span>season points for you, about ${signed(t.gain / weeks)} a week</span></div>
        <div class="tile"><b class="${t.their_looks >= 0 ? '' : 'down'}">${signed(t.their_looks)}</b><span>for them on looks (this season and last)</span></div>
        <div class="tile"><b class="${t.their_near >= 0 ? '' : 'down'}">${signed(t.their_near)}</b><span>their lineups, next three weeks</span></div>
        <div class="tile"><b class="${t.their_gain >= 0 ? '' : 'down'}">${signed(t.their_gain)}</b><span>for them over the season, our numbers</span></div>
      </div></div>`);
  }
  out.push(`<p class="small muted">Your gain is the change in points from your best daily lineups for the rest of the season, simulated as on the Week tab.
    An idea is listed when it looks even or better to them and doesn't weaken their lineups over the next three weeks, or when it adds 15+ points to those
    lineups and costs them at most a tenth of what they give on looks. Asking for the best player in a deal takes a clear premium on looks unless he is hurt.
    No one is racing you for a trade, so these are optional; every week you wait is a week of the gain gone${T.deadline ? `. Trade deadline: ${esc(new Date(T.deadline * 1000).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: TZ }))} ET` : ''}.
    One player of yours appears in at most three ideas.</p>`);
  return out.join('');
}

// ----- Stats -----
// Every finished game this season (d.gamelog: [days since opening night, fantasy points, minutes])
// against the projection the dashboard started from: PROJ = projected points a game times games,
// xMIN = projected minutes times games, xFP = minutes played times projected points a minute.
// The shots view (games that also carry [shooting points, what the attempts were worth at his own make
// rates, what the minutes were worth at his own rate for everything else, FGA, 3PA, FTA]) splits FP
// against his own standards: sxFP = attempts at his rates + minutes at his other rate.
// The usage view reads the rest of a game [points, plays he used, plays his team used while he was on]:
// USG% = plays he used / his team's while he was on, TS% = points / (2 x (FGA + 0.44 FTA)), against
// last season's (d.usage.players: [USG%, TS%]).
const USAGE_RATES = ['usg', 'usg0', 'dusg', 'ts', 'ts0', 'dts', 'fpm', 'xfpm'];
const usageRates = (r, plays, on, pts, shots) => {
  r.usg = on ? 100 * plays / on : null;
  r.ts = shots ? 100 * pts / (2 * shots) : null;
  r.fpm = r.min ? r.fp / r.min : null;
};
function saveStats() {
  const { range, who, per, view, onTeam, from, to } = S.st;
  setItem('hq.stats', JSON.stringify({ range, who, per, view, onTeam, from, to }));
}
function dayIndex(iso) { return Math.round((isoDate(iso) - isoDate(S.data.calendar.start)) / 86400000); }
function dayIso(i) { return new Date(isoDate(S.data.calendar.start).getTime() + i * 86400000).toISOString().slice(0, 10); }
function etIso(ts) { return new Date(ts * 1000).toLocaleDateString('en-CA', { timeZone: TZ }); }

function statsRange() {
  const c = S.data.calendar, t = dayIndex(c.today), wk = c.week ?? 0;
  const week = i => c.weeks[i] ? [dayIndex(c.weeks[i][0]), dayIndex(c.weeks[i][1])] : [0, -1];
  switch (S.st.range) {
    case 'week': return week(wk);
    case 'lastweek': return week(wk - 1);
    case '7': return [t - 7, t];
    case '15': return [t - 15, t];
    case '30': return [t - 30, t];
    case 'custom': return [S.st.from ? dayIndex(S.st.from) : 0, S.st.to ? dayIndex(S.st.to) : t];
    default: return [0, t];
  }
}

function statsPlayers() {
  const d = S.data, who = S.st.who;
  const onTeam = id => (team(id) || { roster: [] }).roster.map(e => [e.id, e]);
  if (who === 'mine') return onTeam(me());
  if (who === 'opp') return d.matchup ? onTeam(d.matchup.opp) : [];
  if (who.startsWith('t')) return onTeam(Number(who.slice(1)));
  const ps = Object.values(d.players).filter(p => who === 'all' || (who === 'fa' ? !p.owner : !!p.owner));
  return ps.map(p => [p.id, null]);
}

function statsRows() {
  const d = S.data, [lo, hi] = statsRange(), log = d.gamelog || {};
  const rows = [];
  for (const [id, entry] of statsPlayers()) {
    const p = P(id);
    if (!p) continue;
    let first = lo;
    if (entry && S.st.onTeam && entry.acquired !== 'DRAFT' && entry.since) first = Math.max(lo, dayIndex(etIso(entry.since)) + 1);
    const games = (log[String(id)] || []).filter(g => g[0] >= first && g[0] <= hi);
    const proj = p.ros.prior, pm = p.proj_mpg;
    const shots = games.every(g => g[4] != null);
    const r = { p, gp: games.length, min: 0, fp: 0, proj: proj * games.length, xmin: pm ? pm * games.length : null, xfp: pm ? 0 : null,
      fga: shots ? 0 : null, tpa: shots ? 0 : null, fta: shots ? 0 : null, sxfp: shots ? 0 : null, shoot: shots ? 0 : null, other: shots ? 0 : null };
    let plays = 0, on = 0, pts = 0, sh = 0;
    for (const [, fp, min, sf, sx, ox, fga, tpa, fta, pt, pl, tpl] of games) {
      r.fp += fp; r.min += min;
      if (tpl) { plays += pl; on += tpl; }
      if (pt != null) { pts += pt; sh += fga + 0.44 * fta; }
      if (pm) r.xfp += min * proj / pm;
      if (shots) { r.fga += fga; r.tpa += tpa; r.fta += fta; r.sxfp += sx + ox; r.shoot += sf - sx; r.other += fp - sf - ox; }
    }
    r.dfp = r.xfp == null ? null : r.fp - r.xfp;
    r.dsfp = r.sxfp == null ? null : r.fp - r.sxfp;
    Object.assign(r, { plays, on, pts, sh });
    usageRates(r, plays, on, pts, sh);
    const base = ((d.usage || {}).players || {})[String(id)];
    r.usg0 = base ? base[0] : null; r.ts0 = base ? base[1] : null;
    r.dusg = r.usg != null && r.usg0 != null ? r.usg - r.usg0 : null;
    r.dts = r.ts != null && r.ts0 != null && sh >= 5 ? r.ts - r.ts0 : null;
    r.xfpm = pm ? proj / pm : null;
    rows.push(r);
  }
  return rows;
}

function viewStats() {
  const d = S.data, c = d.calendar, wk = c.week ?? 0;
  const ranges = [['week', 'This matchup'], ['lastweek', 'Last matchup'], ['7', '7 days'], ['15', '15 days'], ['30', '30 days'], ['season', 'Season']]
    .filter(([k]) => k !== 'lastweek' || wk > 0)
    .map(([k, l]) => `<button data-srange="${k}" class="${S.st.range === k ? 'on' : ''}">${l}</button>`).join('');
  const per = [['game', 'Per game'], ['total', 'Totals']]
    .map(([k, l]) => `<button data-sper="${k}" class="${S.st.per === k ? 'on' : ''}">${l}</button>`).join('');
  const views = [['min', 'Minutes'], ['shots', 'Shots'], ['usage', 'Usage']]
    .map(([k, l]) => `<button data-sview="${k}" class="${S.st.view === k ? 'on' : ''}">${l}</button>`).join('');
  const opp = d.matchup ? team(d.matchup.opp) : null;
  const teams = Object.values(d.league.teams).filter(t => t.id !== me() && (!opp || t.id !== opp.id))
    .sort((a, b) => a.abbrev.localeCompare(b.abbrev));
  const opt = (v, l) => `<option value="${v}"${S.st.who === v ? ' selected' : ''}>${esc(l)}</option>`;
  const whoSel = `<select id="swho">${opt('mine', 'My roster')}${opp ? opt('opp', 'Opponent: ' + opp.abbrev) : ''}${opt('rostered', 'All rostered')}${opt('fa', 'Free agents')}${opt('all', 'Everyone')}
    ${teams.map(t => opt('t' + t.id, t.abbrev + ' · ' + t.name)).join('')}</select>`;
  const pos = ['', 'PG', 'SG', 'SF', 'PF', 'C']
    .map(k => `<button data-pos="${k}" class="${S.pos === k ? 'on' : ''}">${k || 'All'}</button>`).join('');
  const [lo, hi] = statsRange();
  const isTeam = ['mine', 'opp'].includes(S.st.who) || S.st.who.startsWith('t');
  return `<div class="toolbar"><div class="seg">${ranges}</div></div>
    <div class="toolbar">${whoSel}<div class="seg">${views}</div><div class="seg">${per}</div>
      <label class="check small">From <input type="date" id="sfrom" value="${dayIso(Math.max(0, lo))}" min="${c.start}" max="${c.today}"></label>
      <label class="check small">to <input type="date" id="sto" value="${dayIso(Math.min(hi, dayIndex(c.today)))}" min="${c.start}" max="${c.today}"></label></div>
    <div class="toolbar"><div class="seg">${pos}</div>
      ${isTeam ? `<label class="check"><input type="checkbox" id="sonteam" ${S.st.onTeam ? 'checked' : ''}> Only games while on this team</label>` : ''}
      <input type="search" id="sq" placeholder="Search players or teams" value="${esc(S.q)}" autocomplete="off" spellcheck="false"></div>
    <div id="slist">${statsTable()}</div>
    <p class="small muted">${S.st.view === 'usage' ? `<b>USG%</b> (usage rate): the share of his team's plays he used while
    he was on the floor, a play being a shot, a trip to the line (0.44 of a free throw attempt) or a turnover. 20% is an even share of five;
    stars run 28–35%. <b>TS%</b> (true shooting): points per shot, counting threes and free throws, as a percentage (points ÷ 2 × (FGA + 0.44 FTA));
    the league runs about 58%. <b>last</b> is last season's (with ESPN's projection added for players with under 500 minutes; TS% needs 100 shots).
    Last season's usage is his plays a minute against this season's league pace, so it can be a point or two off the usual figure.
    <b>FP/MIN</b>: fantasy points a minute; <b>proj/MIN</b> the preseason projection's. Usage settles within a few games; shooting takes
    weeks, so a TS% swing over a week or two is mostly luck.</p><p class="small muted">` : S.st.view === 'shots' ? `<b>xFP</b> here is his game at his own standards: the twos, threes and free throws he
    took at his own make rates, plus his minutes at his own rate for rebounds, assists, steals, blocks and turnovers. His standards are
    last season's totals (with ESPN's projection added for players with under 500 minutes last season), each make rate pulled toward the
    league's as if he had taken another 150 twos, 200 threes and 50 free throws at the league average. <b>Shooting</b> = his shooting
    points minus what those attempts were worth: making more or fewer than usual. <b>Other</b> = his other points minus what his minutes
    were worth. <b>vs xFP</b> = Shooting + Other. Shot volume shows in FGA, 3PA and FTA; ESPN gives no shot locations, so a two is a two.
    Shooting swings a lot from game to game; read it over weeks.</p><p class="small muted">` : ''}<b>PROJ</b>: his projected points a game (the preseason number the dashboard starts from) times games played.
    <b>xMIN</b>: projected minutes times games. <b>xFP</b>: the minutes he actually played times his projected points a minute, what the
    projection says those minutes were worth. So <b>xFP − PROJ</b> is the role (more or fewer minutes than expected) and <b>FP − xFP</b>
    (the <b>vs xFP</b> column) is what he did with the minutes. A game counts once it has finished (3½ hours after tip-off), and every game
    he played is counted, started or benched, so a team's FP here is not its matchup score.
    ${isTeam ? 'Players acquired by trade or pickup count from the day after they joined when the box is ticked (ESPN does not say which game an add first counted for).' : ''}</p>`;
}

function statsTable() {
  const per = S.st.per === 'game';
  const rows = statsRows().filter(r => passes(r.p) && (r.gp || ['mine', 'opp'].includes(S.st.who) || S.st.who.startsWith('t')));
  const val = (r, k) => k === 'name' ? r.p.name : k === 'gp' ? r.gp
    : r[k] == null ? null : USAGE_RATES.includes(k) ? r[k] : per && k !== 'gp' ? (r.gp ? r[k] / r.gp : null) : r[k];
  const { sort, dir } = S.st;
  rows.sort((a, b) => {
    const x = val(a, sort), y = val(b, sort);
    if (x == null || y == null) return (x == null) - (y == null);
    return (sort === 'name' ? x.localeCompare(y) : x - y) * dir || b.gp - a.gp;
  });
  const shown = rows.slice(0, 200);
  const cols = S.st.view === 'usage'
    ? [['gp', 'GP'], ['min', 'MIN'], ['usg', 'USG%'], ['usg0', 'last'], ['dusg', '±'], ['ts', 'TS%'], ['ts0', 'last'], ['dts', '±'], ['fpm', 'FP/MIN'], ['xfpm', 'proj/MIN']]
    : S.st.view === 'shots'
    ? [['gp', 'GP'], ['min', 'MIN'], ['fga', 'FGA'], ['tpa', '3PA'], ['fta', 'FTA'], ['fp', 'FP'], ['sxfp', 'xFP'], ['shoot', 'Shooting'], ['other', 'Other'], ['dsfp', 'vs xFP']]
    : [['gp', 'GP'], ['min', 'MIN'], ['xmin', 'xMIN'], ['fp', 'FP'], ['proj', 'PROJ'], ['xfp', 'xFP'], ['dfp', 'vs xFP']];
  const fmt = (k, x) => x == null ? '–' : k === 'gp' ? x : ['fpm', 'xfpm'].includes(k) ? x.toFixed(2)
    : ['dusg', 'dts'].includes(k) ? `<span class="${x > 1 ? 'pos' : x < -1 ? 'neg' : ''}">${signed1(x)}</span>`
    : ['usg', 'usg0', 'ts', 'ts0'].includes(k) ? n1(x) : ['dfp', 'dsfp', 'shoot', 'other'].includes(k) ? `<span class="${x > 0.5 ? 'pos' : x < -0.5 ? 'neg' : ''}">${per ? signed1(x) : signed(x)}</span>` : per ? n1(x) : n0(x);
  const head = `<tr><th data-ssort="name" class="sortable">Player${sort === 'name' ? (dir > 0 ? ' ▲' : ' ▼') : ''}</th>${cols.map(([k, l]) =>
    `<th class="r sortable" data-ssort="${k}">${l}${sort === k ? (dir > 0 ? ' ▲' : ' ▼') : ''}</th>`).join('')}</tr>`;
  const body = shown.map(r => `<tr data-pid="${r.p.id}" class="${r.p.owner === me() ? 'mine' : ''}"><td><div class="nm">${esc(r.p.name)} ${statusChip(r.p)}</div>
    <div class="meta">${meta(r.p)} · ${esc(ownerLabel(r.p))}</div></td>${cols.map(([k]) => `<td class="r">${fmt(k, val(r, k))}</td>`).join('')}</tr>`).join('');
  const t = { gp: 0, min: 0, fp: 0, proj: 0, xmin: 0, xfp: 0, fga: 0, tpa: 0, fta: 0, sxfp: 0, shoot: 0, other: 0, plays: 0, on: 0, pts: 0, sh: 0 };
  for (const r of rows) for (const k of Object.keys(t)) t[k] += r[k] || 0;
  usageRates(t, t.plays, t.on, t.pts, t.sh);
  t.dfp = t.fp - t.xfp;
  t.dsfp = t.shoot + t.other;
  const tv = k => k === 'gp' ? t.gp : USAGE_RATES.includes(k) ? t[k] ?? null : per ? (t.gp ? t[k] / t.gp : null) : t[k];
  const foot = rows.length > 1 && t.gp ? `<tr class="total"><td><b>All ${rows.length}</b>${per ? '<div class="meta">per game, across their games</div>' : ''}</td>${cols.map(([k]) => `<td class="r"><b>${fmt(k, tv(k))}</b></td>`).join('')}</tr>` : '';
  if (!rows.length) return '<div class="empty">No finished games in this range.</div>';
  return `<div class="card scroll-x"><table class="tbl stats"><thead>${head}</thead><tbody>${body}${foot}</tbody></table></div>
    ${rows.length > shown.length ? `<p class="small muted">Showing the first ${shown.length} of ${rows.length}; sort or filter to see others.</p>` : ''}`;
}

// ----- Roster -----
function viewRoster() {
  const seg = [['values', 'Values'], ['vs', 'Actual vs projected'], ['news', 'News']]
    .map(([k, l]) => `<button data-rtab="${k}" class="${S.rtab === k ? 'on' : ''}">${l}</button>`).join('');
  const body = S.rtab === 'vs' ? viewVsProjection() : S.rtab === 'news' ? viewTeamNews() : viewValues();
  return `<div class="toolbar"><div class="seg">${seg}</div></div>${body}`;
}

function viewValues() {
  const d = S.data;
  const entries = [...myRoster()].filter(e => P(e.id)).sort((a, b) => bySlot(a, b) || P(b.id).ros.value - P(a.id).ros.value);
  const ir = entries.filter(e => e.slot === 'IR').length;
  const rows = entries.map(e => {
    const p = P(e.id);
    const lu = p.lineup;
    return row(p, [['ROS', n1(p.ros.fppg)], ['wk starts', lu ? `${n1(lu.week_starts)}/${lu.week_games}` : '–', '', true],
      ['starts', lu ? n0(lu.starts) : '–', '', true], ['value', n0(p.ros.value)]],
      { prefix: `<span class="chip slot${e.slot === 'IR' ? ' ir' : ''}" ${e.today !== e.slot ? `title="${e.today ? esc(e.today) + ' today, ' : 'Joins '}${esc(e.slot)} from tomorrow (the move counts from the next day)"` : ''}>${e.today && e.today !== e.slot ? esc(e.today) + ' → ' : ''}${esc(e.slot)}</span> `, meta: meta(p) + ' · ' + esc(nextGame(p)),
        note: injuryNote(p), plain: true });
  }).join('');
  const drops = d.drop_order.slice(0, 4).map(id => esc(P(id).name)).join(', ');
  const vals = entries.map(e => P(e.id)).sort((a, b) => b.ros.value - a.ros.value).map(p => ({
    label: p.name, value: Math.max(0, p.ros.value), text: n0(p.ros.value), pid: p.id,
    tip: `${p.name}: value ${n0(p.ros.value)} (points above a waiver pickup, rest of season), ${n1(p.ros.fppg)} a game, ${n1(p.ros.games)} games left` }));
  return `<div class="panel"><h3>Rest-of-season value</h3><p class="cap">Points above a waiver pickup over the rest of the season, playoff weeks 1.5×. The list below has the same numbers.</p>
    ${Charts.hbars(vals, { labelWidth: 170 })}</div>
    <h2>Your roster <span class="sub">${entries.length} players · IR ${ir}/${d.league.ir_slots}</span></h2>
    <div class="rows">${rows}</div>
    ${lineupTotals(entries)}
    <p class="small muted"><b>ROS</b>: projected points per game for the rest of the season. <b>wk starts</b>: expected starts in your lineup over
    the rest of this matchup week, out of his games left. <b>Starts</b>: expected starts from here to the end of the season if you hold this roster;
    only starters score, so this is his games less the ones he would sit on your bench. Players in IR count from their projected return; when the roster is full, a teammate still Out goes to IR for them, else the lowest-valued player is dropped.
    <b>Value</b>: points above a waiver pickup over the rest of the season, playoff weeks counting 1.5×.
    Lowest value first: ${drops}.</p>`;
}

function lineupTotals(entries) {
  const t = team(me()).outlook;
  if (!t) return '';
  let games = 0, starts = 0, wg = 0, ws = 0;
  for (const e of entries) {
    const p = P(e.id), lu = p.lineup;
    if (!lu) continue;
    games += p.ros.games; starts += lu.starts; wg += lu.week_games; ws += lu.week_starts;
  }
  return `<div class="tiles">
    <div class="tile"><b>${n0(t.points)}</b><span>points from your starters over the rest of the season, about ${n0(t.per_week)} a week</span></div>
    <div class="tile"><b>${n0(starts)} of ${n0(games)}</b><span>expected starts of expected games; the rest sit on your bench</span></div>
    <div class="tile"><b>${n1(ws)} of ${wg}</b><span>starts of games left this week</span></div>
  </div>`;
}

const FLAGS = {
  hot: ['HOT', 'up', 'At least 8 games, 15% or more above his projection'],
  cold: ['COLD', 'down', 'At least 8 games, 15% or more below his projection'],
  min_up: ['MIN ▲', 'up', 'At least 3 games, 4 or more minutes a game above his projection'],
  min_down: ['MIN ▼', 'down', 'At least 3 games, 4 or more minutes a game below his projection'],
};

function viewVsProjection() {
  const d = S.data, R = d.team_report;
  if (!R) return '<div class="empty">This view fills in after the next refresh.</div>';
  const t = R.team, chk = R.league, out = [];
  if (!t.games) {
    out.push(`<div class="banner">No games yet: the season starts <b>${dayLabel(d.calendar.start)}</b>. Actual numbers fill in as games are played,
      with every refresh. Until then this shows the projections the dashboard is working from.</div>`);
  } else {
    const diff = t.points - t.projected, pct = t.projected ? 100 * diff / t.projected : 0;
    out.push(`<div class="tiles">
      <div class="tile"><b class="${diff >= 0 ? 'pos' : 'down'}">${signed(diff)}</b><span>points against projection over ${plural(t.games, 'game')} (${pct >= 0 ? '+' : '−'}${Math.abs(pct).toFixed(1)}%)</span></div>
      <div class="tile"><b>${n1(t.mpg)}</b><span>minutes a game${t.proj_mpg ? ', projected ' + n1(t.proj_mpg) : ''}</span></div>
      <div class="tile"><b>${t.games} of ${t.team_games}</b><span>team games played</span></div>
    </div>`);
  }
  const chart = vsRows(40);
  if (chart.length) out.push(`<div class="panel"><h3>Points a game against projection</h3><p class="cap">So far this season, minus the preseason projection. The table below has the same numbers.</p>
    ${Charts.hbars(chart, { diverging: true, labelWidth: 170 })}</div>`);
  const rows = R.rows.map(r => {
    const p = P(r.id);
    if (!p) return '';
    const flags = r.flags.map(f => FLAGS[f] ? `<span class="chip ${FLAGS[f][1]}" title="${esc(FLAGS[f][2])}">${FLAGS[f][0]}</span>` : '').join(' ');
    const bits = [r.gp ? `${r.gp} of ${r.team_gp} games` : esc(nextGame(p))];
    if (r.proj_mpg) bits.push(r.gp ? `${n1(r.mpg)} min (proj ${n1(r.proj_mpg)})` : `proj ${n1(r.proj_mpg)} min`);
    if (r.gp && p.stats.l7) bits.push(`last 7 days ${n1(p.stats.l7[2])}`);
    if (r.espn) bits.push(`ESPN proj ${n1(r.espn)}`);
    const latest = (p.news || [])[0];
    const when = latest && Date.parse(latest.at) / 1000;
    const note = latest ? `<span class="muted">${esc(when ? ago(when) : '')}:</span> ${esc(latest.headline)}` : '';
    return row(p, [['proj', n1(r.proj)], ['actual', r.gp ? n1(r.fppg) : '–'],
      ['gap', r.gp ? signed1(r.gap) : '–', r.gap == null ? '' : r.gap >= 0 ? 'pos' : 'down'], ['now', n1(r.now), '', true]],
      { prefix: `<span class="chip slot${r.slot === 'IR' ? ' ir' : ''}">${esc(r.slot)}</span> `,
        meta: (flags ? flags + ' ' : '') + bits.join(' · '), note, plain: true, cls: 'wrap' });
  }).join('');
  out.push(`<div class="rows">${rows}</div>`);
  if (chk && chk.games) {
    out.push(`<p class="small">Across the ${plural(chk.players, 'rostered player')} the draft board valued (${plural(chk.games, 'game')} so far), the board's
      projection misses by <b>${n1(chk.board_miss)}</b> points a game on average and ESPN's by <b>${n1(chk.espn_miss)}</b>; players are
      ${chk.board_bias >= 0 ? 'beating' : 'falling short of'} the board by ${n1(Math.abs(chk.board_bias))} a game. Over the first few weeks most of
      either miss is game-to-game noise.</p>`);
  }
  out.push(`<p class="small muted"><b>Proj</b>: the draft board's points per game for him (frozen at the draft${d.model.priors_from ? ', ' + esc(d.model.priors_from) : ''}).
    <b>Actual</b>: this season's fantasy points per game. <b>Gap</b>: actual minus projected; with few games it is mostly noise.
    <b>Now</b>: the per-game number the dashboard values him at: the projection moved toward his actual average as games accrue,
    the two counting equally after ${n0(d.model.prior_games)} games. <b>HOT/COLD</b>: 8+ games and 15% off projection.
    <b>MIN ▲/▼</b>: 3+ games and 4+ minutes a game off projection; minutes settle faster than scoring, so they are the first sign of a role change.</p>`);
  return out.join('');
}

function viewTeamNews() {
  const items = [];
  for (const e of myRoster()) {
    const p = P(e.id);
    for (const n of (p && p.news) || []) items.push([Date.parse(n.at) / 1000 || 0, p, n]);
  }
  items.sort((a, b) => b[0] - a[0]);
  if (!items.length) return '<div class="empty">No news on your players yet.</div>';
  const since = S.prev && S.prev.at;
  return `<p class="lead small">ESPN's fantasy news on your players, newest first. Tap one for his card.</p>
    <div class="card">${items.slice(0, 60).map(([ts, p, n]) => `<div class="news" data-pid="${p.id}">
      <div class="when"><b>${esc(p.name)}</b> ${statusChip(p)} · ${esc(ts ? whenLabel(ts) + ' · ' + ago(ts) : '')}${n.kind === 'article' ? ' · ESPN article' : ''}${since && ts > since ? ' <span class="chip new">NEW</span>' : ''}</div>
      <div class="hl">${esc(n.headline)}</div>${n.story ? `<div class="st">${esc(n.story)}</div>` : ''}</div>`).join('')}</div>`;
}

// ----- Waivers -----
function viewWaivers() {
  const seg = [['adds', 'Season-long'], ['streams', 'Streams (this week)'], ['stash', 'IR stash'], ['trending', 'Trending']]
    .map(([k, l]) => `<button data-wtab="${k}" class="${S.wtab === k ? 'on' : ''}">${l}</button>`).join('');
  const pos = ['', 'PG', 'SG', 'SF', 'PF', 'C']
    .map(k => `<button data-pos="${k}" class="${S.pos === k ? 'on' : ''}">${k || 'All'}</button>`).join('');
  return `<div class="toolbar"><div class="seg">${seg}</div></div>
    <div class="toolbar"><div class="seg">${pos}</div>
      <label class="check"><input type="checkbox" id="instant" ${S.instant ? 'checked' : ''}> Free agents only (no waivers)</label>
      <input type="search" id="q" placeholder="Search players or teams" value="${esc(S.q)}" autocomplete="off" spellcheck="false"></div>
    <div id="wlist">${waiverList()}</div>`;
}

function passes(p) {
  if (S.pos && !p.pos.includes(S.pos)) return false;
  if (S.instant && p.fa !== 'FREEAGENT') return false;
  if (S.q) {
    const q = S.q.toLowerCase();
    if (!p.name.toLowerCase().includes(q) && p.team.toLowerCase() !== q) return false;
  }
  return true;
}
const UPSIDE_NOTE = `<span class="muted">Pickups lean to upside: each is judged at his expected points plus half the gap to his upside
  (his points a game at his last 3 games' minutes, scaled up if his games swing bigger than most). <b>Ceiling</b> is his 1-in-10 game.</span>`;
function freeAgents() { return Object.values(S.data.players).filter(p => !p.owner); }

function waiverList() {
  const d = S.data;
  const dropId = d.upgrades.drop;
  const drop = dropId ? P(dropId) : null;
  const floor = drop ? drop.ros.value_up : 0;
  const waiverNote = d.waivers.all_on_waivers
    ? `<div class="banner small">Every free agent is on waivers until <b>${esc(d.waivers.clears_label)}</b>; claims then process in waiver order, and you are #${d.waivers.my_rank} of ${d.league.size}.</div>` : '';
  if (S.wtab === 'adds') {
    const list = freeAgents().filter(p => !p.ros.out && passes(p)).sort((a, b) => b.ros.value_up - a.ros.value_up).slice(0, 60);
    const bar = d.upgrades.bar || 0;
    return waiverNote + `<p class="lead small"><b>Players to keep.</b> Ranked on rest-of-season upside value against your weakest kept player${drop ? `, <b>${esc(drop.name)}</b> (upside value ${n0(floor)})` : ''};
      this week's schedule doesn't count here (that is the Streams list). Only a player at least <b>+${n0(bar)}</b> over him (about 2 points a game for the rest of the season) is recommended, so a small edge doesn't turn over a keeper. ${UPSIDE_NOTE}
      Replacement level is ${n1(d.replacement)} points per game.</p>
      <div class="rows">${list.map(p => row(p, [['ROS', n1(p.ros.fppg)], ['ceiling', n0(p.ros.ceiling), '', true], ['upside', n1(p.ros.upside), p.ros.upside > p.ros.fppg + 0.5 ? 'pos' : ''],
        ['wk G', p.week.games, '', true], ['value', n0(p.ros.value_up)], ['vs drop', signed(p.ros.value_up - floor), p.ros.value_up - floor >= bar ? 'pos' : p.ros.value_up > floor ? '' : 'neg']],
        { meta: meta(p) + ' · ' + esc(nextGame(p)) + ` · ${n1(p.own)}% owned` })).join('') || '<div class="empty">No one matches.</div>'}</div>`;
  }
  if (S.wtab === 'stash') {
    const list = freeAgents().filter(p => p.status === 'OUT' && !p.ros.season_over && passes(p)).sort((a, b) => b.ros.value - a.ros.value).slice(0, 40);
    const free = d.stash.free_ir;
    return waiverNote + `<p class="lead small">Free agents tagged Out, so they can sit in an IR slot, ranked by what they add once back. You have <b>${plural(free, 'free IR slot')}</b>.
      Holding one costs nothing while he is Out, but ESPN may want a free roster spot for the add itself; a player still in IR after he is healthy blocks all your adds until you activate him.</p>
      <div class="rows">${list.map(p => row(p, [['back', p.ros.back ? dayShort(p.ros.back) : '?'], ['ROS', n1(p.ros.fppg)], ['games', n1(p.ros.games), '', true], ['value', n0(p.ros.value)]],
        { meta: meta(p) + ' · ' + esc([p.inj && p.inj.type, p.inj && p.inj.detail].filter(Boolean).join(' ') || 'injury'), note: p.inj && p.inj.short ? esc(clip(p.inj.short, 160)) : '' })).join('') || '<div class="empty">No one matches.</div>'}</div>`;
  }
  if (S.wtab === 'streams') {
    const st = d.streams;
    if (!st.days.length) return `<div class="empty">No days left in this matchup week.</div>`;
    const list = st.list.filter(r => passes(P(r.id)));
    return `<p class="lead small"><b>This week only.</b> Best pickups for the next day an add counts (${st.days.map(dayShort).join(', ')}), ranked on what he adds to the week's lineups from that day on.
      A stream only ever replaces one of your streaming spots${(st.spot || []).length ? ` (${st.spot.map(id => esc(P(id).name)).join(', ')}${st.open ? ', or the open roster spot' : ''})` : ''}, whichever costs the week less, never a player you keep.
      Points use a near-term number: his own minutes count as much as the preseason guess after 2 games instead of 4, which picked better for the next week in the minutes backtest.
      <b>Season</b> is how much more (or less) he is worth than the player dropped over the rest of the season: shown, not counted.
      Only free agents you can add right away are listed. ${UPSIDE_NOTE}
      ${linesBlend() ? `<span class="muted">A game with DraftKings player lines counts ${Math.round(100 * linesBlend())}% the lines' number, rebuilt into this league's scoring, and ${Math.round(100 * (1 - linesBlend()))}% the HQ's own
      (on this season's games the lines forecast free agents' games better and picked better streams). Lines post the evening before a game and move until tip-off; posted so far: ${esc(linesPosted())} games.</span>` : ''}</p>
      ${streamCall(st)}
      <div class="rows">${list.map(r => { const p = P(r.id); return row(p, [['games', r.games], ['starts', n1(r.starts), '', true], ['+pts', signed(r.gain), r.gain > 0 ? 'pos' : 'neg'], ['season', r.drop ? signed(r.season || 0) : '–', '', true]],
        { meta: meta(p) + (r.drop ? ' · drop ' + esc(P(r.drop).name) : ' · into the open spot') + ` · ceiling ${n0(p.ros.ceiling)}` + linesNote(p, st.days) }); }).join('') || `<div class="empty">${d.waivers.all_on_waivers ? 'Nobody can be added outright until waivers clear.' : 'No pickup improves this week.'}</div>`}</div>
      ${hunchList()}`;
  }
  // trending
  const list = freeAgents().filter(p => passes(p) && p.own_chg).sort((a, b) => b.own_chg - a.own_chg).slice(0, 40);
  return `<p class="lead small">Free agents being added fastest across all ESPN leagues (change in % owned).</p>
    <div class="rows">${list.map(p => row(p, [['owned', n1(p.own) + '%', '', true], ['change', (p.own_chg > 0 ? '+' : '') + n1(p.own_chg), p.own_chg > 0 ? 'pos' : 'neg'], ['ROS', n1(p.ros.fppg)], ['value', n0(p.ros.value)]],
      { meta: meta(p) + ' · ' + esc(nextGame(p)) })).join('') || '<div class="empty">No one matches.</div>'}</div>`;
}

function hunchList() {
  const H = S.data.hunches;
  if (!H || !H.days.length) return '';
  const list = H.list.filter(r => passes(P(r.id)));
  return `<h2>On a hunch <span class="sub">${H.days.map(dayShort).join(', ')}</span></h2>
    <p class="lead small">Free agents playing that day whose role may be bigger than the projections know: minutes over their last few games
      well above ESPN's projection, a teammate at their position newly ruled out, or a jump in adds across ESPN. The points are still the model's,
      which does not read those signs (tested: a teammate being out did not predict more minutes once his own recent minutes were counted); <b>vs top</b> is what the hunch costs against the best stream above if he only plays to projection.
      A stream lasts a day, so a wrong hunch is cheap.</p>
    <div class="rows">${list.map(r => { const p = P(r.id); return row(p, [['starts', n1(r.starts), '', true], ['+pts', signed(r.net), r.net > 0 ? 'pos' : 'neg'], ['vs top', signed(r.vs_top), r.vs_top >= 0 ? 'pos' : 'neg']],
      { meta: meta(p) + ' · ' + esc(nextGame(p)) + (r.drop ? ' · drop ' + esc(P(r.drop).name) : '') + linesNote(p, H.days), note: r.signs.map(esc).join('<br>') }); }).join('')
      || '<div class="empty">No free agent playing that day shows a sign.</div>'}</div>`;
}

// ----- Injuries -----
function viewInjuries() {
  const seg = [['all', 'All'], ['mine', 'Yours'], ['opp', 'Opponent'], ['fa', 'Free agents'], ['league', 'Other teams']]
    .map(([k, l]) => `<button data-who="${k}" class="${S.who === k ? 'on' : ''}">${l}</button>`).join('');
  const rows = S.data.injuries.filter(r => S.who === 'all' || r.who === S.who).map(r => {
    const p = P(r.id);
    const ben = (r.beneficiaries || []).map(id => esc(P(id).name)).join(', ');
    const note = [injuryNote(p), ben ? `<span class="muted">On waivers at his positions:</span> ${ben}` : ''].filter(Boolean).join('<br>');
    return row(p, [['back', p.ros.out ? (p.ros.season_over ? 'season' : p.ros.back ? dayShort(p.ros.back) : '?') : '–'], ['value', n0(p.ros.value)]],
      { meta: meta(p) + ' · ' + esc(ownerLabel(p)), note });
  }).join('');
  return `<div class="toolbar"><div class="seg scroll-x">${seg}</div></div>
    <p class="lead small">Everyone hurt whom a team holds or might add, from ESPN's injury report. Return dates are ESPN's estimates; long layoffs often run later.</p>
    <div class="rows">${rows || '<div class="empty">No injuries here.</div>'}</div>`;
}

// ----- League -----
// Every team's points and expected starts, this week and the next few, rosters as they are (no moves).
// This week counts the score so far and the starts already made.
function weekTable() {
  const W = S.data.week_table, lg = S.data.league;
  if (!W || !W.weeks.length) return '';
  const now = S.data.calendar.week, mine = W.teams[String(me())] || [];
  const has = mine[0] && mine[0].moves, moves = has && getItem('hq.wt') === 'moves', at = c => moves ? c.moves : c;
  const tids = Object.keys(W.teams).sort((a, b) => at(W.teams[b][0]).points - at(W.teams[a][0]).points);
  const best = W.weeks.map((_, i) => Math.max(...tids.map(t => at(W.teams[t][i]).points)));
  const addsWk = t => {                        // adds a week over the finished weeks: who really streams
    const done = Array.from({ length: now }, (_, i) => (t.adds || {})[String(i + 1)] || 0);
    return done.length ? done.reduce((x, y) => x + y, 0) / done.length : null;
  };
  const md = iso => isoDate(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
  const heads = W.weeks.map((w, i) => `<th class="r">Week ${w.period}${w.period === now + 1 ? ' <span class="muted">now</span>' : ''}<div class="muted small">${esc(md(w.dates[0]))} – ${esc(md(w.dates[1]))}</div></th>`).join('');
  const rows = tids.map(tid => {
    const t = lg.teams[tid];
    const cells = W.teams[tid].map((c, i) => {
      const v = at(c), vsMe = c.opp === me(), per = v.starts ? v.points / v.starts : 0, up = has ? c.moves.points - c.points : 0;
      const plan = Number(tid) === me() && i === 0;
      const tip = `${t.abbrev}, week ${c.period}${moves ? ` with best moves${c.moves.adds ? ` (${plural(c.moves.adds, 'more add')})` : ''}` : ''}: ${n0(v.points)} points from ${n1(v.starts)} starts${c.made ? ` (${c.made} made, ${n1(v.starts - c.made)} to come)` : ''}, ${n1(per)} a start`
        + `${has ? `; ${moves ? `as it stands ${n0(c.points)}` : `with best moves ${n0(c.moves.points)}`}` : ''}`
        + `${c.score ? `; ${n0(c.score)} scored so far` : ''}${c.opp ? `; plays ${abbr(c.opp)}` : ''}`;
      return `<td class="r wk-cell${vsMe ? ' vs-me' : ''}" data-tip="${esc(tip)}"><b class="${v.points >= best[i] ? 'pos' : ''}">${n0(v.points)}</b>
        <span class="muted small">${n1(v.starts)} st</span><div class="muted small">${c.opp ? `v ${esc(abbr(c.opp))}` : ''}${moves ? ` · ${signed(up)}` : has && Number(tid) === me() && up >= 0.5 ? ` · <span class="wk-up">${n0(c.moves.points)} ${plan ? 'with your moves' : 'if you stream'}</span>` : ''}</div></td>`;
    }).join('');
    const pace = addsWk(t);
    return `<tr class="${Number(tid) === me() ? 'mine' : ''}"><td><b>${esc(t.abbrev)}</b> <span class="muted small">${esc(t.name)}</span>${pace == null ? '' : `<div class="muted small">${n1(pace)} adds a week</div>`}</td>${cells}</tr>`;
  }).join('');
  const seg = has ? `<div class="seg small wt">${[['as_is', 'As they stand'], ['moves', 'With best moves']].map(([k, l]) => `<button data-wt="${k}" class="${moves === (k === 'moves') ? 'on' : ''}">${l}</button>`).join('')}</div>` : '';
  const what = moves
    ? `Each team streaming the best free agent every day that helps, on the adds it has left, in place of its lowest-valued player. You: this week's suggested moves (the Dashboard's number), then the same streaming estimate as everyone ("If I stream" there). Each team is worked out alone, so several count the same free agent: read it as a best case.`
    : `No more adds. Players in IR come back when they're expected, into an open spot, or in place of a teammate still Out (who goes to IR), else of the team's lowest-valued player. The Dashboard's "My lineup" and "Their lineup" are the same numbers.`;
  return `<div class="panel"><h3>Week by week</h3>${seg}<p class="cap">Projected points and starts (st) each matchup week; this week includes the points and starts already made. ${what}</p>
    <p class="cap">Which is closer depends on the team: in weeks 2 to 9, teams adding 5 or more players a week finished nearest "With best moves", teams adding 2 or fewer nearest "As they stand". Outlined: the team you play that week.</p>
    <div class="scroll-x"><table class="tbl wk-tbl"><thead><tr><th>Team</th>${heads}</tr></thead><tbody>${rows}</tbody></table></div></div>`;
}
function viewLeague() {
  const d = S.data, lg = d.league;
  const teams = Object.values(lg.teams).sort((a, b) => (b.record.w - a.record.w) || (b.record.pf - a.record.pf));
  const standings = teams.map((t, i) => `<tr class="${t.id === me() ? 'mine' : ''}"><td>${i + 1}</td><td><b>${esc(t.abbrev)}</b> <span class="muted">${esc(t.name)}</span></td>
    <td class="r">${t.record.w}-${t.record.l}${t.record.t ? '-' + t.record.t : ''}</td><td class="r">${n0(t.record.pf)}</td><td class="r">${n0(t.record.pa)}</td><td class="r">${t.outlook ? n0(t.outlook.per_week) : '–'}</td><td class="r">${t.waiver_rank || '–'}</td></tr>`).join('');
  const week = d.calendar.week;
  const games = lg.matchups.filter(m => week != null && m.period === week + 1).map(m =>
    `<tr class="${[m.home, m.away].includes(me()) ? 'mine' : ''}"><td>${esc(abbr(m.home))}</td><td class="r">${n0(m.home_pts)}</td><td class="r">${n0(m.away_pts)}</td><td>${esc(abbr(m.away))}</td></tr>`).join('');
  const tx = d.transactions.map(t => {
    const what = [];
    if (t.adds.length) what.push('added ' + t.adds.map(id => esc((P(id) || { name: '#' + id }).name)).join(', '));
    if (t.drops.length) what.push('dropped ' + t.drops.map(id => esc((P(id) || { name: '#' + id }).name)).join(', '));
    if (t.trade.length) what.push('trade: ' + t.trade.map(([id, f, to]) => esc((P(id) || { name: '#' + id }).name) + ' to ' + esc(abbr(to))).join(', '));
    return `<tr class="${t.team === me() ? 'mine' : ''}"><td class="muted">${esc(whenLabel(t.at))}</td><td><b>${esc(abbr(t.team))}</b> ${what.join('; ')}</td></tr>`;
  }).join('');
  const strength = standingsRows();
  return `${seasonPanel(true)}${weekTable()}${strength.length ? `<div class="panel"><h3>Roster strength from here</h3><p class="cap">How many points a week each team should score from here if nobody makes another move (its best lineup every day, injuries counted, players in IR from their projected return, a teammate still Out making way before anyone is dropped): the Proj/wk column. Hover a bar for its record and points scored so far.</p>
    ${Charts.hbars(strength, { labelWidth: 130 })}</div>` : ''}
    <h2>Standings</h2><div class="card scroll-x"><table class="tbl"><thead><tr><th>#</th><th>Team</th><th class="r">W-L</th><th class="r" title="Points for: fantasy points this team has scored this season">Scored</th><th class="r" title="Points against: fantasy points scored against this team">Allowed</th><th class="r" title="Points a week from each roster's best daily lineups over the rest of the season, as it stands">Proj/wk</th><th class="r">Waiver</th></tr></thead><tbody>${standings}</tbody></table></div>
    <p class="small muted"><b>Proj/wk</b>: points a week each roster's starters should score over the rest of the season if it is held as is (players in IR activated on their return; a teammate still Out makes way before anyone is dropped).</p>
    ${games ? `<h2>This week</h2><div class="card scroll-x"><table class="tbl"><tbody>${games}</tbody></table></div>` : ''}
    <h2>Recent moves <span class="sub">last four days</span></h2><div class="card scroll-x">${tx ? `<table class="tbl"><tbody>${tx}</tbody></table>` : '<div class="muted">No adds, drops or trades yet.</div>'}</div>
    <p class="small muted" style="margin-top:20px">Values start from the draft board (${esc(d.model.priors_from || '?')}) and move toward each player's actual scoring as games come in. Refreshed every 20 minutes from ESPN.
    <a href="#" id="lock-now">Forget the passphrase on this device</a></p>`;
}

// ----- player card -----
// A game's result for the player card from the game log's flow columns [his team's margin, garbage
// minutes, his minutes in them]: "L 30", plus a blowout chip when the game had BLOWOUT_MIN+ of garbage time.
const BLOWOUT_MIN = 4;
function gameResult(g) {
  if (g[12] == null) return '';
  const res = `${g[12] > 0 ? 'W' : 'L'} ${Math.abs(g[12])}`;
  if (!(g[13] >= BLOWOUT_MIN)) return res;
  const sat = Math.max(0, g[13] - g[14]);
  return `${res} <span class="chip dtd">blowout</span> <span class="muted small">${sat >= 1 ? `sat ${n0(sat)} of ${n0(g[13])} garbage min` : `played all ${n0(g[13])} garbage min`}</span>`;
}

function openPlayer(id) {
  const p = P(id);
  if (!p) return;
  const r = p.ros, i = p.inj;
  const statRows = [['This season', 'season'], ['Last 7 days', 'l7'], ['Last 15 days', 'l15'], ['Last 30 days', 'l30'], ['Last season', 'last'], ['ESPN projection', 'proj']]
    .filter(([, k]) => p.stats[k]).map(([l, k]) => { const s = p.stats[k]; return `<tr><td>${l}</td><td class="r">${s[0]}</td><td class="r">${n1(s[1])}</td><td class="r">${n1(s[2])}</td></tr>`; }).join('');
  const start = S.data.calendar.start, log = (S.data.gamelog || {})[String(id)];
  const recent = log ? log.slice(-10).reverse().map(g => `<tr><td>${dayShort(dayIso(g[0]))}</td><td class="r">${n0(g[2])}</td><td class="r">${n1(g[1])}</td><td>${gameResult(g)}</td></tr>`).join('')
    : (p.recent || []).filter(g => g[0] >= 1).map(g => {
      const day = new Date(isoDate(start).getTime() + (g[0] - 1) * 86400000).toISOString().slice(0, 10);
      return `<tr><td>${dayShort(day)}</td><td class="r">${g[2]}</td><td class="r">${n1(g[1])}</td><td></td></tr>`;
    }).join('');
  const sched = (p.next || []).map(([d, opp, home, tip]) => `<tr><td>${dayShort(d)}</td><td>${home ? 'vs' : '@'} ${esc(opp)}</td><td>${timeLabel(tip)}</td><td class="r">${p.odds && p.odds[d] != null ? Math.round(100 * p.odds[d]) + '%' : ''}</td></tr>`).join('');
  const news = (p.news || []).map(n => `<div class="news"><div class="when">${esc(n.at ? whenLabel(Date.parse(n.at) / 1000) + ' · ' + ago(Date.parse(n.at) / 1000) : '')}${n.kind === 'article' ? ' · ESPN article' : ''}</div>
    <div class="hl">${esc(n.headline)}</div>${n.story ? `<div class="st">${esc(n.story)}</div>` : ''}</div>`).join('');
  const prior = r.mpg != null
    ? `${n1(r.mpg)} min × ${r.rate.toFixed(2)} a minute · ${p.stats.season ? `his ${n1(p.stats.season[1])} min over ${plural(p.stats.season[0], 'game')} (recent ones first) blended with the ${esc(r.prior_from)}'s ${n1(p.proj_mpg)} (${Math.round(100 * (1 - r.prior_weight))}% weight on this season); preseason ${n1(r.prior)} a game` : `the ${esc(r.prior_from)}'s preseason minutes and rate (no games yet this season)`}`
    : r.prior_weight < 1
    ? `${n1(r.prior)} from the ${esc(r.prior_from)}, blended with ${p.stats.season ? n1(p.stats.season[2]) + ' over ' + plural(p.stats.season[0], 'game') : 'this season'} (${Math.round(100 * (1 - r.prior_weight))}% weight on this season)`
    : `${n1(r.prior)} from the ${esc(r.prior_from)} (no games yet this season)`;
  $('#drawer').innerHTML = `<button class="close" id="drawer-close" aria-label="Close">×</button>
    <div class="dr-top" style="--tc:${TEAM_COLOR[p.team] || '#7d7d78'}">${face(p.id, 'xl')}<div><h3>${esc(p.name)} ${statusChip(p)}</h3>
    <div class="muted">${esc(p.team)} · ${esc(p.pos.join('/'))} · ${esc(ownerLabel(p))}${p.owner ? '' : (p.fa === 'WAIVERS' && p.waiver_until ? ' · on waivers until ' + esc(whenLabel(p.waiver_until)) : ' · can be added now')} · ${n1(p.own)}% owned on ESPN</div></div></div>
    ${gameBars(p.id)}
    ${p.note ? `<div class="banner small" style="margin-top:10px">${esc(p.note)}</div>` : ''}
    ${i || p.status !== 'ACTIVE' ? `<div class="sec"><div class="h">Injury</div><dl class="kv">
      <dt>ESPN tag</dt><dd>${esc(p.status.replace(/_/g, ' ').toLowerCase())}${p.status === 'OUT' ? ' (can go in an IR slot)' : ''}</dd>
      ${i ? `<dt>Report</dt><dd>${esc([i.status, i.side, i.type, i.detail].filter(Boolean).join(' · '))}</dd>
      <dt>Expected back</dt><dd>${i.return ? esc(dayLabel(i.return)) + ' (ESPN estimate)' : '–'}</dd>
      <dt>Updated</dt><dd>${i.updated ? esc(whenLabel(Date.parse(i.updated) / 1000)) : '–'}</dd>` : ''}</dl>
      ${i && i.short ? `<p class="small">${esc(i.short)}</p>` : ''}${i && i.long && i.long !== i.short ? `<p class="small muted">${esc(i.long)}</p>` : ''}</div>` : ''}
    ${takesFor([p.id]).length ? `<div class="sec"><div class="h">Analyst take</div>${takesFor([p.id]).map(takeBlock).join('')}</div>` : ''}
    ${p.rank ? `<div class="sec"><div class="h">League rank</div><div class="ranks">
      <div><b>${p.rank.total ? '#' + p.rank.total : '–'}</b><span>total points so far</span></div>
      <div><b>${p.rank.pg ? '#' + p.rank.pg : '–'}</b><span>${p.rank.pg ? 'per game so far' : `per game: ${p.rank.gp} of ${p.rank.team_gp || 0} games, needs 60%`}</span></div>
      <div><b>${p.rank.ros_pg ? '#' + p.rank.ros_pg : '–'}</b><span>per game, rest of season</span></div>
      <div><b>${p.rank.ros ? '#' + p.rank.ros : '–'}</b><span>value, rest of season</span></div></div>
      <p class="small muted">Against every player the HQ tracks. Rest-of-season per game is the projection, which blends a short start with his preseason number, so it ranks everyone.</p></div>` : ''}
    <div class="sec"><div class="h">Rest of season</div><dl class="kv">
      <dt>Per game</dt><dd><b>${n1(r.fppg)}</b> · ${prior}</dd>
      ${r.limit ? `<dt>Minutes limit</dt><dd>${Object.keys(r.limit).length} game${Object.keys(r.limit).length === 1 ? '' : 's'} through ${dayShort(Object.keys(r.limit).sort().pop())} at ${Math.round(100 * Math.min(...Object.values(r.limit)))}% of his points a game (season note); those games don't count toward his minutes</dd>` : ''}
      <dt>Games</dt><dd>${n1(r.games)} expected of ${r.team_games} left${r.absent ? ` · ${n1(r.absent)} missed while Out` : ''} · ${n1(r.playoff_games)} in the playoff weeks</dd>
      ${p.lineup ? `<dt>Starts</dt><dd><b>${n0(p.lineup.starts)}</b> expected in your lineup, ${n0(p.lineup.points)} points from them</dd>` : ''}
      <dt>Ceiling</dt><dd><b>${n0(r.ceiling)}</b> in his 1-in-10 game${r.ceiling / Math.max(r.fppg, 1) > 1 + 2.9 / Math.sqrt(Math.max(r.fppg, 5)) + 0.03 ? ' · spikier than most at his average' : ''}</dd>
      <dt>Upside</dt><dd><b>${n1(r.upside)}</b> a game as pickups judge him${r.role > r.fppg + 0.3 ? ` · ${n1(r.role)} if his last 3 games' minutes hold` : ''}</dd>
      <dt>Value</dt><dd><b>${n0(r.value)}</b> points above a waiver pickup${r.bar ? ` (break-even ${n1(r.bar)} per game)` : ''}; ${n0(r.value_up)} at his upside</dd>
      <dt>This week</dt><dd>${p.lineup ? `${plural(p.lineup.week_games, 'game')}, ${n1(p.lineup.week_starts)} expected starts, ${n1(p.lineup.week_points)} points from them`
        : `${plural(p.week.games, 'game')}, ${n1(p.week.points)} expected points if he starts them all`}</dd></dl></div>
    ${sched ? `<div class="sec"><div class="h">Next games</div><table class="tbl"><thead><tr><th>Day</th><th>Game</th><th>Tip</th><th class="r">Plays</th></tr></thead><tbody>${sched}</tbody></table></div>` : ''}
    ${statRows ? `<div class="sec"><div class="h">Fantasy points</div><table class="tbl"><thead><tr><th></th><th class="r">GP</th><th class="r">Min</th><th class="r">Per game</th></tr></thead><tbody>${statRows}</tbody></table></div>` : ''}
    ${recent ? `<div class="sec"><div class="h">Latest games</div><table class="tbl"><thead><tr><th>Day</th><th class="r">Min</th><th class="r">Points</th><th>Result</th></tr></thead><tbody>${recent}</tbody></table>
      ${log && log.some(g => g[13] >= BLOWOUT_MIN) ? `<p class="small muted">Blowout: ${BLOWOUT_MIN}+ minutes of garbage time (a 4th-quarter lead of 25 with 9+ minutes left, 20 with 6+, 15 after, that never closed). "Sat 7 of 12" means 12 minutes of garbage time and he was on the bench for 7, which is why his minutes ran short; the projections still count those games as they are.</p>` : ''}</div>` : ''}
    ${news ? `<div class="sec"><div class="h">News</div>${news}</div>` : ''}`;
  $('#drawer').hidden = false;
  $('#scrim').hidden = false;
  $('#drawer').scrollTop = 0;
  $('#drawer-close').focus();
}
function closeDrawer() { $('#drawer').hidden = true; $('#scrim').hidden = true; }

// ---------- what changed since the last visit ----------
function computeChanges() {
  const d = S.data;
  const watch = new Set(myRoster().map(e => e.id));
  for (const p of freeAgents().sort((a, b) => b.ros.value - a.ros.value).slice(0, 40)) watch.add(p.id);
  for (const r of d.stash.list) watch.add(r.id);
  const snap = {};
  for (const id of watch) { const p = P(id); if (p) snap[id] = [p.status, p.owner]; }
  const prev = S.prev, out = [];
  const label = s => ({ ACTIVE: 'healthy', DAY_TO_DAY: 'day-to-day', OUT: 'Out', SUSPENSION: 'suspended' }[s] || s);
  if (prev && prev.snap) {
    for (const [id, [status, owner]] of Object.entries(snap)) {
      const was = prev.snap[id], p = P(id);
      if (!was) continue;
      const mine = p.owner === me() ? ' <span class="muted">(yours)</span>' : '';
      if (was[0] !== status) out.push(`<b>${esc(p.name)}</b>${mine}: ${label(was[0])} → <b>${label(status)}</b>`);
      if (was[1] === 0 && owner && owner !== me()) out.push(`<b>${esc(p.name)}</b> was picked up by ${esc(abbr(owner))}`);
    }
  }
  S.changes = out;
  setItem('hq.seen', JSON.stringify({ at: d.generated, snap }));
}

// ---------- loading ----------
async function fetchData() {
  if (IS_LOCAL) {
    try {
      const r = await fetch('data.json?t=' + Date.now(), { cache: 'no-store' });
      if (r.ok) return await r.json();
    } catch (e) { /* fall through to the encrypted copy */ }
  }
  if (!S.key) { const e = new Error('no passphrase'); e.code = 'nokey'; throw e; }
  const r = await fetch('data.enc?t=' + Date.now(), { cache: 'no-store' });
  if (!r.ok) throw new Error('could not load data.enc (HTTP ' + r.status + ')');
  return JSON.parse(await hqDecrypt(await r.arrayBuffer(), S.key));
}

let loading = false;
// Loads the latest published data (on open, every 5 minutes, when the tab comes back). Quiet.
async function refresh(first) {
  if (loading) return;
  loading = true;
  try {
    await loadData(first);
  } catch (e) {
    if (e.code === 'nokey' || e.code === 'badkey') {
      showLock(e.code === 'badkey' ? 'That passphrase did not open the data.' : '');
    } else if (!S.data) {
      $('#view').innerHTML = `<div class="banner bad">Could not load the data: ${esc(e.message)}. Try again in a minute.</div>`;
    }
  } finally {
    loading = false;
  }
}

// Fetches the data and redraws the page if it is newer. Returns whether it was.
async function loadData(first) {
  const d = await fetchData();
  const changed = !S.data || d.generated !== S.data.generated;
  S.data = d;
  if (changed) {
    if (first) S.prev = getJSON('hq.seen');
    computeChanges();
    showApp();
    render();
    if (!first) freshFlash();
  } else {
    freshness();
  }
  return changed;
}

let toastTimer = null;
// ms 0 keeps it up until the next toast
function toast(kind, head, sub, ms = 5000) {
  const el = $('#toast');
  el.className = 'toast show ' + kind;
  el.innerHTML = `<b>${esc(head)}</b>${sub ? `<span>${esc(sub)}</span>` : ''}`;
  el.hidden = false;
  clearTimeout(toastTimer);
  if (ms) toastTimer = setTimeout(() => { el.classList.remove('show'); setTimeout(() => { el.hidden = true; }, 300); }, ms);
}

function showLock(msg) {
  S.data = null;
  $('#lock').hidden = false;
  $('#view').innerHTML = '';
  $('#tabs').hidden = true;
  $('#fresh').hidden = true;
  $('#lock-error').hidden = !msg;
  $('#lock-error').textContent = msg || '';
  $('#lock-input').focus();
}
function showApp() {
  $('#lock').hidden = true;
  $('#tabs').hidden = false;
  $('#fresh').hidden = false;
}

function boot() {
  if (location.hash.startsWith('#k=')) {
    S.key = decodeURIComponent(location.hash.slice(3));
    setItem('hq.key', S.key);
    history.replaceState(null, '', location.pathname + location.search);
  } else {
    S.key = getItem('hq.key');
  }
  S.tab = getItem('hq.tab') || 'home';
  S.tab = OLD_TABS[S.tab] || S.tab;
  S.rtab = getItem('hq.rtab') || 'values';
  S.ptab = getItem('hq.ptab') || 'adds';
  S.ltab = getItem('hq.ltab') || 'standings';
  Charts.install();
  S.ttab = getItem('hq.ttab') || 'ideas';
  S.lu = getItem('hq.lu') === 'plan' ? 'plan' : 'mine';
  Object.assign(S.st, getJSON('hq.stats') || {});

  $('#tabs').addEventListener('click', e => {
    const b = e.target.closest('button[data-tab]');
    if (!b) return;
    S.tab = b.dataset.tab;
    setItem('hq.tab', S.tab);
    render();
    window.scrollTo(0, 0);
  });
  $('#fresh').addEventListener('click', freshDetails);
  $('#view').addEventListener('click', e => {
    const t = e.target.closest('[data-sub],[data-wtab],[data-lu],[data-wt],[data-rtab],[data-ttab],[data-mkind],[data-pos],[data-who],[data-srange],[data-sper],[data-sview],[data-ssort],[data-pid],[data-goto],[data-dismiss],[data-unhide],[data-hw],[data-hd],[data-hv],#lock-now');
    if (!t) return;
    if (t.dataset.srange != null) { S.st.range = t.dataset.srange; saveStats(); render(); return; }
    if (t.dataset.sper != null) { S.st.per = t.dataset.sper; saveStats(); render(); return; }
    if (t.dataset.sview != null) { S.st.view = t.dataset.sview; saveStats(); render(); return; }
    if (t.dataset.ssort != null) {
      S.st.dir = S.st.sort === t.dataset.ssort ? -S.st.dir : (t.dataset.ssort === 'name' ? 1 : -1);
      S.st.sort = t.dataset.ssort; render(); return;
    }
    if (t.dataset.hw) { S.hw = t.dataset.hw; S.hd = null; render(); return; }
    if (t.dataset.hd) { S.hd = t.dataset.hd; render(); return; }
    if (t.dataset.hv) { const [side, v] = t.dataset.hv.split(':'); setItem('hq.hv.' + side, v); render(); return; }
    if (t.dataset.dismiss != null) { setHidden(t.dataset.dismiss, true); render(); return; }
    if (t.dataset.unhide) { e.preventDefault(); setHidden(null, false); render(); return; }
    if (t.dataset.goto) { e.preventDefault(); go(t.dataset.goto); return; }
    if (t.id === 'lock-now') { e.preventDefault(); setItem('hq.key', null); S.key = null; showLock(''); return; }
    if (t.dataset.wtab != null) { S.wtab = t.dataset.wtab; render(); return; }
    if (t.dataset.wt) { setItem('hq.wt', t.dataset.wt); render(); return; }
    if (t.dataset.lu != null) { S.lu = t.dataset.lu; setItem('hq.lu', S.lu); render(); return; }
    if (t.dataset.rtab != null) { S.rtab = t.dataset.rtab; setItem('hq.rtab', S.rtab); render(); return; }
    if (t.dataset.sub) { const [k, v] = t.dataset.sub.split(':'); S[k] = v; setItem('hq.' + k, v); render(); return; }
    if (t.dataset.mkind != null) { S.mkind = t.dataset.mkind; render(); return; }
    if (t.dataset.ttab != null) { S.ttab = t.dataset.ttab; setItem('hq.ttab', S.ttab); render(); return; }
    if (t.dataset.pos != null) { S.pos = t.dataset.pos; render(); return; }
    if (t.dataset.who != null) { S.who = t.dataset.who; render(); return; }
    if (t.dataset.pid) openPlayer(t.dataset.pid);
  });
  $('#view').addEventListener('input', e => {
    if (e.target.id === 'q') { S.q = e.target.value.trim(); $('#wlist').innerHTML = waiverList(); }
    if (e.target.id === 'sq') { S.q = e.target.value.trim(); $('#slist').innerHTML = statsTable(); }
  });
  $('#view').addEventListener('change', e => {
    if (e.target.id === 'instant') { S.instant = e.target.checked; $('#wlist').innerHTML = waiverList(); }
    if (e.target.id === 'swho') { S.st.who = e.target.value; saveStats(); render(); }
    if (e.target.id === 'sonteam') { S.st.onTeam = e.target.checked; saveStats(); $('#slist').innerHTML = statsTable(); }
    if (e.target.id === 'sfrom' || e.target.id === 'sto') {
      S.st[e.target.id === 'sfrom' ? 'from' : 'to'] = e.target.value; S.st.range = 'custom'; saveStats(); render();
    }
  });
  $('#drawer').addEventListener('click', e => { if (e.target.id === 'drawer-close') closeDrawer(); });
  $('#scrim').addEventListener('click', closeDrawer);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDrawer(); });
  $('#lock-form').addEventListener('submit', e => {
    e.preventDefault();
    S.key = $('#lock-input').value.trim();
    if ($('#lock-remember').checked) setItem('hq.key', S.key);
    $('#lock-input').value = '';
    refresh(true);
  });
  document.addEventListener('load', e => { const f = e.target.closest && e.target.closest('.face'); if (f) f.classList.add('ok'); }, true);
  document.addEventListener('error', e => { if (e.target.closest && e.target.closest('.face')) e.target.remove(); }, true);   // no headshot: his initials stay
  setInterval(tickClocks, 15 * 1000);
  refresh(true);
  // every minute: update the status; load new data every 5 minutes, or every minute once a pull is due
  let tick = 0;
  setInterval(() => {
    if (!S.data) return;
    freshness();
    if (++tick % 5 === 0 || pullState().state !== 'ok') refresh(false);
  }, 60 * 1000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(false); });
}

boot();
