import {$,esc,html,key,livePartner,prizeCount,time,bingoSound,waitingTrack} from './core.js'

const power=$('#power'), modes=$('#modes'), preview=$('.preview')
const scenes=[...modes.querySelectorAll('button')], filters=[...document.querySelectorAll('[data-desk-filter]')]
let current, offline=false, changingPower=false, changingScene=false, filter='all', alertPlayer

function controls(){
 const unavailable=!current||offline
 power.disabled=unavailable||changingPower
 power.textContent=changingPower?'Aguarde…':!current||current.Settings.Running?'Pausar leitor':'Retomar leitor'
 for(const button of scenes){
  const selected=!unavailable&&button.dataset.scene===current.Mode
  button.classList.toggle('active',selected)
  button.setAttribute('aria-pressed',selected)
  button.disabled=unavailable||changingScene
 }
 for(const button of document.querySelectorAll('[data-try]'))button.disabled=unavailable
}

function sceneInfo(z){
 const visible=[z.Focus,z.Pair].filter(Boolean).map(a=>a.Name).sort(lookLast)
 const stage=z.Visual?.Paused?'Exibição pausada':z.Stage+(visible.length?' · '+visible.join(' + '):'')
 const label=offline?'Sem conexão':stage+(z.Mode==='auto'?'':' · temporário')
 preview.classList.toggle('offline',offline)
 preview.classList.toggle('paused',!!z.Visual?.Paused)
 if($('#scene-label').textContent!==label)$('#scene-label').textContent=label
 const track=waitingTrack(z.Visual||{},z.Music)
 const volume=!track?'Sem faixa':!track.enabled?'Desativado':track.volume===0?'Mudo':track.volume+'%'
 $('#desk-volume').textContent=offline?'Indisponível':volume
 $('#desk-audio').title=offline?'Configurar áudio da espera':track?.name||'Adicionar faixa da espera'
}

function lookLast(a,b){
 return Number(a.startsWith('LOOK '))-Number(b.startsWith('LOOK '))
}

function renderSchedule(){
 if(!current)return
 const z=current, seen=new Set(), rows=[]
 let complete=0,total=0
 for(const slot of z.Schedule){
  if(slot.Day!==z.Day||seen.has(key(slot)))continue
  const other=livePartner(z,slot)
  const group=other?[slot,other]:[slot]
  for(const s of group)seen.add(key(s))
  const active=group.some(s=>[z.Focus,z.Pair].some(f=>f&&key(f)===key(s)))
  const next=!z.Focus&&group.some(s=>z.Next&&key(s)===key(z.Next))
  const future=group.every(s=>time(s)>z.Now)
  const n=group.reduce((count,s)=>count+prizeCount(z.Results,s),0)
  const expected=7*group.length
  total++
  if(n===expected)complete++
  if(filter==='partial'&&(!n||n===expected))continue
  if(filter==='future'&&(!future||n))continue
  const clock=[...new Set(group.map(s=>s.Time))].sort().join(' / ')
  const labels=group.map(s=>s.Name).sort(lookLast).map(name=>name.startsWith('LOOK ')?'LOOK':name)
  const name=labels.join(' + ')
  const desc=n?n+'/'+expected:offline?'Sem conexão':active?'Na tela':next?'Próxima':!future?'Em busca':
   group.some(a=>a.Source==='Manual')?'Manual':group.some(a=>a.Source.startsWith('Canal'))?'Anunciada':'Prevista'
  const tag=n?'a':'div'
  const link=n?' href="/tv?rodada='+encodeURIComponent(slot.Name)+'" target="_blank" rel="noopener" title="Conferir placar sem mudar o OBS"':''
  const progress=n===expected?'full':n?'partial':''
  rows.push(`<${tag}${link} class="slot${!offline&&(active||next)?' now':''}"><time>${esc(clock)}</time><b>${esc(name)}</b><small class="${progress}">${desc}</small></${tag}>`)
 }
 const empty={all:'Sem horários de hoje.',partial:'Nenhuma apuração parcial.',future:'Sem próximos horários hoje.'}
 html($('#schedule'),rows.join('')||'<p class="empty">'+empty[filter]+'</p>')
 $('#desk-total').textContent=complete+' de '+total+' concluídas'
 $('#desk-progress').max=total||1
 $('#desk-progress').value=complete
 $('#agendanote').textContent=offline?'Última agenda recebida':z.Status.agenda||'Horários de Brasília'
}

export function renderDesk(data,disconnected){
 if(current&&data&&current.Day!==data.Day)selectFilter('all')
 current=data
 offline=disconnected
 controls()
 if(current){
  sceneInfo(current)
  renderSchedule()
 }else if(disconnected){
  preview.classList.add('offline')
  $('#scene-label').textContent='Sem conexão'
 }
}

function selectFilter(value){
 filter=value
 for(const button of filters)button.setAttribute('aria-pressed',button.dataset.deskFilter===filter)
 $('#schedule').scrollTop=0
}

export function attachDesk(send,go,toast){
 controls()
 for(const button of filters)button.onclick=()=>{
  selectFilter(button.dataset.deskFilter)
  renderSchedule()
 }
 $('#desk-audio').onclick=()=>{
  go('ajustes',true)
  $('#music-card').focus({preventScroll:true})
  $('#music-card').scrollIntoView({block:'start'})
 }
 power.onclick=async e=>{
  if(power.disabled||e.detail>1)return
  const Running=!current.Settings.Running
  changingPower=true
  controls()
  try{await send('power',{Running},Running?'Leitor retomado':'Leitor pausado')}
  finally{changingPower=false;controls()}
 }
 for(const button of scenes)button.onclick=async()=>{
  if(button.disabled||current.Mode===button.dataset.scene)return
  changingScene=true
  controls()
  try{await send('scene',{Scene:button.dataset.scene})}
  finally{changingScene=false;controls()}
 }
 const dialog=$('#demo')
 for(const button of document.querySelectorAll('[data-try]'))button.onclick=()=>{
  if(button.disabled)return
  const trial=button.dataset.try
  $('#demo .viewport').innerHTML=`<iframe title="Ensaio" src="/tv?ensaio=${trial}"></iframe>`
  dialog.showModal()
  if(trial==='bingo'&&current.Settings.Alert){
   alertPlayer=new Audio(bingoSound(current.Visual))
   alertPlayer.play().catch(()=>{if(dialog.open)toast('Confira o alerta em Mídias e a permissão de áudio.')})
  }
 }
 $('#close').onclick=()=>dialog.close()
 dialog.onclose=()=>{
  alertPlayer?.pause()
  alertPlayer=null
  $('#demo .viewport').replaceChildren()
 }
}
