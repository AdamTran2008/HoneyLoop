/* What the app calls, after all pages are defined. */
const PAGES = {home, quests: line, gather, jobs, planters, hive: hivePage, unlocks};
globalThis.HL = {
  show(s) { const c = s.cheer; delete s.cheer; Object.assign(S, s); still = !!S.still; document.body.classList.toggle('still', still);
    for (const p in PAGES) $('pg-' + p).hidden = p != S.page; PAGES[S.page](); if (c) cheer(c); },
  take() { return JSON.stringify(out.splice(0)); },
};
$('bub').style.opacity = 0; put(...from); requestAnimationFrame(tick);
