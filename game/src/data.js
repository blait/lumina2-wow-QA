// Static game data. Everything tunable lives here so QA can reason about expected values.
export const params = new URLSearchParams(location.search);

export const BUILDS = {
  'stable': { version: '1.0.0', label: '안정 빌드', bugs: [] },
  'rc': { version: '1.1.0-rc1', label: '릴리스 후보 (결함 주입)', bugs: ['potion_no_heal', 'shop_no_check', 'hud_hp_stuck', 'load_loses_gold', 'whirl_no_cd'] },
  'rc2': { version: '1.1.0-rc2', label: '릴리스 후보 2 (다른 결함 주입)', bugs: ['fireball_free', 'gold_lost', 'equip_no_stat', 'levelup_no_points', 'quest_skip_archer'] },
};
export const BUG_INFO = {
  potion_no_heal: '생명력 물약을 마시면 소모만 되고 회복되지 않음',
  shop_no_check: '골드가 부족해도 구매되어 골드가 음수가 됨',
  hud_hp_stuck: '생명력 구슬 UI가 실제 생명력을 반영하지 않음',
  load_loses_gold: '불러오기 후 골드가 0이 됨',
  whirl_no_cd: '회오리 베기 재사용 대기시간이 적용되지 않음',
  fireball_free: '화염구가 마나를 소모하지 않음',
  gold_lost: '골드를 주워도 소지금이 늘지 않음',
  equip_no_stat: '장비를 착용해도 능력치가 변하지 않음',
  levelup_no_points: '레벨이 올라도 능력치 포인트를 받지 못함',
  quest_skip_archer: '해골 궁수 처치가 퀘스트에 집계되지 않음',
};
const b = BUILDS[params.get('build')] || BUILDS.stable;
export const BUILD = { ...b, bugs: params.get('bugs') ? params.get('bugs').split(',').filter(x => BUG_INFO[x]) : b.bugs };
export const bug = id => BUILD.bugs.includes(id);

let s = 1;
export const seedRng = v => { s = (v >>> 0) || 1; };
export const rnd = () => { s |= 0; s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
export const rr = (a, b) => a + rnd() * (b - a);
export const ri = (a, b) => Math.floor(rr(a, b + 1));
export const pick = a => a[Math.floor(rnd() * a.length)];

export const MOBS = {
  skeleton: { name: '해골 전사', model: 'skeleton', hp: 34, dmg: [4, 7], speed: 3.1, range: 1.7, atk: 1.5, xp: 22, r: .45, h: 1.95, aggro: 9, anims: ['attack1', 'attack2'], hitAt: .3, snd: 'bone' },
  archer: { name: '해골 궁수', model: 'archer', hp: 24, dmg: [4, 7], speed: 2.8, range: 9, atk: 2.2, xp: 26, r: .45, h: 1.95, aggro: 11, anims: ['shoot'], hitAt: .55, ranged: true, snd: 'bone' },
  ghoul: { name: '구울', model: 'ghoul', hp: 22, dmg: [3, 5], speed: 4.7, range: 1.5, atk: 1.1, xp: 18, r: .45, h: 1.6, aggro: 10, anims: ['attack1', 'attack2'], hitAt: .3, snd: 'flesh' },
  boss: { name: '잿불군주 말가로스', model: 'boss', hp: 900, dmg: [14, 22], speed: 3, range: 3.2, atk: 2, xp: 500, r: 1.1, h: 3.5, aggro: 15, anims: ['attack1', 'attack2'], hitAt: .33, boss: true, snd: 'boss' },
};

export const SKILLS = {
  fireball: { key: 'RMB', name: '화염구', icon: '🔥', mana: 10, cd: .5, mult: 1.7, desc: '커서 방향으로 폭발하는 화염구를 던진다.' },
  whirl: { key: '1', name: '회오리 베기', icon: '🌀', mana: 18, cd: 4, mult: .75, desc: '회전하며 주위의 모든 적을 벤다.' },
  leap: { key: '2', name: '도약 강타', icon: '⚒️', mana: 20, cd: 6, mult: 2.2, desc: '커서 위치로 뛰어올라 내려찍어 기절시킨다.' },
  nova: { key: '3', name: '서리 폭발', icon: '❄️', mana: 22, cd: 8, mult: .9, desc: '주변의 적을 얼려 느리게 만든다.' },
};
export const POTION = { hp: { name: '생명력 물약', key: 'Q', frac: .45, price: 20 }, mp: { name: '마나 물약', key: 'E', frac: .5, price: 15 }, cd: 1, max: 20 };
export const DODGE = { key: 'Space', cd: 1.2, dist: 5 };

export const RARITY = {
  normal: { name: '일반', color: '#d8d8d8', k: 1, affix: 0, w: 58 },
  magic: { name: '마법', color: '#6f8dff', k: 1.25, affix: 1, w: 28 },
  rare: { name: '희귀', color: '#ffe14d', k: 1.6, affix: 2, w: 11 },
  legendary: { name: '전설', color: '#ff8a24', k: 2.2, affix: 3, w: 3 },
};
export const SLOTS = {
  weapon: { name: '무기', icon: '🗡️', model: 'it_weapon', bases: ['낡은 대검', '기사의 장검', '처형인의 칼날', '잿불 대검'] },
  armor: { name: '갑옷', icon: '🛡️', model: 'it_armor', bases: ['녹슨 흉갑', '사슬 갑옷', '성기사 판금', '잿불 흉갑'] },
  helm: { name: '투구', icon: '⛑️', model: 'it_helm', bases: ['가죽 두건', '강철 투구', '뿔 투구', '군주의 면갑'] },
  ring: { name: '반지', icon: '💍', model: 'it_ring', bases: ['구리 반지', '은 반지', '룬 반지', '망자의 인장'] },
};
const AFFIX = [['str', '힘', 2, 5], ['vit', '활력', 2, 5], ['ene', '정신력', 2, 5], ['crit', '치명타 확률 %', 2, 6]];
let uid = 1;
export function makeItem(lvl = 1, slot, rarity) {
  slot ||= pick(Object.keys(SLOTS));
  if (!rarity) { let r = rnd() * 100; for (const k in RARITY) { if ((r -= RARITY[k].w) <= 0) { rarity = k; break; } } rarity ||= 'normal'; }
  const R = RARITY[rarity], tier = Math.min(3, Math.floor(lvl / 3) + (rarity === 'legendary' ? 2 : rnd() < .3 ? 1 : 0));
  const it = { id: uid++, slot, rarity, name: SLOTS[slot].bases[tier], lvl, stats: {} };
  const p = (4 + lvl * 1.6) * R.k;
  if (slot === 'weapon') it.stats.dmg = Math.round(p * rr(.85, 1.15));
  if (slot === 'armor') it.stats.armor = Math.round(p * 1.4 * rr(.85, 1.15));
  if (slot === 'helm') it.stats.armor = Math.round(p * .7 * rr(.85, 1.15));
  if (slot === 'ring') it.stats[pick(['str', 'vit', 'ene'])] = Math.max(2, Math.round(p * .4));
  const pool = [...AFFIX];
  for (let i = 0; i < R.affix; i++) { const [k, , a, z] = pool.splice(Math.floor(rnd() * pool.length), 1)[0]; it.stats[k] = (it.stats[k] || 0) + Math.round(rr(a, z) * R.k); }
  it.value = Math.round((6 + lvl * 3) * R.k * R.k);
  return it;
}
export const STAT_NAMES = { dmg: '공격력', armor: '방어력', str: '힘', vit: '활력', ene: '정신력', crit: '치명타 확률 %' };
export const xpFor = l => Math.round(100 * Math.pow(l, 1.35));

// --- level layout: 1 cell = 2 m -------------------------------------------------
export const CELL = 2, GW = 60, GH = 42;
export const ZONES = [
  { id: 'sanctuary', name: '잿불 성소', r: [2, 26, 12, 36], safe: true, go: [8, 31] },
  { id: 'passage', name: '침묵의 회랑', r: [13, 30, 17, 32], go: [15, 31] },
  { id: 'crypt', name: '망자의 납골당', r: [18, 22, 34, 36], go: [20, 31] },
  { id: 'stairs', name: '뼈의 통로', r: [21, 17, 23, 21], go: [22, 19] },
  { id: 'ossuary', name: '유골 안치소', r: [16, 5, 29, 16], go: [22, 14] },
  { id: 'hall2', name: '숨겨진 통로', r: [13, 10, 15, 11], go: [14, 10] },
  { id: 'vault', name: '잊힌 보물고', r: [4, 6, 12, 14], go: [10, 10] },
  { id: 'gateway', name: '군주의 문', r: [35, 28, 40, 30], go: [36, 29] },
  { id: 'throne', name: '잿불 옥좌', r: [41, 20, 57, 38], boss: true, go: [43, 29] },
];
export const GATE = { x: 38, y: 29 };
export const PACKS = [ // type, cell, n, elite
  ['skeleton', 21, 29, 3], ['ghoul', 27, 33, 3], ['skeleton', 27, 26, 3], ['archer', 31, 25, 2], ['skeleton', 31, 32, 2, true], ['archer', 32, 34, 1],
  ['ghoul', 22, 12, 4], ['skeleton', 18, 8, 3], ['archer', 26, 7, 3], ['skeleton', 27, 13, 2, true], ['ghoul', 8, 10, 3],
];
export const PROPS = [ // model, cellX, cellY, rotDeg, blocking radius (m), scale
  ...[[4, 28], [10, 28], [4, 34], [10, 34]].map(([x, y]) => ['pillar', x, y, 0, .8]),
  ...[[21, 25], [26, 24.5], [31, 27.5], [22, 34], [26, 30], [31, 29.5]].map(([x, y], i) => [i % 3 === 1 ? 'pillar_broken' : 'pillar', x, y, i * 40 * (i % 3 === 1), i % 3 === 1 ? 1 : .8]),
  ...[[19, 7.5], [26, 9.5], [19, 13.5], [26, 13]].map(([x, y], i) => [i % 2 ? 'pillar_broken' : 'pillar', x, y, i * 70 * (i % 2), .9]),
  ...[[44, 23], [49, 22], [54, 23], [44, 35], [49, 36], [54, 35]].map(([x, y]) => ['pillar', x, y, 0, .8]),
  ['brazier', 5.6, 27, 0, .5], ['brazier', 5.6, 35, 0, .5], ['brazier', 34, 27.2, 0, .5], ['brazier', 34, 30.8, 0, .5], ['brazier', 19, 22.8, 0, .5], ['brazier', 24, 36, 0, .5], ['brazier', 17, 16, 0, .5], ['brazier', 29, 6, 0, .5], ['brazier', 5, 7, 0, .5],
  ['brazier', 46, 26, 0, .5], ['brazier', 46, 32, 0, .5], ['brazier', 53, 26, 0, .5], ['brazier', 53, 32, 0, .5],
  ['statue', 2.6, 29, 90, .8], ['statue', 2.6, 33, 90, .8], ['statue', 57, 27, -90, .8, 1.35], ['statue', 57, 31, -90, .8, 1.35],
  ...[[24, 23], [27, 23], [30, 23]].map(([x, y]) => ['sarcophagus', x, y, 0, 1.15]), ['sarcophagus', 19, 35, 90, 1.15], ['sarcophagus', 28, 16, 90, 1.1], ['sarcophagus', 20, 5.6, 90, 1.1],
  ...[[23, 27.5], [24.5, 27.5], [28, 28.5], [29.5, 35.5], [33.5, 23]].map(([x, y], i) => ['grave', x, y, (i * 37) % 30 - 15, .5]),
  ['grave', 23, 6.2, 5, .5], ['grave', 25, 6.2, -8, .5],
  ['candles', 3, 31, 0, 0], ['candles', 24, 24.2, 0, 0], ['candles', 30, 24.2, 50, 0], ['candles', 7, 6.4, 0, 0], ['candles', 17, 6, 0, 0], ['candles', 16.5, 30.3, 0, 0],
  ['bones', 20, 26.8, 0, 0], ['bones', 25, 35, 60, 0], ['bones', 32, 31.5, 120, 0], ['bones', 17, 11, 0, 0], ['bones', 24, 9, 90, 0], ['bones', 28, 11, 200, 0], ['bones', 48, 33, 0, 0], ['bones', 51, 25, 80, 0], ['bones', 22, 18.5, 0, 0], ['bones', 14.3, 31.8, 30, 0],
  ['rubble', 18.5, 24, 0, 0], ['rubble', 33.5, 35.5, 90, 0], ['rubble', 29, 15, 0, 0], ['rubble', 16.5, 14, 40, 0], ['rubble', 42, 21, 0, 0], ['rubble', 56, 37, 40, 0], ['rubble', 4.5, 13.5, 0, 0], ['rubble', 11.5, 35.6, 0, 0],
  ['crate', 11.6, 27, 12, .6], ['crate', 11.7, 28.1, -8, .6], ['crate', 3, 26.8, 0, .6], ['crate', 12, 7, 0, .6], ['crate', 11.9, 13.4, 20, .6],
];
export const BREAKABLES = [[2.8, 35.5], [3.6, 35.9], [19, 32.8], [33.8, 33], [28.6, 24.6], [17, 9.5], [28.8, 9], [5, 13], [5.8, 13.6], [9, 6.6], [20, 16], [25.5, 16]].map(([x, y], i) => ({ type: i % 2 ? 'urn' : 'barrel', x, y }));
export const CHESTS = [{ x: 6, y: 10, rot: 90, tier: 'rare' }, { x: 33, y: 36, rot: 180, tier: 'magic' }, { x: 29, y: 12, rot: -90, tier: 'magic' }];
export const SHRINE = { x: 7, y: 27.6 }, MERCHANT = { x: 4.2, y: 31 };
export const TORCH_EVERY = 4;
