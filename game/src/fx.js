import * as THREE from 'three';
const MAX = 1400;
export class FX {
  constructor(scene) {
    this.scene = scene; this.p = []; this.tmp = [];
    const g = this.g = new THREE.BufferGeometry(); this.pos = new Float32Array(MAX * 3); this.col = new Float32Array(MAX * 3); this.siz = new Float32Array(MAX);
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3)); g.setAttribute('color', new THREE.BufferAttribute(this.col, 3)); g.setAttribute('size', new THREE.BufferAttribute(this.siz, 1));
    const m = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, vertexColors: true,
      vertexShader: 'attribute float size; varying vec3 c; void main(){ c=color; vec4 v=modelViewMatrix*vec4(position,1.); gl_PointSize=size*620./-v.z; gl_Position=projectionMatrix*v; }',
      fragmentShader: 'varying vec3 c; void main(){ float d=length(gl_PointCoord-.5); float a=smoothstep(.5,0.,d); gl_FragColor=vec4(c*a*a*1.8,a); }' });
    this.pts = new THREE.Points(g, m); this.pts.frustumCulled = false; scene.add(this.pts);
    const c = document.createElement('canvas'); c.width = c.height = 128; const x = c.getContext('2d'), gr = x.createRadialGradient(64, 64, 4, 64, 64, 62); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(.7, 'rgba(255,255,255,.4)'); gr.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = gr; x.fillRect(0, 0, 128, 128); this.soft = new THREE.CanvasTexture(c);
  }
  spawn(x, y, z, vx, vy, vz, life, size, col, grav = 0, drag = 1) { if (this.p.length >= MAX) this.p.shift(); this.p.push({ x, y, z, vx, vy, vz, l: life, L: life, s: size, c: col, g: grav, d: drag }); }
  burst(x, y, z, n, sp, col, o = {}) { for (let i = 0; i < n; i++) { const a = Math.random() * 6.283, b = Math.random() * 2 - .4, s = sp * (.35 + Math.random() * .65); this.spawn(x, y, z, Math.cos(a) * s, b * s * (o.up ?? .8), Math.sin(a) * s, (o.life || .6) * (.5 + Math.random() * .5), (o.size || .16) * (.5 + Math.random()), col, o.g ?? 9, o.d ?? 2); } }
  add(obj, life, fn) { this.scene.add(obj); this.tmp.push({ obj, l: life, L: life, fn }); return obj; }
  ring(x, z, r, color, life = .5, from = .2) { const m = new THREE.Mesh(new THREE.RingGeometry(.86, 1, 48), new THREE.MeshBasicMaterial({ color, transparent: true, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false })); m.rotation.x = -Math.PI / 2; m.position.set(x, .08, z); this.add(m, life, (o, t) => { o.scale.setScalar(r * (from + (1 - from) * (1 - (1 - t) ** 3))); o.material.opacity = 1 - t; }); }
  disc(x, z, r, color, life, op = .5) { const m = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.MeshBasicMaterial({ map: this.soft, color, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false })); m.rotation.x = -Math.PI / 2; m.position.set(x, .06, z); m.scale.setScalar(r); this.add(m, life, (o, t) => { o.material.opacity = op * (1 - t); }); }
  telegraph(x, z, r, life) { const g = new THREE.Group(), a = new THREE.Mesh(new THREE.RingGeometry(.95, 1, 48), new THREE.MeshBasicMaterial({ color: 0xff3010, transparent: true, opacity: .9, depthWrite: false })), b = new THREE.Mesh(new THREE.CircleGeometry(1, 48), new THREE.MeshBasicMaterial({ color: 0xff2000, transparent: true, opacity: .28, depthWrite: false })); g.add(a, b); g.rotation.x = -Math.PI / 2; g.position.set(x, .07, z); a.scale.setScalar(r); this.add(g, life, (o, t) => { b.scale.setScalar(Math.max(.01, r * t)); }); }
  slash(x, z, ang, r, color = 0xffc080, w = 2.4) { const m = new THREE.Mesh(new THREE.RingGeometry(r * .45, r, 28, 1, -w / 2, w), new THREE.MeshBasicMaterial({ color, transparent: true, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false })); m.rotation.x = -Math.PI / 2; m.position.set(x, 1.05, z); m.rotation.z = Math.atan2(-Math.cos(ang), Math.sin(ang)); this.add(m, .16, (o, t) => { o.material.opacity = .75 * (1 - t); o.scale.setScalar(.85 + t * .25); }); }
  light(x, y, z, color, i, life) { const l = this.fl; if (!l) return; l.position.set(x, y, z); l.color.set(color); this.fi = i; this.flL = this.flT = life; }
  update(dt) {
    let n = 0; for (let i = this.p.length - 1; i >= 0; i--) { const p = this.p[i]; if ((p.l -= dt) <= 0) { this.p[i] = this.p[this.p.length - 1]; this.p.pop(); continue; } const k = Math.exp(-p.d * dt); p.vx *= k; p.vy = p.vy * k - p.g * dt; p.vz *= k; p.x += p.vx * dt; p.y += p.vy * dt; p.z += p.vz * dt; if (p.y < .04) { p.y = .04; p.vy *= -.35; } }
    for (const p of this.p) { const f = p.l / p.L; this.pos.set([p.x, p.y, p.z], n * 3); this.col.set([p.c[0] * f, p.c[1] * f, p.c[2] * f], n * 3); this.siz[n++] = p.s * (.4 + .6 * f); }
    this.g.setDrawRange(0, n); for (const k of ['position', 'color', 'size']) this.g.attributes[k].needsUpdate = true;
    for (let i = this.tmp.length - 1; i >= 0; i--) { const t = this.tmp[i]; t.l -= dt; if (t.l <= 0) { this.scene.remove(t.obj); t.obj.traverse(o => { o.geometry?.dispose(); o.material?.dispose?.(); }); this.tmp.splice(i, 1); } else t.fn(t.obj, 1 - t.l / t.L); }
    if (this.fl && this.flL > 0) { this.flL -= dt; this.fl.intensity = Math.max(0, this.fi * this.flL / this.flT); }
  }
}
export const C = { fire: [1, .42, .08], blood: [.75, .04, .03], bone: [.8, .75, .6], ice: [.3, .75, 1], gold: [1, .75, .2], spark: [1, .7, .3], heal: [1, .15, .12], mana: [.2, .35, 1], soul: [.2, .8, 1], ember: [1, .3, .05] };
