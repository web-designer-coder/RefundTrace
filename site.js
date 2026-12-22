// Each plane uses the same isometric projection, so the two renderings stay aligned.
const at = (n,fn) => Array.from({length:n},(_,i)=>fn(i)).join('');
function planes(id, wire=false) {
  const line=wire?'#3779ad':'#74dfff', ink=wire?'#4b8ebe':'#bdefff';
  const fill = (key) => wire?'#071932':'url(#'+id+key+')';
  const mark = wire?'none':'#4fc3ff';
  const frame = (i,y,art) => `<g class="layer" data-i="${i}" style="transform: translateY(${y}px)">
  <g transform="translate(350 0) matrix(.925 -.405 .85 .49 0 0)">
  ${at(4,k=>`<rect x="-174" y="-111" width="348" height="222" rx="20" transform="translate(${(4-k)*-2.8} ${(4-k)*3.05})" fill="${fill('edge')}" stroke="${line}" stroke-width=".65"/>`)}
  <rect x="-174" y="-111" width="348" height="222" rx="20" fill="${fill(i===0?'card':'glass')}" stroke="${line}" stroke-width="1.7"/>
  <rect x="-168" y="-105" width="336" height="210" rx="16" fill="none" stroke="${ink}" stroke-width=".65" opacity=".62"/>
  ${art}
  </g></g>`;
  const card = `<g clip-path="url(#${id}cut)" stroke="${ink}" opacity=".34" fill="none">
    ${at(36,k=>`<path d="M${-140+k*6} -135 Q${80+k*5} ${-97+k*2} ${53+k*2.9} 8 T${-5+k*9} 130" stroke-width=".65"/>`)}
  </g>
  <g transform="translate(-143 -80)" fill="${ink}"><path d="M0 8 16 0 32 8 16 16zM0 15 5 12.5 16 18 27 12.5 32 15 16 23zM0 22 5 19.5 16 25 27 19.5 32 22 16 30z"/>
  <text x="42" y="21" font-size="17" font-weight="650">RefundTrace</text></g>
  <g transform="translate(-141 -21)" stroke="${wire?line:'#1865af'}" stroke-width="1.2">
  <rect width="52" height="40" rx="8" fill="${wire?'none':'url(#'+id+'chip)'}" stroke="${ink}"/>
  <path d="M0 12H15L21 6V0M0 27H15L21 34V40M52 12H37L31 6V0M52 27H37L31 34V40M15 12V27M37 12V27M15 20H0M37 20H52" fill="none"/></g>
  <g stroke="${ink}" stroke-width="2.5" stroke-linecap="round" fill="none">
  ${at(4,k=>`<path d="M${-73+6*k} ${-7-3*k}q${4+k*2} ${7+k*3} 0 ${14+k*6}"/>`)}</g>
  <g fill="${ink}">${at(12,k=>`<circle cx="${-139+k*12+Math.floor(k/4)*13}" cy="57" r="3.1"/>`)}
  <text font-family="Mono, monospace" x="52" y="65" font-size="23" letter-spacing="5">0482</text>
  <path d="M-140 80h69v3h-69zm78 0h30v3h-30z" opacity=".64"/>
  </g>
  <g transform="translate(133 -66)" fill="none" stroke="${ink}" stroke-width="2">${at(3,k=>`<circle r="${9+k*5}"/>`)}</g>`;
  const circuit=`<g stroke="${line}" fill="none">
    ${at(4,j=>`<g transform="rotate(${j*90})">${at(7,k=>`<path d="M${-33+11*k} -33v-${12+Math.abs(k-3)*4} l${(k-3)*9} -17 v-${13+(j%2?38:0)}" stroke-width="1.3"/><circle cx="${-60+k*20}" cy="${-75-Math.abs(k-3)*4-(j%2?38:0)}" r="3" fill="${mark}"/>`)}</g>`)}
    <rect x="-42" y="-42" width="84" height="84" rx="10" fill="${fill('card')}" stroke-width="2"/>
    <rect x="-34" y="-34" width="68" height="68" rx="6" stroke-width="1"/>
    <path d="M-20 0h10l7-17 8 34 8-17h9" stroke-width="4"/>
  </g>`;
  const doc=`<g fill="none" stroke="${line}">
    ${at(3,k=>`<g transform="translate(-136 ${-75+k*54})"><circle r="13" cx="13" cy="13"/><path d="M8 13l4 5 7-10" stroke-width="2"/>
    <rect rx="2" x="43" width="${115+k*26}" height="6" fill="${mark}" opacity=".65"/><rect rx="2" x="43" y="16" width="90" height="4" fill="${mark}" opacity=".4"/></g>`)}
    <path d="M-146 78h292" stroke-dasharray="4 5"/>${at(18,k=>`<path d="M${52+k*5} 80v14" stroke-width="${k%3+1}"/>`)}</g>`;
  return frame(2,434,doc)+frame(1,315,circuit)+frame(0,191,card)
}
function diagram(id,hero) {
  let defs=`<defs>
    <linearGradient id="${id}card" x2=".97" y2=".45">
      <stop stop-color="#052475"/><stop offset=".4" stop-color="#1149ba"/><stop offset=".78" stop-color="#1974e8"/><stop offset="1" stop-color="#3bbded"/>
    </linearGradient>
    <linearGradient id="${id}glass" x2=".7" y2="1"><stop stop-color="#104890" stop-opacity=".82"/><stop offset=".55" stop-color="#0b2152" stop-opacity=".93"/><stop offset="1" stop-color="#155fbb" stop-opacity=".77"/></linearGradient>
    <linearGradient id="${id}edge"><stop stop-color="#123a8b"/><stop offset=".46" stop-color="#27bfff"/><stop offset=".53" stop-color="#0849ac"/><stop offset="1" stop-color="#338bff"/></linearGradient>
    <linearGradient id="${id}chip" x2=".85" y2=".4"><stop stop-color="#8bc9f8"/><stop offset=".5" stop-color="white"/><stop offset="1" stop-color="#83cfff"/></linearGradient>
    <clipPath id="${id}cut"><rect x="-174" y="-111" width="348" height="222" rx="20"/></clipPath>
    <radialGradient id="${id}fog"><stop stop-color="#147cff" stop-opacity=".45"/><stop offset="1" stop-color="#115cee" stop-opacity="0"/></radialGradient>
    <radialGradient id="fade"><stop offset=".73" stop-color="white"/><stop offset="1" stop-color="white" stop-opacity="0"/></radialGradient>
    <mask maskUnits="userSpaceOnUse" x="0" y="0" width="700" height="630" id="reveal"><circle id="lens" cx="350" cy="305" r="330" fill="url(#fade)"/></mask>
    </defs>`;
  if(!hero) defs=defs.replace(/<radialGradient id="fade"[\s\S]+?<\/mask>/,'');
  const traces=`<g stroke="#3177b9" stroke-width="1" fill="none" opacity=".64">
    ${at(2,j=>`<g transform="translate(${j*700} 0) scale(${j?-1:1} 1)">
      ${at(7,k=>`<path d="M${24+k*7} ${244+22*k}h${35+k*3}l90 48h110" opacity="${.4+k*.065}"/>
      <circle cx="${24+k*7}" cy="${244+22*k}" r="2" fill="#498dd2"/>`)}
      <path d="M125 128v375m70-409v414m75-465v531M16 255 504 41M12 499 650 214M90 556 662 295" stroke-dasharray="3 6"/>
      </g>`)}
    </g>`;
  const pins=`<g fill="none" stroke="#53c6ff" stroke-dasharray="4 6">
  ${[116,173,256,350,455,530,583].map(x=>`<path d="M${x} ${302-Math.abs(x-350)*.41}v241"/>`).join('')}</g>
  <g fill="#90eeff">${[116,173,256,350,455,530,583].map((x,i)=>`<circle cx="${x}" cy="${315-Math.abs(x-350)*.41}" r="3" class="spark" style="animation-delay:-${i*.52}s"/>`).join('')}</g>`;
  const labels=`<g font-family="Mono,monospace" font-size="13" letter-spacing="1" fill="#92c2ed">
    <path d="M197 186 123 112H55M387 475l63 64h122" fill="none" stroke="#75b6ed"/>
    <circle cx="197" cy="186" r="4" fill="#9aefff"/><circle cx="387" cy="475" r="4" fill="#9aefff"/>
    <text x="55" y="101">PAYMENT</text><text x="476" y="560">TICKET #0482</text>
    <path d="M478 320l37 38h55" stroke="#ff976c" fill="none"/><circle cx="478" cy="320" r="10" fill="#ff7745" opacity=".24"/><circle cx="478" cy="320" r="4" fill="#ffbb88"/>
    <g transform="translate(520 340)"><rect width="160" height="36" rx="7" fill="#231c23" stroke="#8f5148"/><circle cx="18" cy="18" r="4" fill="#ff9163"/><text x="32" y="23" fill="#ffad8a" letter-spacing="0" font-size="15">refund.failed</text></g>
    </g>`;
  return `<svg viewBox="0 0 700 610" aria-hidden="true">${defs}
  <ellipse cx="350" cy="360" rx="340" ry="300" fill="url(#${id}fog)"/>
  ${hero?traces+planes(id,true)+`<g id="lit" mask="url(#reveal)">${planes(id)}</g>`+pins+labels:planes(id)}
  </svg>`
}
document.querySelector('#blueprint').innerHTML=diagram('hero',true);
document.querySelector('#stack').innerHTML=diagram('story',false);
const box=document.querySelector('#blueprint'),lens=document.querySelector('#lens'),lit=document.querySelector('#lit');
const hints={wire:'Wireframe · Three linked records',lens:'Move over the stack to reveal the payment',solid:'Live view · Simulated payment data'};
if(matchMedia('(pointer:coarse)').matches) hints.lens='Touch the stack to reveal the payment';
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
if(reduced.matches) hints.lens='Select a point on the diagram to reveal it';
let mode='lens';
function resetLens(){
  lens.setAttribute('r',330); lens.setAttribute('cx',350); lens.setAttribute('cy',305)
}
document.querySelectorAll('.mode button').forEach(btn=>{
  btn.setAttribute('aria-pressed',btn.dataset.view===mode);
  btn.onclick=()=>{
    mode=btn.dataset.view;
    document.querySelectorAll('.mode button').forEach(b=>b.setAttribute('aria-pressed',b===btn));
    lit.style.opacity=mode==='wire'?0:1;
    lit.setAttribute('mask',mode==='solid'?'none':'url(#reveal)');
    resetLens();
    document.querySelector('#hint').textContent=hints[mode]
  }
});
document.querySelector('#hint').textContent=hints.lens;
function reveal(e){
  if(mode!=='lens'||(reduced.matches&&e.type==='pointermove'))return;
  const rect=box.getBoundingClientRect();
  lens.setAttribute('cx',(e.clientX-rect.left)/rect.width*700);
  lens.setAttribute('cy',(e.clientY-rect.top)/rect.height*610);
  lens.setAttribute('r',186)
}
box.addEventListener('pointermove',reveal);
box.addEventListener('pointerdown',reveal);
box.addEventListener('pointerleave',e=>{if(e.pointerType!=='touch')resetLens()});
const layers=[...document.querySelectorAll('#stack .layer')];
const steps=[...document.querySelectorAll('.steps button')];

let selected=0,opened=false;
function updateStack(){
  layers.forEach(layer=>{
    const i=Number(layer.dataset.i);
    const y=opened?[167,307,450][i]:284+22*i;
    layer.style.transform='translateY('+y+'px)';
    layer.style.opacity=opened && [0,2,1][selected] !== i ? 0.36 : 1;
  });
  steps.forEach((b,i)=>b.setAttribute('aria-pressed',i===selected));
}
steps.forEach((button,i)=>button.onclick=()=>{selected=i;opened=true;updateStack()});
updateStack();
new IntersectionObserver(([entry])=>{
  if(entry.intersectionRatio>.4||reduced.matches)opened=true;
  else if(!entry.isIntersecting)opened=false;
  updateStack()
},{threshold:[0,.4,.55]}).observe(document.querySelector('#stack'));

