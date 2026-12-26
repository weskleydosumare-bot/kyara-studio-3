import {$,animals,esc,face,guess,html,pad,time} from './core.js'

const selected=new Set()
let current,saving=false

$('#animals').innerHTML=animals.map((animal,i)=>i?`<button type="button" data-group="${pad(i)}" aria-pressed="false">${face(i)}<b>${animal}</b><span>${pad(i)}</span></button>`:'').join('')

function selectOptions(id,entries){
 const select=$(id), previous=select.value
 html(select,entries.map(([value,label])=>`<option value="${esc(value)}">${esc(label)}</option>`).join(''))
 if(entries.some(([value])=>value===previous))select.value=previous
}

function groupButtons(){
 const scope=$('#bet-slot').value
 const registered=new Set(current?.Guesses.filter(g=>g.Kind==='Grupo'&&g.Slot===scope).map(g=>g.Value))
 for(const button of $('#animals').querySelectorAll('button')){
  const code=button.dataset.group, exists=registered.has(code)
  if(exists)selected.delete(code)
  button.disabled=saving||exists
  button.title=exists?'Já cadastrado nesta rodada':''
  button.setAttribute('aria-pressed',selected.has(code))
 }
 const count=selected.size
 $('#save-groups').textContent=count?`Salvar ${count} ${count===1?'palpite':'palpites'}`:'Salvar seleção'
 $('#save-groups').disabled=!current||!count||saving
 $('#clear-groups').disabled=saving||!count
 $('#bet-slot').disabled=saving
 $('#kind').disabled=saving
 $('#number-form button').disabled=saving
}

export function renderPicks(data){
 if(current&&current.Day!==data.Day)selected.clear()
 current=data
 const today=data.Schedule.filter(s=>s.Day===data.Day)
 const schedule=new Map(today.map(s=>[s.Name,`${s.Name} · ${s.Time}`]))
 const previousScope=$('#bet-slot').value
 selectOptions('#bet-slot',[['','Dia todo'],...today.filter(s=>time(s)>data.Now).map(s=>[s.Name,schedule.get(s.Name)])])
 if(previousScope!==$('#bet-slot').value){selected.clear();$('#number').value=''}
 const roundFilter=[...new Set(data.Guesses.map(g=>g.Slot))].map(slot=>[slot||'@dia',schedule.get(slot)||slot||'Dia todo'])
 selectOptions('#pick-round-filter',[['','Todas'],...roundFilter])
 groupButtons()
 renderList()
}

function renderList(){
 if(!current)return
 const hits=new Map()
 const validHits=current.Hits.filter(h=>!h.Bingo||h.Result.Prize===1)
 for(const hit of validHits){
  const entries=hits.get(hit.Guess.ID)||[]
  entries.push(hit)
  hits.set(hit.Guess.ID,entries)
 }
 const bingos=validHits.filter(h=>h.Bingo).length
 $('#gcount').textContent=current.Guesses.length
 $('#pick-hit-count').textContent=validHits.length-bingos
 $('#pick-bingo-count').textContent=bingos
 const scope=$('#pick-round-filter').value, filter=$('#pick-filter').value
 const picks=current.Guesses.slice().reverse().filter(g=>{
  if(scope&&scope!==(g.Slot||'@dia'))return false
  if(filter==='group')return g.Kind==='Grupo'
  if(filter==='number')return g.Kind!=='Grupo'
  if(filter==='hit')return hits.has(g.ID)
  if(filter==='bingo')return hits.get(g.ID)?.some(h=>h.Bingo)
  return true
 })
 html($('#picks'),picks.map(g=>{
  const details=(hits.get(g.ID)||[]).map(({Bingo,Result:r})=>`<p class="${Bingo?'pick-bingo':'pick-hit'}">${Bingo?'BINGO':'Acerto'} · ${esc(r.Name)} · ${esc(r.Prize)}º prêmio</p>`).join('')
  return `<div class="listitem pick-item">${g.Kind==='Grupo'?face(g.Value):''}<div><b>${esc(guess(g))}</b><p>${esc(g.Kind)} · ${esc(g.Slot)||'Dia todo'}</p>${details}</div><button type="button" class="delete" data-delete="${g.ID}" aria-label="Remover ${esc(guess(g))}">×</button></div>`
 }).join('')||`<p class="empty">${current.Guesses.length?'Nenhum palpite neste filtro.':'Nenhum palpite cadastrado hoje.'}</p>`)
}

export function attachPicks(send){
 const kind=$('#kind'), input=$('#number')
 kind.onchange=()=>{
  const length={Dezena:2,Centena:3,Milhar:4}[kind.value]
  $('#animals').hidden=$('#group-actions').hidden=!!length
  $('#number-form').hidden=!length
  if(length){input.maxLength=length;input.pattern=`[0-9]{${length}}`;input.placeholder='0'.repeat(length);input.value=''}
 }
 $('#bet-slot').onchange=()=>{selected.clear();groupButtons()}
 $('#animals').onclick=e=>{
  const button=e.target.closest('button[data-group]')
  if(!button||button.disabled)return
  const code=button.dataset.group
  if(selected.has(code))selected.delete(code)
  else selected.add(code)
  groupButtons()
 }
 $('#clear-groups').onclick=()=>{selected.clear();groupButtons()}
 async function save(values){
  if(saving||!values.length)return false
  const guesses=values.map(Value=>({Value,Kind:kind.value,Slot:$('#bet-slot').value}))
  saving=true
  groupButtons()
  try{return await send('guesses',{Guesses:guesses},values.length===1?'Palpite salvo':'Palpites salvos')}
  finally{saving=false;groupButtons()}
 }
 $('#save-groups').onclick=async()=>{if(await save([...selected])){selected.clear();groupButtons()}}
 $('#number-form').onsubmit=async e=>{e.preventDefault();if(await save([input.value]))input.value=''}
 $('#pick-filter').onchange=$('#pick-round-filter').onchange=renderList
}
