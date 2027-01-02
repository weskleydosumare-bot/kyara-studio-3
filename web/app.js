import {$,esc,brand,state,html,bingoSound,waitingVideo} from './core.js'
import {enterMaintenance,renderMaintenance,prepareSample} from './guardian.js'
import {attachReader,renderReader,enterReader,hasReaderFrame,readerHealth} from './reader.js'
import {attachDesk,renderDesk} from './desk.js'
import {attachAgenda,renderAgenda} from './agenda.js'
import {attachResults,renderResults} from './results.js'
import {attachPicks,renderPicks} from './palpites.js'
import {showHits} from './acertos.js'
import {attachMusic,renderMusic,pauseLocalMusic} from './music.js'
import {attachMobile,renderMobile,enterMobile} from './mobile.js'
import {attachChecks,renderCheckStatus} from './homologacao.js'
import {attachMedia,renderMedia,pauseMedia} from './midias.js'
import {showMediaCheck} from './verificar-midias.js'
const tabs={mesa:['Mesa de transmissão','M3 4h18v13H3z M8 21h8M12 17v4M10 8l5 3-5 3z'],agenda:['Agenda','M4 5h16v16H4zM4 10h16M8 3v4M16 3v4M8 14h2M14 14h2M8 17h2'],palpites:['Meus palpites','M12 2l3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z'],resultados:['Resultados','M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1'],acertos:['BINGO e acertos','M6 3h12v6a6 6 0 1 1-12 0zM6 5H2v2q0 5 5 5M18 5h4v2q0 5-5 5M12 15v5M8 21h8'],leitor:['Leitor da live','M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6M3 12h18'],ajustes:['OBS e ajustes','M3 6h6m4 0h8M3 17h10m4 0h4M9 3h4v6H9zM13 14h4v6h-4z'],guardian:['Kyara Guardian','M12 2l8 4v5c0 5-4 8-8 11-4-3-8-6-8-11V6zM8 12l3 3 5-6'],midias:['Analisar mídias','M3 4h18v16H3zM3 16l5-5 4 4 3-3 6 6M16 8h1'],mobile:['Android e visual','M7 2h10v20H7z M10 18h4'],atualizacao:['Atualização','M4 12a8 8 0 1 1 3 6M4 4v8h7']}
tabs.homologacao=['Homologação','M9 4H5v17h14V4h-4M9 3h6v4H9z M8 14l3 3 5-6']
const icon=k=>`<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="${tabs[k][1]}"/></svg>`
$('#mark').innerHTML=brand
$('nav').innerHTML=Object.keys(tabs).map(k=>`<button data-go="${k}">${icon(k)}${tabs[k][0]}</button>`).join('')
const menu=$('#menu-toggle'), mediaProfile=$('#media-profile')
function toggleMenu(open){
 menu.setAttribute('aria-expanded',String(open))
 $('aside').classList.toggle('open',open)
}
menu.onclick=()=>toggleMenu(menu.getAttribute('aria-expanded')!=='true')
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&$('aside').classList.contains('open')){
  toggleMenu(false)
  menu.focus()
 }
})
document.addEventListener('click',e=>{
 if(menu.getAttribute('aria-expanded')==='true'&&!e.target.closest('aside'))toggleMenu(false)
})

let z,timer,tab='mesa',lastRequest=0,changingChannel=false,prefsDirty=false
function toast(t){clearTimeout(timer);$('#toast').textContent=t;$('#toast').hidden=false;timer=setTimeout(()=>$('#toast').hidden=true,4500)}
function go(page,navigate=false){
 if(!Object.hasOwn(tabs,page))page='mesa'
 const entering=tab!==page
 tab=page
 enterReader(page==='leitor')
 if(page!='ajustes')pauseLocalMusic()
 if(page!=='midias')pauseMedia()
 document.querySelectorAll('main>section').forEach(el=>el.hidden=el.id!=page)
 document.querySelectorAll('nav button').forEach(el=>{
  if(el.dataset.go===page)el.setAttribute('aria-current','page')
  else el.removeAttribute('aria-current')
 })
 toggleMenu(false)
 $('#title').textContent=tabs[page][0]
 // Navegar sem o salto automático do navegador até a seção abaixo do cabeçalho.
 if(navigate&&location.hash!=='#'+page)history.pushState(null,'','#'+page)
 if(navigate)$('#title').focus({preventScroll:true})
 window.scrollTo(0,0)
 if(z&&entering&&page=='ajustes'&&!prefsDirty)settings()
 if(z){renderSignal();renderAlert()}
 if(page==='acertos')showHits()
 if(page==='agenda'&&z)renderAgenda(z,disconnected)
 enterMaintenance(page)
 enterMobile(page==='mobile')
 if(!z&&page==='midias')renderMedia({})
 if(!z&&page==='homologacao')renderCheckStatus(null)
 updateMediaCheck()
}
function setPrefsDirty(value){
 prefsDirty=value
 $('#discard-prefs').hidden=!value
 $('#prefs-status').textContent=value?'Alterações pendentes':''
}
function settings(){
 const s=z.Settings
 options('#handle',z.Channels.map(c=>'<option>'+esc(c)+'</option>').join(''))
 $('#port').value=s.Port;$('#source').value=s.Source;$('#handle').value=s.Channel
 $('#handle').disabled=changingChannel
 const manual=z.Status.startup==='Ensaio local'
 $('#Startup').disabled=manual
 $('#startup-note').hidden=!manual
 for(const id of ['Launch','Switch','Alert','Voice','Remember','Startup'])$('#'+id).checked=s[id]
 $('#pwd').value=''
 setPrefsDirty(false)
}
async function request(load,message='',timeoutMessage=''){
 const v=++lastRequest
 try{
  const fresh=await load()
  if(v===lastRequest){lastRequest++;render(fresh)}
  if(message)toast(message)
  return true
 }catch(e){
  toast(e.name==='TimeoutError'?timeoutMessage||'A central não confirmou a ação. Confira o estado antes de repetir.':e.message)
  return false
 }
}
function send(Op,data={},message=''){
 return request(()=>state({Op,...data}),message,Op==='channel'?'A central ainda não confirmou a troca do canal.':'')
}
function options(id,contents){
 const el=$(id),v=el.value;html(el,contents)
 if([...el.options].some(o=>o.value==v))el.value=v
}
let disconnected=false
function channelLabel(){
 if(disconnected)return 'Central desconectada'
 if(!z.Settings.Running)return 'Pausado'
 const label=z.Status.youtube||'Aguardando live'
 if(tab==='leitor'){
  const fresh=hasReaderFrame()
  if(!fresh&&label.startsWith('Ao vivo'))return 'Prévia indisponível · aguardando novo quadro'
  if(fresh&&label.startsWith('Prévia indisponível'))return 'Ao vivo · quadro atual'
 }
 return label
}
function status(key,name,page){
 let t=key==='youtube'?channelLabel():z.Status[key]||'Em espera'
 if(disconnected)t='Central desconectada'
 else if(!z.Settings.Running&&key!='engine')t='Pausado'
 let style=/^Pronto|^Conectado|^Ao vivo|^Ouvindo|^\d/.test(t)?'ok':/Falha|Verifique|Prévia indisponível|Central desconectada|Consulta ao YouTube restrita/.test(t)?'fail':''
 return `<button data-go="${page}" class="st ${style}"><span><i></i>${name}</span><b>${esc(t)}</b></button>`
}
function renderAlert(){
 if(disconnected)return
 const {Pending,Conflict,Status}=z
 const review=Pending.length>0&&tab!=='resultados'
 const failure=Status.engine.startsWith('Falha')
 $('#error').hidden=!Conflict&&!review&&!failure
 const message=Conflict||(review
  ? (Pending.length===1?'1 posição':Pending.length+' posições')+(z.Settings.Running?' em conferência automática.':' aguardando conferência.')
  : failure?Status.engine+' · consulte Leitor da live.':'')
 html($('#error'),esc(message)+(review?' <button data-go="resultados" class="link">Ver resultados</button>':''))
}
function render(data){
 const init=!z
 z=data
 disconnected=false
 if(init)settings()
 renderReader(data,false)
 if(!changingChannel)$('#handle').value=z.Settings.Channel
 renderMaintenance(data)
 renderPicks(data)
 renderMusic(data)
 renderMobile(data)
 $('#version').textContent=z.Version
 $('#date').textContent=new Date(z.Now).toLocaleDateString('pt-BR',{weekday:'long',day:'numeric',month:'long',timeZone:'America/Fortaleza'})
 $('#clock').textContent=z.Clock+'  •  BRT'
 renderDesk(z,false)
 renderAlert()
 html($('#channels'),z.Channels.map((c,i)=>`<div class="listitem"><a target="_blank" rel="noreferrer" href="https://www.youtube.com/${encodeURI(c)}/streams">${esc(c)}</a><small>${esc(z.Status['channel'+i]||'Aguardando')}</small></div>`).join(''))
 if(tab==='agenda')renderAgenda(z,false)
 renderResults(z)
 renderSignal()
 $('#obsstatus').textContent=z.Status.obs
 const clip=waitingVideo(z)
 $('#media-status').textContent=clip.startsWith('/media/original/')?'A espera usa o vídeo importado do APK.':z.VideoReady?'Arquivo kiara.webm encontrado. Confira a reprodução na prévia da espera.':'Para usar o vídeo na espera, salve media/kiara.webm no perfil da Kyara.'
}
function updateMediaCheck(){
 showMediaCheck(tab==='midias'&&mediaProfile.open&&!disconnected?z:null)
}
mediaProfile.ontoggle=updateMediaCheck
function renderSignal(){
 if(tab==='midias'&&!disconnected)renderMedia(z)
 if(tab==='homologacao')renderCheckStatus(disconnected?null:z)
 updateMediaCheck()
 const label=channelLabel(),reader=z.Settings.Running&&z.Status.reader
 const alternative=reader&&reader!==z.Settings.Channel
 $('#channel').href='https://www.youtube.com/'+(reader||z.Settings.Channel)+'/live'
 $('#live-channel').textContent=reader&&label.startsWith('Ao vivo')?`Leitor em ${reader}${alternative?' (canal alternativo)':''}`:z.Settings.Running?label:'Leitor pausado'
 html($('#status'),status('engine','Motor','leitor')+status('youtube','YouTube','leitor')+status('look','LOOK Goiás','leitor')+status('rio','Rio','leitor')+status('obs','OBS Studio','ajustes'))
 readerHealth(label)
}
async function poll(){
 const v=lastRequest
 try{
  const fresh=await state()
  if(v===lastRequest)render(fresh)
 }catch{
  if(v===lastRequest){
   disconnected=true
   renderDesk(z,true)
   renderReader(z,true)
   if(z){
    renderResults(z,true)
    renderSignal()
    $('#clock').textContent='Sem conexão'
    $('#obsstatus').textContent='Central desconectada'
    if(tab==='agenda')renderAgenda(z,true)
   }
   $('#error').hidden=false
   html($('#error'),'Central desconectada. Abra a Kyara Studio para reconectar.')
  }
 }finally{setTimeout(poll,1200)}
}
attachReader(send,renderSignal)
attachDesk(send,go,toast)
attachAgenda(send)
attachResults(send)
attachPicks()
attachMusic(send,request,toast)
attachMobile(render)
attachChecks()
attachMedia(file=>{
 go('guardian',true)
 prepareSample(file)
})
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return
 const d=b.dataset
 if(d.go)go(d.go,true)
 if(d.delete)send('remove',{ID:Number(d.delete)})
})
$('#quit').onclick=async()=>{if(confirm('Encerrar a central e interromper a saída de vídeo?')&&await send('quit'))document.body.textContent='Central encerrada. Você pode fechar esta janela.'}
$('#handle').onchange=async e=>{
 if(!z||changingChannel)return
 const select=e.target
 changingChannel=select.disabled=true
 try{
  await send('channel',{Channel:select.value},'Canal preferencial salvo')
 }finally{
  select.value=z.Settings.Channel
  changingChannel=select.disabled=false
 }
}
$('#prefs').oninput=e=>{if(e.target.id!=='handle')setPrefsDirty(true)}
$('#discard-prefs').onclick=settings
$('#prefs').onsubmit=async e=>{
 e.preventDefault()
 const Settings={Port:+$('#port').value,Source:$('#source').value}
 for(let k of ['Launch','Switch','Voice','Alert','Remember','Startup'])Settings[k]=$('#'+k).checked
 const form=e.currentTarget
 form.inert=true
 try{
  if(await send('settings',{Settings,Password:$('#pwd').value},'Configurações salvas')){
   $('#pwd').value=''
   setPrefsDirty(false)
  }
 }finally{form.inert=false}
}
$('#sound').onclick=()=>new Audio(bingoSound(z?.Visual)).play().catch(()=>toast('Confira o alerta em Analisar mídias e a permissão de áudio.'))
$('#copy').onclick=async()=>{try{await navigator.clipboard.writeText(location.origin+'/tv');toast('Endereço copiado')}catch{prompt('Endereço da saída',location.origin+'/tv')}}
// O endereço pode abrir direto no leitor. Inicialize os controles antes de pedir o primeiro quadro.
window.onhashchange=()=>go(location.hash.slice(1))
window.addEventListener('load',()=>window.scrollTo(0,0))
go(location.hash.slice(1))
poll()
