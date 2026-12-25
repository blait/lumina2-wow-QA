// Boxes at fixed places; every line starts and ends exactly on a box edge.
const D={zone:[],box:[],line:[]},at={};
const zone=(x,y,w,h,c,t,s='')=>D.zone.push({x,y,w,h,c,t,s});
const box=(id,x,y,w,h,c,t,d,f='')=>{at[id]={x,y,w,h};D.box.push({x,y,w,h,c,t,d,f})};
// side: l r t b, p = position along that side (0..1)
const pt=(id,s,p)=>{const b=at[id];return s==='l'?[b.x,b.y+b.h*p]:s==='r'?[b.x+b.w,b.y+b.h*p]:s==='t'?[b.x+b.w*p,b.y]:[b.x+b.w*p,b.y+b.h]};
const line=(a,sa,pa,b,sb,pb,label,o={})=>D.line.push({a:pt(a,sa,pa),b:pt(b,sb,pb),label,...o});
function draw(W,H){const r=document.querySelector('#d');r.style.cssText=`position:relative;width:${W}px;height:${H}px`;
 const e=(c,s,h)=>{const n=document.createElement('div');n.className=c;for(const k in s)n.style.setProperty(k,s[k]);n.innerHTML=h;r.append(n);return n},px=o=>({left:o.x+'px',top:o.y+'px',width:o.w+'px',height:o.h+'px'});
 for(const z of D.zone)e('z',{...px(z),'--c':z.c},`<h2>${z.t}</h2><p>${z.s}</p>`);
 let g='<defs><marker id="m" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#33404f"/></marker></defs>';
 for(const l of D.line)g+=`<path d="M${l.a}${(l.via||[]).map(p=>'L'+p).join('')}L${l.b}" fill="none" stroke="#33404f" stroke-width="1.8" ${l.dash?'stroke-dasharray="6 5"':''} marker-end="url(#m)" ${l.both?'marker-start="url(#m)"':''}/>`;
 const s=document.createElement('div');s.innerHTML=`<svg width="${W}" height="${H}" style="position:absolute;inset:0">${g}</svg>`;r.append(s.firstChild);
 for(const b of D.box)e('b',{...px(b),'--c':b.c},`<b>${b.t}</b><span>${b.d}</span>${b.f?`<code>${b.f}</code>`:''}`);
 for(const l of D.line)if(l.label){const x=l.lx??(l.a[0]+l.b[0])/2,y=l.ly??(l.a[1]+l.b[1])/2;e('t',{left:x+'px',top:y+'px'},l.label)}}
