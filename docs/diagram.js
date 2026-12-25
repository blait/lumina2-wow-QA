// Small drawing kit: boxes at fixed places with lines that end exactly on their edges, and sequence charts. No libraries.
const mk=(c,s,h,r)=>{const n=document.createElement('div');n.className=c;for(const k in s)n.style.setProperty(k,s[k]);n.innerHTML=h;r.append(n);return n};
const HEAD='<defs><marker id="m" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#33404f"/></marker></defs>';
const svg=(r,W,H,g)=>{const s=document.createElement('div');s.innerHTML=`<svg width="${W}" height="${H}" style="position:absolute;inset:0">${HEAD}${g}</svg>`;r.append(s.firstChild)};
// centred text spills at both ends, so compare the text's own edges with the box
const over=n=>{const R=document.createRange();R.selectNodeContents(n);const a=R.getBoundingClientRect(),b=n.getBoundingClientRect();if(a.top<b.top+3||a.bottom>b.bottom-3||a.left<b.left||a.right>b.right)n.dataset.over=1};
const px=(x,y,w,h)=>({left:x+'px',top:y+'px',width:w+'px',height:h+'px'});
class Diagram{constructor(id,W,H){this.r=document.getElementById(id);this.W=W;this.H=H;this.at={};this.z=[];this.b=[];this.l=[];this.r.style.cssText=`position:relative;width:${W}px;height:${H}px`}
 zone(x,y,w,h,c,t,s='',id){if(id)this.at[id]={x,y,w,h};this.z.push([x,y,w,h,c,t,s])}
 box(id,x,y,w,h,c,t,d='',f='',fill=0){this.at[id]={x,y,w,h};this.b.push([x,y,w,h,c,t,d,f,fill])}
 pt(id,s,p){const b=this.at[id];return s==='l'?[b.x,b.y+b.h*p]:s==='r'?[b.x+b.w,b.y+b.h*p]:s==='t'?[b.x+b.w*p,b.y]:[b.x+b.w*p,b.y+b.h]}
 // straight line; q is worked out so that it stays level or upright
 line(a,sa,p,b,sb,label='',o={}){const A=this.pt(a,sa,p),t=this.at[b];let q=o.q;if(q==null)q=sb==='l'||sb==='r'?(A[1]-t.y)/t.h:(A[0]-t.x)/t.w;if(q<0||q>1)throw Error(`line ${a}->${b} misses its box`);this.l.push({a:A,b:this.pt(b,sb,q),label,...o})}
 draw(){for(const[x,y,w,h,c,t,s]of this.z)mk('z',{...px(x,y,w,h),'--c':c},`<h3>${t}</h3><p>${s}</p>`,this.r);
  svg(this.r,this.W,this.H,this.l.map(l=>`<path d="M${l.a}${(l.via||[]).map(p=>'L'+p).join('')}L${l.b}" fill="none" stroke="#33404f" stroke-width="1.7" ${l.dash?'stroke-dasharray="6 5"':''} marker-end="url(#m)" ${l.both?'marker-start="url(#m)"':''}/>`).join(''));
  for(const[x,y,w,h,c,t,d,f,fill]of this.b){const n=mk(fill?'b fill':'b',{...px(x,y,w,h),'--c':c},`<b>${t}</b>${d?`<span>${d}</span>`:''}${f?`<code>${f}</code>`:''}`,this.r);over(n)}
  for(const l of this.l)if(l.label)mk('t',{left:(l.lx??(l.a[0]+l.b[0])/2)+'px',top:(l.ly??(l.a[1]+l.b[1])/2)+'px'},l.label,this.r)}}
// actors: [name, small, colour]; steps: ['>',from,to,text,small,h] | ['n',from,to,text,h,colour] | ['loop',from,to,n,text]
function sequence(id,W,actors,steps){const r=document.getElementById(id),L=26,gap=(W-L*2)/actors.length,X=i=>L+gap*(i+.5),top=66;let y=top+16,g='',late=[],loops=[];r.style.cssText=`position:relative;width:${W}px`;
 steps.forEach((s,k)=>{if(s[0]==='>'){const[,a,b,t,sm,h=52]=s,x1=X(a),x2=X(b),d=x2>x1?1:-1,yy=y+h-17;g+=`<path d="M${x1+d*4},${yy}L${x2-d*4},${yy}" stroke="#33404f" stroke-width="1.7" marker-end="url(#m)" ${s[6]?'stroke-dasharray="6 5"':''}/>`;late.push(['m',{left:Math.min(x1,x2)+9+'px',width:Math.abs(x2-x1)-18+'px',bottom:'',top:y+'px',height:h-26+'px'},`<i>${t}${sm?`<small>${sm}</small>`:''}</i>`]);y+=h}
  else if(s[0]==='n'){const[,a,b,t,h=44,c='#8a96a3']=s;late.push(['n',{...px(X(a)-gap*.44,y+4,X(b)-X(a)+gap*.88,h-8),'--c':c},t]);y+=h}
  else{loops.push([y,s]);y+=26}s.end=y});
 for(const[y0,[,a,b,n,t]]of loops){const i=steps.findIndex(s=>s[0]==='loop'&&s[4]===t),e=steps[i+n].end;late.unshift(['loop',px(X(a)-gap*.48,y0,X(b)-X(a)+gap*.96,e-y0+6),`<b>${t}</b>`])}
 const H=y+16;r.style.height=H+'px';let ll='';actors.forEach((a,i)=>ll+=`<path d="M${X(i)},${top-4}L${X(i)},${H}" stroke="#c4ccd6" stroke-width="1.5"/>`);
 late.filter(n=>n[0]==='loop').forEach(n=>mk(n[0],n[1],n[2],r));svg(r,W,H,ll+g);actors.forEach(([t,s,c],i)=>mk('b actor',{...px(X(i)-gap*.44,0,gap*.88,top-6),'--c':c},`<b>${t}</b><span>${s}</span>`,r));
 late.filter(n=>n[0]!=='loop').forEach(n=>{const e=mk(n[0]==='n'?'note-in':'msg',n[1],n[2],r);if(n[0]==='n')over(e);else if(e.firstChild.offsetHeight>e.clientHeight+3||e.firstChild.offsetWidth>e.clientWidth)e.dataset.over=1})}
