import { Game } from './game.js';
import { UI } from './ui.js';
import { loadAll } from './world.js';
import { applyPreset } from './dev.js';
import { params } from './data.js';
const g = new Game(document.getElementById('c')), ui = new UI(g); ui.onScreen();
loadAll(p => { const e = document.getElementById('pg'); if (e) e.textContent = Math.round(p * 100); }).then(() => { g.build(); g.screen = 'title'; ui.onScreen(); requestAnimationFrame(g.loop); applyPreset(g, params.get('preset')); }).catch(e => { g.errors.push(String(e)); document.getElementById('ui').textContent = '로딩 실패: ' + e; console.error(e); });
