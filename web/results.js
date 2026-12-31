import {$,animals,date,downloadText,esc,face,html,key,pad} from './core.js'

const round=$('#round'), prize=$('#prize'), number=$('#value'), replace=$('#replace')
const filter=$('#result-round'), search=$('#result-search')
const normalize=text=>text.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase()
const form=$('#publish'), progress=$('#result-progress'), next=$('#result-next')
const submit=form.querySelector('button'), advance=$('#result-advance'), download=$('#export-results')
const downloadPlain=$('#export-results-text')
const positions=$('#result-positions'), prizes=[1,2,3,4,5,6,7]
let current, results=[], selection, activePosition, published, proposed, draftRound, draftPrize, revision=0
let offline=false, busy=false, refreshing=false

function positionsForRound(){
 const index=items=>new Map(items.filter(r=>key(r)===round.value).map(r=>[r.Prize,r]))
 const saved=index(results), awaiting=index((current?.Pending||[]).map(p=>p.Result))
 return prizes.map(position=>({position,saved:saved.get(position),pending:awaiting.get(position)}))
}

function nextFree(progress){
 const free=progress.filter(({saved,pending})=>!saved&&!pending)
 return free.find(({position})=>position>+prize.value)?.position??free[0]?.position
}

function showProgress(list,unavailable){
 progress.hidden=!list.length
 advance.disabled=unavailable||progress.hidden
 next.disabled=unavailable||!nextFree(list)
 if(progress.hidden)return
 const pending=list.filter(p=>p.pending).length
 const published=list.filter(p=>!p.pending&&p.saved).length
 const free=list.length-published-pending
 const summary=published+(published===1?' publicado':' publicados')+' · '+pending+' em revisão · '+free+(free===1?' livre':' livres')
 const label=$('#result-progress-label')
 if(label.textContent!==summary)label.textContent=summary
 for(const {position,saved,pending} of list){
  const button=positions.children[position-1]
  const badge=pending?'Revisar':saved?.Number||'Livre'
  button.disabled=unavailable
  button.dataset.state=pending?'review':saved?'published':'open'
  button.setAttribute('aria-pressed',String(position===+prize.value))
  button.setAttribute('aria-label',position+'º prêmio · '+(pending?'Aguardando conferência':saved?'Publicado '+saved.Number:'Livre'))
  if(button.lastElementChild.textContent!==badge)button.lastElementChild.textContent=badge
 }
}

function showPosition(){
 const slot=current?.Schedule.find(s=>key(s)===round.value)
 const list=slot?positionsForRound():[]
 const {saved,pending}=list.find(({position})=>position===+prize.value)||{}
 const unavailable=offline||busy||refreshing||!current
 // A autorização vale apenas para a posição conferida, inclusive a origem e o horário.
 const position=slot?JSON.stringify([current.BootID,round.value,prize.value]):''
 const target=JSON.stringify([position,slot?.Time,saved?.Number,saved?.Origin,saved?.At,pending?.Number])
 // Uma rodada temporariamente ausente não deve apagar o rascunho.
 if(position&&position===activePosition&&!busy&&(published!==saved?.Number||proposed!==pending?.Number))number.value=''
 if(target!==selection||unavailable||!saved)replace.checked=false
 selection=target
 activePosition=position
 published=saved?.Number
 proposed=pending?.Number
 replace.disabled=unavailable||!saved
 submit.disabled=unavailable||!slot||!!saved&&!replace.checked
 prize.disabled=number.readOnly=!slot
 for(const button of document.querySelectorAll('#review button'))button.disabled=unavailable
 let message=saved?'Publicado · '+saved.Number+' · '+saved.Origin:'Posição ainda não publicada'
 if(pending)message=(saved?message+' · ':'')+'Aguardando conferência · '+pending.Number
 if(offline)message='Central desconectada. Aguarde a reconexão e confira a posição.'
 else if(busy)message='Aguardando confirmação da central…'
 else if(!current||refreshing)message='Aguardando atualização da central…'
 else if(!slot)message='Rodada indisponível. Escolha uma rodada da agenda antes de publicar.'
 const note=$('#published-value')
 if(note.textContent!==message)note.textContent=message
 showProgress(list,unavailable)
}

function changePosition(){
 revision++
 if(round.value!==draftRound||prize.value!==draftPrize)number.value=''
 replace.checked=false
 showPosition()
}

function filteredResults(){
 const query=normalize(search.value.trim())
 return results.filter(r=>
  (!filter.value||key(r)===filter.value)&&
  (!query||normalize([r.Number,animals[r.Group],r.Origin,r.Name].join(' ')).includes(query)))
}

function showHistory(){
 const matches=filteredResults()
 const summary=results.length
  ? `${matches.length} de ${results.length} ${results.length===1?'posição':'posições'}`
  : 'Nenhum resultado publicado hoje.'
 if($('#result-count').textContent!==summary)$('#result-count').textContent=summary
 $('#clear-results').disabled=!filter.value&&!search.value
 download.disabled=downloadPlain.disabled=!matches.length
 const rows=matches.map(r=>`<div class="result-row">
  <div><a href="/tv?rodada=${encodeURIComponent(r.Name)}" target="_blank" rel="noopener"><b>${esc(r.Name)}</b></a><small>${esc(r.Time)} · ${r.Prize}º prêmio</small></div>
  <div class="result-number">${face(r.Group)}<div><b>${esc(r.Number)}</b><small>${pad(r.Group)} · ${animals[r.Group]}</small></div></div>
  <small>${esc(r.Origin)}</small>
  <button data-round="${esc(key(r))}" data-position="${r.Prize}" aria-label="Conferir ${r.Prize}º prêmio de ${esc(r.Name)}">Conferir</button>
 </div>`)
 html($('#history'),rows.join('')||(results.length?'<p>Nenhum resultado com esses filtros.</p>':''))
}

function csvCell(value){
 let text=String(value??'')
 // Algumas planilhas interpretam o início da célula mesmo com o campo entre aspas.
 if(/^\s*[=+@-]/.test(text))text="'"+text
 return '"'+text.replaceAll('"','""')+'"'
}

function exportResults(){
 const matches=filteredResults()
 if(!matches.length)return
 const lines=[['Data','Rodada','Horário','Prêmio','Número','Grupo','Animal','Origem'],
  ...matches.map(r=>[r.Day,r.Name,r.Time,r.Prize,r.Number,pad(r.Group),animals[r.Group],r.Origin])]
 const csv='\uFEFF'+lines.map(line=>line.map(csvCell).join(';')).join('\r\n')+'\r\n'
 const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}))
 const link=document.createElement('a')
 link.href=url
 link.download='kyara-resultados-'+current.Day+'.csv'
 link.click()
 setTimeout(()=>URL.revokeObjectURL(url),1000)
}

function exportPlain(){
 const matches=filteredResults()
 if(!matches.length)return
 const lines=['Kyara Studio · Resultados · '+date(current.Day), 'Horários de Brasília',
  ...matches.map(r=>`${r.Name} · ${r.Time} · ${r.Prize}º · ${r.Number} · ${pad(r.Group)} ${animals[r.Group]} · ${r.Origin}`)]
 downloadText('kyara-resultados-'+current.Day+'.txt',lines.join('\r\n')+'\r\n')
}

export function renderResults(data,disconnected=false){
 if(disconnected){
  offline=true
  showPosition()
  return
 }
 // Uma resposta de publicação pode chegar depois de uma consulta mais recente.
 if(busy&&current&&current.BootID===data.BootID&&data.Now<current.Now)return
 const slots=data.Schedule.filter(s=>s.Day===data.Day)
 const previousRound=!current&&slots.length?key(slots[0]):round.value
 if(current?.Day!==data.Day){
  search.value=filter.value=number.value=''
  prize.value='1'
  revision++
 }
 current=data
 results=data.Results
 refreshing=offline=false
 // O navegador escolhe a primeira opção se a rodada em edição desaparecer.
 // Mantenha o campo sem destino até o operador fazer uma escolha explícita.
 html(round,'<option value="" disabled>Selecione a rodada</option>'+slots.map(s=>
  `<option value="${esc(key(s))}">${esc(s.Name)} · ${esc(s.Time)}</option>`).join(''))
 round.value=slots.some(s=>key(s)===previousRound)?previousRound:''
 // As pendências ficam sempre visíveis, inclusive com a lista filtrada.
 $('#pending-results').hidden=!data.Pending.length
 $('#pending-count').textContent=data.Pending.length
 html($('#review'),data.Pending.map(({Result:r,Note:n})=>`<div class="listitem">
  <div><strong>${esc(r.Name)} · ${r.Prize}º prêmio · ${esc(r.Number)}</strong><p>${esc(n)}</p></div>
  <div class="buttons" data-number="${esc(r.Number)}"><button data-approve="${r.Prize}" data-key="${esc(key(r))}">Confirmar</button>
  <button data-drop="${r.Prize}" data-key="${esc(key(r))}">Descartar</button></div>
 </div>`).join(''))
 showPosition()
 const previous=filter.value
 const rounds=new Map(results.map(r=>[key(r),r.Name]))
 html(filter,'<option value="">Todas as rodadas</option>'+Array.from(rounds,([id,name])=>
  `<option value="${esc(id)}">${esc(name)}</option>`).join(''))
 if(rounds.has(previous))filter.value=previous
 showHistory()
}

export function attachResults(send){
 async function commit(...args){
  busy=true
  showPosition()
  try{
   const sent=await send(...args)
   refreshing=!sent
   return sent
  }finally{
   busy=false
   showPosition()
  }
 }
 $('#review').onclick=async e=>{
  const b=e.target.closest('button')
  if(!b||b.disabled)return
  const {approve,drop,key}=b.dataset
  const actions=b.parentElement
  const result={Prize:Number(approve||drop),Number:actions.dataset.number}
  const saved=results.find(r=>r.Prize===result.Prize&&r.Day+'/'+r.Name===key)
  await commit(approve?'accept':'discard',{Focus:key,Result:result,ExpectedNumber:saved?.Number||''})
 }
 prize.innerHTML=prizes.map(p=>`<option value="${p}">${p}º prêmio</option>`).join('')
 positions.innerHTML=prizes.map(p=>`<button class="result-position" data-prize="${p}"><b>${p}º</b><small></small></button>`).join('')
 round.onchange=prize.onchange=changePosition
 replace.onchange=showPosition
 number.oninput=()=>{
  draftRound=round.value
  draftPrize=prize.value
  revision++
 }
 showPosition()
 search.oninput=filter.onchange=showHistory
 download.onclick=exportResults
 downloadPlain.onclick=exportPlain
 $('#clear-results').onclick=()=>{
  search.value=filter.value=''
  showHistory()
  search.focus()
 }
 $('#jump-publish').onclick=()=>round.focus()
 function selectPrize(position){
  prize.value=String(position)
  changePosition()
 }
 positions.onclick=e=>{
  const button=e.target.closest('button')
  if(!button||button.disabled)return
  selectPrize(button.dataset.prize)
  number.focus()
 }
 next.onclick=()=>{
  const position=nextFree(positionsForRound())
  if(!position||next.disabled)return
  selectPrize(position)
  number.focus()
 }
 $('#history').onclick=e=>{
  const button=e.target.closest('[data-position]')
  if(!button)return
  round.value=button.dataset.round
  prize.value=button.dataset.position
  changePosition()
  number.focus()
 }
 form.onsubmit=async e=>{
  e.preventDefault()
  showPosition()
  if(submit.disabled)return
  const action={
   Result:{Number:number.value,Prize:+prize.value},Focus:round.value,
   Replace:replace.checked,ExpectedNumber:published||'',ExpectedPending:proposed||''
  }
  const edit=revision, boot=current.BootID, sequence=advance.checked&&!action.Replace
  const sent=await commit('result',action,'Posição registrada')
  if(!sent||edit!==revision||current.BootID!==boot||round.value!==action.Focus||+prize.value!==action.Result.Prize)return
  number.value=''
  const list=positionsForRound()
  const confirmed=list.find(p=>p.position===action.Result.Prize)?.saved?.Number===action.Result.Number
  const nextPosition=sequence&&advance.checked&&!offline&&confirmed&&nextFree(list)
  if(nextPosition){
   selectPrize(nextPosition)
   if(!$('#resultados').hidden&&(form.contains(document.activeElement)||document.activeElement===document.body))number.focus()
  }
 }
}
