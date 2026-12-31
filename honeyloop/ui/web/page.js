/* The app calls HL.show(state) and collects what was clicked with HL.take(). Everything in `state`
   may contain text read from the screen, so it goes through esc() before it becomes HTML. */
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const out = [], say = (...a) => out.push(a);
let S = {quests: [], next: [], line: [], fields: {}, news: [], givers: {}}, who = null, held = null, still = false;
const big = n => n >= 1e9 ? +(n / 1e9).toFixed(1) + 'B' : n >= 1e6 ? +(n / 1e6).toFixed(1) + 'M' : n >= 1e4 ? +(n / 1e3).toFixed(1) + 'k' : n.toLocaleString('en');
const pct = g => g.done ? 100 : g.need ? Math.min(99, 100 * g.have / g.need) : 0;
const bar = g => `<div class="gl"><b>${esc(g.name)}</b><span>${g.done ? 'done' : g.need ? `${big(g.have)} of ${big(g.need)}` : 'not done yet'}</span></div><div class="bar ${g.done ? 'done' : ''}"><i style="width:${pct(g)}%"></i></div>`;
/* Only touch the page where something changed, and never a list or text box that is in use. */
const busy = id => { const a = document.activeElement; return a && /SELECT|INPUT/.test(a.tagName) && $(id).contains(a); };
const seen = {}, draw = (id, html) => { if (seen[id] !== html && !busy(id)) { seen[id] = html; $(id).innerHTML = html; return true; } };
const text = (id, t) => { if (seen[id] !== t) { seen[id] = t; $(id).textContent = t; } };

/* ---- where things are on the mountain ---- */
const SPOT = {hive: () => HIVE(S.hive || 1), clock: [745, 350], blue: [1090, 440], red: [180, 420], blueberrydis: [1000, 560], strawberrydis: [520, 560],
  treatdis: [120, 660], antpass: [250, 660], robopass: [560, 260], normalmm: [450, 230], megamm: [760, 230], extrememm: [600, 90], wintermm: [860, 230], commando: [90, 420], tunnelbear: [1120, 350],
  stockings: [760, 590], feast: [300, 380], gingerbread: [120, 600], snowmachine: [1090, 470], candles: [150, 450], samovar: [860, 300], lidart: [700, 60]};
const spot = (kind, place) => { const p = (kind == 'bear' ? BEAR : POS)[place] || SPOT[place] || SPOT.hive; return typeof p == 'function' ? p() : p; };
let from = HIVE(1), to = from, t0 = 0, takes = 0, trip = '';
const put = (x, y, flip) => { $('flyer').setAttribute('transform', `translate(${x} ${y - 16})${flip ? ' scale(-1 1)' : ''}`);
  const w = +$('bub').firstElementChild.getAttribute('width') / 2; $('bub').setAttribute('transform', `translate(${Math.min(1190 - w, Math.max(10 + w, x))} ${y - 66})`); };
const bubble = t => { $('bub').style.opacity = t ? 1 : 0; if (!t) return; $('bubt').textContent = t; const w = t.length * 9.5 + 26, r = $('bub').firstElementChild; r.setAttribute('x', -w / 2); r.setAttribute('width', w); };
const BUB = {field: 'Tokens and pollen!', hive: 'Making honey', bear: 'Hello!', job: 'Working on it'};
const fly = () => {
  const s = spot(S.kind, S.place), id = [S.kind, S.place, S.via].join();
  if (id == trip) { takes = Math.max(takes, S.seconds * 1000 || 0); return; }
  const here = trip.split(',').slice(0, 2).join() == [S.kind, S.place].join();
  trip = id; if (here && S.via != 'cannon') return;
  if (!here) { from = to; to = s; } t0 = performance.now(); takes = S.seconds * 1000 || 2600;
  const [x, y] = from, [u, v] = to, c = S.via == 'cannon';
  $('rt').setAttribute('d', c ? `M${x} ${y}Q${(x + GUN[0]) / 2} ${Math.max(y, GUN[1]) + 45} ${GUN[0]} ${GUN[1]}Q${(GUN[0] + u) / 2} ${Math.min(v, GUN[1]) - 210} ${u} ${v}` : `M${x} ${y}Q${(x + u) / 2} ${Math.max(y, v) + 40} ${u} ${v}`);
  $('rt').setAttribute('class', 'rt on' + (c ? ' red' : '')); bubble('');
};
let last = 0;
const tick = now => { requestAnimationFrame(tick);
  if (document.hidden || $('pg-home').hidden || S.run != 'run' || now - last < 30) return; last = now;
  const p = $('rt'); if (!p.getAttribute('d')) return put(...to);
  const n = p.getTotalLength(), q = Math.min(1, (now - t0) / takes), a = p.getPointAtLength(n * q), b = p.getPointAtLength(Math.min(n, n * q + 2));
  if (q < 1 && !still) put(a.x, a.y, b.x > a.x); else { put(...to); bubble(BUB[S.kind] || ''); $('rt').classList.remove('on'); } };

/* ---- home ---- */
const hex = '<svg width="26" height="26" viewBox="-11 -11 22 22"><path d="M0-10 8.700-5V5L0 10-8.700 5V-5z" fill="#d99a1c"/></svg>';
const flower = k => `<svg width="34" height="34" viewBox="-11 -11 22 22"><g fill="${F[k] ? F[k][2][0] : '#ffc629'}"><circle cy="-6" r="4.500"/><circle cy="6" r="4.500"/><circle cx="-6" r="4.500"/><circle cx="6" r="4.500"/></g><circle r="3.500" fill="#1b1a14"/></svg>`;
const dot = n => n.kind == 'hive' ? hex : n.kind == 'bear' && FACE[n.place] ? face(n.place, 36) : ART[n.art] ? pic(n.art, 34) : flower(n.place);
const TOP = {off: 'Ready to start', pause: 'Paused', bad: 'Stopped'};
const home = () => {
  text('what', TOP[S.run] || S.title); text('why', S.run == 'off' ? 'Press Start when you are in the game.' : S.run == 'pause' ? 'Press Resume to go on.' : S.run == 'bad' ? '' : S.why);
  $('stop').hidden = S.run != 'bad'; text('stopwhy', S.message); text('ran', S.ran || '0 min'); text('trips', S.trips); text('bagt', S.bag == null ? 'backpack' : `${Math.round(S.bag)}% full`);
  draw('comb', [...Array(18)].map((_, i) => `<path transform="translate(${10 + i * 7.800} ${i % 2 ? 29 : 15})" d="M0-9 7.800-4.500V4.500L0 9-7.800 4.500V-4.500z" fill="${i < (S.bag || 0) * .18 ? i % 3 ? '#ffc629' : '#ffd84d' : '#1b1a1470'}"/>`).join(''));
  $('worldbox').classList.toggle('night', !!S.night); $('gun').classList.toggle('off', !S.cannon);
  document.querySelectorAll('.isle').forEach(e => { const f = S.fields[e.dataset.f] || {}; e.classList.toggle('off', !!f.locked); });
  document.querySelectorAll('.hive path:first-child').forEach((e, i) => e.setAttribute('fill', i + 1 == (S.hive || 1) ? '#d99a1c' : '#7a5230'));
  const g = S.quests.filter(q => q.goals.length).map(q => ({q, g: q.goals.filter(x => !x.done).sort((a, b) => pct(b) - pct(a))[0]}));
  draw('goals', g.map(({q, g}) => `<div class="goal">${face(q.giver, 44)}<div>${bar(g || {name: q.title, done: true})}</div></div>`).join('') || '<p class="empty">Your quests show up here once HoneyLoop has read the quest log.</p>');
  const now = S.run == 'run' && S.title ? [{kind: S.kind, place: S.place, art: S.art, title: S.title, why: S.why}] : [];
  draw('route', [...now, ...S.next].map((n, i) => `<li class="${i || !now.length ? '' : 'now'}"><div class="dot">${dot(n)}</div><div><h3>${esc(n.title)}</h3><small>${esc(n.why)}</small></div><em>${now.length && !i ? 'now' : i == now.length ? 'next' : 'then'}</em></li>`).join('') || '<li><div class="dot">' + hex + '</div><div><h3>Nothing planned yet</h3><small>Press Start and the plan shows up here.</small></div></li>');
  if (draw('news', S.news.map(([t, l, c]) => `<li><time>${esc(t)}</time><span class="${c}">${esc(l)}</span></li>`).join('') || '<li>Nothing yet.</li>')) $('news').scrollTop = 1e6;
  if (S.run == 'run' && S.kind) fly(); else if (S.run != 'pause') bubble(''); if (!$('card').hidden) card(pick);
};
let pick = null;
const card = k => { pick = k; const f = S.fields[k] || {}; $('card').hidden = false; text('cn', F[k][0]); text('cb', F[k][1] ? `Needs ${F[k][1]} bees. You have ${S.bees}.` : 'Open to everyone.');
  text('cw', f.why || ''); text('next', S.wish == k ? `${F[k][0]} is next. Undo` : 'Farm here next'); $('next').hidden = !!f.locked;
  document.querySelectorAll('.isle').forEach(e => e.classList.toggle('sel', e.dataset.f == k)); };
const isleOf = e => e.target.closest('.isle');
$('world').onclick = e => isleOf(e) && card(isleOf(e).dataset.f);
$('world').onkeydown = e => { if (isleOf(e) && (e.key == 'Enter' || e.key == ' ')) { e.preventDefault(); card(isleOf(e).dataset.f); } };
$('cx').onclick = () => { $('card').hidden = true; document.querySelectorAll('.isle').forEach(e => e.classList.remove('sel')); };
$('next').onclick = () => { S.wish = S.wish == pick ? null : pick; say('wish', S.wish); card(pick); };
$('again').onclick = () => say('start');

/* ---- a finished quest ---- */
const cheer = c => { const o = $('cheer'); draw('cf', face(FACE[c.giver] ? c.giver : 'black', 130)); text('ct', `${c.title} is done!`); text('cp', `Handed in to ${S.givers[c.giver]?.name || 'the bear'}. On to the next one.`); o.hidden = false;
  if (!still) for (let i = 0; i < 70; i++) { const h = document.createElement('i'); h.style.cssText = `left:50%;top:46%;background:${['#ffc629', '#ffd84d', '#d99a1c', '#f7f2e4', '#4fa8f6'][i % 5]};width:${14 + i % 4 * 9}px`; o.append(h); const a = i / 70 * 18.85, d = 180 + i * 7;
    h.animate([{transform: 'translate(-50%,-50%) scale(.2)', opacity: 1}, {transform: `translate(${Math.cos(a) * d}px,${Math.sin(a) * d * .6}px) rotate(${i * 40}deg)`, opacity: 1, offset: .6}, {transform: `translate(${Math.cos(a) * d * 1.1}px,${Math.sin(a) * d * .6 + 420}px) rotate(${i * 70}deg)`, opacity: 0}], {duration: 2600, easing: 'cubic-bezier(.15,.7,.4,1)', fill: 'forwards'}).onfinish = () => h.remove(); }
  clearTimeout(o.t); o.t = setTimeout(() => o.hidden = true, 3400); };
$('cheer').onclick = () => $('cheer').hidden = true;

/* ---- the quest line ---- */
const inner = k => face(k, 46).replace(/^<svg[^>]*>|<\/svg>$/g, '');
const body = k => `<svg viewBox="0 0 46 66" aria-hidden="true"><path d="M8 66q-2-28 15-28t15 28z" fill="${FACE[k][0]}"/><ellipse cx="23" cy="58" rx="8" ry="11" fill="${FACE[k][1]}" opacity=".7"/>${inner(k)}`;
const crown = '<path d="M12 9l-2-10 7 4 6-7 6 7 7-4-2 10z" fill="#ffc629" stroke="#d99a1c"/>';
const TAG = {complete: ['Ready to hand in', 'g'], active: ['Working', 'h'], missing: ['Visit planned', ''], unreadable: ["Couldn't read it", 'b']};
const quest = k => S.quests.find(q => q.giver == k);
const line = () => {
  if (!S.line.includes(who)) who = S.line[0];
  $('bears').parentNode.classList.toggle('none', !S.line.length);
  if (held === null) { const x = $('bears').scrollLeft;
    if (draw('bears', S.line.map((k, i) => { const q = quest(k), g = q && q.goals.find(o => !o.done), n = S.givers[k].name; return `<div class="bb ${k == who ? 'sel' : ''}" draggable="true" data-i="${i}"><div class="bubble">${!q ? 'Waiting in line' : q.state == 'complete' ? 'All done! Come and see me' : g ? `${esc(g.name)}<div class="bar"><i style="width:${pct(g)}%"></i></div>` : 'Come and see me'}</div><button data-b="${k}" aria-label="${n}"><div class="hopb">${body(k)}${i ? '' : crown}</svg></div></button><div class="plinth" style="height:${198 - i * 14}px"><b>${i + 1}</b>${n}<div class="mv"><button data-m="-1" aria-label="Move ${n} forward" ${i ? '' : 'disabled'}>←</button><button data-m="1" aria-label="Move ${n} back" ${i < S.line.length - 1 ? '' : 'disabled'}>→</button></div></div></div>`; }).join('') || '<p class="ink">Nobody is in the line. Add a bear below.</p>')) $('bears').scrollLeft = x; }
  const q = quest(who), [t, c] = q ? TAG[q.state] : ['Not read yet', ''];
  draw('detail', who ? `${face(who, 110)}<div><h2>${S.givers[who].name}${q && q.title ? ': ' + esc(q.title) : ''} <span class="tag ${c}">${t}</span></h2>${q ? q.goals.map(bar).join('') : ''}<p style="margin:8px 0 12px">${esc(S.givers[who].note)}</p><button class="go ghost" id="drop">Take out of the line</button></div>` : '');
  const rest = Object.keys(S.givers).filter(k => !S.line.includes(k)); $('resting').hidden = !rest.length;
  draw('away', rest.map(k => `<button data-add="${k}">${face(k, 44)}Add ${S.givers[k].name}</button>`).join(''));
  const o = S.options; draw('opts', !o ? '' : [['kill', 'Fight bugs for quests', 'Goes to the right field when a quest asks for bugs, even if they are off under Jobs.'], ['jobs', 'Use machines for quests', 'Boosters, clocks and dispensers, when a quest asks to use them.'], ['smart', 'Nearly done first', 'Finishes goals that need under 15 minutes first, and leaves those that take more than 4 hours for last. Learns how fast each field is for you.'], ['event', 'Event quests', 'Asks everyone in your line once a day for an extra quest, and hands them in. During Beesmas these unlock machines.'], ['goo', 'Gumdrops are in slot', 'For goo quests it drops them while farming. 0 leaves goo to you.', 1, 0, 7, ''], ['gumdrops', 'Gumdrops to use at most', 'Each time you press Start.', 50, 0, 5000, ''], ['ants', 'Play the Ant Challenge for quests', 'For quests that ask for ants or Ant Field pollen.'], ['tickets', 'Tickets for Ant Passes', 'The most it may spend each time you press Start. Passes cost 10 each; 0 buys nothing.', 10, 0, 1000, ''], ['check_minutes', 'Check progress every', 'Opens the quest log to see what is left.', 1, 1, 60, ' min']]
    .map(([k, n, d, by, lo, hi, u]) => `<div class="opt"><div><h3>${n}</h3><p>${d}</p></div>${by ? `<div class="count"><button data-k="${k}" data-v="${Math.max(lo, o[k] - by)}" aria-label="${n}: less">−</button><b>${o[k]}${u}</b><button data-k="${k}" data-v="${Math.min(hi, o[k] + by)}" aria-label="${n}: more">+</button></div>` : `<button class="sw" role="switch" aria-checked="${o[k]}" data-k="${k}" aria-label="${n}"></button>`}</div>`).join(''));
};
const setLine = l => { S.line = l; say('line', l); line(); };
const move = (a, b) => { const l = [...S.line], [x] = l.splice(a, 1); l.splice(b, 0, x); who = x; setLine(l); };
const Q = $('bears');
Q.onclick = e => { const m = e.target.closest('[data-m]'), b = e.target.closest('[data-b]'); if (m) { const i = +m.closest('.bb').dataset.i; move(i, i + +m.dataset.m); } else if (b) { who = b.dataset.b; line(); } };
Q.ondragstart = e => { const b = e.target.closest('.bb'); held = +b.dataset.i; b.classList.add('drag'); e.dataTransfer.setData('text/plain', ''); };
Q.ondragover = e => e.preventDefault();
Q.ondrop = e => { e.preventDefault(); const t = e.target.closest('.bb'), h = held; held = null; if (t && h !== null) move(h, +t.dataset.i); };
Q.ondragend = () => { held = null; seen.bears = null; line(); };
$('detail').onclick = e => e.target.id == 'drop' && setLine(S.line.filter(k => k != who));
$('away').onclick = e => { const b = e.target.closest('[data-add]'); if (b) { who = b.dataset.add; setLine([...S.line, who]); } };
$('opts').onclick = e => { const b = e.target.closest('[data-k]'); if (!b) return; const k = b.dataset.k; S.options[k] = b.dataset.v == null ? !S.options[k] : +b.dataset.v; say('option', k, S.options[k]); line(); };

