import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { clone as skClone } from 'three/addons/utils/SkeletonUtils.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { CELL, GW, GH, ZONES, GATE, PROPS, BREAKABLES, CHESTS, SHRINE, MERCHANT, rr, params } from './data.js';

const TP = params.get('view') === 'third';
export const assets = { models: {}, props: {}, tex: {} };
export const fadeU = { uHero: { value: new THREE.Vector3() }, uHeroView: { value: new THREE.Vector3() } };
export const walls = new Uint8Array(GW * GH); // 1 = floor
export const zoneAt = (x, z) => { const cx = Math.round(x / CELL), cy = Math.round(z / CELL); return ZONES.find(o => cx >= o.r[0] && cx <= o.r[2] && cy >= o.r[1] && cy <= o.r[3]); };
const floorAt = (cx, cy) => cx >= 0 && cy >= 0 && cx < GW && cy < GH && walls[cy * GW + cx] === 1;
for (const z of ZONES) for (let y = z.r[1]; y <= z.r[3]; y++) for (let x = z.r[0]; x <= z.r[2]; x++) walls[y * GW + x] = 1;

export async function loadAll(progress) {
  const gl = new GLTFLoader(), tl = new THREE.TextureLoader(); let n = 0; const total = 15, tick = () => progress(++n / total);
  const T = async (k, srgb) => { const t = await tl.loadAsync(`./tex/${k}.jpg`); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 8; if (srgb) t.colorSpace = THREE.SRGBColorSpace; assets.tex[k] = t; tick(); };
  await Promise.all([
    ...['floor', 'arena', 'wall', 'rock'].flatMap(k => [T(k + '_c', true), T(k + '_n')]),
    ...['hero', 'skeleton', 'archer', 'ghoul', 'boss', 'merchant'].map(async k => { assets.models[k] = await gl.loadAsync(`./models/${k}.glb`); tick(); }),
    (async () => { const g = await gl.loadAsync('./models/props.glb'); for (const c of [...g.scene.children]) assets.props[c.name] = c; tick(); })(),
  ]);
  const seen = new Set();
  for (const p of Object.values(assets.props)) p.traverse(o => {
    if (!o.isMesh || seen.has(o.material)) return; seen.add(o.material); const m = o.material;
    if (/stone|bone|wood/.test(m.name)) { m.map = assets.tex.rock_c; m.normalMap = assets.tex.rock_n; m.normalScale.set(.8, .8); m.color.multiplyScalar(1.25); }
    fadeable(m);
  });
}

// Walls and tall props dissolve when they stand between the camera and the hero.
function fadeable(m) {
  m.onBeforeCompile = s => {
    Object.assign(s.uniforms, fadeU);
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vFadeV;').replace('#include <project_vertex>', '#include <project_vertex>\nvFadeV = mvPosition.xyz;');
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vFadeV; uniform vec3 uHeroView;')
      .replace('#include <clipping_planes_fragment>', `#include <clipping_planes_fragment>
      { vec2 a = vFadeV.xy / -vFadeV.z, b = uHeroView.xy / -uHeroView.z; float d = distance(a, b);
        float f = (1. - smoothstep(.07, .17, d)) * step(-vFadeV.z, -uHeroView.z - 1.1);
        ivec2 p = ivec2(mod(gl_FragCoord.xy, 4.)); int i = p.x + p.y * 4;
        float t = float((i==0)?0:(i==1)?8:(i==2)?2:(i==3)?10:(i==4)?12:(i==5)?4:(i==6)?14:(i==7)?6:(i==8)?3:(i==9)?11:(i==10)?1:(i==11)?9:(i==12)?15:(i==13)?7:(i==14)?13:5) / 16.;
        if (f * .9 > t) discard; }`);
  };
  m.customProgramCacheKey = () => 'fade';
}

export function prop(name, x, y, rot = 0, scale = 1, h = 0) {
  const o = assets.props[name].clone(); o.position.set(x * CELL, h, y * CELL); o.rotation.y = rot * Math.PI / 180; o.scale.setScalar(scale);
  o.traverse(c => { if (c.isMesh) { c.castShadow = true; c.receiveShadow = true; } }); return o;
}
export function character(name) {
  const g = assets.models[name], o = skClone(g.scene), mats = new Map();
  o.traverse(c => { if (c.isMesh) { c.castShadow = true; c.receiveShadow = true; c.frustumCulled = false; if (!mats.has(c.material)) mats.set(c.material, c.material.clone()); c.material = mats.get(c.material); } });
  return { obj: o, clips: g.animations, mats: [...mats.values()] };
}

export const torchPos = [];
export function buildWorld(scene) {
  const T = assets.tex, std = (c, n, o = {}) => new THREE.MeshStandardMaterial({ map: c, normalMap: n, roughness: .82, metalness: .04, normalScale: new THREE.Vector2(1.3, 1.3), ...o });
  const geo = (list, mat) => {
    const g = new THREE.BufferGeometry(), P = [], N = [], U = [], C = []; for (const q of list) for (const i of [0, 1, 2, 0, 2, 3]) { P.push(...q.p[i]); N.push(...q.n); U.push(...q.u[i]); C.push(...(q.c ? q.c[i] : [1, 1, 1])); }
    g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(N, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(U, 2)); g.setAttribute('color', new THREE.Float32BufferAttribute(C, 3));
    mat.vertexColors = true; const m = new THREE.Mesh(g, mat); m.receiveShadow = true; scene.add(m); return m;
  };
  const fl = [], ar = [], side = [], top = [], h = CELL / 2;
  const isWall = (x, y) => { if (floorAt(x, y)) return false; for (let i = -1; i < 2; i++) for (let j = -1; j < 2; j++) if (floorAt(x + i, y + j)) return true; return false; };
  const height = (x, y) => { if (floorAt(x, y)) return 0; if (!isWall(x, y)) return -1; const front = floorAt(x + 1, y) || floorAt(x, y + 1) || floorAt(x + 1, y + 1); return front || TP ? 3.6 : .75; };
  for (let y = 0; y < GH; y++) for (let x = 0; x < GW; x++) {
    const X = x * CELL, Z = y * CELL;
    if (floorAt(x, y)) {
      const z = zoneAt(X, Z), corner = (i, j) => { let k = 0; for (const [a, b] of [[0, 0], [i, 0], [0, j], [i, j]]) k += floorAt(x + a, y + b) ? 1 : 0; const v = .3 + .7 * k / 4; return [v, v, v]; };
      (z?.boss ? ar : fl).push({ p: [[X - h, 0, Z + h], [X + h, 0, Z + h], [X + h, 0, Z - h], [X - h, 0, Z - h]], n: [0, 1, 0], u: [[X - h, -(Z + h)], [X + h, -(Z + h)], [X + h, -(Z - h)], [X - h, -(Z - h)]].map(a => [a[0] / 4, a[1] / 4]), c: [corner(-1, 1), corner(1, 1), corner(1, -1), corner(-1, -1)] });
      continue;
    }
    const H = height(x, y); if (H < 0) continue;
    top.push({ p: [[X - h, H, Z + h], [X + h, H, Z + h], [X + h, H, Z - h], [X - h, H, Z - h]], n: [0, 1, 0], u: [[X - h, Z + h], [X + h, Z + h], [X + h, Z - h], [X - h, Z - h]].map(a => [a[0] / 4, a[1] / 4]) });
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const H2 = Math.max(0, height(x + dx, y + dy)); if (H2 >= H || height(x + dx, y + dy) < 0) continue;
      const cx = X + dx * h, cz = Z + dy * h, tx = -dy * 1, tz = dx * 1, a = [cx + tx * h, cz + tz * h], b = [cx - tx * h, cz - tz * h], ua = (dx ? a[1] : a[0]) / 4, ub = (dx ? b[1] : b[0]) / 4, lo = [.28, .28, .28], hi = [1, 1, 1];
      side.push({ p: [[a[0], H2, a[1]], [b[0], H2, b[1]], [b[0], H, b[1]], [a[0], H, a[1]]], n: [dx, 0, dy], u: [[ua, H2 / 4], [ub, H2 / 4], [ub, H / 4], [ua, H / 4]], c: [lo, lo, hi, hi] });
      if (H > 2 && (x + y * 3) % 5 === 0 && floorAt(x + dx, y + dy) && (dx > 0 || dy > 0)) torchPos.push({ x: cx, z: cz, dx, dy });
    }
  }
  geo(fl, std(T.floor_c, T.floor_n, { color: 0xb8aca0 })); geo(ar, std(T.arena_c, T.arena_n, { roughness: .6 }));
  const wm = std(T.wall_c, T.wall_n, { side: THREE.DoubleSide }), tm = std(T.rock_c, T.rock_n, { color: 0x2a282c }); fadeable(wm); fadeable(tm);
  const ws = geo(side, wm), tp = geo(top, tm); ws.castShadow = tp.castShadow = true;

  // static props are merged per material
  const stat = new THREE.Group();
  for (const [n, x, y, r, , s] of PROPS) stat.add(prop(n, x, y, r, s || 1));
  for (const t of torchPos) { const o = prop('torch', 0, 0); o.position.set(t.x, 1.9, t.z); o.rotation.y = Math.atan2(t.dx, t.dy); stat.add(o); }
  for (const [x, y, r] of [[3, 25.45, 0], [11, 25.45, 0], [20, 21.45, 0], [26, 21.45, 0], [32, 21.45, 0], [17.4, 24, 90], [20, 4.45, 0], [25, 4.45, 0], [8, 5.45, 0], [44, 19.45, 0], [49, 19.45, 0], [54, 19.45, 0], [40.45, 24, 90], [40.45, 34, 90]]) stat.add(prop('banner', x, y, r));
  stat.add(prop('gate_arch', GATE.x, GATE.y, 90)); stat.updateMatrixWorld(true);
  const by = new Map(); stat.traverse(c => { if (!c.isMesh) return; const g = c.geometry.clone().applyMatrix4(c.matrixWorld); for (const k of Object.keys(g.attributes)) if (!['position', 'normal', 'uv', 'color'].includes(k)) g.deleteAttribute(k); if (g.attributes.color?.itemSize === 4 || g.attributes.color) { const a = g.attributes.color, f = new Float32Array(a.count * 3); for (let i = 0; i < a.count; i++) { f[i * 3] = a.getX(i); f[i * 3 + 1] = a.getY(i); f[i * 3 + 2] = a.getZ(i); } g.setAttribute('color', new THREE.BufferAttribute(f, 3)); } (by.get(c.material) || by.set(c.material, []).get(c.material)).push(g); });
  for (const [m, l] of by) { const M = new THREE.Mesh(mergeGeometries(l), m); M.castShadow = !/fire|rune|lava/.test(m.name); M.receiveShadow = true; scene.add(M); }

  // dust motes
  const n = 900, dp = new Float32Array(n * 3); for (let i = 0; i < n; i++) { const z = ZONES[i % ZONES.length]; dp[i * 3] = rr(z.r[0], z.r[2]) * CELL; dp[i * 3 + 1] = rr(.3, 4); dp[i * 3 + 2] = rr(z.r[1], z.r[3]) * CELL; }
  const dg = new THREE.BufferGeometry(); dg.setAttribute('position', new THREE.BufferAttribute(dp, 3));
  const dust = new THREE.Points(dg, new THREE.PointsMaterial({ color: 0xffa860, size: .045, transparent: true, opacity: .5, blending: THREE.AdditiveBlending, depthWrite: false })); scene.add(dust);
  return { dust };
}
export const lightSpots = () => [...torchPos.map(t => ({ x: t.x + t.dx * .45, y: 2.4, z: t.z + t.dy * .45, i: 16 })), ...PROPS.filter(p => p[0] === 'brazier').map(p => ({ x: p[1] * CELL, y: 1.7, z: p[2] * CELL, i: 26 })), ...PROPS.filter(p => p[0] === 'candles').map(p => ({ x: p[1] * CELL, y: .9, z: p[2] * CELL, i: 6 }))];

// --- navigation: 1 m grid ----------------------------------------------------------
const NW = GW * 2, NH = GH * 2; export const nav = new Uint8Array(NW * NH);
const ni = (x, z) => { const i = Math.floor(x + 1), j = Math.floor(z + 1); return i < 0 || j < 0 || i >= NW || j >= NH ? -1 : j * NW + i; };
export let gateOpen = false;
export function setGate(open) { gateOpen = open; buildNav(); }
const blockers = [];
export function buildNav() {
  blockers.length = 0;
  for (const p of PROPS) if (p[4]) blockers.push([p[1] * CELL, p[2] * CELL, p[4]]);
  for (const c of CHESTS) blockers.push([c.x * CELL, c.y * CELL, .6]);
  blockers.push([SHRINE.x * CELL, SHRINE.y * CELL, 1.05], [MERCHANT.x * CELL, MERCHANT.y * CELL, .5]);
  for (const b of BREAKABLES) if (!b.dead) blockers.push([b.x * CELL, b.y * CELL, .4]);
  for (let j = 0; j < NH; j++) for (let i = 0; i < NW; i++) {
    const x = i - .5, z = j - .5; let ok = floorAt(Math.round(x / CELL), Math.round(z / CELL)) ? 1 : 0;
    if (ok) for (const [bx, bz, r] of blockers) if (Math.hypot(bx - x, bz - z) < r + .42) { ok = 0; break; }
    if (ok && !gateOpen && Math.abs(x - GATE.x * CELL) < .8 && Math.abs(z - GATE.y * CELL) < 3.2) ok = 0;
    if (ok && Math.abs(x - GATE.x * CELL) < .9 && Math.abs(z - GATE.y * CELL) > 1.9 && Math.abs(z - GATE.y * CELL) < 3.2) ok = 0;
    nav[j * NW + i] = ok;
  }
}
export const walk = (x, z) => { const i = ni(x, z); return i >= 0 && nav[i] === 1; };
export function solid(x, z, r = .35) { // continuous collision
  for (const [a, b] of [[r, 0], [-r, 0], [0, r], [0, -r]]) if (!floorAt(Math.round((x + a) / CELL), Math.round((z + b) / CELL))) return true;
  for (const [bx, bz, br] of blockers) if (Math.hypot(bx - x, bz - z) < br + r * .55) return true;
  const gx = Math.abs(x - GATE.x * CELL), gz = Math.abs(z - GATE.y * CELL); if (gx < .6 && (!gateOpen || (gz > 2 && gz < 3.2))) return true;
  return false;
}
export function los(ax, az, bx, bz) { const d = Math.hypot(bx - ax, bz - az), n = Math.ceil(d / .35); for (let i = 1; i < n; i++) if (!walk(ax + (bx - ax) * i / n, az + (bz - az) * i / n)) return false; return true; }
export const floorIn = (x, z) => floorAt(Math.round(x / CELL), Math.round(z / CELL)) && !(!gateOpen && Math.abs(x - GATE.x * CELL) < .5);
export function losWall(ax, az, bx, bz) { const d = Math.hypot(bx - ax, bz - az), n = Math.ceil(d / .4); for (let i = 1; i < n; i++) { const x = ax + (bx - ax) * i / n, z = az + (bz - az) * i / n; if (!floorAt(Math.round(x / CELL), Math.round(z / CELL)) || (!gateOpen && Math.abs(x - GATE.x * CELL) < .5)) return false; } return true; }
export function nearestWalk(x, z, max = 8) { if (walk(x, z)) return [x, z]; for (let r = .5; r <= max; r += .5) for (let a = 0; a < 16; a++) { const X = x + Math.cos(a / 8 * Math.PI) * r, Z = z + Math.sin(a / 8 * Math.PI) * r; if (walk(X, Z)) return [X, Z]; } return null; }
const gS = new Float32Array(NW * NH), from = new Int32Array(NW * NH), stamp = new Int32Array(NW * NH); let run = 0;
export function path(ax, az, bx, bz) {
  const e = nearestWalk(bx, bz), s0 = nearestWalk(ax, az, 3); if (!e || !s0) return null; [bx, bz] = e;
  if (los(ax, az, bx, bz)) return [[bx, bz]];
  const s = ni(...s0), t = ni(bx, bz), tx = t % NW, ty = (t / NW) | 0; run++; const heap = [[0, s]]; gS[s] = 0; stamp[s] = run; from[s] = -1; const closed = new Set();
  const push = n => { heap.push(n); let i = heap.length - 1; while (i) { const p = (i - 1) >> 1; if (heap[p][0] <= heap[i][0]) break;[heap[p], heap[i]] = [heap[i], heap[p]]; i = p; } };
  const pop = () => { const r = heap[0], l = heap.pop(); if (heap.length) { heap[0] = l; let i = 0; for (; ;) { let c = i * 2 + 1; if (c >= heap.length) break; if (c + 1 < heap.length && heap[c + 1][0] < heap[c][0]) c++; if (heap[i][0] <= heap[c][0]) break;[heap[c], heap[i]] = [heap[i], heap[c]]; i = c; } } return r; };
  let ok = false;
  while (heap.length) {
    const [, c] = pop(); if (c === t) { ok = true; break; } if (closed.has(c)) continue; closed.add(c); const x = c % NW, y = (c / NW) | 0;
    for (let dy = -1; dy < 2; dy++) for (let dx = -1; dx < 2; dx++) { if (!dx && !dy) continue; const n = (y + dy) * NW + x + dx; if (nav[n] !== 1 || (dx && dy && (nav[y * NW + x + dx] !== 1 || nav[(y + dy) * NW + x] !== 1))) continue; const g = gS[c] + (dx && dy ? 1.414 : 1); if (stamp[n] === run && g >= gS[n]) continue; stamp[n] = run; gS[n] = g; from[n] = c; push([g + Math.hypot(x + dx - tx, y + dy - ty), n]); }
  }
  if (!ok) return null; const pts = []; for (let c = t; c !== -1; c = from[c]) pts.push([(c % NW) - .5, ((c / NW) | 0) - .5]); pts.reverse(); pts.push([bx, bz]);
  const out = []; let cx = ax, cz = az, i = 0; while (i < pts.length) { let j = Math.min(pts.length - 1, i + 24); while (j > i && !los(cx, cz, ...pts[j])) j--; out.push(pts[j]);[cx, cz] = pts[j]; i = j + 1; } return out;
}
