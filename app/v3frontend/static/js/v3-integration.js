/* GER-052-A: adapter over the approved visual shell. All data comes from RC-04 APIs. */
(function () {
'use strict';
const by=id=>document.getElementById(id);
const esc=x=>String(x==null?'':x).replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;','\'':'&#39;'}[ch]));
const norm=x=>String(x||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim().replace(/\s+/g,' ');
const statusLine=(id,msg)=>{const n=by(id);if(n)n.textContent=msg};
const party=['AGIR','AVANTE','CIDADANIA','DC','DEMOCRATA','MDB','MISSÃO','MOBILIZA','NOVO','PCB','PCdoB','PCO','PDT','PL','PODE','PP','PRD','PRTB','PSB','PSD','PSDB','PSOL','PSTU','PT','PV','REDE','REPUBLICANOS','SOLIDARIEDADE','UNIÃO','UP','Sem filiação partidária'];
const fallback=['Agricultura e Pecuária','Cidades','Ciência, Tecnologia e Inovação','Comunicações','Cultura','Defesa','Desenvolvimento Agrário e Agricultura Familiar','Desenvolvimento e Assistência Social, Família e Combate à Fome','Desenvolvimento, Indústria, Comércio e Serviços','Direitos Humanos e da Cidadania','Educação','Empreendedorismo, Microempresa e Empresa de Pequeno Porte','Esporte','Fazenda','Gestão e Inovação em Serviços Públicos','Igualdade Racial','Integração e Desenvolvimento Regional','Justiça e Segurança Pública','Meio Ambiente e Mudança do Clima','Minas e Energia','Mulheres','Pesca e Aquicultura','Planejamento e Orçamento','Portos e Aeroportos','Povos Indígenas','Previdência Social','Relações Exteriores','Saúde','Trabalho e Emprego','Transportes'];
const allowed=new Set(['inicio','painel','palpites','ranking','radar','confirmacoes','regras','admin','resultados','bloqueios','editorial','outros','apuracao']);
document.addEventListener('click',e=>{
 const a=e.target.closest('[data-go]');
 if(!a)return;
 const route=a.dataset.go;
 if(!allowed.has(route)||(['admin','resultados','bloqueios','editorial'].includes(route)&&role!=='admin')){
  e.stopImmediatePropagation();e.preventDefault();return;
 }
 if(route==='apuracao'){if(role==='participant')loadApuration();else{e.stopImmediatePropagation();e.preventDefault();}return;}
 if(route==='outros'&&by('outros'))return;
},true);
document.querySelectorAll('[data-go]').forEach(n=>{if(!allowed.has(n.dataset.go))n.style.display='none'});
document.querySelectorAll('.demo,.navfoot').forEach(n=>{n.style.display='none'});
const landing=by('inicio');
if(landing){const metric=landing.querySelector('.hero .grid');if(metric)metric.innerHTML='<div><div class="metric">2027</div><small>Temporada</small></div><div><div class="metric">100%</div><small>Gratuito</small></div><div><div class="metric">18+</div><small>Participação</small></div>';const notice=landing.querySelector('.notice');if(notice)notice.textContent='Participação recreativa e independente. Sem premiação financeira.';}
const footer=document.querySelector('footer');if(footer){footer.classList.remove('demo');footer.style.display='block';footer.textContent='Bolão da Esplanada 2027 • Independente • ';const a=document.createElement('a');a.href='/legal';a.textContent='Termos e privacidade';footer.append(a);}
async function api(path,opt){
 const options=Object.assign({cache:'no-store',credentials:'same-origin'},opt||{});
 const r=await fetch(path,options);
 let j;try{j=await r.json()}catch{j={}};
 if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'Falha HTTP '+r.status);
 return j;
}
const send=(path,payload,method='POST')=>api(path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
let role='anonymous',own=null,admin=null,rank=null,radar=null;
let ministrySimilarityMinimum=60;
let predictionsBusy=false;
let predictionAutosaveTimer=null;
window.__v3AllowScreen=id=>allowed.has(id)&&!(['admin','resultados','bloqueios','editorial'].includes(id)&&role!=='admin')&&!(['palpites','apuracao'].includes(id)&&role==='admin')&&(role!=='anonymous'||['inicio','painel','regras','radar','confirmacoes'].includes(id));
function select(options,val,attrs){return '<select '+(attrs||'')+'>'+options.map(v=>'<option value="'+esc(v)+'"'+(String(v)===String(val)?' selected':'')+'>'+esc(v||'Selecione')+'</option>').join('')+'</select>'}
function goSafe(screen){if(typeof go==='function')go(screen);else location.hash=screen}
function gate(){
 const screen=by('painel');if(!screen)return;
 screen.innerHTML='<div class="hero"><h1>Acesse o Bolão</h1><p>Temporada 2027 • Participação gratuita</p></div>'+
 '<div class="card form" style="max-width:560px;margin:auto"><label>Apelido<input id="realNick" autocomplete="username"></label>'+
 '<label>Senha<input id="realPassword" type="password" autocomplete="current-password"></label>'+
 '<label>Código de convite (somente cadastro)<input id="realInvite"></label>'+
 '<label style="display:flex;align-items:center;gap:9px"><input id="realAdult" type="checkbox" style="width:auto"> Declaro que tenho 18 anos completos ou mais e li os <a href="/legal">termos de uso e privacidade</a>.</label>'+
 '<div class="spread"><button id="realLogin">Entrar</button><button id="realRegister">Criar conta</button></div>'+
 '<p id="realAuthError" role="status"></p></div>';
 for(const action of ['login','register']){
  by('real'+(action==='login'?'Login':'Register')).onclick=async()=>{
   const data={nick:by('realNick').value,password:by('realPassword').value,invite:by('realInvite').value};
   if(action==='register'){data.ageConfirmed=by('realAdult').checked;if(!data.ageConfirmed){statusLine('realAuthError','Confirme sua maioridade para se cadastrar.');return}}
   try{const session=await send('/api/'+action,data);history.replaceState(null,'','/v3#'+(session.role==='admin'?'admin':'painel'));location.reload()}catch(e){statusLine('realAuthError',e.message)}
  };
 }
 by('palpites').innerHTML='<h1>Meus palpites</h1><div class="card">Entre em sua conta para registrar previsões.</div>';
 by('admin').style.display='none';
 goSafe('painel');
}
function cleanRow(x){return {n:String(x.n||''),a:String(x.a||'Manter'),origin:String(x.origin||''),person:String(x.person||''),party:String(x.party||''),status:String(x.status||'')}}
async function logoutToLogin(){
 try{await send('/api/logout',{});role='anonymous';history.replaceState(null,'','/v3#painel');location.reload()}
 catch(e){alert(e.message)}
}
function setDashboard(){
 const n=by('painel');if(!n)return;
 const items=[['palpites','✎','Meus palpites','Preencha e salve suas previsões'],['ranking','♜','Ranking geral','Acompanhe os pontos'],['apuracao','✓','Minha Apuração','Entenda sua pontuação'],['radar','◎','Radar da Esplanada','Registros editoriais'],['confirmacoes','✓','Confirmações','Informações oficialmente publicadas'],['regras','?','Como jogar','Regras e privacidade']];
 n.innerHTML='<div class="hero"><h1>Bolão da Esplanada 2027</h1><p>Preveja • Compita • Conquiste</p></div>'+
 '<div class="grid two">'+items.map(v=>'<button class="card tile" data-go="'+v[0]+'"><span class="symbol">'+v[1]+'</span><h3>'+v[2]+'</h3><small>'+v[3]+'</small></button>').join('')+'</div>'+
 '<div class="card"><button id="realLogout">Sair da conta</button></div>';
 by('realLogout').onclick=logoutToLogin;
}
async function loadApuration(){
 const n=by('apuracao');if(!n||role!=='participant')return;
 n.innerHTML='<h1>Minha Apuração</h1><p role="status">Consultando apuração...</p>';
 try{
  const data=await api('/api/my-apuration');
  if(role!=='participant')return;
  if(!data.hasBet){n.innerHTML='<h1>Minha Apuração</h1><div class="card">Nenhum palpite definitivo registrado.</div>';return;}
  const signed=v=>(v>0?'+':'')+String(v);
  const names={person:'Titular',party:'Partido',status:'Situação',structure:'Ação estrutural',bonus:'Bônus',total:'Total de ministérios',extra:'Previsão complementar'};
  const criteria=items=>items.length?items.map(e=>'<div class="spread"><span>'+esc(names[e.criterion]||e.criterion)+' — '+esc(e.reason)+'</span><strong>'+esc(signed(e.points))+'</strong></div>').join(''):'<p class="muted">Nenhum lançamento de pontos neste momento.</p>';
  const fields=[['n','Ministério'],['person','Titular'],['party','Partido'],['status','Situação'],['a','Ação'],['origin','Origem']];
  n.innerHTML='<h1>Minha Apuração</h1><div class="grid two">'+
   [['Pontuação',data.points],['Posição',data.position+'º'],['Apurados',data.apuredCount],['Aguardando',data.pendingCount]].map(x=>'<div class="card"><small>'+esc(x[0])+'</small><div class="metric">'+esc(x[1])+'</div></div>').join('')+'</div>'+
   '<div class="card"><p>Pontuação bruta: '+esc(data.rawPoints)+' · Ajuste piso zero: '+esc(data.floorAdjustment)+'</p><small>Último salvamento definitivo identificado: '+esc(radarTimestamp(data.savedAt))+'</small></div>'+
   (data.rows||[]).map(r=>'<details class="card"><summary><strong>'+esc(r.original.n)+'</strong> · '+esc(r.status==='apured'?signed(r.points)+' pts':r.status==='pending'?'Aguardando apuração':'Não contabilizado')+'</summary>'+
    (r.canonicalName&&norm(r.canonicalName)!==norm(r.original.n)?'<p>Equivalência reconhecida: '+esc(r.canonicalName)+'</p>':'')+
    '<div class="tablewrap"><table><thead><tr><th>Critério</th><th>Palpite original</th><th>Publicado</th></tr></thead><tbody>'+fields.map(([key,label])=>'<tr><td>'+label+'</td><td>'+esc(r.original[key]||'—')+'</td><td>'+esc(r.official?.[key]||'—')+'</td></tr>').join('')+'</tbody></table></div>'+
    criteria(r.criteria||[])+'</details>').join('')+
   '<div class="card"><h3>Previsão do total e demais lançamentos</h3><p>Previsto: '+esc(data.predictedTotal??'—')+' · Oficial: '+esc(data.officialTotal??'Aguardando finalização')+'</p>'+criteria(data.generalCriteria||[])+'</div>';
 }catch(e){n.innerHTML='<h1>Minha Apuração</h1><p role="status">'+esc(e.message)+'</p>'}
}
async function loadRanking(){
 const n=by('ranking');if(!n)return;
 try{
  rank=await api('/api/ranking');
  const rows=rank.ranking||[];
  const podium=rows.length?'<div class="grid" style="grid-template-columns:repeat(3,minmax(0,1fr))">'+[1,0,2].map(i=>{
   const r=rows[i];if(!r)return '<div class="card" aria-hidden="true"></div>';
   return '<div class="card" style="text-align:center'+(i===0?';border-color:var(--gold)':'')+'"><span class="'+(i===0?'gold':'muted')+'">'+(i===0?'♜ ':'')+(i+1)+'º</span><h3>'+esc(r.nick)+'</h3><div class="metric">'+Number(r.pts||0)+'</div></div>';
  }).join('')+'</div>':'';
  n.innerHTML='<h1>Ranking geral</h1>'+podium+
    '<div class="card"><div class="spread"><h3>Classificação</h3><small>'+Number(rank.participantCount||0)+' participante(s)</small></div>'+
    '<div class="tablewrap"><table><thead><tr><th>Posição</th><th>Participante</th><th>Pontos</th></tr></thead><tbody>'+
    rows.map((r,i)=>'<tr><td>'+(i+1)+'º</td><td>'+esc(r.nick)+'</td><td>'+Number(r.pts||0)+'</td></tr>').join('')+
    '</tbody></table></div></div>';
  if(!rows.length)n.innerHTML+='<p class="muted">Nenhum palpite registrado.</p>';
  const confirmations=by('confirmacoes');
  if(confirmations)confirmations.innerHTML='<h1>Últimas confirmações</h1><div class="stack">'+(rank.published||[]).map(r=>'<div class="card"><h3>'+esc(r.n)+'</h3><p>'+esc(r.person||'Aguardando titular')+'</p><small>'+esc(r.source||'Fonte não informada')+'</small></div>').join('')+'</div>';
 }catch(e){n.innerHTML='<h1>Ranking geral</h1><p role="status">'+esc(e.message)+'</p>'}
}
function radarTimestamp(ts){
 return Number.isFinite(Number(ts))&&Number(ts)>0?
  new Date(Number(ts)*1000).toLocaleString('pt-BR',{dateStyle:'short',timeStyle:'short'}):'Sem registro de atualização';
}
function radarHistory(entry){
 const history=(radar?.history||[]).filter(e=>e.id&&entry.id&&e.id===entry.id&&e.action!=='remove');
 return history.sort((a,b)=>a.ts-b.ts);
}
function radarChart(entry){
 const history=radarHistory(entry), points=history.filter(x=>Number.isFinite(x.confidence));
 if(points.length<2)return '<p class="muted">Sem histórico suficiente para gráfico de evolução.</p>';
 const w=290,h=98,left=12,top=9,span=w-24,height=h-18;
 const start=points[0].ts,end=points[points.length-1].ts;
 const xy=points.map((p,i)=>[left+(end>start?(p.ts-start)/(end-start):i/(points.length-1))*span,top+(100-p.confidence)*height/100]);
 const path=xy.map(([x,y],i)=>(i?'L':'M')+x.toFixed(1)+' '+y.toFixed(1)).join(' ');
 return '<svg viewBox="0 0 '+w+' '+h+'" role="img" aria-label="Evolução percentual de '+esc(entry.person)+'"><path d="'+path+'" fill="none" stroke="currentColor" stroke-width="2.5"/>'+
  xy.map(([x,y])=>'<circle cx="'+x.toFixed(1)+'" cy="'+y.toFixed(1)+'" r="3" fill="currentColor"/>').join('')+'</svg>'+
  '<small>'+points.length+' atualizações registradas desde '+radarTimestamp(start)+'</small>';
}
function radarShare(entry){
 const status=entry.category==='official'?'Confirmação oficial':'Cotação editorial (especulação)';
 const message=['Radar da Esplanada',entry.ministry,entry.person+' — '+entry.confidence+'%',status,
  entry.headline||'',entry.publishedAt?('Publicado em '+entry.publishedAt):'',entry.source||'',entry.url||'',location.origin+'/v3#radar'].filter(Boolean).join('\n');
 if(navigator.share)navigator.share({title:'Radar da Esplanada',text:message}).catch(()=>{});
 else if(navigator.clipboard?.writeText)navigator.clipboard.writeText(message).catch(()=>{});
 else window.prompt('Copie as informações do Radar:',message);
}
async function loadRadar(){
 const n=by('radarCards');if(!n)return;
 try{
  radar=await api('/api/radar');
  const grouped=new Map();
  for(const r of radar.entries||[]){
   const ministry=String(r.ministry||'Ministério não informado');
   if(!grouped.has(ministry))grouped.set(ministry,[]);
   grouped.get(ministry).push(r);
  }
  n.innerHTML=[...grouped.entries()].map(([ministry,entries])=>
   '<div class="card"><h3>▥ '+esc(ministry)+'</h3>'+
   entries.map(r=>{
    const pct=Math.min(100,Math.max(0,Number(r.confidence)||0)),index=(radar.entries||[]).indexOf(r);
    const label=r.category==='official'?'Confirmação oficial':'Especulação editorial';
    const changes=radarHistory(r),prior=changes.length>1?changes[changes.length-2].confidence:null;
    const delta=prior===null?'':(pct-prior>0?'▲ +':pct-prior<0?'▼ ':'▬ ')+(pct-prior)+' p.p.';
    return '<div class="row"><div class="spread"><button type="button" class="plain" data-radar-index="'+index+'">'+esc(r.person)+'</button><strong>'+pct+'%</strong></div>'+
      '<div class="bar"><i style="width:'+pct+'%"></i></div>'+
      '<small>'+esc(label)+' · '+esc(r.source||'Fonte não informada')+' · '+radarTimestamp(r.updatedAt)+'</small>'+
      (delta?'<small>'+esc(delta)+'</small>':'')+
      (r.headline?'<p>'+esc(r.headline)+'</p>':'')+
      (r.publishedAt?'<small>Publicação: '+esc(r.publishedAt)+'</small>':'')+
      (r.url?'<a href="'+esc(r.url)+'" target="_blank" rel="noopener noreferrer">Consultar fonte</a>':'')+
      '<div class="spread"><button type="button" class="plain" data-radar-index="'+index+'">Ver evolução</button><button type="button" class="plain" data-radar-share="'+index+'">Compartilhar</button></div></div>';
   }).join('')+'</div>'
  ).join('')||'<div class="card">Ainda não há cotações editoriais registradas.</div>';
  n.onclick=e=>{
   const share=e.target.closest('[data-radar-share]');
   if(share){const record=(radar.entries||[])[Number(share.dataset.radarShare)];if(record)radarShare(record);return}
   const selected=e.target.closest('[data-radar-index]');if(!selected)return;
   const record=(radar.entries||[])[Number(selected.dataset.radarIndex)];if(!record)return;
   const p=by('profile');if(!p)return;
   const events=radarHistory(record);
   p.innerHTML='<h2>'+esc(record.person)+'</h2><small>'+esc(record.ministry)+'</small>'+
    '<div class="metric red">'+Math.min(100,Math.max(0,Number(record.confidence)||0))+'%</div>'+
    '<p>'+(record.category==='official'?'Confirmação oficial':'Especulação editorial')+'</p>'+
    (record.headline?'<h3>'+esc(record.headline)+'</h3>':'')+
    '<p>'+esc(record.source||'Fonte não informada')+' · Atualizado: '+radarTimestamp(record.updatedAt)+'</p>'+ 
    (record.publishedAt?'<p>Publicação da notícia: '+esc(record.publishedAt)+'</p>':'')+
    (record.url?'<p><a href="'+esc(record.url)+'" target="_blank" rel="noopener noreferrer">Ler notícia vinculada</a></p>':'')+
    radarChart(record)+
    '<h3>Histórico de atualizações</h3>'+
    (events.length?'<div class="stack">'+events.slice().reverse().map(item=>
     '<small>'+radarTimestamp(item.ts)+' · '+item.confidence+'%'+(item.action==='update'?' · Atualização':' · Primeira cotação')+'</small>').join('')+'</div>':
     '<p class="muted">Cotação anterior à implementação do histórico; não há registros anteriores disponíveis.</p>')+
    '<small>As porcentagens são índices editoriais e não pesquisas eleitorais.</small>';
  };
  const rise=by('rise'),fall=by('fall');
  const deltas=(radar.entries||[]).map(r=>{const h=radarHistory(r);return {r,delta:h.length>1?h[h.length-1].confidence-h[h.length-2].confidence:null}}).filter(x=>x.delta!==null);
  const fmt=list=>list.map(x=>'<p>'+esc(x.r.person)+' ('+esc(x.r.ministry)+'): '+(x.delta>0?'+':'')+x.delta+' p.p.</p>').join('')||'<p class="muted">Ainda não há duas atualizações comparáveis.</p>';
  if(rise)rise.innerHTML=fmt(deltas.filter(x=>x.delta>0).sort((a,b)=>b.delta-a.delta).slice(0,5));
  if(fall)fall.innerHTML=fmt(deltas.filter(x=>x.delta<0).sort((a,b)=>a.delta-b.delta).slice(0,5));
  const p=by('profile');if(p)p.innerHTML='<h2>Radar editorial</h2><p>Selecione um nome para consultar fonte, evolução percentual e histórico registrado.</p>';
 }catch(e){n.textContent=e.message}
}
function currentBets(){
 const s=own.state,source=s.draft||s.bet||{};
 const rows=(source.rows||[]).map(cleanRow);
 const canonical=(s.bet&&s.bet.rows)||[];
 const existing=new Set(rows.map(r=>norm(r.n)));
 for(const r of canonical){const k=norm(r.n);if(!existing.has(k)){rows.push(cleanRow(r));existing.add(k)}}
 const present=new Set(rows.map(r=>norm(r.n)));
 const frozen=new Set((s.lockedPastas||[]).map(norm));
 const seed=(s.reference&&s.reference.length?s.reference:fallback);
 for(const name of seed)if(!rows.some(r=>norm(r.n)===norm(name))&&!frozen.has(norm(name)))rows.push(cleanRow({n:name}));
 return {nick:s.nick||'',total:source.total||40,rows,extras:Object.assign({},source.extras||{})};
}
function renderPredictions(){
 if(!own||!by('palpites'))return;
 const s=own.state;
 if(!s.initialized){
  by('palpites').innerHTML='<h1>Meus palpites</h1><div class="card" role="status"><h3>Competição ainda não configurada</h3><p>O administrador precisa inicializar a lista de ministérios antes do registro de palpites.</p></div>';
  return;
 }
 const source=currentBets(),frozen=new Set((s.lockedPastas||[]).map(norm));
 const protectedRow=r=>frozen.has(norm(r.n))||frozen.has(norm(r.origin));
 const recognized=new Set(s.knownMinistryKeys||[]);
 const existingNames=new Set(source.rows.map(r=>norm(r.n)));
 const missingLocked=(s.blockedMinistries||[]).filter(x=>!existingNames.has(norm(x.key||x.name)));
 const n=by('palpites');const actions=['Manter','Criar','Extinguir','Fundir','Dividir','Renomear'];
 if(predictionAutosaveTimer!==null){clearTimeout(predictionAutosaveTimer);predictionAutosaveTimer=null;}
 const knownNames=[...new Set([...(s.draft?.rows||[]),...(s.bet?.rows||[])].map(r=>String(r.person||'').trim()).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'pt-BR'));
 const completed=source.rows.filter(r=>r.person.trim()&&r.party.trim()&&r.status.trim()).length;
 const progress=source.rows.length?Math.round(100*completed/source.rows.length):0;
 n.innerHTML='<div class="spread"><div><h1>Meus palpites</h1><small>Monte seu governo</small></div><button id="realSave" type="button" '+(s.locked?'disabled':'')+'>Salvar rascunho</button></div>'+
 (s.locked?'<div class="card" role="status">Competição bloqueada. Nenhum palpite ou rascunho pode ser alterado.</div>':'')+
 '<div class="card"><div class="spread"><h3>Progresso dos palpites</h3><span id="progressText">'+completed+' de '+source.rows.length+'</span></div><div class="bar"><i id="progressBar" style="width:'+progress+'%"></i></div><small id="realSaveIndicator" role="status" aria-live="polite">Rascunho carregado do servidor.</small></div>'+ 
 '<div class="card form"><label>Buscar ministério<input type="search" id="realSearchMinistry" placeholder="Digite o nome do ministério"></label><label>Filtrar palpites<select id="realFilterMinistry"><option value="all">Todos</option><option value="incomplete">Incompletos</option><option value="complete">Completos</option><option value="locked">Bloqueados</option></select></label><small id="realFilterCount" aria-live="polite"></small></div>'+
 '<datalist id="realKnownNames">'+knownNames.map(x=>'<option value="'+esc(x)+'"></option>').join('')+'</datalist>'+ 
 '<div class="grid two mobile-full" id="realRows">'+source.rows.map((r,i)=>cardRow(r,i,protectedRow(r)||s.locked,s.structureLocked)).join('')+'</div>'+
 '<div id="realLockedNotices" class="stack">'+(missingLocked.length?'<h3>Outras pastas bloqueadas</h3>':'')+
 missingLocked.map(x=>'<div class="card" data-locked-notice="'+esc(x.key)+'"><div class="spread"><strong>'+esc(x.name)+'</strong><span class="badge">Bloqueado</span></div>'+
 '<p>Esta pasta está bloqueada. Não é possível registrar novos palpites.</p>'+
 '<small>Informação de bloqueio, não constitui palpite registrado.</small></div>').join('')+'</div>'+
 '<div class="card"><details><summary>Estrutura ministerial e palpites complementares</summary><label>Total previsto de ministérios<input id="realTotal" type="number" min="1" max="200" value="'+esc(source.total)+'" '+(s.locked||s.extrasLocked?'disabled':'')+'></label>'+
 '<div class="grid two">'+['Mulheres','Ministros mantidos','Partidos representados','Sem filiação'].map((x,i)=>'<label>'+x+'<input class="realExtra" data-extra="'+i+'" type="number" min="0" value="'+esc(source.extras[i]??'')+'" '+(s.locked||s.extrasLocked?'disabled':'')+'></label>').join('')+'</div></details>'+
 '<div class="spread"><button id="realAdd" type="button" '+(s.locked||s.structureLocked?'disabled':'')+'>Adicionar ministério</button><button id="realBet" type="button" '+(s.locked?'disabled':'')+'>Registrar palpite</button></div>'+
 '<details><summary>Solicitar conferência de ministério novo</summary><label>Denominação proposta<input id="realProposalName" maxlength="300" placeholder="Nome da nova pasta" '+(s.locked||s.structureLocked?'disabled':'')+'></label>'+
 '<button id="realSubmitProposal" type="button" '+(s.locked||s.structureLocked?'disabled':'')+'>Enviar para conferência administrativa</button><p id="realProposalStatus" role="status"></p></details>'+
 '<div id="realPendingNames" class="stack"></div><p id="realStatus" role="status"></p></div>';
 let dirtyVersion=0,savedVersion=0;
 const cards=()=>Array.from(by('realRows').querySelectorAll('[data-row]'));
 const complete=card=>['person','party','status'].every(key=>card.querySelector('[data-field="'+key+'"]')?.value.trim());
 const refreshProgress=()=>{
  const all=cards(),done=all.filter(complete).length;
  by('progressText').textContent=done+' de '+all.length;
  by('progressBar').style.width=(all.length?100*done/all.length:0)+'%';
  for(const card of all){
   const badge=card.querySelector('[data-completeness]');
   const name=norm(card.querySelector('[data-field="n"]')?.value);
   const proposal=(s.ministryProposalStatuses||{})[name];
   if(badge)badge.textContent=card.querySelector('[data-field="person"]')?.disabled?'Bloqueado':
    proposal==='pending'?'Pendente':proposal==='rejected'?'Rejeitado':
    proposal==='approved-alias'?'Equivalente':proposal==='approved-distinct'?'Liberado':complete(card)?'Completo':'Incompleto';
  }
  applyMinistryFilter();
  const unknown=[...new Set(rowInputs().flatMap(r=>[r.n,r.origin]).filter(x=>norm(x)&&!recognized.has(norm(x))))];
  by('realPendingNames').innerHTML=unknown.map(name=>'<div class="card"><strong>'+esc(name)+'</strong><p>Denominação não reconhecida. Conferência administrativa necessária.</p><button type="button" data-review-name="'+esc(name)+'" '+(s.locked||s.structureLocked?'disabled':'')+'>Solicitar conferência</button></div>').join('');
 };
 const applyMinistryFilter=()=>{
  const term=norm(by('realSearchMinistry').value),filter=by('realFilterMinistry').value;
  let shown=0;
  for(const card of cards()){
   const isLocked=Boolean(card.querySelector('[data-field="person"]')?.disabled);
   const matches=norm(card.querySelector('[data-field="n"]').value).includes(term);
   const selected=filter==='all'||(filter==='locked'&&isLocked)||(filter==='complete'&&complete(card))||(filter==='incomplete'&&!complete(card));
   card.hidden=!(matches&&selected);
   card.style.display=card.hidden?'none':'';
   if(!card.hidden)shown++;
  }
  for(const notice of n.querySelectorAll('[data-locked-notice]')){
   const matches=norm(notice.dataset.lockedNotice).includes(term);
   notice.hidden=!(matches&&(filter==='all'||filter==='locked'));
   notice.style.display=notice.hidden?'none':'';
   if(!notice.hidden)shown++;
  }
  by('realFilterCount').textContent=shown+' ministério(s) e aviso(s) exibido(s)';
 };
 by('realSearchMinistry').addEventListener('input',applyMinistryFilter);
 by('realFilterMinistry').addEventListener('change',applyMinistryFilter);
 const markDirty=()=>{
  dirtyVersion++;
  statusLine('realSaveIndicator','Alterações não salvas. Salvamento automático pendente.');
  if(predictionAutosaveTimer!==null)clearTimeout(predictionAutosaveTimer);
  if(!s.locked)predictionAutosaveTimer=setTimeout(()=>{predictionAutosaveTimer=null;void persist(false)},900);
 };
 by('realRows').addEventListener('input',()=>{refreshProgress();markDirty()});
 by('realRows').addEventListener('change',()=>{refreshProgress();markDirty()});
 for(const id of ['realTotal'])by(id).addEventListener('input',markDirty);
 n.querySelectorAll('.realExtra').forEach(el=>el.addEventListener('input',markDirty));
 refreshProgress();
 function rowInputs(){return Array.from(by('realRows').querySelectorAll('[data-row]')).map(card=>{
  const get=key=>card.querySelector('[data-field="'+key+'"]').value;
  return cleanRow({n:get('n'),a:get('a'),origin:get('origin'),person:get('person'),party:get('party'),status:get('status')});
 })}
 function collect(){
  const rows=rowInputs().filter(r=>r.n.trim());

  const seen=new Set();for(const row of rows){const key=norm(row.n);if(seen.has(key))throw Error('Não repita ministérios.');seen.add(key)}
  if(rows.length>200)throw Error('Limite de 200 registros excedido.');
  if(!rows.length)throw Error('Informe ao menos um ministério para salvar.');
  const extras={};document.querySelectorAll('.realExtra').forEach(el=>{if(el.value.trim()!=='')extras[el.dataset.extra]=Number(el.value)});
  return {nick:s.nick,total:Number(by('realTotal').value||40),rows,extras};
 }
 async function persist(register){
  if(s.locked){statusLine('realStatus','Competição bloqueada. Nenhuma alteração enviada.');return;}
  if(predictionAutosaveTimer!==null){clearTimeout(predictionAutosaveTimer);predictionAutosaveTimer=null;}
  if(predictionsBusy){
   if(register){
    const retry=()=>{if(!n.isConnected)return;if(predictionsBusy){setTimeout(retry,200);return}void persist(true)};
    setTimeout(retry,200);
   }else if(!s.locked){predictionAutosaveTimer=setTimeout(()=>{predictionAutosaveTimer=null;void persist(false)},900)}
   return;
  }
  predictionsBusy=true;
  const savingVersion=dirtyVersion;
  by('realSave').disabled=true;by('realBet').disabled=true;
  statusLine('realSaveIndicator',register?'Registrando palpite no servidor...':'Salvando rascunho no servidor...');
  try{
   const state=collect(),previousDraft=own.state.draft||{};
   if(register){
    const unknown=state.rows.filter(r=>!protectedRow(r)).flatMap(r=>[r.n,r.origin]).filter(x=>norm(x)&&!recognized.has(norm(x)));
    if(unknown.length)throw Error('Conferência administrativa necessária: '+[...new Set(unknown)].join(', '));
    const result=await send('/api/own/register',{revision:own.revision,gameRevision:s.gameRevision,confirm:true,bet:state});
    own.revision=result.revision;own.state.bet=result.bet;
    statusLine('realStatus','Palpite registrado com sucesso. Pastas bloqueadas e rascunho preservados.');
    statusLine('realSaveIndicator','Registro definitivo confirmado. Rascunho independente.');
    return;
   }
   // Each record (draft versus registered bet) has independent frozen state.
   const assemble=(original)=>{
    const allowedRows=state.rows.filter(r=>!protectedRow(r));
    const exactFrozen=(original.rows||[]).filter(protectedRow);
    const result={...state,rows:[...allowedRows,...exactFrozen]};
    if(s.extrasLocked){result.total=original.total??40;result.extras=original.extras||{}}
    return result;
   };
   const draft=assemble(previousDraft);
   const registered=own.state.bet||null;
   const r=await send('/api/own',{revision:own.revision,state:{draft,bet:registered}},'PUT');
   own.revision=r.revision;own.state.draft=draft;
   savedVersion=savingVersion;
   statusLine('realSaveIndicator',dirtyVersion===savedVersion?'Rascunho salvo no servidor.':'Há alterações posteriores ainda não salvas.');
   statusLine('realStatus',register?'Palpite registrado com sucesso.':'Rascunho salvo com sucesso.');
  }catch(e){
   const reason=String(e.message||'Falha desconhecida');
   const denied=/bloquead|não reconhecid|conferência|HTTP 409/i.test(reason);
   statusLine('realStatus',(denied?'Palpite ou rascunho recusado pelo servidor. Nenhum registro novo foi confirmado. ':'Não foi possível salvar. ')+reason);
   statusLine('realSaveIndicator','Não salvo no servidor: '+reason);
   // Do not replace the edited DOM or overwrite the draft silently on a conflict.
  }finally{
   predictionsBusy=false;
   if(n.isConnected){by('realSave').disabled=Boolean(s.locked);by('realBet').disabled=Boolean(s.locked)}
   if(!register&&dirtyVersion>savedVersion&&predictionAutosaveTimer===null&&!s.locked){
    // Retry only after a new edit to avoid an infinite loop on HTTP 403/409.
    statusLine('realSaveIndicator', 'Existem alterações não salvas. Revise e use Salvar rascunho.');
   }
  }
 }
 by('realSubmitProposal').onclick=async()=>{
  const name=by('realProposalName').value.trim();if(!name){statusLine('realProposalStatus','Informe a denominação.');return}
  if(frozen.has(norm(name))){statusLine('realProposalStatus','Esta denominação está bloqueada. Não é possível cadastrar palpite para esta pasta.');return}
  try{const result=await send('/api/ministry-proposals',{name});
   statusLine('realProposalStatus',result.message+' Estado: '+(result.status==='pending'?'Pendente de conferência':
    result.status==='rejected'?'Rejeitado':result.status==='approved-alias'?'Equivalente':
    result.status==='approved-distinct'?'Liberado':result.status)+'. Nenhum palpite foi criado.');}
  catch(e){statusLine('realProposalStatus',e.message)}
 };
 by('realSave').onclick=()=>persist(false);
 by('realBet').onclick=()=>{if(confirm('Registrar somente as pastas abertas? Os registros definitivos bloqueados, extras e total bloqueados serão preservados. O rascunho não será substituído.'))void persist(true)};
 by('realPendingNames').onclick=ev=>{const button=ev.target.closest('[data-review-name]');if(!button)return;by('realProposalName').value=button.dataset.reviewName;by('realProposalName').closest('details').open=true;by('realSubmitProposal').click()};
 by('realAdd').onclick=()=>{const items=rowInputs();items.push(cleanRow({n:'',a:'Criar'}));source.rows=items; n.querySelector('#realRows').innerHTML=items.map((r,i)=>cardRow(r,i,protectedRow(r)||s.locked,s.structureLocked)).join('');refreshProgress();markDirty()};
}
function cardRow(r,i,locked,structureLocked=false){
 const disable=locked?'disabled':'';
 const structureDisable=locked||structureLocked?'disabled':'';
 const row=(label,body)=>'<label>'+label+body+'</label>';
 const inp=(key,value)=>'<input data-field="'+key+'" value="'+esc(value)+'" '+disable+'>';
 return '<div class="card form" data-row="'+i+'"><div class="spread"><h3>'+esc(r.n||'Novo ministério')+'</h3><span class="badge" data-completeness>'+(locked?'Bloqueado':r.person&&r.party&&r.status?'Completo':'Incompleto')+'</span></div>'+
 '<input data-field="n" aria-label="Ministério" value="'+esc(r.n)+'" '+structureDisable+'>'+
 row('Nome do titular','<input data-field="person" list="realKnownNames" autocomplete="off" value="'+esc(r.person)+'" '+disable+'>')+
 row('Partido',select(['',...party],r.party,'data-field="party" '+disable))+
 row('Situação',select(['','Permanece','Novo titular'],r.status,'data-field="status" '+disable))+
 '<details><summary>Alterações na estrutura ministerial</summary>'+
 row('Ação',select(['Manter','Criar','Extinguir','Fundir','Dividir','Renomear'],r.a,'data-field="a" '+structureDisable))+
 row('Pasta de origem / relacionada','<input data-field="origin" value="'+esc(r.origin)+'" '+structureDisable+'>')+'</details></div>';
}
async function adminRefresh(){
 try{
  const info=await api('/api/state'),users=await api('/api/users');
  admin=info;
  if(info.state===null){
   // The authoritative /api/state is empty. No Radar, locks or results can
   // be persisted until the administrator explicitly initializes it.
   const section=by('admin');
   if(section){
    section.innerHTML='<div class="hero"><h1>Central administrativa</h1><p>Configuração inicial da competição</p></div>'+
      '<div class="card form"><h3>Inicializar competição</h3>'+
      '<p>Não existe estado inicial neste banco. Confira a lista de referência antes de habilitar os resultados, o Radar e os bloqueios.</p>'+
      '<label>Ministérios de referência (um por linha)<textarea id="realInitialMinistries" rows="12"></textarea></label>'+
      '<button id="realInitializeCompetition" type="button">Inicializar competição</button>'+
      '<p id="realInitMessage" role="status"></p></div><div class="card"><button id="realAdminLogout" type="button">Sair da conta</button></div>';
    by('realAdminLogout').onclick=logoutToLogin;
    by('realInitialMinistries').value=fallback.join('\n');
    by('realInitializeCompetition').onclick=async()=>{
     const names=by('realInitialMinistries').value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
     if(!names.length||names.length>200||new Set(names.map(norm)).size!==names.length){
      statusLine('realInitMessage','Informe entre 1 e 200 ministérios, sem duplicações.');return;
     }
     if(!confirm('Inicializar a competição com '+names.length+' ministérios?'))return;
     const button=by('realInitializeCompetition');button.disabled=true;
     try{
      const latest=await api('/api/state');
      if(latest.state!==null){statusLine('realInitMessage','A competição já foi inicializada. Recarregue o painel.');return;}
      const state={reference:names,official:[],published:[],publishedExtras:{},
                   lockedPastas:[],extrasLocked:false,locked:false,final:false,
                   radar:[],total:40,extras:{},players:[]};
      await send('/api/state',{revision:latest.revision,state},'PUT');
      await adminRefresh();await loadRadar();
     }catch(error){statusLine('realInitMessage','Não foi possível inicializar: '+error.message)}
     finally{if(button.isConnected)button.disabled=false}
    };
   }
   if(by('painel')){
    const n=by('painel');
    const alert=document.createElement('div');alert.className='card';
    alert.innerHTML='<h3>Configuração inicial pendente</h3><p>A competição ainda não possui estado cadastrado.</p><button data-go="admin" type="button">Abrir configuração administrativa</button>';
    n.prepend(alert);
   }
   for(const id of ['resultados','bloqueios','editorial']){
    if(by(id))by(id).innerHTML='<h1>'+({resultados:'Resultados oficiais',bloqueios:'Bloqueios ministeriais',editorial:'Radar editorial'}[id])+'</h1><div class="card" role="status">Inicialize a competição na Central administrativa antes de utilizar este módulo.</div>';
   }
   return;
  }
  let refreshLockCenter=async()=>{};
  if(by('admin')){
   const active=users.filter(u=>u.status==='active');
   const registered=users.filter(u=>u.registered);
   const published=(info.state.published||[]).length;
   const reference=(info.state.reference||[]).length;
   const metricCards=[[users.length,'Contas cadastradas'],[registered.length,'Palpites registrados'],[active.length,'Contas ativas'],[published+'/'+reference,'Ministérios apurados']];
   const adminMenu=[['resultados','✓','Resultados','Publicar confirmações'],['bloqueios','▣','Bloqueios','Encerrar pastas'],['editorial','◎','Radar político','Registros editoriais'],['ranking','♜','Ranking','Consultar classificação'],['regras','▧','Documentação','Regras, termos e políticas']];
   by('admin').innerHTML='<div class="hero"><div class="caps">Acesso restrito</div><h1>Central de comando</h1><p>Bolão da Esplanada 2027</p></div>'+
    '<div class="grid" id="adminMetrics">'+metricCards.map(([v,label])=>'<div class="card"><div class="metric red">'+esc(v)+'</div><small>'+esc(label)+'</small></div>').join('')+'</div>'+
    '<div class="grid two mobile-full"><div class="card"><h3>Crescimento de participantes</h3><div id="growth"><p class="muted">Histórico diário não disponibilizado nesta API.</p></div></div>'+
    '<div class="card"><h3>Infraestrutura</h3><div id="infra"><p class="muted">Métricas de CPU, memória e backups não disponibilizadas nesta API.</p></div></div></div>'+
    '<h2>Menu administrativo</h2><div class="grid two" id="adminMenu">'+adminMenu.map(item=>'<button class="card tile" data-go="'+item[0]+'"><span class="symbol">'+item[1]+'</span><h3>'+item[2]+'</h3><small>'+item[3]+'</small></button>').join('')+'</div>'+
    '<div class="card"><button id="realAdminLogout" type="button">Sair da conta</button></div>'+ 
    '<h2>Participantes</h2><div id="realUsers" class="stack"></div><div class="card"><h3>Ministérios sugeridos pelos participantes</h3><div id="realCustomMinistries"></div><button id="realRefreshCustom" type="button">Atualizar sugestões</button><p id="realCustomMessage" role="status"></p></div><div class="card"><h3>Revisão de grafias de nomes</h3><div id="realNameReview"></div><button id="realRefreshReview" type="button">Conferir divergências</button><p id="realReviewMessage" role="status"></p></div><div class="card"><h3>Conferência ministerial</h3><p>Analise cada denominação uma única vez. A similaridade apenas sugere vínculos; nenhuma decisão é automática.</p><label>Similaridade mínima das sugestões automáticas (%)<input id="ministrySimilarityMinimum" type="number" min="0" max="100" step="1" value="'+ministrySimilarityMinimum+'"></label><button type="button" id="applyMinistrySimilarity">Aplicar filtro</button><p id="ministrySuggestionCount" role="status"></p><p id="realMinistryFilterMessage" role="status"></p><div id="realMinistryProposals"></div><button id="realRefreshMinistryProposals" type="button">Atualizar solicitações</button><p id="realMinistryProposalsMessage" role="status"></p><div id="realMinistryReview"></div><button id="realRefreshMinistryReview" type="button">Atualizar equivalências</button><p id="realMinistryReviewMessage" role="status"></p></div><p id="adminMessage" role="status"></p>';
   by('realAdminLogout').onclick=logoutToLogin;
   by('realUsers').innerHTML=users.map(u=>'<div class="card"><div class="spread"><b>'+esc(u.nick)+'</b><small>'+esc(u.status)+'</small></div><small>'+(u.registered?'Palpite registrado':'Sem palpite')+'</small><p><button class="realUserAction" data-uid="'+u.id+'" data-action="'+(u.status==='active'?'delete':'activate')+'">'+(u.status==='active'?'Excluir':'Reativar')+'</button> <button class="realUserAction" data-uid="'+u.id+'" data-action="suspend">Suspender</button> <button class="realUserAction" data-uid="'+u.id+'" data-action="purge">Excluir definitivamente</button></p></div>').join('')||'<div class="card">Nenhum participante.</div>';
   by('realUsers').onclick=async ev=>{const b=ev.target.closest('.realUserAction');if(!b)return;const action=b.dataset.action;if(!confirm('Confirmar operação '+action+'?'))return;const payload={action};if(action==='purge'){payload.confirm=prompt('Digite EXCLUIR para confirmar');if(payload.confirm!=='EXCLUIR')return}try{await send('/api/users/'+b.dataset.uid,payload);await adminRefresh()}catch(e){statusLine('adminMessage',e.message)}};
   const loadCustom=async()=>{try{
    const items=await api('/api/custom-ministries');
    by('realCustomMinistries').innerHTML=items.map((item,i)=>'<div class="spread" data-custom="'+i+'"><span>'+esc(item.name)+(item.locked?' · Bloqueado':'')+'</span>'+(item.inOfficial?'Conferido':'<button type="button" data-add="'+i+'">Adicionar à conferência</button>')+'</div>').join('')||'<small>Nenhuma sugestão disponível.</small>';
    by('realCustomMinistries').onclick=async e=>{const btn=e.target.closest('[data-add]');if(!btn)return;const item=items[Number(btn.dataset.add)];if(!item||item.inOfficial)return;
      const current=await api('/api/state');const g=current.state||{};const official=g.official||[];
      if(official.some(r=>norm(r.n)===norm(item.name))){statusLine('realCustomMessage','A pasta já está na conferência.');return}
      try{await send('/api/state',{revision:current.revision,state:{...g,official:[...official,{n:item.name,a:'Criar',origin:'',person:'',party:'',status:'',source:'',structureConfirmed:false}]}},'PUT');await adminRefresh()}catch(err){statusLine('realCustomMessage',err.message)}
    };
   }catch(err){statusLine('realCustomMessage',err.message)}};
   const loadReview=async()=>{try{
    const items=await api('/api/name-review');
    by('realNameReview').innerHTML=items.map((item,i)=>'<div class="spread"><span>'+esc(item.pasta)+' · '+esc(item.name)+' → '+esc(item.official)+'</span><button type="button" data-review="'+i+'">'+(item.approved?'Revogar':'Confirmar equivalência')+'</button></div>').join('')||'<small>Nenhuma divergência para revisão.</small>';
    by('realNameReview').onclick=async e=>{const btn=e.target.closest('[data-review]');if(!btn)return;const item=items[Number(btn.dataset.review)];if(!item)return;if(!confirm('Confirmar revisão de nome?'))return;
      try{await send('/api/name-review',{...item,approve:!item.approved});await loadReview()}catch(err){statusLine('realReviewMessage',err.message)}
    };
   }catch(err){statusLine('realReviewMessage',err.message)}};
   let ministryDecisionBusy=false;
   // The confirmation stays inside the administrative page, not a native dialog.
   const confirmMinistryDecision=(question,messageId)=>new Promise(resolve=>{
    const message=by(messageId);
    const panel=document.createElement('div');
    panel.className='card';
    panel.setAttribute('data-ministry-confirmation','');
    panel.innerHTML='<p>'+esc(question)+'</p><div class="spread"><button type="button" data-ministry-confirm>Confirmar operação</button><button type="button" data-ministry-cancel>Cancelar</button></div>';
    message.before(panel);
    const finish=value=>{panel.remove();resolve(value);};
    panel.querySelector('[data-ministry-confirm]').onclick=()=>finish(true);
    panel.querySelector('[data-ministry-cancel]').onclick=()=>finish(false);
    panel.querySelector('[data-ministry-confirm]').focus();
    panel.scrollIntoView({block:'nearest'});
   });
   let ministryReviewRequest=0,ministryProposalRequest=0;
   let automaticSuggestionCount=0,explicitSuggestionCount=0;
   const updateMinistrySuggestionCount=()=>statusLine('ministrySuggestionCount',(automaticSuggestionCount+explicitSuggestionCount)+' sugestões automáticas exibidas. O catálogo integral e o histórico não são filtrados.');
   const loadMinistryReview=async()=>{
    const request=++ministryReviewRequest;
    const container=by('realMinistryReview');
    try{
     const [records,history]=await Promise.all([
      api('/api/ministry-review'),api('/api/ministry-review-history')]);
     if(request!==ministryReviewRequest||container!==by('realMinistryReview'))return;
     const allPending=records.filter(r=>(r.status||'pending')==='pending');
     const pending=allPending.filter(r=>!r.explicitProposal&&r.similarity>=ministrySimilarityMinimum)
      .sort((a,b)=>b.similarity-a.similarity);
     const groups=new Map();
     const manual=allPending.filter(r=>!r.explicitProposal);
     manual.forEach((item,i)=>{const key=norm(item.name);if(!groups.has(key))groups.set(key,{name:item.name,items:[],manual:[]});groups.get(key).manual.push({item,i});});
     pending.forEach((item,i)=>{groups.get(norm(item.name)).items.push({item,i});});
     automaticSuggestionCount=pending.length;updateMinistrySuggestionCount();
     const decided=records.filter(r=>(r.status||'pending')!=='pending');
     const keyOf=(official,name)=>norm(official)+'|'+norm(name);
     const combined=new Map();
     for(const item of decided)combined.set(keyOf(item.official,item.name),item);
     // Prior decisions must remain visible even if the corresponding user
     // is no longer active. Historical timestamps are never fabricated.
     for(const event of history){
      const key=keyOf(event.official,event.name);
      if(!decided.some(item=>keyOf(item.official,item.name)===key)){
       const state=event.action==='approve'?'approved':event.action==='revoke'?'revoked':'rejected';
       // The most recent event is the current decision when the original
       // participant is no longer active; do not freeze at the first event.
       combined.set(key,{official:event.official,name:event.name,status:state,
                         count:0,similarity:null,decidedAt:event.at});
      }
     }
     const archive=[...combined.values()];
     const itemTitle=item=>'<b>'+esc(item.name)+'</b><small> → '+esc(item.official)+
      (item.similarity===null?'':' · similaridade '+item.similarity+'%')+'</small>';
     const statusLabel=status=>status==='approved'?'Aprovada':status==='revoked'?'Revogada':
      status==='rejected'?'Rejeitada':'Pendente';
     by('realMinistryReview').innerHTML=
      '<h3>Outras denominações em palpites ('+groups.size+')</h3>'+
      ([...groups.values()].map(group=>'<div class="card" data-automatic-ministry><b>'+esc(group.name)+'</b><span class="badge">Pendente</span>'+
       '<label>Pesquisar referência para conferência manual<input type="search" data-legacy-search placeholder="Pesquisar ministério"></label><select data-legacy-target><option value="">Selecione uma referência</option>'+
       group.manual.map(({item,i})=>'<option value="'+i+'">'+esc(item.official)+'</option>').join('')+'</select><button type="button" data-legacy-link>Vincular referência selecionada</button>'+
       group.items.map(({item,i})=>'<div class="row"><small>'+esc(item.official)+' · similaridade '+item.similarity+'%</small><div class="spread"><button type="button" data-ministry-pending-approve="'+i+'">Confirmar equivalência</button>'+
       '<button type="button" data-ministry-pending-reject="'+i+'">Rejeitar equivalência</button></div></div>').join('')+'</div>').join('')||
       '<p class="muted">Nenhuma equivalência pendente.</p>')+
      '<h3>Histórico de decisões ('+archive.length+')</h3>'+
      (archive.map((item,i)=>'<div class="card"><div class="spread"><div>'+itemTitle(item)+
       '</div><span class="badge">'+statusLabel(item.status)+'</span></div>'+
       (item.decidedAt?'<small>Última decisão: '+radarTimestamp(item.decidedAt)+'</small>':
        '<small>Decisão anterior à implantação do histórico; data não disponível.</small>')+
       '<button type="button" data-ministry-review-toggle="'+i+'">Revisar decisão</button>'+
       '<div data-ministry-review-actions="'+i+'" hidden style="display:none"><div class="spread">'+
       (item.status==='approved'?'<button type="button" data-ministry-history-reject="'+i+'">Revogar aprovação</button>':
        '<button type="button" data-ministry-history-approve="'+i+'">Reavaliar e aprovar</button>')+'</div></div></div>').join('')||
       '<p class="muted">Nenhuma decisão registrada.</p>')+
      '<details><summary>Eventos de conferência ('+history.length+')</summary>'+
      history.slice().reverse().map(event=>'<div class="row"><small>'+
       radarTimestamp(event.at)+' · '+esc(event.name)+' → '+esc(event.official)+
       ' · '+statusLabel(event.action==='approve'?'approved':event.action==='revoke'?'revoked':'rejected')+
       '</small></div>').join('')+'</details>';
     by('realMinistryReview').oninput=ev=>{
      const input=ev.target.closest('[data-legacy-search]');if(!input)return;
      const select=input.closest('[data-automatic-ministry]').querySelector('[data-legacy-target]');
      for(const option of select.options)option.hidden=option.value!==''&&!norm(option.textContent).includes(norm(input.value));
      if(select.selectedOptions[0]?.hidden)select.value='';
     };
     by('realMinistryReview').onclick=async ev=>{
      const manualButton=ev.target.closest('[data-legacy-link]');
      if(manualButton){
       const select=manualButton.closest('[data-automatic-ministry]').querySelector('[data-legacy-target]');
       if(!select.value||ministryDecisionBusy){statusLine('realMinistryReviewMessage','Selecione uma referência válida.');return;}
       const item=manual[Number(select.value)];if(!item)return;
       ministryDecisionBusy=true;manualButton.disabled=true;
       try{
        if(!await confirmMinistryDecision('Vincular "'+item.name+'" → "'+item.official+'"?','realMinistryReviewMessage'))return;
        await send('/api/ministry-review',{revision:item.revision,referenceId:item.referenceId,name:item.name,approve:true});
        await refreshMinistrySections();await loadRanking();
        statusLine('realMinistryReviewMessage','Equivalência confirmada.');
       }catch(err){await loadMinistryReview();statusLine('realMinistryReviewMessage',err.message)}
       finally{ministryDecisionBusy=false;if(manualButton.isConnected)manualButton.disabled=false;}
       return;
      }
      const toggle=ev.target.closest('[data-ministry-review-toggle]');
      if(toggle){
       const controls=by('realMinistryReview').querySelector('[data-ministry-review-actions="'+toggle.dataset.ministryReviewToggle+'"]');
       if(controls){controls.hidden=!controls.hidden;controls.style.display=controls.hidden?'none':''}
       return;
      }
      const button=ev.target.closest('[data-ministry-pending-approve],[data-ministry-pending-reject],[data-ministry-history-approve],[data-ministry-history-reject]');
      if(!button||ministryDecisionBusy)return;
      const pendingAction=button.hasAttribute('data-ministry-pending-approve')||button.hasAttribute('data-ministry-pending-reject');
      const approve=button.hasAttribute('data-ministry-pending-approve')||button.hasAttribute('data-ministry-history-approve');
      const i=Number(button.dataset.ministryPendingApprove??button.dataset.ministryPendingReject??
        button.dataset.ministryHistoryApprove??button.dataset.ministryHistoryReject);
      const item=(pendingAction?pending:archive)[i];if(!item)return;
      if((item.status==='approved'&&approve)||(!approve&&['rejected','revoked'].includes(item.status))){
       statusLine('realMinistryReviewMessage','Esta decisão já está registrada.');return;
      }
      ministryDecisionBusy=true;button.disabled=true;
      try{
       if(!Number.isInteger(item.revision)||!item.referenceId){statusLine('realMinistryReviewMessage','Decisão histórica sem referência atual. Atualize a conferência.');return;}
       if(!await confirmMinistryDecision((approve?'Confirmar':item.status==='approved'?'Revogar':'Rejeitar')+' a equivalência "'+item.name+'" → "'+item.official+'"?','realMinistryReviewMessage')){
        statusLine('realMinistryReviewMessage','Operação cancelada. Nenhuma alteração realizada.');return;
       }
       await send('/api/ministry-review',{revision:item.revision,referenceId:item.referenceId,name:item.name,approve});
       await refreshMinistrySections();
       await loadRanking();
       statusLine('realMinistryReviewMessage',approve?'Equivalência confirmada.':item.status==='approved'?'Aprovação revogada.':'Equivalência rejeitada.');
      }catch(err){
       const reason=String(err.message||'Falha desconhecida');
       await loadMinistryReview();
       statusLine('realMinistryReviewMessage',(/estrutura ministerial bloqueada/i.test(reason)?'Operação proibida pelo bloqueio estrutural. ':'Operação não concluída: ')+reason);
      }
      finally{ministryDecisionBusy=false;if(button.isConnected)button.disabled=false}
     };
    }catch(err){statusLine('realMinistryReviewMessage',err.message)}
   };
   const loadMinistryProposals=async()=>{
    const request=++ministryProposalRequest,container=by('realMinistryProposals');
    try{
     const list=await api('/api/ministry-proposals');
     if(request!==ministryProposalRequest||container!==by('realMinistryProposals'))return;
     const pending=list.filter(item=>item.status==='pending');
     const history=list.filter(item=>item.status!=='pending');
     const suggestionsFor=item=>(item.suggestions||[]).filter(x=>x.similarity>=ministrySimilarityMinimum).sort((a,b)=>b.similarity-a.similarity);
     explicitSuggestionCount=pending.reduce((count,item)=>count+suggestionsFor(item).length,0);updateMinistrySuggestionCount();
     const previous=new Map([...container.querySelectorAll('[data-ministry-proposal-card]')].map(card=>[card.dataset.ministryProposalCard,{name:card.querySelector('[data-proposal-reference]')?.value,search:card.querySelector('[data-proposal-search]')?.value,target:card.querySelector('[data-proposal-target]')?.value}]));
     const options=(item,term='')=>'<option value="">Escolha o ministério existente</option>'+(item.suggestions||[]).filter(x=>norm(x.official).includes(norm(term))).map(x=>'<option value="'+esc(x.referenceId)+'">'+esc(x.official)+'</option>').join('');
     container.innerHTML='<h3>Pendentes de conferência ('+pending.length+')</h3>'+pending.map((item,i)=>
      '<div class="card" data-ministry-proposal-card="'+esc(norm(item.name))+'"><b>'+esc(item.name)+'</b><p>Pendente</p>'+
      '<h3>Sugestões automáticas ('+suggestionsFor(item).length+')</h3><div data-proposal-automatic="'+i+'">'+
       (suggestionsFor(item).map(x=>'<div class="spread"><small>'+esc(x.official)+' · '+x.similarity+'%</small><button type="button" data-proposal-suggestion="'+i+'" data-reference-id="'+esc(x.referenceId)+'">Selecionar</button></div>').join('')||'<p class="muted">Nenhuma sugestão atinge '+ministrySimilarityMinimum+'%. Pesquise no catálogo integral ou crie uma referência.</p>')+'</div>'+
       '<label>Pesquisar no catálogo integral<input type="search" data-proposal-search="'+i+'" placeholder="Filtrar ministérios pelo nome"></label><label>Selecione o ministério de destino<select data-proposal-target="'+i+'">'+options(item)+'</select></label><button type="button" data-proposal-alias="'+i+'">Vincular a ministério existente</button>'+
       '<label>Denominação principal da nova referência<input maxlength="300" data-proposal-reference="'+i+'" value="'+esc(item.name)+'"></label><div class="spread"><button type="button" data-proposal-distinct="'+i+'">Criar ministério de referência</button>'+
       '<button type="button" data-proposal-reject="'+i+'">Rejeitar denominação</button></div></div>').join('')+
      (pending.length?'':'<p class="muted">Nenhuma solicitação pendente.</p>')+
      '<details><summary>Histórico de conferências ('+history.length+')</summary>'+history.map(item=>
       '<div class="row"><strong>'+esc(item.name)+'</strong> — '+esc(item.status==='approved-distinct'?'Liberado como distinto':
        item.status==='approved-alias'?'Equivalente':item.status==='rejected'?'Rejeitado':item.status)+(item.referenceName?' · Referência: '+esc(item.referenceName):'')+'</div>').join('')+'</details>'+
      '<p class="muted">Criar referência não publica resultado, não altera a estrutura original nem concede pontos.</p>';
     pending.forEach((item,i)=>{
      const saved=previous.get(norm(item.name));if(!saved)return;
      const principal=container.querySelector('[data-proposal-reference="'+i+'"]'),search=container.querySelector('[data-proposal-search="'+i+'"]'),target=container.querySelector('[data-proposal-target="'+i+'"]');
      if(saved.name!==undefined)principal.value=saved.name;
      search.value=saved.search||'';target.innerHTML=options(item,search.value);
      if([...target.options].some(x=>x.value===saved.target))target.value=saved.target;
     });
     container.oninput=event=>{
      const input=event.target.closest('[data-proposal-search]');if(!input)return;
      const index=Number(input.dataset.proposalSearch),item=pending[index];
      const list=by('realMinistryProposals').querySelector('[data-proposal-target="'+index+'"]');
      if(!item||!list)return;
      const selected=list.value,term=norm(input.value);
      list.innerHTML=options(item,term);
      if([...list.options].some(x=>x.value===selected))list.value=selected;
     };
     container.onclick=async event=>{
      const suggestion=event.target.closest('[data-proposal-suggestion]');
      if(suggestion&&!ministryDecisionBusy){
       const i=Number(suggestion.dataset.proposalSuggestion),item=pending[i];
       if(!item||!suggestionsFor(item).some(x=>x.referenceId===suggestion.dataset.referenceId))return;
       const search=container.querySelector('[data-proposal-search="'+i+'"]'),target=container.querySelector('[data-proposal-target="'+i+'"]');
       search.value='';target.innerHTML=options(item);target.value=suggestion.dataset.referenceId;return;
      }
      const button=event.target.closest('[data-proposal-distinct],[data-proposal-reject],[data-proposal-alias]');
      if(!button||ministryDecisionBusy)return;
      const approve=button.hasAttribute('data-proposal-distinct');
      const alias=button.hasAttribute('data-proposal-alias');
      const index=Number(approve?button.dataset.proposalDistinct:alias?button.dataset.proposalAlias:button.dataset.proposalReject),item=pending[index];
      if(!item)return;
      const target=alias?by('realMinistryProposals').querySelector('[data-proposal-target="'+index+'"]')?.value:'';
      const selectedReference=(item.suggestions||[]).find(x=>x.referenceId===target);
      if(alias&&!selectedReference){statusLine('realMinistryProposalsMessage','Selecione o ministério existente para confirmar a equivalência.');return}
      const principal=approve?by('realMinistryProposals').querySelector('[data-proposal-reference="'+index+'"]')?.value.trim():'';
      if(approve&&!principal){statusLine('realMinistryProposalsMessage','Informe a denominação principal da referência.');return}
      ministryDecisionBusy=true;button.disabled=true;
      try{
       if(!await confirmMinistryDecision((alias?'Vincular a '+selectedReference.official:approve?'Criar referência '+principal+' a partir de':'Rejeitar')+' a denominação '+item.name+'?','realMinistryProposalsMessage')){
        statusLine('realMinistryProposalsMessage','Operação cancelada. Nenhuma alteração realizada.');return;
       }
       if(alias)await send('/api/ministry-review',{revision:item.revision,referenceId:target,name:item.name,approve:true});
       else await send('/api/ministry-proposal-review',{revision:item.revision,name:item.name,decision:approve?'create-reference':'reject',...(approve?{referenceName:principal}:{})});
       await refreshMinistrySections();
       statusLine('realMinistryProposalsMessage','Decisão administrativa registrada.');
      }catch(error){
       const reason=String(error.message||'Falha desconhecida');
       await loadMinistryProposals();
       statusLine('realMinistryProposalsMessage',(/estrutura ministerial bloqueada/i.test(reason)?'Operação proibida pelo bloqueio estrutural. ':'Operação não concluída: ')+reason);
      }
      finally{ministryDecisionBusy=false;if(button.isConnected)button.disabled=false}
     };
    }catch(e){statusLine('realMinistryProposalsMessage',e.message)}
   };
   const refreshMinistrySections=async()=>{
    admin=await api('/api/state');
    await loadMinistryReview();
    await Promise.all([loadMinistryProposals(),loadCustom(),refreshLockCenter()]);
   };
   by('applyMinistrySimilarity').onclick=async()=>{
    if(ministryDecisionBusy)return;
    const value=by('ministrySimilarityMinimum').valueAsNumber;
    if(!Number.isInteger(value)||value<0||value>100){statusLine('realMinistryFilterMessage','Informe um percentual inteiro de 0 a 100.');return;}
    ministrySimilarityMinimum=value;statusLine('realMinistryFilterMessage','');
    await Promise.all([loadMinistryReview(),loadMinistryProposals()]);
   };
   by('realRefreshCustom').onclick=loadCustom;
   by('realRefreshReview').onclick=loadReview;
   by('realRefreshMinistryReview').onclick=loadMinistryReview;
   by('realRefreshMinistryProposals').onclick=loadMinistryProposals;
   // Optional lookups must never delay registration of the official-results handler.
   void Promise.allSettled([loadCustom(),loadReview(),loadMinistryReview(),loadMinistryProposals()]);
  }
  const state=admin.state||{},rows=state.official||[];
  if(by('bloqueios')){
   const section=by('bloqueios');
   section.innerHTML='<h1>Central de bloqueios</h1><p class="muted">Bloqueios administrativos temporários são separados dos resultados oficiais publicados.</p>'+
    '<div id="lockCenterContent" role="status">Carregando pastas e bloqueios...</div>';
   let lockBusy=false,lockRenderVersion=0;
   async function renderLockCenter(message=''){
    const version=++lockRenderVersion;
    const searchValue=section.querySelector('#lockCenterSearch')?.value||'';
    const filterValue=section.querySelector('#lockCenterFilter')?.value||'all';
    try{
     const snapshot=await api('/api/lock-center');
     if(!section.isConnected||version!==lockRenderVersion)return false;
     const records=snapshot.ministries||[];
     section.innerHTML='<h1>Central de bloqueios</h1>'+
      '<div class="grid two"><div class="card"><div class="metric">'+snapshot.open+'</div><small>Pastas efetivamente abertas</small></div>'+
      '<div class="card"><div class="metric red">'+snapshot.blocked+'</div><small>Pastas efetivamente bloqueadas</small></div>'+
      '<div class="card"><div class="metric">'+snapshot.definitiveBlocked+'</div><small>Bloqueios definitivos ou legados</small></div>'+
      '<div class="card"><div class="metric">'+snapshot.temporaryBlocked+'</div><small>Bloqueios administrativos individuais</small></div></div>'+
      '<p id="lockCenterMessage" role="status" aria-live="polite">'+esc(message)+'</p>'+
      '<div id="lockCenterConfirmation" class="card" hidden style="display:none"><p id="lockCenterQuestion"></p><div class="spread"><button type="button" id="lockCenterConfirm">Confirmar operação</button><button type="button" id="lockCenterCancel">Cancelar</button></div></div>'+
      '<div class="card"><h3>Bloqueio total da competição</h3>'+
      '<p id="lockCenterFullStatus">'+(snapshot.permanentFullLock?'Bloqueio total definitivo — não reversível':snapshot.temporaryFullLock?'Bloqueio total ativo':'Bloqueio total desativado')+'</p>'+
      '<button type="button" data-lock-action="'+(snapshot.temporaryFullLock?'unlock_all':'lock_all')+'" '+(snapshot.permanentFullLock?'disabled':'')+'>'+
      (snapshot.temporaryFullLock?'Desativar bloqueio total temporário':'Bloquear toda a competição')+'</button>'+
      '<small>Desativar o bloqueio total não remove bloqueios individuais nem aqueles originados em resultados publicados.</small></div>'+
      '<div class="card"><h3>Estrutura ministerial</h3>'+
      '<p>'+(snapshot.structureLock?'Alterações estruturais temporariamente bloqueadas':'Controle estrutural temporário desativado')+'</p>'+
      '<button type="button" data-lock-action="'+(snapshot.structureLock?'unlock_structure':'lock_structure')+'">'+
      (snapshot.structureLock?'Liberar estrutura ministerial':'Bloquear estrutura ministerial')+'</button>'+
      '<small>O controle estrutural limita criação e mudanças de nome, ação ou origem; não modifica os dados já registrados.</small></div>'+
      '<div class="card form"><label>Pesquisar ministério<input type="search" id="lockCenterSearch" placeholder="Nome ou denominação equivalente"></label>'+
      '<label>Filtrar situação<select id="lockCenterFilter"><option value="all">Todos</option><option value="open">Abertos</option><option value="blocked">Bloqueados</option><option value="definitive">Definitivos</option><option value="temporary">Temporários</option><option value="review">Pendentes de conferência</option></select></label>'+
      '<small id="lockCenterCount"></small></div>'+
      '<div id="lockCenterRows" class="stack">'+records.map((r,i)=>
       '<div class="card" data-lock-row="'+i+'"><div class="spread"><div><h3>'+esc(r.name)+'</h3>'+
       '<small>'+esc(r.origins.join(', '))+' · '+r.participantCount+' participante(s)</small></div>'+
       '<span class="badge">'+(r.definitive?'Definitivo/legado':r.temporary?'Administrativo':snapshot.fullLock?'Bloqueio total':r.blocked?'Bloqueado':'Aberto')+'</span></div>'+
       (r.aliases.length?'<small>Equivalências reconhecidas: '+esc(r.aliases.join(', '))+'</small>':'')+
       (r.requiresReview?'<p class="muted">Denominação aguardando conferência administrativa</p>':'')+
       '<div class="spread"><button type="button" data-lock-item="'+i+'" data-lock-action="'+(r.temporary?'unlock':'lock')+'" '+
       (r.definitive||(!r.temporary&&r.blocked)?'disabled':'')+'>'+
       (r.temporary?'Desbloquear':'Bloquear')+'</button>'+
       (r.definitive?'<small>Bloqueio definitivo não removível</small>':'')+'</div></div>').join('')+'</div>'+
      '<div class="card"><h3>Últimas operações</h3>'+
      (snapshot.operations||[]).map(op=>'<div class="row"><small>'+esc(new Date(op.at*1000).toLocaleString('pt-BR'))+
       ' · '+esc(op.actor)+' · '+esc(op.action.replace('lock_center_',''))+
       (op.ministry?' · '+esc(op.ministry):'')+'</small></div>').join('')+
      '</div>';
     const apply=()=>{
      const search=norm(by('lockCenterSearch').value),filter=by('lockCenterFilter').value;
      let visible=0;
      for(const el of section.querySelectorAll('[data-lock-row]')){
       const r=records[Number(el.dataset.lockRow)];
       const matches=norm(r.name).includes(search)||r.aliases.some(alias=>alias.includes(search));
       const selected=filter==='all'||(filter==='open'&&!r.blocked&&!snapshot.fullLock)||
        (filter==='blocked'&&(r.blocked||snapshot.fullLock))||(filter==='definitive'&&r.definitive)||
        (filter==='temporary'&&r.temporary)||(filter==='review'&&r.requiresReview);
       el.hidden=!(matches&&selected);el.style.display=el.hidden?'none':'';
       if(!el.hidden)visible++;
      }
      by('lockCenterCount').textContent=visible+' de '+records.length+' pastas';
     };
     by('lockCenterSearch').value=searchValue;
     by('lockCenterFilter').value=filterValue;
     by('lockCenterSearch').oninput=apply;
     by('lockCenterFilter').onchange=apply;
     apply();
     const panel=by('lockCenterConfirmation');
     let pending=null;
     const showConfirmation=visible=>{panel.hidden=!visible;panel.style.display=visible?'':'none';};
     const cancel=()=>{pending=null;showConfirmation(false);};
     by('lockCenterCancel').onclick=()=>{if(!lockBusy){cancel();statusLine('lockCenterMessage','Operação cancelada. Nenhuma alteração realizada.');}};
     section.onclick=ev=>{
      const button=ev.target.closest('[data-lock-action]');if(!button||button.disabled||lockBusy)return;
      const action=button.dataset.lockAction;
      const item=button.hasAttribute('data-lock-item')?records[Number(button.dataset.lockItem)]:null;
      const label=action==='lock'?'bloquear':action==='unlock'?'desbloquear':
       action==='lock_all'?'bloquear toda a competição':action==='unlock_all'?'desativar o bloqueio total':
       action==='lock_structure'?'bloquear a estrutura':'desbloquear a estrutura';
      if(button.hasAttribute('data-lock-item')&&!item){statusLine('lockCenterMessage','Pasta indisponível. Atualize a central.');return;}
      pending={action,revision:snapshot.revision,confirm:true,...(item?{name:item.name}:{})};
      by('lockCenterQuestion').textContent='Confirmar '+label+(item?' — '+item.name:'')+'?';
      showConfirmation(true);
      statusLine('lockCenterMessage','Aguardando confirmação administrativa.');
      by('lockCenterConfirm').focus();
      panel.scrollIntoView({block:'nearest'});
     };
     by('lockCenterConfirm').onclick=async()=>{
      if(!pending||lockBusy)return;
      const payload=pending;
      lockBusy=true;
      const controls=[...section.querySelectorAll('[data-lock-action],#lockCenterConfirm,#lockCenterCancel')];
      const disabled=controls.map(el=>el.disabled);controls.forEach(el=>el.disabled=true);
      statusLine('lockCenterMessage','Enviando operação ao servidor...');
      let committed=false;
      try{
       const response=await send('/api/lock-center',payload);
       if(response.ok!==true||response.action!==payload.action)throw Error('Resposta inesperada do servidor.');
       committed=true;
       const messages={lock_all:'Bloqueio total ativado com sucesso.',unlock_all:'Bloqueio total desativado com sucesso. Bloqueios anteriores preservados.',lock_structure:'Bloqueio estrutural ativado com sucesso.',unlock_structure:'Bloqueio estrutural desativado com sucesso.',lock:'Bloqueio individual ativado com sucesso.',unlock:'Bloqueio individual desativado com sucesso.'};
       cancel();
       await renderLockCenter(messages[payload.action]);
       if(admin)admin.revision=response.revision;
      }catch(error){
       cancel();
       await renderLockCenter((committed?'Operação registrada; atualização incompleta: ':'Operação não confirmada: ')+error.message);
      }finally{
       lockBusy=false;
       controls.forEach((el,i)=>{if(el.isConnected)el.disabled=disabled[i]});
      }
     };
     return true;
    }catch(error){
     if(version!==lockRenderVersion)return false;
     section.onclick=null;
     section.innerHTML='<h1>Central de bloqueios</h1><p id="lockCenterMessage" role="status">'+esc((message?message+' ':'')+'Não foi possível consultar a central: '+error.message)+'</p><button type="button" id="lockCenterRetry">Tentar novamente</button>';
     by('lockCenterRetry').onclick=()=>renderLockCenter();
     return false;
    }
   }
   refreshLockCenter=()=>lockBusy?Promise.resolve(false):renderLockCenter();
   await renderLockCenter();
  }
  if(by('resultados')){
   let editingIndex=null;
   const structural=['Manter','Criar','Extinguir','Fundir','Dividir','Renomear'];
   by('resultados').innerHTML='<h1>Resultados oficiais</h1><div class="card form"><h3 id="officialFormTitle">Adicionar pasta à conferência</h3><label>Pasta<input id="officialName"></label><label>Ação '+select(structural,'Manter','id="officialAction"')+'</label><label>Pasta de origem ou relacionada<input id="officialOrigin"></label><label>Titular<input id="officialPerson"></label><label>Partido'+select(['',...party],'','id="officialParty"')+'</label><label>Situação'+select(['','Permanece','Novo titular'],'','id="officialStatus"')+'</label><label>Fonte oficial<input id="officialSource"></label><label><input id="officialConfirmed" type="checkbox"> Confirmo a conferência da fonte oficial</label><button id="officialAdd" type="button">Salvar registro oficial</button> <button id="officialCancel" type="button">Limpar</button><p id="officialMessage" role="status"></p></div>'+
    '<div class="stack">'+rows.map((r,i)=>'<div class="card"><div class="spread"><b>'+esc(r.n)+'</b><small>'+esc(r.person||'Pendente')+'</small></div><p>'+esc(r.source||'Sem fonte')+'</p>'+(r.publishedKey?'<small>Resultado já publicado</small>':'<button class="realEditOfficial" type="button" data-index="'+i+'">Editar</button> <button class="realPreviewOfficial" type="button" data-index="'+i+'">Prévia da apuração</button> <button class="realPublish" type="button" data-index="'+i+'">Publicar resultado</button>')+'</div>').join('')+'</div>';
   const clearOfficial=()=>{editingIndex=null;['officialName','officialOrigin','officialPerson','officialSource'].forEach(id=>by(id).value='');by('officialAction').value='Manter';by('officialParty').value='';by('officialStatus').value='';by('officialConfirmed').checked=false;by('officialFormTitle').textContent='Adicionar pasta à conferência';};
   by('officialCancel').onclick=clearOfficial;
   const controls=document.createElement('div');
   controls.className='card form';
   controls.innerHTML='<h3>Controle da apuração</h3><label>Total oficial de ministérios<input id="realOfficialTotal" type="number" min="1" max="200" value="'+esc(state.total||40)+'"></label>'+
     '<h3>Resultados extras</h3>'+['Mulheres','Ministros mantidos','Partidos representados','Sem filiação'].map((label,i)=>'<label>'+label+'<input type="number" min="0" class="realOfficialExtra" data-extra="'+i+'" value="'+esc((state.extras||{})[i]??'')+'"></label>').join('')+
     '<div class="spread"><button id="realSaveOfficialTotal" type="button">Salvar conferência</button><button id="realPublishOfficialExtras" type="button" '+(state.extrasLocked?'disabled':'')+'>Publicar resultados extras</button><button id="realFinalizeOfficial" type="button" '+(state.final?'disabled':'')+'>Finalizar apuração</button></div><p id="realOfficialControlsMsg" role="status"></p>';
   by('resultados').append(controls);
   const officialControls=()=>{
     const total=Number(by('realOfficialTotal').value);
     if(!Number.isInteger(total)||total<1||total>200)throw Error('Informe um total oficial válido.');
     const extras={};
     document.querySelectorAll('.realOfficialExtra').forEach(el=>{
       if(el.value.trim()==='')return;
       const value=Number(el.value);
       if(!Number.isInteger(value)||value<0)throw Error('Informe valores inteiros nos extras.');
       extras[el.dataset.extra]=value;
     });
     return {total,extras};
   };
   const saveControls=async()=>{
     const latest=await api('/api/state');
     const values=officialControls();
     if(latest.state?.extrasLocked)values.extras=latest.state.extras||{};
     const updated={...(latest.state||{}),...values};
     const response=await send('/api/state',{revision:latest.revision,state:updated},'PUT');
     return response.revision;
   };
   by('realSaveOfficialTotal').onclick=async()=>{
     try{await saveControls();await adminRefresh()}catch(err){statusLine('realOfficialControlsMsg',err.message)}
   };
   by('realPublishOfficialExtras').onclick=async()=>{
     if(!confirm('Confirmar a publicação dos resultados extras?'))return;
     try{
       const revision=await saveControls();
       await send('/api/publish',{revision,extras:true});
       await adminRefresh();await loadRanking();
     }catch(err){statusLine('realOfficialControlsMsg',err.message)}
   };
   by('realFinalizeOfficial').onclick=async()=>{
     if(!confirm('Finalizar a apuração? Esta operação não pode ser revertida pela interface.'))return;
     try{
       const latest=await api('/api/state');
       await send('/api/state',{revision:latest.revision,state:{...(latest.state||{}),final:true}},'PUT');
       await adminRefresh();await loadRanking();
     }catch(err){statusLine('realOfficialControlsMsg',err.message)}
   };

   by('officialAdd').onclick=async()=>{
    const button=by('officialAdd'), message=by('officialMessage');
    if(button.disabled)return;
    const name=by('officialName').value.trim();
    if(!name){statusLine('officialMessage','Informe a pasta ministerial.');return}
    if(!by('officialConfirmed').checked){statusLine('officialMessage','Confirme a conferência da fonte oficial antes de salvar.');return}
    const entry={n:name,a:by('officialAction').value,origin:by('officialOrigin').value.trim(),person:by('officialPerson').value.trim(),party:by('officialParty').value,status:by('officialStatus').value,source:by('officialSource').value.trim(),structureConfirmed:true};
    const target=editingIndex;
    button.disabled=true;
    statusLine('officialMessage','Salvando registro oficial...');
    try{
     // Read a fresh revision immediately before saving; Radar, locks and reviews
     // share the same game revision and can advance it after adminRefresh().
     const latest=await api('/api/state');
     if(!latest||!latest.state)throw Error('Inicialize a competição antes de cadastrar resultados.');
     const currentRows=latest.state.official||[];
     if(target!==null && (!rows[target] || norm(currentRows[target]?.n)!==norm(rows[target].n))){
       throw Error('A lista oficial mudou. Recarregue e confira o registro antes de editar.');
     }
     if(currentRows.some((r,i)=>i!==target&&norm(r.n)===norm(name))){
       throw Error('Esta pasta já está na lista oficial.');
     }
     if(target!==null && currentRows[target]?.publishedKey){
       throw Error('Este resultado já foi publicado e não pode ser editado neste formulário.');
     }
     const updated=currentRows.slice();
     if(target===null)updated.push(entry);else updated[target]={...currentRows[target],...entry};
     const saved=await send('/api/state',{revision:latest.revision,state:{...latest.state,official:updated}},'PUT');
     admin.revision=saved.revision;
     statusLine('officialMessage','Registro oficial salvo. A publicação permanece uma etapa separada.');
     await adminRefresh();
    }catch(err){
     if(message.isConnected){
      const msg=String(err.message||'');
      message.textContent=/Recarregue a página|HTTP 409/.test(msg)?
       'Outro administrador ou módulo atualizou a apuração durante o salvamento. Os campos foram preservados; revise e tente novamente.':
       /HTTP 403|Área administrativa/.test(msg)?'Sessão administrativa sem permissão para salvar. Entre novamente com a conta administradora.':
       /HTTP 422/.test(msg)?'Os dados oficiais foram recusados. Confira pasta, ação e informações obrigatórias.':
       'Não foi possível salvar o resultado oficial: '+msg;
     }
    }finally{if(button.isConnected)button.disabled=false}
   };
   by('resultados').onclick=async e=>{
    const preview=e.target.closest('.realPreviewOfficial');
    if(preview){
     try{
      const report=await api('/api/official-preview?index='+Number(preview.dataset.index));
      statusLine('officialMessage','Prévia sem publicação: '+report.affected+' de '+report.participants+
       ' participante(s) com alteração de pontos; total atual '+report.currentPoints+
       ' e total simulado '+report.projectedPoints+'. Nenhum dado foi modificado.');
     }catch(error){statusLine('officialMessage','Não foi possível calcular a prévia: '+error.message)}
     return;
    }
    const edit=e.target.closest('.realEditOfficial');
    if(edit){
     const index=Number(edit.dataset.index),item=rows[index];
     if(!item||item.publishedKey)return;
     editingIndex=index;
     by('officialName').value=item.n||'';
     by('officialAction').value=item.a||'Manter';
     by('officialOrigin').value=item.origin||'';
     by('officialPerson').value=item.person||'';
     by('officialParty').value=item.party||'';
     by('officialStatus').value=item.status||'';
     by('officialSource').value=item.source||'';
     by('officialConfirmed').checked=false;
     by('officialFormTitle').textContent='Editar pasta na conferência';
     return;
    }
    const publish=e.target.closest('.realPublish');
    if(!publish)return;
    if(!confirm('Publicar resultado após conferir a fonte oficial?'))return;
    try{await send('/api/publish',{revision:admin.revision,index:Number(publish.dataset.index)});await adminRefresh();await loadRanking()}
    catch(error){statusLine('officialMessage',error.message)}
   };
  }
  if(by('editorial')){
   by('editorial').innerHTML='<h1>Radar editorial</h1><div class="card form">'+
    '<h3 id="radarEditorTitle">Adicionar cotação</h3><label>Ministério<input id="radarMinistryReal" maxlength="300"></label>'+
    '<label>Nome<input id="radarPersonReal" maxlength="300"></label>'+
    '<label>Veículo ou fonte<input id="radarSourceReal" maxlength="300"></label>'+
    '<label>Manchete<input id="radarHeadlineReal" maxlength="300"></label>'+ 
    '<label>Data de publicação da notícia<input id="radarPublishedReal" type="date"></label>'+
    '<label>Link da notícia (HTTPS)<input id="radarUrlReal" type="url" placeholder="https://..." maxlength="1000"></label>'+
    '<label>Classificação<select id="radarCategoryReal"><option value="speculation">Especulação editorial</option><option value="official">Confirmação oficial</option></select></label>'+
    '<label>Índice editorial (0–100)<input id="radarConfidenceReal" type="number" min="0" max="100"></label>'+
    '<div class="spread"><button type="button" id="radarPublishReal">Salvar cotação</button><button type="button" id="radarCancelEdit">Cancelar edição</button></div>'+
    '<p id="radarEditorialMsg" role="status"></p></div><div id="radarAdminRows" class="stack"></div>';
   await loadRadar();
   let editing=null;
   const clear=()=>{editing=null;for(const id of ['radarMinistryReal','radarPersonReal','radarSourceReal','radarHeadlineReal','radarPublishedReal','radarUrlReal','radarConfidenceReal'])by(id).value='';by('radarCategoryReal').value='speculation';by('radarEditorTitle').textContent='Adicionar cotação';};
   by('radarCancelEdit').onclick=clear;
   const renderAdminRows=()=>{
    by('radarAdminRows').innerHTML=(radar.entries||[]).map((r,i)=>
     '<div class="card"><div class="spread"><strong>'+esc(r.person)+'</strong><span>'+Number(r.confidence||0)+'%</span></div>'+
     '<small>'+esc(r.ministry)+' · '+(r.category==='official'?'Confirmação oficial':'Especulação')+' · '+radarTimestamp(r.updatedAt)+'</small>'+
     (r.headline?'<p>'+esc(r.headline)+'</p>':'')+
     '<div class="spread"><button type="button" data-radar-edit="'+i+'">Editar</button><button type="button" class="radarRemoveReal" data-index="'+i+'">Remover</button></div></div>'
    ).join('')||'<p class="muted">Nenhuma cotação cadastrada.</p>';
   };
   renderAdminRows();
   by('radarPublishReal').onclick=async()=>{
    const value=by('radarConfidenceReal').value.trim();
    const number=Number(value);
    if(value===''||!Number.isInteger(number)||number<0||number>100){statusLine('radarEditorialMsg','Informe índice inteiro de 0 a 100.');return}
    const payload={action:editing===null?'add':'update',revision:radar.revision,
     ministry:by('radarMinistryReal').value.trim(),person:by('radarPersonReal').value.trim(),
     source:by('radarSourceReal').value.trim(),headline:by('radarHeadlineReal').value.trim(),
     publishedAt:by('radarPublishedReal').value,
     url:by('radarUrlReal').value.trim(),category:by('radarCategoryReal').value,confidence:number};
    if(editing!==null)payload.index=editing;
    const button=by('radarPublishReal');button.disabled=true;
    try{
     const updated=await send('/api/radar',payload);
     radar=updated;
     clear();renderAdminRows();await loadRadar();
     statusLine('radarEditorialMsg','Cotação registrada no servidor com data e histórico.');
    }catch(e){statusLine('radarEditorialMsg',e.message)}
    finally{if(button.isConnected)button.disabled=false}
   };
   by('radarAdminRows').onclick=async e=>{
    const edit=e.target.closest('[data-radar-edit]');
    if(edit){
     const i=Number(edit.dataset.radarEdit),r=(radar.entries||[])[i];if(!r)return;
     editing=i;
     for(const [id,key] of [['radarMinistryReal','ministry'],['radarPersonReal','person'],['radarSourceReal','source'],
      ['radarHeadlineReal','headline'],['radarPublishedReal','publishedAt'],['radarUrlReal','url'],['radarConfidenceReal','confidence']])by(id).value=r[key]??'';
     by('radarCategoryReal').value=r.category||'speculation';
     by('radarEditorTitle').textContent='Editar cotação existente';
     return;
    }
    const b=e.target.closest('.radarRemoveReal');if(!b)return;
    if(!confirm('Remover a cotação? O histórico continuará registrado.'))return;
    try{
     const updated=await send('/api/radar',{action:'remove',revision:radar.revision,index:Number(b.dataset.index)});
     radar=updated;clear();renderAdminRows();await loadRadar();
     statusLine('radarEditorialMsg','Cotação removida; histórico preservado.');
    }catch(err){statusLine('radarEditorialMsg',err.message)}
   };
  }
 }catch(e){if(by('admin'))by('admin').textContent='Erro de carregamento administrativo: '+e.message}
}
async function start(){
 try{
  const session=await api('/api/me');role=session.role||'participant';
  if(role==='participant'&&!by('apuracao')){const section=document.createElement('section');section.id='apuracao';section.className=by('ranking').className;by('ranking').after(section);}
  setDashboard();
  if(role==='admin'){document.querySelectorAll('[data-go="palpites"]').forEach(n=>n.style.display='none');await adminRefresh()}
  else {document.querySelectorAll('[data-go="admin"],[data-go="resultados"],[data-go="bloqueios"],[data-go="editorial"]').forEach(n=>n.style.display='none');own=await api('/api/own');renderPredictions()}
  await Promise.all([loadRanking(),loadRadar()]);
  const requested=location.hash.slice(1);
  const destination=role==='admin'?'admin':'painel';
  if(!requested || requested==='inicio' || !window.__v3AllowScreen(requested))goSafe(destination);
  else {if(requested==='apuracao')await loadApuration();goSafe(requested);}
 }catch(e){
  if(/Entre na sua conta|HTTP 401/.test(e.message))gate();
  else {gate();const n=by('realAuthError');if(n)n.textContent='Serviço indisponível: '+e.message}
  await loadRadar();
 }
 const rules=by('regras');if(rules)rules.innerHTML+='<p><a href="/legal">Termos de uso e política de privacidade</a></p>';
}
start();
})();