// Local simulation. No real payments, tickets, network calls or account data.
const $ = id => document.getElementById(id);
const labels = {failed:'Needs review',offline:'On hold',replaced:'Replaced',approved:'Approved'};
const seeds = [
  ['0482','8231','2,400','Card refund','failed'],
  ['0479','7214','899','Partial refund','offline'],
  ['0475','6180','1,290','Card refund','replaced'],
  ['0471','6104','650','Delivery fee refund','failed']
];
let cases, selected;
function reset(query=false){
  const params = new URLSearchParams(query ? location.search : '');
  cases=seeds.map(([id,order,value,kind,status])=>({
    id,order,kind,status,value:'₹'+value,duplicates:0,note:'',
    draft:'We previously told you that your ₹'+value+' refund went through. Our payment provider has since reported that the refund failed. We’re reviewing the next step and will update you here.'
  }));
  selected=cases.find(c=>c.id===params.get('case'))||cases[0];
  if(['offline','replaced'].includes(params.get('event'))) selected.status=params.get('event');
  $('search').value='';$('filter').value='';
  show();
}
function badge(c){
  return `<span class="badge ${c.status}">${labels[c.status]}</span>`
}
function matches(){
  let q=$('search').value.trim().toLowerCase().replace(/^(ord-|#)/,'');
  return cases.filter(c=>(!$('filter').value||labels[c.status]===$('filter').value)&&
   (c.id.includes(q)||c.order.includes(q)||c.kind.toLowerCase().includes(q)));
}
function queue(){
  const rows=matches();
  $('count').textContent=rows.length+' / '+cases.length;
  $('queue').innerHTML=rows.map(c=>`<button class="item" data-id="${c.id}" aria-current="${c===selected}"><span class="row"><span class="id">#${c.id}</span>${badge(c)}</span><b>${c.kind} · ${c.value}</b><p>Order ORD-${c.order}</p></button>`).join('')||'<p class="empty">No matching cases.</p>';
}
function filter(){
  let rows=matches();
  if(!rows.includes(selected))selected=rows[0];
  show();
}
function show(){
  queue();
  const c=selected;
  if(!c){$('case').innerHTML='<p class="empty">Change the search or filter to see more tickets.</p>';return}
  const live=c.status==='failed', approved=c.status==='approved';
  const finding={
    failed:'The payment provider now reports a failure. The earlier reply confirmed completion. No replacement refund appears in this case.',
    offline:'Verification timed out. The last known attempt failed, but a replacement could exist. Retry the provider check before approving a reply.',
    replaced:'A successful replacement covers the full '+c.value+'. The earlier correction is out of date and approval is blocked.',
    approved:'Follow-up F-'+c.id+' is linked to closed ticket #'+c.id+'. This simulation created one internal record. No message or payment was sent.'
  };
  const events=[
    ['Day 1 · 09:12','Provider reports initial success'],
    ['Day 1 · 09:18','Support confirms refund and closes ticket'],
    ['Day 2 · 14:06','Provider reports a failed refund']
  ];
  if(c.status==='replaced') events.push(['Day 2 · 15:01','Replacement succeeds for '+c.value]);
  if(c.status==='offline') events.push(['Day 2 · 15:01','Provider status check times out']);
  if(approved)events.push(['Review · F-'+c.id,'Linked follow-up approved']);
  $('case').innerHTML=`
    <div class="record"><div class="row"><h2>Ticket #${c.id} &nbsp;·&nbsp; ${c.value}</h2>${badge(c)}</div>
    <p class="id">ORD-${c.order} &nbsp; / &nbsp; ${c.kind}</p></div>
    <div class="columns"><div>
    <h3>Original support reply</h3>
    <blockquote>“Your ${c.value} refund went through.”<small>Ticket #${c.id} · Closed</small></blockquote>
    <h3>Evidence timeline</h3>
    <ol>${events.map(([time,text])=>`<li>${text}<time>${time}</time></li>`).join('')}</ol>
    </div><div>
    <h3>${approved?'Review complete':'Investigation summary'}</h3>
    <p class="finding">${finding[c.status]}</p>
    <label for="draft">${approved?'Approved draft':live?'Suggested follow-up':'Previous draft · Blocked'}</label>
    <textarea id="draft" ${live?'':'disabled'}></textarea>
    <p>Simulation only · No customer contact</p>
    <div class="actions">
    ${c.status==='offline'?'<button id="retry">Retry verification</button>':''}
    <button class="primary" id="approve" ${live&&c.draft.trim()?'':'disabled'}>${approved?'Follow-up approved':'Approve follow-up'}</button></div>
    <p id="note" role="status"></p></div></div>
    <div class="tools"><label for="scenario">Simulate an event</label>
    <select id="scenario" ${approved?'disabled':''}>
    ${['failed','replaced','offline'].map((v,i)=>`<option value="${v}" ${c.status===v?'selected':''}>${['No replacement','Replacement succeeds','Provider goes offline'][i]}</option>`).join('')}
    </select><button id="repeat">Replay failure event</button></div>`;
  if(approved)$('scenario').value='failed';
  $('draft').value=c.draft;
  $('note').textContent=c.note;
  $('draft').oninput=e=>{c.draft=e.target.value;$('approve').disabled=!c.draft.trim()||c.status!=='failed'};
  function change(status,note){
    c.status=status;c.note=note;
    $('filter').value='';
    show();
    $('note').setAttribute('tabindex','-1');$('note').focus({preventScroll:true});
  }
  $('scenario').onchange=e=>{
    if(c.status!=='approved')change(e.target.value,'Updated the simulated provider record. Review the current evidence.')
  };
  if($('retry'))$('retry').onclick=()=>change('failed','Provider restored in this simulation. No replacement refund found.');
  $('approve').onclick=()=>{
    if(c.status==='failed'&&c.draft.trim()) change('approved','Created one simulated follow-up. Reset the demo to try again.')
  };
  $('repeat').onclick=()=>{
    c.duplicates++;
    c.note='Duplicate deliveries ignored · '+c.duplicates+'. Linked follow-ups · '+(c.status==='approved'?1:0)+'.';
    $('note').textContent=c.note;
  };
}
$('queue').onclick=e=>{
  const row=e.target.closest('[data-id]');
  if(!row)return;
  selected=cases.find(c=>c.id===row.dataset.id);
  show();
  if(matchMedia('(max-width:770px)').matches)$('case').scrollIntoView({block:'start'});
  else $('queue').querySelector('[aria-current=true]').focus({preventScroll:true});
};
$('filter').onchange=filter;$('search').oninput=filter;
$('reset').onclick=()=>reset();
reset(true);

