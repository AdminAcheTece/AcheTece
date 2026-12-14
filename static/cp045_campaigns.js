'use strict';
(() => {
 const $ = id => document.getElementById(id);
 const content = $('cp-content');
 const statuses = {rascunho:'Rascunho',programada:'Programada',ativa:'Ativa',suspensa:'Suspensa',esgotada:'Esgotada',encerrada:'Encerrada'};
 const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const money = cents => (cents/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
 const date = v => v ? String(v).replace(/^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}:\d{2}))?$/,(_,y,m,d,t)=>`${d}/${m}/${y}${t?' '+t:''}`) : 'Não definido';
 const founder = {id:'fundadoras',name:'Malharias Fundadoras',description:'Seis meses gratuitos para as dez primeiras novas malharias elegíveis.',limit:10,months:6,cents:3700,start:'',end:'',status:'rascunho',linked:false,confirmed:0,reserved:0,people:[],events:[],example:false};
 let campaigns=[], examples=false, filter='todas', pending=null, saving=false;
 let token=null;
 const prefix='/admin/campanhas';
 const expired=()=>{campaigns=[];content.replaceChildren();location.replace('/admin/login');};
 async function api(path,body){const r=await fetch(prefix+path,{credentials:'same-origin',cache:'no-store',method:body===undefined?'GET':'POST',...(body===undefined?{}:{body:new URLSearchParams({csrf_token:token,payload:JSON.stringify(body)})})});if(r.status===403||r.status===401){expired();throw Error('Sessão encerrada.');}if(!r.ok)throw Error(r.status===409?'A campanha mudou de situação ou não permite esta operação. Atualize a página.':'Operação recusada ('+r.status+').');return r.json();}
 async function refresh(){token=(await api('/api/csrf')).csrf_token;campaigns=(await api('/api/campaigns')).campaigns;}


 const visible=()=>campaigns.filter(c=>examples||!c.example);
 const unoccupied=c=>Math.max(0,c.limit-c.confirmed-c.reserved);
 const available=c=>c.accepting?unoccupied(c):0;
 const badge=c=>`<span class="cp-pill cp-pill-${esc(c.status)}">${esc(statuses[c.status])}</span>`;
 const stat=(label,value)=>`<div class="admin-card"><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`;
 const field=(label,value)=>`<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`;
 const msg=s=>{$('cp-message').textContent=s;};
 const nav=hash=>{if(location.hash===hash) render(); else location.hash=hash;};
 const action=(id,label,cls='',disabled=false)=>`<button type="button" class="admin-button ${cls}" data-action="${id}" ${disabled?'disabled':''}>${esc(label)}</button>`;
 function list(){
   const rows=visible(), filtered=rows.filter(c=>filter==='todas'||c.status===filter);
   const totalUnoccupied=rows.reduce((n,c)=>n+unoccupied(c),0);
   const totalOpen=rows.reduce((n,c)=>n+available(c),0);
   content.innerHTML=`<dl class="cp-stats" aria-label="Indicadores">${stat('Campanhas ativas',rows.filter(c=>c.status==='ativa').length)}${stat('Adesões confirmadas',rows.reduce((n,c)=>n+c.confirmed,0))}${stat('Vagas reservadas',rows.reduce((n,c)=>n+c.reserved,0))}${stat('Vagas ainda não ocupadas',totalUnoccupied)}${stat('Vagas abertas para novas adesões',totalOpen)}</dl>
   <section class="admin-card"><div class="cp-head"><h2>Campanhas cadastradas</h2><label class="cp-field cp-filter">Situação<select id="cp-filter"><option value="todas">Todas as situações</option>${Object.entries(statuses).map(([k,v])=>`<option value="${k}" ${filter===k?'selected':''}>${v}</option>`).join('')}</select></label></div>

   ${filtered.map(c=>`<article class="admin-card cp-card"><div class="cp-head"><h3>${esc(c.name)}</h3>${badge(c)}</div><dl class="cp-fields">${field('Gratuidade',c.months+' meses')}${field('Mensalidade posterior',money(c.cents))}${field('Adesões confirmadas',c.confirmed+' de '+c.limit)}${field('Vagas ainda não ocupadas',unoccupied(c))}${field('Vagas abertas para novas adesões',available(c))}</dl><progress aria-label="Vagas confirmadas" value="${c.confirmed}" max="${c.limit}"></progress><div class="cp-head"><span class="admin-muted">${c.status==='rascunho'?'Aguardando ativação':c.reserved+' reserva(s) temporária(s)'}</span><a class="admin-button" href="#detalhe/${esc(c.id)}">Gerenciar campanha</a></div></article>`).join('')||'<p class="cp-empty">Nenhuma campanha corresponde ao filtro.</p>'}</section>`;
   $('cp-filter').onchange=e=>{filter=e.target.value;list();$('cp-filter').focus();};

 }
 function form(c){
   const edit=!!c; c=c||{...founder,name:'',description:'',start:'',end:''};
   content.innerHTML=`<section class="admin-card cp-form"><h2>${edit?'Editar campanha':'Nova campanha'}</h2><p class="admin-muted">Configure os termos comerciais. A ativação real exigirá integração validada com o Mercado Pago.</p><form id="cp-form">
   <fieldset><legend>Identificação da campanha</legend><div class="cp-form-grid"><label class="cp-field cp-full">Nome da campanha<input id="cp-name" required maxlength="160" value="${esc(c.name)}"></label><label class="cp-field cp-full">Descrição da campanha<textarea id="cp-desc" maxlength="2000" rows="3">${esc(c.description)}</textarea></label></div></fieldset>
   <fieldset><legend>Condições comerciais</legend><div class="cp-form-grid cp-three"><label class="cp-field">Limite de vagas<input id="cp-limit" type="number" required min="1" max="10000" step="1" value="${c.limit}"></label><label class="cp-field">Meses de gratuidade<input id="cp-months" type="number" required min="1" max="60" step="1" value="${c.months}"></label><label class="cp-field">Mensalidade posterior (R$)<input id="cp-price" type="number" required min="0.01" max="99999.99" step="0.01" value="${(c.cents/100).toFixed(2)}"></label></div></fieldset>
   <fieldset><legend>Período de adesões</legend><div class="cp-form-grid"><label class="cp-field">Início (horário de Brasília)<input id="cp-start" type="datetime-local" value="${esc(c.start)}"></label><label class="cp-field">Encerramento (opcional)<input id="cp-end" type="datetime-local" value="${esc(c.end)}"></label></div><p class="admin-muted">O início pode ficar em branco no rascunho. A campanha também será encerrada para novas adesões ao atingir o limite de vagas.</p></fieldset>
   <h3>Resumo comercial</h3><div class="cp-summary" aria-live="polite"><div><span class="admin-muted">Benefício por malharia</span><strong id="cp-benefit-one"></strong></div><div><span class="admin-muted">Benefício potencial total</span><strong id="cp-benefit-all"></strong></div></div><p class="admin-muted">Estimativa nominal, não representa desembolso. Uma adesão por CNPJ elegível.</p><div class="admin-actions"><button class="admin-button cp-primary" type="submit">Salvar rascunho</button><a class="admin-button" href="${edit?'#detalhe/'+esc(c.id):'#lista'}">Voltar</a></div></form></section>`;
   const values=()=>({limit:Number($('cp-limit').value),months:Number($('cp-months').value),cents:Math.round(Number($('cp-price').value)*100)});
   const calc=()=>{const {limit,months,cents}=values();const valid=['cp-limit','cp-months','cp-price'].every(id=>$(id).validity.valid);$('cp-benefit-one').textContent=valid?money(months*cents):'—';$('cp-benefit-all').textContent=valid?money(limit*months*cents):'—';};
   $('cp-form').addEventListener('input',calc);calc();
   $('cp-form').onsubmit=async e=>{e.preventDefault();if(saving)return;const name=$('cp-name').value.trim(),start=$('cp-start').value,end=$('cp-end').value;if(!name){msg('Informe um nome válido.');return;}if(end&&(!start||end<=start)){msg('O encerramento deve ser posterior ao início.');return;}saving=true;const submit=e.currentTarget.querySelector('[type=submit]');submit.disabled=true;try{const next=await api('/api/save',{id:edit?c.id:null,...values(),name,description:$('cp-desc').value,start,end});await refresh();msg('Rascunho gravado no banco de dados.');nav('#detalhe/'+next.id);}catch(e){msg(e.message+' Consulte a lista antes de repetir a operação.');}finally{saving=false;submit.disabled=false;}};
 }
 function actions(c){return (c.status==='rascunho'&&!c.linked?action('edit','Editar')+action('link','Vincular Mercado Pago','',true)+action('activate','Ativar campanha','cp-primary',true):'')+(['ativa','programada'].includes(c.status)?action('suspender','Suspender'):'')+(['ativa','programada','suspensa','esgotada'].includes(c.status)?action('encerrar','Encerrar'):'')+(c.status==='suspensa'?action('reactivate','Reativar (bloqueado)','',true):'');}
 const columns=[['code','Código'],['name','Malharia'],['status','Situação'],['auth','Autorização'],['end','Fim da gratuidade'],['charge','Primeira cobrança prevista'],['mp','Mercado Pago']];
 function detail(c){
   content.innerHTML=`<div class="cp-head"><h2>${esc(c.name)}</h2>${badge(c)}</div><p class="admin-muted">${esc(c.description)}</p><dl class="cp-stats">${stat('Limite de vagas',c.limit)}${stat('Confirmadas',c.confirmed)}${stat('Reservadas',c.reserved)}${stat('Gratuidade',c.months+' meses')}</dl>
   <section class="admin-card cp-card"><h3>Condições comerciais</h3><div class="cp-summary"><div><span class="admin-muted">Mensalidade posterior</span><strong>${money(c.cents)}</strong></div><div><span class="admin-muted">Benefício potencial total</span><strong>${money(c.limit*c.months*c.cents)}</strong></div></div><dl class="cp-fields">${field('Início das adesões',date(c.start))}${field('Fim das adesões',date(c.end))}${field('Vagas ainda não ocupadas',unoccupied(c))}${field('Vagas abertas para novas adesões',available(c))}${field('Benefício por malharia',money(c.months*c.cents))}</dl></section>
   <section class="admin-card cp-card"><div class="cp-head"><h3>Mercado Pago</h3><span class="cp-pill">${c.linked?'Não vinculado':'Não vinculado'}</span></div><p class="admin-muted">${c.linked?'Identificador de provedor não disponível. Não há conexão, credenciais ou chamadas ao Mercado Pago.':'Integração com Mercado Pago ainda não realizada. Vinculação e ativação permanecem bloqueadas até a etapa financeira.'}</p><div class="admin-actions">${actions(c)||'<span class="admin-muted">Somente consulta e exportação.</span>'}</div>${c.status==='rascunho'&&(!c.linked||!c.start)?'<p class="admin-muted">Operações financeiras indisponíveis nesta etapa.</p>':''}</section>
   <section class="admin-card cp-card"><div class="cp-head"><h3>Malharias participantes</h3>${action('csv','Exportar CSV','',!c.people.length)}</div>${c.people.length?`<div class="cp-table-wrap"><table class="admin-table"><thead><tr>${columns.map(x=>`<th scope="col">${esc(x[1])}</th>`).join('')}</tr></thead><tbody>${c.people.map(p=>'<tr>'+columns.map(x=>`<td><span class="admin-cell-label">${esc(x[1])}</span>${esc(p[x[0]])}</td>`).join('')+'</tr>').join('')}</tbody></table></div>`:'<p class="cp-empty">Nenhuma adesão confirmada ou reserva registrada.</p>'}</section>
   <section class="admin-card cp-card"><h3>Histórico da campanha</h3>${c.events.length?'<ul>'+c.events.map(e=>`<li>${esc(e)}</li>`).join('')+'</ul>':'<p class="admin-muted">Nenhum evento registrado.</p>'}</section>`;
   content.querySelectorAll('[data-action]').forEach(b=>b.onclick=()=>handle(c,b.dataset.action));
 }
 async function handle(c,a){
   if(a==='edit'&&c.status==='rascunho'&&!c.linked){nav('#editar/'+c.id);return;}
   if(a==='csv'){
     try{const r=await fetch(prefix+'/api/csv/'+encodeURIComponent(c.id),{credentials:'same-origin',cache:'no-store'});if(r.status===403){expired();return;}if(!r.ok)throw Error('Exportação recusada.');const u=URL.createObjectURL(await r.blob());const link=document.createElement('a');link.href=u;link.download='campanha-'+c.id+'.csv';document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(u),1000);msg('CSV exportado.');}catch(e){msg(e.message);}return;
   }
   if(!['suspender','encerrar'].includes(a)||saving)return;
   if(!window.confirm((a==='suspender'?'Suspender':'Encerrar')+' esta campanha? Novas adesões serão bloqueadas. Os benefícios já concedidos serão preservados.'))return;
   saving=true;try{await api('/api/transition',{id:c.id,action:a,confirmed:true});await refresh();render();msg('Situação atualizada.');}catch(e){msg(e.message);}finally{saving=false;}
 }
 function render(){const [route,id]=(location.hash.slice(1)||'lista').split('/');const c=campaigns.find(x=>x.id===id);if(route==='nova')form();else if(route==='detalhe'&&c)detail(c);else if(route==='editar'&&c&&c.status==='rascunho')form(c);else list();}
 window.addEventListener('hashchange',render);
 window.addEventListener('pagehide',()=>{campaigns=[];content.replaceChildren();});
 window.addEventListener('pageshow',e=>{if(e.persisted)refresh().then(render).catch(()=>expired());});
 refresh().then(render).catch(e=>msg('Falha ao consultar banco de dados: '+e.message));
})();
