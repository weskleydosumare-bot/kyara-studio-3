import {$,date,esc,html,key,livePartner,prizeCount} from './core.js'

const list=$('#list'), search=$('#agenda-search'), source=$('#agenda-source')
const today=$('#agenda-today'), tomorrow=$('#agenda-tomorrow')
const day=$('#which'), name=$('#name'), hour=$('#hour')
const save=$('#plan-save'), remove=$('#plan-remove'), reload=$('#plan-reload')
let current, viewDay, expected, offline, busy=false

function sourceType(slot){
 if(slot.Source==='Manual')return 'manual'
 if(slot.Source.startsWith('Canal'))return 'announced'
 if(slot.Source.startsWith('Estimativa'))return 'estimate'
 return 'other'
}

function renderList(){
 if(!current)return
 const query=search.value.trim().toUpperCase()
 const slots=current.Schedule.filter(slot=>slot.Day===viewDay)
 const visible=slots.filter(slot=>(!source.value||sourceType(slot)===source.value)&&
  (!query||slot.Name.toUpperCase().includes(query)||slot.Time.includes(query)))
 const filtered=!!(search.value||source.value)
 $('#agenda-clear').hidden=!filtered
 const count=(filtered?visible.length+' de ':'')+slots.length+(slots.length===1?' rodada':' rodadas')
 const summary=count+' · Horário de Brasília'
 if($('#agenda-count').textContent!==summary)$('#agenda-count').textContent=summary
 today.setAttribute('aria-pressed',viewDay===today.value)
 tomorrow.setAttribute('aria-pressed',viewDay===tomorrow.value)
 const rows=visible.map(slot=>{
  const id=key(slot), pair=livePartner(current,slot)
  const active=[current.Focus,current.Pair].some(s=>s&&key(s)===id)
  const next=current.Next&&key(current.Next)===id
  const count=prizeCount(current.Results,slot)
  const status=active?'Na tela':next?'Próxima':''
  const link=count?`<a href="/tv?rodada=${encodeURIComponent(slot.Name)}" target="_blank" rel="noopener" aria-label="Abrir placar de ${esc(slot.Name)}">${count}/7</a>`:''
  return `<div class="agenda-row${status?' upcoming':''}">
   <time>${esc(slot.Time)}</time>
   <div class="agenda-round"><b>${esc(slot.Name)}</b>${pair?`<small>Dupla com ${esc(pair.Name)}</small>`:''}</div>
   <span class="agenda-origin ${sourceType(slot)}">${esc(slot.Source)}</span>
   <div class="agenda-progress">${status}${link}</div>
   <button type="button" data-edit-slot="${esc(id)}" aria-label="Editar horário de ${esc(slot.Name)}"${busy?' disabled':''}>Editar</button>
  </div>`
 })
 html(list,rows.join('')||'<p>Nenhuma rodada encontrada.</p>')
}

function roundName(){
 const value=name.value.trim().toUpperCase()
 if(current.Schedule.some(s=>s.Day===day.value&&s.Name===value))return value
 // Ofereça a sigla da grade para LOOK 7 ou LOOK  07, sem renomear rodadas personalizadas.
 const match=/^LOOK\s+(\d{1,2})$/.exec(value)
 if(match){
  const canonical='LOOK '+match[1].padStart(2,'0')
  if(current.Schedule.some(s=>s.Day===day.value&&s.Name===canonical))return canonical
 }
 return value
}

function selected(){
 const label=roundName()
 return current.Schedule.find(slot=>slot.Day===day.value&&slot.Name===label)
}

// Mantenha o horário que o operador viu, sem atualizar a referência a cada consulta.
function remember(){
 const slot=selected()
 expected=slot?{Day:slot.Day,Name:slot.Name,Time:slot.Time,Source:slot.Source}:{}
}

function updateForm(){
 if(!current)return
 const slot=selected(), label=roundName()
 const stale=slot?.Time!==expected.Time||slot?.Source!==expected.Source||slot?.Name!==expected.Name
 const blocked=busy||offline||!day.value||stale
 save.disabled=blocked||!label||!hour.value
 remove.hidden=slot?.Source!=='Manual'
 remove.disabled=blocked
 reload.hidden=!stale||!day.value||busy
 reload.disabled=offline
 $('#plan-clear').hidden=!name.value&&!hour.value
 for(const el of [name,hour,day,$('#plan-clear'),$('#agenda-new')])el.disabled=busy
 const note=$('#plan-state')
 note.classList.toggle('attention',!busy&&(offline||!day.value||stale))
 let message='Escolha uma rodada na lista ou digite uma nova sigla. O ajuste manual tem prioridade.'
 if(busy)message='Aguardando confirmação da central…'
 else if(!day.value)message='O dia da edição passou. Escolha a nova data antes de salvar.'
 else if(offline)message='Central desconectada. Aguarde a reconexão para salvar.'
 else if(stale)message=slot?'A agenda mudou. Confira o horário atual de '+slot.Name+' · '+slot.Time+' · '+slot.Source+'.':'A rodada foi removida. Atualize antes de continuar.'
 else if(slot)message=slot.Name+' · '+slot.Time+' · '+slot.Source
 else if(label)message='Nova rodada · '+label+' · '+date(day.value)
 if(note.textContent!==message)note.textContent=message
}

function edit(slot){
 day.value=slot?.Day||viewDay
 name.value=slot?.Name||''
 hour.value=slot?.Time||''
 refreshNames()
 remember()
 updateForm()
}

function refreshNames(){
 html($('#agenda-rounds'),current.Schedule.filter(s=>s.Day===day.value).map(s=>
  `<option value="${esc(s.Name)}">${esc(s.Time)}</option>`).join(''))
}

export function renderAgenda(data,disconnected){
 const previous=current
 current=data
 offline=disconnected
 if(previous?.Day!==data.Day){
  const old=day.value
  const next=new Date(Date.parse(data.Day)+86400000).toISOString().slice(0,10)
  today.value=data.Day
  tomorrow.value=next
  today.textContent='Hoje · '+date(data.Day).slice(0,5)
  tomorrow.textContent='Amanhã · '+date(next).slice(0,5)
  viewDay=data.Day
  html(day,`<option value="" disabled>Selecione o dia</option><option value="${data.Day}">${today.textContent}</option><option value="${next}">${tomorrow.textContent}</option>`)
  // Uma edição para amanhã continua na mesma data absoluta após a meia-noite.
  day.value=previous&&(name.value||hour.value)&&old!==data.Day?'':data.Day
  if(!previous||!name.value)remember()
 }
 refreshNames()
 renderList()
 updateForm()
}

export function attachAgenda(send){
 for(const button of [today,tomorrow])button.onclick=()=>{
  if(!current)return
  viewDay=button.value
  if(!busy&&!name.value&&!hour.value)edit()
  renderList()
 }
 $('#agenda-back').onclick=()=>{
  const selectedDay=viewDay===today.value?today:tomorrow
  selectedDay.focus({preventScroll:true})
  $('.agenda-board').scrollIntoView()
 }
 search.oninput=source.onchange=renderList
 $('#agenda-clear').onclick=()=>{
  search.value=source.value=''
  renderList()
  search.focus()
 }
 $('#agenda-new').onclick=$('#plan-clear').onclick=()=>{
  if(!current)return
  edit()
  name.focus()
 }
 list.onclick=e=>{
  const button=e.target.closest('[data-edit-slot]')
  if(!button||busy)return
  const slot=current.Schedule.find(s=>key(s)===button.dataset.editSlot)
  if(!slot)return
  edit(slot)
  hour.focus()
 }
 day.onchange=()=>{
  viewDay=day.value
  refreshNames()
  remember()
  renderList()
  updateForm()
 }
 name.oninput=()=>{if(current){remember();updateForm()}}
 hour.oninput=updateForm
 reload.onclick=()=>{
  const slot=selected()
  if(slot)hour.value=slot.Time
  remember()
  updateForm()
  hour.focus()
 }
 async function submit(deleting){
  if(busy||offline||!day.value||(deleting?remove.disabled:save.disabled))return
  const slot={Day:day.value,Name:roundName(),Time:hour.value}
  if(deleting&&!confirm(`Remover o ajuste de ${slot.Name} em ${date(slot.Day)}? Os resultados publicados serão preservados.`))return
  const target=deleting?{Focus:key(slot)}:{Slot:slot}
  busy=true
  updateForm()
  renderList()
  try{
   const ok=await send(deleting?'unslot':'slot',{...target,ExpectedSlot:expected},
    deleting?'Ajuste manual removido':'Horário atualizado')
   if(ok){
    viewDay=slot.Day===tomorrow.value?slot.Day:today.value
    edit()
   }
  }finally{
   busy=false
   updateForm()
   renderList()
  }
 }
 $('#plan').onsubmit=e=>{e.preventDefault();submit(false)}
 remove.onclick=()=>submit(true)
}
