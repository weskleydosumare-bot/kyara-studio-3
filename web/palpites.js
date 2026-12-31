import {$,animals,downloadText,esc,face,guess,guessGroup,guessLine,html,pad,state,time} from './core.js'
import {prizeLabel,renderHits} from './acertos.js'
import {clearDraft,keepDraft,openDraft} from './rascunhos.js'

const editor=$('#guess-sheet'), notice=$('#pick-save-status')
const selected=new Set()
let current, originDay, revision, saving=false, dirty=false, blocked=false, enteringFile=false, timer, importedNote='', retries=0
let baseItems=[],draftChecked=''
const destination=g=>g.Slot||[g.Game,g.Time].filter(Boolean).join(' · ')||'Todas de hoje'
const scopeKey=g=>JSON.stringify([g.Slot||'',g.Game||'',g.Time||''])
function rememberDraft(){
 if(!dirty){clearDraft();return}
 if(keepDraft({day:originDay,text:editor.value,revision,base:baseItems})===false)
  status('Sem espaço para o rascunho local. Use Baixar texto para guardar uma cópia.','error')
}

function status(message,tone='normal'){
 notice.textContent=message
 notice.dataset.state=tone
}

function adopt(sheet,day){
 clearTimeout(timer)
 editor.value=sheet.Text
 revision=sheet.Revision
 baseItems=structuredClone(current?.Guesses||[])
 originDay=day
 dirty=blocked=false
 retries=0
 $('#pick-reload').hidden=true
}

function hold(message){
 blocked=true
 $('#pick-reload').hidden=false
 status(message,'error')
}

function scheduleSave(delay=350){
 clearTimeout(timer)
 if(!blocked&&dirty)timer=setTimeout(saveDraft,delay)
}

function markDirty(){
 dirty=true
 retries=0
 if(!blocked)status('Salvamento automático em andamento…')
 rememberDraft()
 groupButtons()
 scheduleSave()
}

async function saveDraft(){
 if(saving||blocked||!dirty||!current?.Picks)return false
 if(originDay!==current.Day){hold('O dia mudou. Abra a lista de hoje para continuar.');return false}
 const value=editor.value, day=originDay, base=revision, previous=structuredClone(baseItems)
 saving=true
 groupButtons()
 try{
  const updated=await state({Op:'guess-sheet',GuessText:value,GuessDate:day,GuessRevision:base,GuessBase:previous})
  if(updated.Day!==day){hold('O dia mudou. Abra a lista de hoje para continuar.');return false}
  dirty=editor.value!==value
  revision=dirty&&updated.Picks.Merged?updated.Picks.MergeRevision:updated.Picks.Revision
  baseItems=structuredClone(dirty&&updated.Picks.Merged?(updated.Picks.MergeBase||[]):updated.Guesses)
  if(!dirty&&updated.Picks.Merged)editor.value=updated.Picks.Text
  rememberDraft()
  retries=0
  renderPicks(updated)
  const notes=[updated.Picks.Merged?'Alterações de duas janelas reunidas automaticamente.':'Lista salva e atualizada na saída.',updated.Picks.Duplicates?'Repetidos ignorados · '+updated.Picks.Duplicates:'',updated.Picks.Ignored?.length?'Linhas sem leitura · '+updated.Picks.Ignored.slice(0,6).join(', '):'',importedNote].filter(Boolean)
  status(notes.join(' · '),'success')
  importedNote=''
  if(dirty)scheduleSave()
  return true
 }catch(error){
  const message=error.message.trim()
  if(/lista mudou|dia mudou/i.test(message)){
   hold('A lista mudou em outra janela. Seu texto está no campo. Use a lista salva para recarregar.');
  }else if(error instanceof TypeError||error.name==='TimeoutError'){
   status('Central temporariamente indisponível. Tentando salvar novamente.','error')
   scheduleSave(Math.min(8000,1000*2**Math.min(retries++,3)))
  }else status(message,'error')
  return false
 }finally{saving=false;groupButtons()}
}

$('#animals').innerHTML=animals.map((animal,i)=>i?`<button type="button" data-group="${pad(i)}" aria-pressed="false">${face(i)}<b>${animal}</b><span>${pad(i)}</span></button>`:'').join('')

function selectOptions(id,entries){
 const select=$(id), previous=select.value
 html(select,entries.map(([value,label])=>`<option value="${esc(value)}">${esc(label)}</option>`).join(''))
 if(entries.some(([value])=>value===previous))select.value=previous
}

function groupButtons(){
 const scope=$('#bet-slot').value
 const registered=new Set(current?.Guesses.filter(g=>g.Kind==='Grupo'&&g.Slot===scope&&!g.Game&&!g.Time).map(g=>g.Value))
 for(const button of $('#animals').querySelectorAll('button')){
  const code=button.dataset.group, exists=registered.has(code)
  if(exists)selected.delete(code)
  button.disabled=saving||blocked||exists
  button.title=exists?'Já cadastrado nesta rodada':''
  button.setAttribute('aria-pressed',selected.has(code))
 }
 const count=selected.size
 $('#save-groups').textContent=count?`Salvar ${count} ${count===1?'palpite':'palpites'}`:'Salvar seleção'
 $('#save-groups').disabled=!current||!count||saving||blocked
 $('#clear-groups').disabled=saving||!count
 $('#bet-slot').disabled=saving
 $('#kind').disabled=saving
 $('#number-form button').disabled=saving||blocked
 $('#pick-undo').disabled=saving||!current?.Picks||!dirty&&(blocked||!current.Picks.CanUndo)
 $('#pick-reload').disabled=saving
 for(const button of $('#pick-history').querySelectorAll('[data-pick-restore]'))button.disabled=saving||dirty||blocked||button.dataset.pickRestore===revision
}

export function renderPicks(data){
 if(current?.BootID===data.BootID&&data.Now<current.Now)return
 if(current&&current.Day!==data.Day){
  selected.clear()
  $('#number').value=''
  $('#bet-slot').value=''
 }
 current=data
 if(data.Picks){
  editor.disabled=false
  $('#pick-download').disabled=false
  if(!originDay||!dirty&&!saving&&(data.Picks.Revision!==revision||originDay!==data.Day)){
   adopt(data.Picks,data.Day)
   status(data.Guesses.length?'Lista salva e atualizada na saída.':'Pronto para receber sua lista.')
  }else if(originDay!==data.Day&&!blocked){
   hold('O dia mudou. Seu texto está no campo. Use a lista salva para abrir o novo dia.')
  }
  if(draftChecked!==data.Day&&originDay===data.Day){
   draftChecked=data.Day
   const draft=openDraft(data.Day)
   if(draft){
    editor.value=draft.text
    revision=draft.revision
    baseItems=draft.base
    dirty=true
    status('Rascunho local recuperado. Salvando automaticamente…')
    scheduleSave()
   }
  }
  $('#pick-page').textContent=data.Guesses.length+' '+(data.Guesses.length===1?'palpite':'palpites')
  html($('#pick-preview'),data.Guesses.length?`<div class="pick-preview-list">${data.Guesses.map(g=>{const group=guessGroup(g);return `<div class="pick-preview-row">${group?face(group):'<span class="pick-star" aria-hidden="true">✦</span>'}<div><b>${esc(g.Kind)}</b><small>${esc(destination(g))}</small></div><strong>${esc(g.Kind==='Grupo'?'G'+g.Value:guess(g))}</strong></div>`}).join('')}</div>`:'<p class="empty">Seus palpites aparecerão aqui assim que você os adicionar.</p>')
  html($('#pick-history'),data.Picks.History.map(edit=>{
   const at=new Date(edit.At).toLocaleTimeString('pt-BR',{timeZone:'America/Fortaleza',hour:'2-digit',minute:'2-digit'})
   const additions=edit.Added?`${edit.Added} ${edit.Added===1?'adição':'adições'}`:''
   const removals=edit.Removed?`${edit.Removed} ${edit.Removed===1?'remoção':'remoções'}`:''
   return `<div class="listitem"><div><time>${at} · ${edit.Count} itens</time><small>${[additions,removals].filter(Boolean).join(' · ')||'Ordem atualizada'}</small></div><button type="button" class="link" data-pick-restore="${esc(edit.Revision)}">Restaurar</button></div>`
  }).join('')||'<p class="empty">Nenhuma alteração na lista de hoje.</p>')
 }
 const today=data.Schedule.filter(s=>s.Day===data.Day)
 const agenda=new Map(today.map(s=>[s.Name,`${s.Name} · ${s.Time}`]))
 const previousScope=$('#bet-slot').value
 selectOptions('#bet-slot',[['','Dia todo'],...today.map(s=>[s.Name,agenda.get(s.Name)])])
 if(previousScope!==$('#bet-slot').value){selected.clear();$('#number').value=''}
 const roundFilter=[...new Map(data.Guesses.map(g=>[scopeKey(g),[scopeKey(g),agenda.get(g.Slot)||destination(g)]])).values()]
 selectOptions('#pick-round-filter',[['','Todas'],...roundFilter])
 groupButtons()
 renderList()
}

function renderList(){
 if(!current)return
 const valid=current.Hits.filter(h=>!h.Bingo||h.Result.Prize===1)
 const tardios=current.LateHits||[]
 const hits=new Map(), published=new Map()
 const entries=[...valid,...tardios.map(h=>({...h,Late:true}))]
 for(const entry of entries){
  if(!hits.has(entry.Guess.ID))hits.set(entry.Guess.ID,[])
  hits.get(entry.Guess.ID).push(entry)
 }
 for(const r of current.Results){
  const at=r.FirstAt||r.At||time(r)
  published.set(r.Name,Math.min(published.get(r.Name)||Infinity,at))
 }
 const late=g=>(hits.get(g.ID)||[]).some(h=>h.Late)||!!g.Slot&&(g.PlacedAt||g.ID)>=(published.get(g.Slot)||Infinity)
 const bingos=valid.filter(h=>h.Bingo).length
 renderHits(current,entries,published)
 html($('#pick-confirmed'),entries.map(h=>`<div class="listitem"><div><b>${esc(h.Result.Name)} · ${esc(h.Guess.Kind)} · ${esc(guess(h.Guess))}</b><small>${prizeLabel(h)}</small></div><strong class="${h.Late?'pick-late':h.Bingo?'pick-bingo':'pick-hit'}">${h.Late?'Registro tardio':h.Bingo?'BINGO':'Acerto'}</strong></div>`).join('')||'<p class="empty">Nenhum acerto confirmado até agora.</p>')
 $('#gcount').textContent=current.Guesses.length
 $('#pick-hit-count').textContent=valid.length-bingos
 $('#pick-bingo-count').textContent=bingos
 const scope=$('#pick-round-filter').value, filter=$('#pick-filter').value
 const picks=current.Guesses.slice().reverse().filter(g=>{
  if(scope&&scope!==scopeKey(g))return false
  if(filter==='group')return ['Grupo','Dupla de passe','Terno de grupos'].includes(g.Kind)
  if(filter==='number')return !['Grupo','Dupla de passe','Terno de grupos'].includes(g.Kind)
  if(filter==='hit')return hits.get(g.ID)?.some(h=>!h.Late)
  if(filter==='bingo')return hits.get(g.ID)?.some(h=>h.Bingo)
  if(filter==='late')return late(g)
  return true
 })
 html($('#picks'),picks.map(g=>{
  const details=(hits.get(g.ID)||[]).map(({Bingo,Late,Result:r,Prizes})=>`<p class="${Late?'pick-late':Bingo?'pick-bingo':'pick-hit'}">${Late?'Acerto tardio':Bingo?'BINGO':'Acerto'} · ${esc(r.Name)} · ${prizeLabel({Result:r,Prizes})}</p>`).join('')
  const note=late(g)&&!details?'<p class="pick-late">Registrado após a primeira publicação</p>':''
  return `<div class="listitem pick-item">${g.Kind==='Grupo'?face(g.Value):''}<div><b>${esc(guess(g))}</b><p>${esc(g.Kind)} · ${esc(destination(g))}</p>${details}${note}</div><button type="button" class="delete" data-pick-delete="${g.ID}" aria-label="Remover ${esc(guess(g))}">×</button></div>`
 }).join('')||`<p class="empty">${current.Guesses.length?'Nenhum palpite neste filtro.':'Nenhum palpite cadastrado hoje.'}</p>`)
}

function asLine(g){
 return guessLine(g)
}

function appendText(text){
 const previous=editor.value.trimEnd()
 editor.value=previous?`${previous}\n${text}`:text
 markDirty()
}

async function importFiles(files){
 if(enteringFile||!files.length||!current?.Picks||blocked)return
 enteringFile=true
 $('#pick-files').disabled=true
 const day=current.Day, chunks=[], failures=[]
 let ignored=0
 try{
  for(const file of files){
   status(`Lendo ${file.name} no computador…`)
   try{
    if(file.size>12*1024*1024)throw new Error('Arquivo maior que 12 MB.')
    const response=await fetch('/api/palpites/ler',{method:'POST',body:file,signal:AbortSignal.timeout(115000)})
    if(!response.ok)throw new Error((await response.text()).trim())
    const result=await response.json()
    if(result.Day!==day||current.Day!==day)throw new Error('O dia mudou durante a leitura.')
    chunks.push(result.Text)
    ignored+=result.Ignored
   }catch(error){failures.push(`${file.name} · ${error.message}`)}
  }
  if(chunks.length&&current.Day===day&&!blocked){
   importedNote=['Importação concluída.',ignored?`${ignored} ${ignored===1?'linha fora do formato foi ignorada.':'linhas fora do formato foram ignoradas.'}`:'',...failures].filter(Boolean).join(' ')
   appendText(chunks.join('\n'))
  }else status(failures.join(' ')||'Nenhum palpite importado.','error')
 }finally{
  enteringFile=false
  $('#pick-files').disabled=false
  $('#pick-files').value=''
 }
}

export function attachPicks(){
 const kind=$('#kind'), input=$('#number'), drop=$('#pick-drop')
 editor.oninput=e=>{if(!e.isComposing)markDirty()}
 editor.addEventListener('compositionend',markDirty)
 editor.onblur=e=>{clearTimeout(timer);if(e.relatedTarget?.closest('#pick-undo,#pick-reload,[data-pick-restore]'))return;if(dirty&&!blocked)saveDraft()}
 document.addEventListener('visibilitychange',()=>{
  if(document.hidden&&dirty&&!blocked){clearTimeout(timer);saveDraft()}
 })
 window.addEventListener('pagehide',()=>{if(dirty&&!blocked)saveDraft()})
 $('#pick-download').onclick=()=>downloadText('kyara-palpites-'+originDay+'.txt',editor.value)
 $('#palpites').addEventListener('paste',e=>{if(e.clipboardData?.files.length){e.preventDefault();importFiles(Array.from(e.clipboardData.files))}})
 $('#pick-files').onchange=e=>importFiles(Array.from(e.target.files))
 drop.ondragover=e=>{e.preventDefault();drop.classList.add('dragging')}
 drop.ondragleave=e=>{if(!drop.contains(e.relatedTarget))drop.classList.remove('dragging')}
 drop.ondrop=e=>{e.preventDefault();drop.classList.remove('dragging');importFiles(Array.from(e.dataTransfer.files))}
 $('#pick-reload').onclick=()=>{
  if(!current?.Picks)return
  adopt(current.Picks,current.Day)
  clearDraft()
  status('Lista salva carregada.')
  renderPicks(current)
 }
 $('#pick-undo').onclick=async()=>{
  if(saving||!current?.Picks)return
  if(dirty){adopt(current.Picks,current.Day);rememberDraft();renderPicks(current);status('Alteração não salva desfeita.','success');return}
  if(blocked||!current.Picks.CanUndo)return
  saving=true
  editor.readOnly=true
  groupButtons()
  try{
   const updated=await state({Op:'guess-undo',GuessDate:originDay,GuessRevision:revision})
   current=updated
   adopt(updated.Picks,updated.Day)
   rememberDraft()
   renderPicks(updated)
   status('Última alteração desfeita.','success')
  }catch(error){status(error.message.trim(),'error')}
  finally{saving=false;editor.readOnly=false;groupButtons()}
 }
 $('#pick-history').onclick=async e=>{
  const button=e.target.closest('[data-pick-restore]')
  if(!button||saving||dirty||blocked)return
  saving=true;editor.readOnly=true;groupButtons()
  try{const updated=await state({Op:'guess-restore',GuessDate:originDay,GuessRevision:revision,GuessTarget:button.dataset.pickRestore});current=updated;adopt(updated.Picks,updated.Day);rememberDraft();renderPicks(updated);status('Revisão restaurada e salva.','success')}catch(error){status(error.message.trim(),'error')}finally{saving=false;editor.readOnly=false;groupButtons()}
 }
 $('#picks').onclick=e=>{
  const button=e.target.closest('button[data-pick-delete]')
  if(!button||!current?.Picks)return
  if(dirty||saving||blocked){status('Aguarde o texto ser salvo antes de remover um item.','error');return}
  editor.value=current.Guesses.filter(g=>g.ID!==Number(button.dataset.pickDelete)).map(asLine).join('\n')
  markDirty()
 }
 kind.onchange=()=>{
  const length={Dezena:2,Centena:3,Milhar:4}[kind.value]
  $('#animals').hidden=$('#group-actions').hidden=!!length
  $('#number-form').hidden=!length
  if(length){input.maxLength=length;input.pattern=`[0-9]{${length}}`;input.placeholder='0'.repeat(length);input.value=''}
 }
 $('#bet-slot').onchange=()=>{selected.clear();input.value='';groupButtons()}
 $('#animals').onclick=e=>{
  const button=e.target.closest('button[data-group]')
  if(!button||button.disabled)return
  const code=button.dataset.group
  if(selected.has(code))selected.delete(code)
  else selected.add(code)
  groupButtons()
 }
 $('#clear-groups').onclick=()=>{selected.clear();groupButtons()}
 function add(values){
  if(saving||blocked||!values.length)return
  appendText(values.map(Value=>asLine({Value,Kind:kind.value,Slot:$('#bet-slot').value})).join('\n'))
  clearTimeout(timer)
  saveDraft()
 }
 $('#save-groups').onclick=()=>{add([...selected]);selected.clear();groupButtons()}
 $('#number-form').onsubmit=e=>{e.preventDefault();add([input.value]);input.value=''}
 $('#pick-filter').onchange=$('#pick-round-filter').onchange=renderList
}
