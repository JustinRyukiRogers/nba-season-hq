// The page's faces and pictures: player headshots in team colors, the win chance, the week's race, the season
// against the league, form and range. Loaded after charts.js and before app.js, whose helpers (P, team, me, esc,
// n0...) these use when they are called. Same rules as charts.js: --c-1 is you (or above his average), --c-neg
// is them (or below it), gray is everyone else, numbers in text ink, a tooltip on every mark.

const TEAM_COLOR = {
  ATL: '#e03a3e', BOS: '#00844a', BRK: '#8a8d8f', CHO: '#00788c', CHI: '#ce1141', CLE: '#a3264f', DAL: '#0064b1', DEN: '#f5b81c',
  DET: '#1d5fd1', GSW: '#fdb927', HOU: '#ce1141', IND: '#fdbb30', LAC: '#c8102e', LAL: '#7a4bb8', MEM: '#5d76a9', MIA: '#c4204b',
  MIL: '#1f8a4c', MIN: '#3e7fb5', NOP: '#b4975a', NYK: '#f58426', OKC: '#0a84d6', ORL: '#0a7ec2', PHI: '#2f6fd6', PHO: '#e56020',
  POR: '#e03a3e', SAC: '#7b4fb0', SAS: '#9aa1a6', TOR: '#d3264a', UTA: '#6a5acd', WAS: '#d6304a',
};

// "Trey Murphy III" -> "Murphy", "Darius Acuff Jr." -> "Acuff"
function lastName(p) {
  const w = String((p && p.name) || '').split(' ').filter(x => !/^(jr\.?|sr\.?|ii|iii|iv|v)$/i.test(x));
  return w.length > 1 ? w.slice(1).join(' ') : w[0] || '';
}
// A headshot from ESPN's public image server on his team's color, over his initials: they show until the
// picture loads, and stay if there is none (boot() removes a picture that fails). No referrer is sent.
function face(id, cls = '') {
  const p = P(id);
  if (!p) return '';
  const ini = p.name.split(' ').slice(0, 2).map(w => w[0]).join('');
  return `<span class="face ${cls}" style="--tc:${TEAM_COLOR[p.team] || '#7d7d78'}" aria-hidden="true"><b>${esc(ini)}</b>`
    + `<img src="https://a.espncdn.com/combiner/i?img=/i/headshots/nba/players/full/${encodeURIComponent(id)}.png&w=130&h=95&cb=1" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer"></span>`;
}

// His name, or just the last one where a phone has no room (style.css picks).
function nameFit(p) { return `<span class="full">${esc(p.name)}</span><span class="short">${esc(lastName(p))}</span>`; }

// ---------- win chance ----------
// The projected margin against how far final margins have landed from the forecast with that many points still
// to play (advice.WIN_SPREAD, measured by research/season_review/win_odds.py).
function winSpread() { return (S.data.model || {}).win_spread || 3.2; }
function normCdf(z) {
  const t = 1 / (1 + 0.2316419 * Math.abs(z)), d = 0.3989423 * Math.exp(-z * z / 2);
  const p = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274))));
  return z > 0 ? 1 - p : p;
}
function winChance(margin, left) {
  if (left < 1) return margin > 0 ? 1 : margin < 0 ? 0 : 0.5;
  return normCdf(margin / (winSpread() * Math.sqrt(left)));
}
function pct(p) { return p > 0.99 ? '99%+' : p < 0.01 ? '<1%' : Math.round(100 * p) + '%'; }

// ---------- finished weeks ----------
function weekScores() {               // [{period, pts: {team: points}, opp: {team: opponent}}], finished weeks, oldest first
  const by = {};
  for (const m of S.data.league.matchups) {
    if (m.winner === 'UNDECIDED' || m.home == null || m.away == null) continue;
    const w = by[m.period] = by[m.period] || { period: m.period, pts: {}, opp: {} };
    w.pts[m.home] = m.home_pts; w.pts[m.away] = m.away_pts;
    w.opp[m.home] = m.away; w.opp[m.away] = m.home;
  }
  return Object.values(by).sort((a, b) => a.period - b.period);
}
function resultOf(w, tid) { const a = w.pts[tid], b = w.pts[w.opp[tid]]; return a > b ? 'W' : a < b ? 'L' : 'T'; }
function formPills(tid) {
  const ws = weekScores().filter(w => w.pts[tid] != null).slice(-5);
  return ws.length ? `<span class="wl" aria-label="Last ${ws.length} weeks">${ws.map(w => {
    const r = resultOf(w, tid);
    return `<i class="${r.toLowerCase()}" data-tip="${esc(`Week ${w.period}: ${n0(w.pts[tid])}–${n0(w.pts[w.opp[tid]])} against ${abbr(w.opp[tid])}`)}">${r}</i>`;
  }).join('')}</span>` : '';
}
// Every team's score against every other team's, every week: the record its scoring alone would have, the wins that
// is worth, and how far the schedule has moved its real record from it.
function luckTable() {
  const ws = weekScores(), t = {};
  for (const w of ws) {
    const ids = Object.keys(w.pts);
    for (const a of ids) {
      const r = t[a] = t[a] || { id: Number(a), w: 0, l: 0, t: 0, exp: 0, won: 0 };
      const beat = ids.filter(b => w.pts[a] > w.pts[b]).length, tied = ids.filter(b => a !== b && w.pts[a] === w.pts[b]).length;
      r.w += beat; r.t += tied; r.l += ids.length - 1 - beat - tied; r.exp += (beat + tied / 2) / (ids.length - 1);
      r.won += { W: 1, L: 0, T: 0.5 }[resultOf(w, a)];
    }
  }
  return Object.values(t).map(r => ({ ...r, luck: r.won - r.exp })).sort((a, b) => b.luck - a.luck);
}

function allPlay(r) { return `${r.w}–${r.l}${r.t ? '–' + r.t : ''}`; }

// Each finished week as a column of dots, one a team: yours in blue and joined up, that week's opponent in red.
function seasonDots() {
  const ws = weekScores(), mine = me();
  if (ws.length < 2) return '';
  const all = ws.flatMap(w => Object.values(w.pts));
  const lo = Math.floor(Math.min(...all) / 200) * 200, hi = Math.ceil(Math.max(...all) / 200) * 200;
  const y = v => 100 - 100 * (v - lo) / (hi - lo), x = i => 100 * (i + 0.5) / ws.length;
  const grid = [];
  for (let g = lo; g <= hi; g += (hi - lo) > 1000 ? 400 : 200) grid.push(g);
  const cols = ws.map((w, i) => {
    const opp = w.opp[mine], rank = Object.values(w.pts).filter(v => v > w.pts[mine]).length + 1, r = resultOf(w, mine);
    const near = Math.abs(y(w.pts[mine]) - y(w.pts[opp])) < 7;        // a close one: side by side, or one dot hides the other
    const dots = Object.entries(w.pts).sort(([a], [b]) => (Number(a) === mine) - (Number(b) === mine) || (Number(a) === opp) - (Number(b) === opp))
      .map(([t, v]) => `<i class="${Number(t) === mine ? 'me' : Number(t) === opp ? 'them' : ''}" style="top:${y(v).toFixed(1)}%${near && Number(t) === opp ? ';transform:translateX(12px)' : ''}"></i>`).join('');
    return `<div class="sd-col" tabindex="0" data-tip="${esc(`Week ${w.period}: you ${n0(w.pts[mine])}, ${ordinal(rank)} of ${Object.keys(w.pts).length}. ${r === 'W' ? 'Beat' : r === 'L' ? 'Lost to' : 'Tied'} ${abbr(opp)}, ${n0(w.pts[opp])}`)}">${dots}</div>`;
  }).join('');
  const line = ws.map((w, i) => `${x(i).toFixed(2)},${y(w.pts[mine]).toFixed(2)}`).join(' ');
  return `<div class="sd"><div class="sd-plot">${grid.map(g => `<span class="grid" style="top:${y(g)}%"><em>${n0(g)}</em></span>`).join('')}
      <div class="sd-in"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><polyline points="${line}"/></svg><div class="sd-cols">${cols}</div></div></div>
    <div class="sd-x">${ws.map(w => { const r = resultOf(w, mine); return `<span>${w.period}<b class="wlb ${r.toLowerCase()}">${r}</b></span>`; }).join('')}</div>
    <div class="legend"><span><i class="key dot me"></i>You</span><span><i class="key dot them"></i>Your opponent</span><span><i class="key dot"></i>Everyone else</span></div></div>`;
}
function luckLine() {
  const t = luckTable(), i = t.findIndex(r => r.id === me());
  if (i < 0) return '';
  const r = t[i], rec = team(me()).record, off = Math.abs(r.luck).toFixed(1);
  const where = i === t.length - 1 ? 'the worst luck in the league' : i === 0 ? 'the best luck in the league' : `${ordinal(i + 1)} luckiest of ${t.length}`;
  return `<div class="lucky"><div><b>${allPlay(r)}</b><span>if you played every team every week</span></div>
    <div><b>${rec.w}–${rec.l}${rec.t ? '–' + rec.t : ''}</b><span>your real record</span></div>
    <div><b>${signed1(r.luck)}</b><span>${Math.abs(r.luck) < 0.05 ? 'wins from the schedule' : `wins from the schedule: ${where}`}</span></div></div>`;
}
function seasonPanel(full) {
  const dots = seasonDots();
  if (!dots) return '';
  const bars = full ? `<h3 style="margin-top:18px">Who the schedule has helped</h3>
    <p class="cap">Real wins minus the wins each team's scores were worth: its record had it played all ${Object.keys(S.data.league.teams).length - 1} others each week.</p>
    ${Charts.hbars(luckTable().map(r => {
    const t = team(r.id);
    return { label: `${t.abbrev} · ${t.record.w}-${t.record.l}`, value: r.luck, text: signed1(r.luck), cls: r.id === me() ? 'mine' : '',
      tip: `${t.abbrev}: ${allPlay(r)} against everyone, worth ${r.exp.toFixed(1)} wins; has ${n1(r.won).replace('.0', '')}` };
  }), { diverging: true, labelWidth: 110 })}` : '';
  return `<div class="panel"><h3>Your season against the league ${full ? '' : '<a href="#" data-goto="league">Everyone →</a>'}</h3>
    <p class="cap">Every team's score each week. Blue is you.</p>${luckLine()}${dots}${bars}</div>`;
}

// ---------- the week's race ----------
// Both sides' running totals through the week: solid is scored, dashed is projected from here, and the shading is
// where a side lands about two times in three (the win chance's spread, on that side's points still to play).
function raceChart(m, A, B) {
  const today = S.data.calendar.today, opp = team(m.opp);
  const past = !m.ahead && m.past ? m.past.me.map((a, i) => [a, m.past.them[i]]).filter(([a, b]) => b && a.date === b.date) : [];
  const days = [...past.map(([a]) => a.date), ...A.lineups.map(a => a.date)], n = days.length;
  if (n < 2) return '';
  const side = (key, V) => {
    const j = key === 'me' ? 0 : 1, solid = [[0, 0]], dash = [], band = [];
    let sum = 0, left = 0;
    past.forEach((p, i) => { sum += p[j].actual; solid.push([i + 1, sum]); });
    if (!m.ahead && m[key].score) sum = m[key].score;       // ESPN's own total, today's live points included
    V.lineups.forEach((lu, i) => {
      const k = past.length + i, live = lu.date === today && !m.ahead && m[key].live;
      if (i === 0) {
        const at = live && live.today ? k + Math.min(0.98, live.today / Math.max(1, live.today + lu.points)) : k;
        if (at > k) solid.push([at, sum]);
        dash.push([at, sum]); band.push([at, sum, sum]);
      }
      sum += lu.points; left += lu.points;
      const sd = winSpread() * Math.sqrt(left);
      dash.push([k + 1, sum]); band.push([k + 1, Math.max(0, sum - sd), sum + sd]);
    });
    return { key, solid, dash, band, total: V.total != null ? V.total : sum };      // the scoreboard's own number
  };
  const two = [side('them', B), side('me', A)];
  const top = Math.ceil(Math.max(...two.flatMap(s => [s.total, ...s.band.map(b => b[2])])) / 100) * 100;
  const X = v => (100 * v / n).toFixed(2), Y = v => (100 - 100 * v / top).toFixed(2);
  const pts = a => a.map(([x, y]) => `${X(x)},${Y(y)}`).join(' ');
  const step = top > 1200 ? 500 : top > 500 ? 250 : 100, grid = [];
  for (let g = step; g < top; g += step) grid.push(g);
  const svg = two.filter(s => s.band.length).map(s => `<polygon class="${s.key}" points="${pts(s.band.map(b => [b[0], b[2]]))} ${pts([...s.band].reverse().map(b => [b[0], b[1]]))}"/>`).join('')
    + two.map(s => `<polyline class="${s.key} dash" points="${pts(s.dash)}"/><polyline class="${s.key}" points="${pts(s.solid)}"/>`).join('');
  const at = (s, k) => { const p = [...s.solid, ...s.dash].filter(q => q[0] <= k + 1e-9); return p[p.length - 1][1]; };
  const strips = days.map((d, i) => `<div class="rc-hit" tabindex="0" data-tip="${esc(`After ${wkday(d)}: you ${n0(at(two[1], i + 1))}, ${opp.abbrev} ${n0(at(two[0], i + 1))}${!m.final && (d >= today || m.ahead) ? ' (projected)' : ''}`)}"></div>`).join('');
  // the two end labels, kept apart when the totals are close
  let ya = Number(Y(two[1].total)), yb = Number(Y(two[0].total));
  if (Math.abs(ya - yb) < 10) { const mid = (ya + yb) / 2, up = ya <= yb ? -5 : 5; ya = mid + up; yb = mid - up; }
  const now = two[1].solid[two[1].solid.length - 1], nowB = two[0].solid[two[0].solid.length - 1];
  const dot = (p, k) => p[0] > 0 ? `<i class="rc-now ${k}" style="left:${X(p[0])}%;top:${Y(p[1])}%"></i>` : '';
  return `<div class="h2h-h">The race <span class="muted">· running total${m.final ? '' : ', shaded where each side lands two times in three'}</span></div>
    <div class="rc"><div class="rc-plot">${grid.map(g => `<span class="grid" style="top:${Y(g)}%"><em>${n0(g)}</em></span>`).join('')}
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label="Running totals: you ${n0(two[1].total)} projected, ${esc(opp.abbrev)} ${n0(two[0].total)}">${svg}</svg>
      ${dot(nowB, 'them')}${dot(now, 'me')}<div class="rc-hits">${strips}</div>
      <span class="rc-end me" style="top:${ya}%">${n0(two[1].total)}</span><span class="rc-end them" style="top:${yb}%">${n0(two[0].total)}</span></div>
      <div class="rc-x">${days.map(d => `<span class="${d === today ? 'on' : ''}">${wkday(d)}</span>`).join('')}</div>
      <div class="legend"><span><i class="key ln me"></i>You</span><span><i class="key ln them"></i>${esc(opp.abbrev)}</span>${m.final ? '' : '<span><i class="key ln dash"></i>Projected</span>'}</div></div>`;
}

// The biggest single games of a finished week, either side's starters.
function bestGames(m, n = 6) {
  const all = ['me', 'them'].flatMap(k => m.past[k].flatMap(d => d.rows.filter(r => r[1] && r[5] && P(r[1])).map(r => ({ k, id: r[1], exp: r[2], pts: r[3], day: d.date }))))
    .sort((a, b) => b.pts - a.pts).slice(0, n);
  return all.length ? `<div class="h2h-h">Biggest games of the week</div>${all.map((g, i) => `<div class="bg ${g.k}" data-pid="${g.id}"><span class="bg-n">${i + 1}</span>${face(g.id, 'm')}
    <div><div class="fo-nm">${esc(P(g.id).name)}</div><div class="fo-meta">${g.k === 'me' ? 'yours' : esc(abbr(m.opp))} · ${esc(dayLabel(g.day))} · expected ${n0(g.exp)}</div></div><b>${n0(g.pts)}</b></div>`).join('')}` : '';
}

// ---------- the next move, with its clock ----------
function untilText(ts) {
  const s = Math.max(0, ts - Date.now() / 1000), h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  return h >= 48 ? `${Math.floor(h / 24)}d ${h % 24}h` : h ? `${h}h ${m}m` : `${m}m`;
}
function tickClocks() {
  for (const el of document.querySelectorAll('[data-until]')) el.textContent = untilText(Number(el.dataset.until));
}
function nextUp() {
  const T = ((S.data.plan || {}).timeline || []).filter(t => !t.by || t.by > Date.now() / 1000), t = T[0];
  if (!t) return '';
  const opens = t.from && t.from > Date.now() / 1000, ts = opens ? t.from : t.by;
  const more = T.length - 1;
  const what = { to_ir: ['Move', 'to IR'], activate: ['Activate', 'from IR'], stash: [t.slot === 'claim' ? 'Claim' : 'Add', 'and stash in IR'], add: [t.slot === 'claim' ? 'Claim' : 'Add', ''] }[t.kind];
  return `<section class="nextup" data-goto="week"><div class="nu-k">Next move${t.provisional ? '<em>provisional</em>' : ''}</div>
    <div class="nu-who">${face(t.id, 'l')}<div><div class="nu-t">${what[0]} ${esc(P(t.id).name)} ${what[1]}</div>
      <div class="nu-s">${esc(t.label)}${t.gain != null ? ` · ${signed(t.gain)} this week` : ''}</div></div></div>
    ${t.drop ? `<div class="nu-who out"><span class="nu-d">drop</span>${face(t.drop)}<div class="nu-o">${esc(P(t.drop).name)}</div></div>` : ''}
    ${ts ? `<div class="nu-c"><b data-until="${ts}">${untilText(ts)}</b><span>${opens ? 'until it opens' : 'left'}</span></div>` : ''}
    <div class="nu-m">${more ? `+${more} more →` : 'Week plan →'}</div></section>`;
}

// ---------- form ----------
const FORM_MIN = 8;                 // games before form or range means anything
function played(id) { return ((S.data.gamelog || {})[String(id)] || []).filter(g => g[2] > 0); }
function mean(xs) { return xs.reduce((a, b) => a + b, 0) / Math.max(1, xs.length); }
function formRows() {               // your players: season average, last five games against it, hottest first
  return myRoster().map(e => P(e.id)).filter(Boolean).map(p => {
    const g = played(p.id), avg = mean(g.map(x => x[1]));
    return { p, g, avg, five: mean(g.slice(-5).map(x => x[1])), off: mean(g.slice(-5).map(x => x[1])) - avg };
  }).filter(r => r.g.length >= FORM_MIN).sort((a, b) => b.off - a.off);
}
function spark(r, n = 12) {
  const g = r.g.slice(-n), top = Math.max(1, ...g.map(x => x[1]));
  return `<span class="spark">${g.map(x => `<i class="${x[1] >= r.avg ? 'up' : 'dn'}" style="height:${Math.max(4, 100 * Math.max(0, x[1]) / top).toFixed(0)}%"></i>`).join('')}
    <u style="bottom:${(100 * r.avg / top).toFixed(0)}%"></u></span>`;
}
function rollingPanel() {
  const rows = formRows();
  if (rows.length < 4) return '';
  const line = r => `<div class="roll" data-pid="${r.p.id}" data-tip="${esc(`${r.p.name}: ${n1(r.five)} a game over his last 5, ${n1(r.avg)} on the season`)}">${face(r.p.id)}
    <span class="nm">${esc(r.p.name)} ${statusChip(r.p)}</span>${spark(r)}<b class="${r.off >= 0 ? 'pos' : 'down'}">${signed1(r.off)}</b></div>`;
  const up = rows.filter(r => r.off > 0).slice(0, 3), down = rows.filter(r => r.off < 0).slice(-3).reverse();
  return `<div class="panel"><h3>Who's rolling, who's not <a href="#" data-goto="team:form">Everyone →</a></h3>
    <p class="cap">Last 5 games against his own season average, with his last 12. Mostly noise from week to week: the projections lean on it only a little.</p>
    ${up.map(line).join('')}${up.length && down.length ? '<div class="roll-gap"></div>' : ''}${down.map(line).join('')}</div>`;
}
function viewForm() {
  const rows = formRows();
  if (!rows.length) return '<div class="card muted">Form needs at least 8 games a player.</div>';
  const N = 10;
  const cell = (r, g) => {
    if (!g) return '<span class="fm-c none"></span>';
    const off = (g[1] - r.avg) / Math.max(12, r.avg * 0.6), k = Math.min(1, Math.abs(off));
    return `<span class="fm-c" style="--k:${Math.round(8 + 62 * k)}%;--h:var(${off >= 0 ? '--c-1' : '--c-neg'})" tabindex="0"
      data-tip="${esc(`${r.p.name}, ${dayShort(dayIso(g[0]))}: ${n0(g[1])} points in ${n0(g[2])} min (${signed(g[1] - r.avg)} on his average)`)}">${n0(g[1])}</span>`;
  };
  const heat = rows.map(r => {
    const g = r.g.slice(-N);
    return `<div class="fm-row" data-pid="${r.p.id}">${face(r.p.id)}<span class="nm">${nameFit(r.p)} ${statusChip(r.p)}</span><span class="fm-a">${n1(r.avg)}</span>
      <span class="fm-g">${Array.from({ length: N - g.length }, () => cell(r)).join('')}${g.map(x => cell(r, x)).join('')}</span>
      <b class="${r.off >= 0.5 ? 'pos' : r.off <= -0.5 ? 'down' : ''}">${signed1(r.off)}</b></div>`;
  }).join('');
  // range: a bad night (1 in 10), the middle half, a big one (1 in 10)
  const q = (xs, p) => { const i = (xs.length - 1) * p, a = Math.floor(i); return xs[a] + (xs[Math.min(xs.length - 1, a + 1)] - xs[a]) * (i - a); };
  const R = rows.map(r => { const s = r.g.map(x => x[1]).sort((a, b) => a - b); return { ...r, lo: q(s, 0.1), a: q(s, 0.25), m: q(s, 0.5), b: q(s, 0.75), hi: q(s, 0.9), best: s[s.length - 1] }; })
    .sort((a, b) => b.m - a.m);
  const top = Math.ceil(Math.max(...R.map(r => r.best)) / 20) * 20, X = v => (100 * Math.max(0, v) / top).toFixed(1), bar = S.data.replacement;
  const ticks = []; for (let t = 0; t <= top; t += 20) ticks.push(t);
  const range = R.map(r => `<div class="rg-row" data-pid="${r.p.id}" tabindex="0" data-tip="${esc(`${r.p.name}: ${n0(r.lo)} on a bad night (1 in 10), usually ${n0(r.a)} to ${n0(r.b)}, ${n0(r.hi)} on a big one (1 in 10); best ${n0(r.best)}`)}">
      ${face(r.p.id)}<span class="nm">${nameFit(r.p)}</span><span class="rg-t"><i class="thin" style="left:${X(r.lo)}%;width:${X(r.hi - Math.max(0, r.lo))}%"></i>
        <i class="mid" style="left:${X(r.a)}%;width:${X(r.b - Math.max(0, r.a))}%"></i><i class="med" style="left:${X(r.m)}%"></i><i class="best" style="left:${X(r.best)}%"></i></span>
      <span class="rg-v">${n0(r.lo)}–${n0(r.hi)}</span></div>`).join('');
  return `<div class="panel"><h3>Last ${N} games</h3>
      <p class="cap">Fantasy points, newest on the right (the last 6 on a phone). Blue is above his own season average, red below, stronger the further off. The last column is his last 5 against his average.</p>
      <div class="scroll-x"><div class="fm"><div class="fm-row head"><span></span><span>Player</span><span class="fm-a">Avg</span><span class="fm-h"><span>older</span><span>newest</span></span><b>Last 5</b></div>${heat}</div></div></div>
    <div class="panel"><h3>Floor and ceiling</h3>
      <p class="cap">Every game he has played this season. The thick bar is his middle half, the thin one runs from a 1-in-10 bad night to a 1-in-10 big one, the notch is his median and the dot his best.
        ${bar ? `The line at ${n0(bar)} is a waiver pickup's average.` : ''}</p>
      <div class="rg">${range}<div class="rg-row axis"><span></span><span></span><span class="rg-t">${ticks.map(t => `<em style="left:${X(t)}%">${t}</em>`).join('')}</span><span></span></div>
        ${bar ? `<div class="rg-row line"><span></span><span></span><span class="rg-t"><u style="left:${X(bar)}%"></u></span><span></span></div>` : ''}</div></div>`;
}
// Every game of the season as a column, for the player card.
function gameBars(id) {
  const g = played(id);
  if (g.length < 3) return '';
  const avg = mean(g.map(x => x[1])), top = Math.max(1, ...g.map(x => x[1]));
  return `<div class="sec"><div class="h">Every game this season <span class="gb-avg">average ${n1(avg)}</span></div><div class="gb">${g.map(x =>
    `<span tabindex="0" data-tip="${esc(`${dayShort(dayIso(x[0]))}: ${n1(x[1])} points in ${n0(x[2])} min`)}"><i style="height:${Math.max(2, 100 * Math.max(0, x[1]) / top).toFixed(1)}%"></i></span>`).join('')}
    <u style="bottom:${(100 * avg / top).toFixed(1)}%"></u></div></div>`;
}

// The best single game one of your starters has had this week (last week's until there is one).
function weekStar() {
  const find = m => {
    if (!m || !m.me) return null;
    const rows = [...((m.past || {}).me || []).flatMap(d => d.rows.filter(r => r[1] && r[5]).map(r => ({ id: r[1], pts: r[3], day: d.date }))),
      ...((m.me.live || {}).rows || []).filter(r => r[3]).map(r => ({ id: r[0], pts: r[2], day: S.data.calendar.today, live: r[4] === 'in' }))];
    return rows.filter(r => P(r.id)).sort((a, b) => b.pts - a.pts)[0] || null;
  };
  const now = find(S.data.matchup), last = now ? null : find(S.data.last_matchup);
  return now ? { ...now, when: 'this week' } : last ? { ...last, when: 'last week' } : null;
}

// Paper for a week won: once per week per browser, and never for anyone who has asked for less motion.
function celebrate(period) {
  const key = 'hq.won', el = $('.h2h');
  if (!el || getItem(key) === String(period) || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  setItem(key, String(period));
  const hue = ['var(--c-1)', 'var(--warning)', 'var(--good)', 'var(--c-neg)', 'var(--ink)'];
  const box = document.createElement('div');
  box.className = 'confetti';
  box.setAttribute('aria-hidden', 'true');
  for (let i = 0; i < 70; i++) {
    const s = document.createElement('i');
    s.style.cssText = `left:${(Math.random() * 100).toFixed(1)}%;background:${hue[i % hue.length]};animation-delay:${(Math.random() * 0.9).toFixed(2)}s;animation-duration:${(1.8 + Math.random() * 1.6).toFixed(2)}s;--dx:${Math.round(Math.random() * 120 - 60)}px;--r:${Math.round(Math.random() * 900)}deg`;
    box.appendChild(s);
  }
  el.appendChild(box);
  setTimeout(() => box.remove(), 4600);
}
