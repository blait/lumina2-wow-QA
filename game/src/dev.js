// Developer launch presets, as most studios have in test builds: they only set up a starting situation.
// Launch with  EMBERFALL.app --args -build rc -preset lowhp
import * as D from './data.js';
import * as W from './world.js';
const PRESETS = {
  start: { scenario: 'fresh' }, sanctuary: { scenario: 'sanctuary' }, combat: { scenario: 'combat' }, duel: { scenario: 'combat', spawn: [['skeleton', 1]] }, horde: { scenario: 'horde', hero: { level: 8, hpPotions: 10, mpPotions: 10 } }, archers: { scenario: 'archers' }, loot: { scenario: 'loot' }, chest: { scenario: 'chest' }, gate: { scenario: 'gate' },
  boss: { scenario: 'boss' }, boss_half: { scenario: 'boss', bossHp: 500 }, boss_weak: { scenario: 'boss', bossHp: 100 }, lowhp: { scenario: 'sanctuary', hero: { hpPct: 30 } }, lowmana: { scenario: 'sanctuary', hero: { mpPct: 5 } }, poor: { scenario: 'sanctuary', hero: { gold: 10 } }, nopotion: { scenario: 'sanctuary', hero: { hpPotions: 0, hpPct: 50 } },
  nearlevel: { scenario: 'combat', spawn: [['skeleton', 1]], hero: { xp: 99 } }, quest9: { scenario: 'combat', spawn: [['skeleton', 1]], quest: { count: 9 } }, statpoints: { scenario: 'sanctuary', hero: { statPoints: 5, level: 2 } }, bag: { scenario: 'sanctuary', items: [['weapon', 'rare'], ['armor', 'magic']] }, field: { scenario: 'hunt', hero: { level: 4, hpPotions: 8, mpPotions: 8 } }, dying: { scenario: 'horde', hero: { hpPct: 10, gold: 100, hpPotions: 0 } },
};
export function applyPreset(g, name) {
  const SC = { // scenario -> [zone cell, start options]
    fresh: { }, sanctuary: { empty: true }, combat: { empty: true, at: [26, 31], spawn: [['skeleton', 3]] }, horde: { empty: true, at: [26, 31], spawn: [['skeleton', 5], ['ghoul', 5], ['archer', 2]] }, archers: { empty: true, at: [26, 31], spawn: [['archer', 3]] }, loot: { empty: true, at: [26, 31], loot: true }, chest: { empty: true, at: [8, 12] }, boss: { at: [48, 29], quest: 1, hero: { level: 8 }, bossOnly: true }, gate: { empty: true, at: [35, 29], quest: 0 }, hunt: { at: [19, 31] },
  };
  // the red dots a player sees on the minimap, as a screen direction and distance
  const radar = () => { const h = g.hero; if (g.screen !== 'play' || !h) return []; const c = g.project(h.x, 0, h.z); return g.mobs.filter(m => !m.dead && Math.abs(m.x - h.x) < 39 && Math.abs(m.z - h.z) < 31).map(m => { const k = Math.min(1, 5 / Math.hypot(m.x - h.x, m.z - h.z)), p = g.project(h.x + (m.x - h.x) * k, 0, h.z + (m.z - h.z) * k), l = Math.hypot(p.x - c.x, p.y - c.y) || 1; return { dist: +Math.hypot(m.x - h.x, m.z - h.z).toFixed(1), ux: +((p.x - c.x) / l).toFixed(3), uy: +((p.y - c.y) / l).toFixed(3), boss: !!m.def.boss, zone: W.zoneAt(m.x, m.z)?.name, reach: W.zoneAt(m.x, m.z)?.id !== 'throne' || W.gateOpen }; }).sort((a, b) => a.dist - b.dist); };
  const fixture = (o = {}) => {
    const c = SC[o.scenario] || SC.fresh; if (o.scenario === 'title') { if (!o.keepSave) localStorage.removeItem('emberfall.save'); g.screen = 'title'; g.ui.closeAll(); g.ui.onScreen(); return; } if (!o.keepSave) localStorage.removeItem('emberfall.save');
    g.start({ seed: o.seed ?? 7, empty: !!c.empty || c.bossOnly }); const h = g.hero, H = { ...c.hero, ...o.hero }; const at = c.at; if (at) { const p = W.nearestWalk(at[0] * 2, at[1] * 2); h.x = p[0]; h.z = p[1]; }
    if (H.level) { h.lvl = H.level; h.str = h.vit = h.ene = 10 + (H.level - 1) * 2; } if (H.xp != null) h.xp = H.xp; if (H.statPoints != null) h.pts = H.statPoints; if (H.gold != null) h.gold = H.gold; if (H.hpPotions != null) h.pots.hp = H.hpPotions; if (H.mpPotions != null) h.pots.mp = H.mpPotions;
    if (c.hero?.level) { h.eq.weapon = D.makeItem(6, 'weapon', 'rare'); h.eq.armor = D.makeItem(6, 'armor', 'rare'); }
    for (const [slot, rarity] of o.items || []) h.inv.push(D.makeItem(3, slot, rarity)); g.calc(); h.hp = H.hpPct != null ? Math.max(1, Math.round(h.maxHp * H.hpPct / 100)) : h.maxHp; h.mp = H.mpPct != null ? Math.round(h.maxMp * H.mpPct / 100) : h.maxMp;
    if (c.quest != null) { g.quest.stage = c.quest; W.setGate(c.quest >= 1); g.gateY = c.quest >= 1 ? 3.3 : 0; g.gate.position.y = g.gateY; } if (o.quest) { Object.assign(g.quest, o.quest); }
    if (c.bossOnly) { const b = g.spawn('boss', 53 * 2, 29 * 2); if (o.bossHp) b.hp = Math.min(b.maxHp, o.bossHp); } let i = 0; for (const [t, n, elite] of o.spawn || c.spawn || []) for (let k = 0; k < n; k++) { const a = (i++) * 2.399 + .6, r = 5.5 + (i % 4) * .8, p = W.nearestWalk(h.x + Math.sin(a) * r, h.z + Math.cos(a) * r); if (p) g.spawn(t, ...p, { elite, aggro: !o.passive }); }
    if (c.loot || o.loot) { const L = [{ gold: 25 }, { item: D.makeItem(3, 'weapon', 'rare') }, { item: D.makeItem(3, 'armor', 'magic') }, { pot: 'hp' }]; L.forEach((d, k) => g.drop(h.x + Math.sin(k * 1.57 + .4) * 3.6, h.z + Math.cos(k * 1.57 + .4) * 3.6, d)); }
    h.sync(); g.camPos = null; g.ui.dirty = true; g.ev('fixture', { scenario: o.scenario }); return;
  };
  if (PRESETS[name]) fixture(PRESETS[name]);
}
