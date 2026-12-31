import {attachSchedule, renderSchedule, scheduleGroups} from './agenda.js'
import {$,esc,brand,bingoSound,key,originalMedia,state,html,time} from './core.js'
import {renderHits} from './acertos.js'
import {enterMaintenance,renderMaintenance,prepareSample} from './guardian.js'
import {attachPicks,renderPicks} from './palpites.js'
import {attachMusic,renderMusic,pauseLocalMusic} from './music.js'
import {attachMobile,renderMobile,enterMobile} from './mobile.js'
import {attachResults,enterResults,renderResults} from './resultados.js'
import {enterRehearsal} from './ensaio.js'
import {enterPreparation, observePreparation} from './preparo.js'
import {attachChecks,renderCheckStatus} from './homologacao.js'
import {attachMedia,renderMedia,pauseMedia} from './midias.js'

const tabs = {
 mesa:['Mesa de transmissão','M3 4h18v13H3z M8 21h8M12 17v4M10 8l5 3-5 3z'],
 agenda:['Agenda','M4 5h16v16H4zM4 10h16M8 3v4M16 3v4M8 14h2M14 14h2M8 17h2'],
 palpites:['Meus palpites','M12 2l3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z'],
 resultados:['Resultados','M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1'],
 acertos:['BINGO e acertos','M6 3h12v6a6 6 0 1 1-12 0zM6 5H2v2q0 5 5 5M18 5h4v2q0 5-5 5M12 15v5M8 21h8'],
 preparo:['Antes da live','M8 4H5v18h14V4h-3M8 2h8v5H8zM8 14l3 3 5-6'],
 ensaio:['Ensaio local','M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0zM10 8l6 4-6 4z'],
 leitor:['Leitor da live','M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6M3 12h18'],
 midias:['Analisar mídias','M3 4h18v16H3zM10 8l6 4-6 4z'],
 ajustes:['OBS e ajustes','M3 6h6m4 0h8M3 17h10m4 0h4M9 3h4v6H9zM13 14h4v6h-4z'],
 guardian:['Kyara Guardian','M12 2l8 4v5c0 5-4 8-8 11-4-3-8-6-8-11V6zM8 12l3 3 5-6'],
 mobile:['Android e visual','M7 2h10v20H7z M10 18h4'],
 homologacao:['Homologação','M9 4H5v17h14V4h-4M9 3h6v4H9z M8 14l3 3 5-6'],
 atualizacao:['Atualização','M4 12a8 8 0 1 1 3 6M4 4v8h7']
}
const icon=k=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${tabs[k][1]}"/></svg>`
$('#mark').innerHTML=brand
$('nav').innerHTML=Object.keys(tabs).map(k=>`<button data-go="${k}">${icon(k)}${tabs[k][0]}</button>`).join('')

const menu = $('#menu-toggle')
function setMenu(open) {
 menu.setAttribute('aria-expanded', open)
 $('#sidebar-menu').classList.toggle('expanded', open)
}
menu.onclick = () => setMenu(menu.getAttribute('aria-expanded') !== 'true')
document.addEventListener('keydown', event => {
 if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
  setMenu(false)
  menu.focus()
 }
})
document.addEventListener('focusin', event => {
 if (!event.target.closest('aside')) setMenu(false)
})
document.addEventListener('pointerdown', event => {
 if (!event.target.closest('aside')) setMenu(false)
})
matchMedia('(max-width: 900px)').addEventListener('change', () => setMenu(false))

let z,timer,crop,tab='mesa',lastRequest=0,pendingActions=0,changingChannel=false
function toast(t){clearTimeout(timer);$('#toast').textContent=t;$('#toast').hidden=false;timer=setTimeout(()=>$('#toast').hidden=true,4500)}
function go(page){
 if(!Object.hasOwn(tabs,page))page='mesa'
 const entering=tab!==page
 const fromMenu=menu.getAttribute('aria-expanded')==='true'
 setMenu(false)
 tab=page
 if(page!='leitor'){
  finishCrop(true)
  abortFrameRequest()
 }
 if(page!='ajustes')pauseLocalMusic()
 if(page!=='midias')pauseMedia()
 document.querySelectorAll('main>section').forEach(el=>el.hidden=el.id!=page)
 for (const button of document.querySelectorAll('nav button')) {
  if (button.dataset.go === page) button.setAttribute('aria-current', 'page')
  else button.removeAttribute('aria-current')
 }
 $('#title').textContent=tabs[page][0]
 if (fromMenu) $('#title').focus({preventScroll:true})
 window.scrollTo(0,0)
 enterRehearsal(page==='ensaio')
 enterPreparation(page==='preparo')
 enterResults(page==='resultados')
 if(page==='acertos')renderHits(disconnected ? null : z)
 if(z&&entering&&page=='ajustes')settings()
 if(z)renderSignal()
 if(page==='midias'&&!z)renderMedia({})
 if(page=='leitor')image()
 enterMaintenance(page)
 enterMobile(page==='mobile')
}
function settings(){
 const s=z.Settings
 options('#handle',z.Channels.map(c=>'<option>'+esc(c)+'</option>').join(''))
 $('#port').value=s.Port;$('#source').value=s.Source;$('#handle').value=s.Channel
 $('#handle').disabled=changingChannel
 for(const id of ['Launch','Switch','Alert','Voice','Remember','Startup'])$('#'+id).checked=s[id]
}
async function request(load,message='',timeoutMessage=''){
 const v=++lastRequest
 pendingActions++
 try{
  const fresh=await load()
  if(v===lastRequest){lastRequest++;render(fresh)}
  if(message)toast(message)
  return true
 }catch(e){
  toast(timeoutMessage&&e.name==='TimeoutError'?timeoutMessage:e.message)
  return false
 }finally{
  pendingActions--
 }
}
function send(Op,data={},message=''){
 let timeout = ''
 if (Op==='channel') timeout = 'A central ainda não confirmou a troca do canal.'
 if (Op==='slot'||Op==='unslot') timeout = 'A central ainda não confirmou o ajuste. Confira a agenda antes de repetir.'
 return request(()=>state({Op,...data}),message,timeout)
}
function options(id,contents){
 const el=$(id),v=el.value;html(el,contents)
 if([...el.options].some(o=>o.value==v))el.value=v
}
const empty=t=>`<p class="empty">${t}</p>`
let disconnected=false
function channelLabel(){
 if(!z.Settings.Running)return 'Pausado'
 if(disconnected)return 'Central desconectada'
 const label=z.Status.youtube||'Aguardando live'
 if(tab==='leitor'&&label.startsWith('Ao vivo')&&(video.hidden||Date.now()>=frameUntil))
  return 'Prévia indisponível · aguardando novo quadro'
 return label
}
function status(key,name,page){
 let t=key==='youtube'?channelLabel():z.Status[key]||'Em espera'
 if(!z.Settings.Running&&key!='engine')t='Pausado'
 if(disconnected)t='Sem conexão'
 let style=''
 if (/Falha|Verifique|indisponível|Sem conexão|Informe a senha|Consulta ao YouTube restrita|^0\//.test(t)) style='fail'
 else if (/^(Pronto|Conectado|Ao vivo|Ouvindo|[1-9]\d*)/.test(t)) style='ok'
 return `<button data-go="${page}" class="st ${style}"><span><i></i>${name}</span><b>${esc(t)}</b></button>`
}
function render(data){
 const init=!z, changedPreview=!init&&(data.CaptureID!==z.CaptureID||data.PreviewID!==z.PreviewID||data.Status.reader!==z.Status.reader||data.Settings.Running!==z.Settings.Running)
 z=data
 disconnected=false
 if(init){
  settings()
  $('#power').disabled=false
 }
 if(changedPreview)resetPreview()
 else if(frameURL&&z.Status.youtube?.startsWith('Prévia indisponível')){
  abortFrameRequest()
  clearFrame('Aguardando novo quadro')
 }
 if(init&&tab=='leitor')image()
 if(!changingChannel)$('#handle').value=z.Settings.Channel
 renderMaintenance(data)
 renderPicks(data)
 renderMusic(data)
 observePreparation(data)
 renderMobile(data)
 $('#date').textContent=new Date(z.Now).toLocaleDateString('pt-BR',{weekday:'long',day:'numeric',month:'long',timeZone:'America/Fortaleza'})
 $('#clock').textContent=z.Clock+' BRT'
 $('#power').textContent=z.Settings.Running?'Pausar leitor':'Retomar leitor'
 $('#power').classList.toggle('paused',!z.Settings.Running)
 $('#error').hidden=!z.Pending.length&&!z.Conflict&&!z.Status.engine.startsWith('Falha')
 $('#error').textContent=z.Conflict||(z.Pending.length?z.Pending.length+' posições aguardam conferência em Resultados.':z.Status.engine+' · consulte Leitor da live.')
 const visible=[z.Focus,z.Pair].filter(Boolean).map(a=>a.Name).sort((a,b)=>Number(a.startsWith('LOOK '))-Number(b.startsWith('LOOK ')))
 const label = z.Stage+(visible.length?' · '+visible.join(' + '):'')+(z.Mode==='auto'?'':' · temporário')
 $('#scene-label').textContent = z.Visual?.Paused ? 'Exibição pausada' :
  z.Visual?.HidePrizes ? label + ' · Prêmios ocultos' : label
 $('#output-light').classList.toggle('ready', !z.Visual?.Paused)
 for (const button of document.querySelectorAll('[data-scene]')) {
  const selected = button.dataset.scene === z.Mode
  button.classList.toggle('active', selected)
  button.setAttribute('aria-pressed', selected)
 }
 const grouped=scheduleGroups(z,z.Day)
 const rows=grouped.map(group=>{
  const clock=[...new Set(group.map(s=>s.Time))].join(' / ')
  const active=group.some(s=>[z.Focus,z.Pair].some(f=>f&&key(f)==key(s)))
  const next=!z.Focus&&group.some(s=>z.Next&&key(s)==key(z.Next))
  const n=z.Results.filter(r=>group.some(a=>key(r)==key(a))).length
  const labels=group.map(a=>a.Name.startsWith('LOOK ')?'LOOK':a.Name).sort((a,b)=>Number(a=='LOOK')-Number(b=='LOOK'))
  const desc=n?n+'/'+7*group.length:(active?'Na tela':next?'Próxima':time(group[0])<z.Now?'Em busca':group.some(a=>a.Source.startsWith('Canal'))?'Anunciada':'Prevista')
  const tag=n?'a':'div'
  const link=n?'href="/tv?rodada='+encodeURIComponent(group[0].Name)+'" target="_blank" rel="noopener" title="Conferir placar sem mudar o OBS"':''
  return `<${tag} ${link} class="slot ${active||next?'now':''}"><time>${esc(clock)}</time><b>${esc(labels.join(' + '))}</b><small class="${n===7*group.length?'full':''}">${desc}</small></${tag}>`
 })
 html($('#schedule'),rows.join('')||empty('Sem horários de hoje.'))
 $('#agendanote').textContent=z.Status.agenda||'Horários de Brasília'
 html($('#channels'),z.Channels.map((c,i)=>`<div class="listitem"><a target="_blank" rel="noreferrer" href="https://www.youtube.com/${encodeURI(c)}/streams">${esc(c)}</a><small>${esc(z.Status['channel'+i]||'Aguardando')}</small></div>`).join(''))
 renderSchedule(z,grouped)
 renderResults(z)
 if(tab==='acertos')renderHits(z)
 renderSignal()
 $('#obsstatus').textContent=z.Status.obs
 $('#media-status').textContent=originalMedia(z.Visual,'espera.mp4')?'Vídeo de espera selecionado no pacote importado.':
  z.VideoReady?'Arquivo de vídeo encontrado no perfil.':'Para usar o vídeo na espera, salve media/kiara.webm no perfil da Kyara.'
 $('#retry').textContent=z.Status.engine.startsWith('Falha')?'Reparar motor':'Reiniciar leitor'
 $('#retry').disabled=z.Status.engine.startsWith('Instalando')
}
function renderSignal(){
 if(tab==='midias')renderMedia(z)
 if(tab==='homologacao')renderCheckStatus(disconnected ? null : z)
 const label=channelLabel(),reader=z.Settings.Running&&z.Status.reader
 const alternative=reader&&reader!==z.Settings.Channel
 $('#channel').href='https://www.youtube.com/'+(reader||z.Settings.Channel)+'/live'
 $('#live-channel').textContent=reader&&label.startsWith('Ao vivo')?`Leitor em ${reader}${alternative?' (canal alternativo)':''}`:z.Settings.Running?label:'Leitor pausado'
 $('#crop-channel').hidden=!alternative
 html($('#status'),status('engine','Motor','leitor')+status('youtube','YouTube','leitor')+status('look','LOOK Goiás','leitor')+status('rio','Rio','leitor')+status('obs','OBS Studio','ajustes'))
 let labels={engine:'Motor',startup:'Início no Windows',youtube:'Canal',agenda:'Agenda',ocr:'Imagem',ocrReserve:'OCR de reserva',ocrCheck:'Última conferência do OCR',voice:'Voz',rio:'Rio · portais',look:'LOOK Goiás',archive:'Gravações',history:'Histórico de atrasos',obs:'OBS Studio',program:'Cena Programa',programAt:'Última mudança observada',proof:'Captura do Programa'}
 html($('#health'),Object.entries(labels).map(([k,v])=>`<div class="listitem">${v}<small>${esc(k==='youtube'?label:z.Status[k]||'Em espera')}</small></div>`).join('')+`<p>Última consulta · ${z.Checked?new Date(z.Checked).toLocaleTimeString('pt-BR'):'pendente'}</p><p>Última leitura · ${esc(z.Last)||'aguardando'}</p>`)
}
async function poll(){
 const v=lastRequest
 try{
  if(pendingActions)return
  const fresh=await state()
  if(v===lastRequest)render(fresh)
 }catch{
  if(v===lastRequest){
   disconnected=true
   if(tab==='acertos')renderHits(null)
   observePreparation(null)
   $('#output-light').classList.remove('ready')
   $('#scene-label').textContent='Sem conexão'
   $('#clock').textContent=''
   if(z)renderSignal()
   $('#error').hidden=false
   $('#error').textContent='Central desconectada. Abra a Kyara Studio para reconectar.'
  }
 }finally{setTimeout(poll,1200)}
}
attachPicks()
attachSchedule(send)
attachResults(send)
attachMusic(send,request,toast)
attachMobile(render)
attachChecks()
attachMedia(file=>{
 go('guardian')
 prepareSample(file)
})
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return
 const d=b.dataset
 if(d.go){
  if (location.hash !== '#' + d.go) history.pushState(null, '', '#' + d.go)
  go(d.go)
 }
 if(d.delete)send('remove',{ID:Number(d.delete)})
 if(d.scene)send('scene',{Scene:d.scene})
 if(d.try){
 $('#demo .viewport').innerHTML=`<iframe title="Ensaio" src="/tv?ensaio=${d.try}"></iframe>`
 $('#demo').showModal()
 if(d.try=='bingo'&&z?.Settings.Alert)new Audio('/bingo.wav').play().catch(()=>{})
 }
})
$('#power').onclick=async()=>{
 $('#power').disabled=true
 try { await send('power') }
 finally { $('#power').disabled=false }
}
$('#retry').onclick=()=>send('retry',{},'Reinício solicitado')
$('#quit').onclick=async()=>{if(confirm('Encerrar a central e interromper a saída de vídeo?')&&await send('quit'))document.body.textContent='Central encerrada. Você pode fechar esta janela.'}
$('#close').onclick=()=>$('#demo').close()
$('#demo').onclose=()=>$('#demo .viewport').replaceChildren()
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
$('#prefs').onsubmit=async e=>{
 e.preventDefault()
 const Settings={Port:+$('#port').value,Source:$('#source').value}
 for(let k of ['Launch','Switch','Voice','Alert','Remember','Startup'])Settings[k]=$('#'+k).checked
 if(await send('settings',{Settings,Password:$('#pwd').value},'Configurações salvas'))$('#pwd').value=''
}
$('#sound').onclick=()=>new Audio(bingoSound(z?.Visual)).play().catch(()=>toast('Confira o arquivo e a permissão de áudio'))
$('#copy').onclick=async()=>{try{await navigator.clipboard.writeText(location.origin+'/tv');toast('Endereço copiado')}catch{prompt('Endereço da saída',location.origin+'/tv')}}
const frame=$('#frame'),video=$('#video'),noFrame=$('#noframe')
const frameMaxAge=10000
let drag,frameRequest,frameURL,frameTag,frameUntil=0
function abortFrameRequest(){
 frameRequest?.abort()
 frameRequest=undefined
}
function clearFrame(message){
 finishCrop(true,false)
 video.hidden=true
 video.removeAttribute('src')
 if(frameURL)URL.revokeObjectURL(frameURL)
 frameURL=frameTag=undefined
 frameUntil=0
 noFrame.textContent=message
 noFrame.hidden=false
 $('#crop').disabled=true
 box()
 renderSignal()
}
async function decodeFrame(src,signal){
 signal.throwIfAborted()
 const candidate=new Image()
 candidate.src=src
 let abortDecode
 try{
  const cancelled=new Promise((_,reject)=>{
   abortDecode=()=>reject(signal.reason)
   signal.addEventListener('abort',abortDecode,{once:true})
  })
  await Promise.race([candidate.decode(),cancelled])
 }finally{
  signal.removeEventListener('abort',abortDecode)
 }
}
async function image(){
 if(tab!='leitor'||!z?.Settings.Running)return
 if(frameURL&&Date.now()>=frameUntil)clearFrame('Imagem atrasada · aguardando novo quadro')
 if(frameRequest||drag)return
 const request=new AbortController()
 frameRequest=request
 const signal=AbortSignal.any([request.signal,AbortSignal.timeout(4000)])
 let nextURL
 try{
  const query=new URLSearchParams({captura:z.CaptureID,previa:z.PreviewID||''})
  const response=await fetch('/frame.jpg?'+query,{
   cache:'no-store',signal,
   headers:frameTag?{'If-None-Match':frameTag}:{}
  })
  if(frameRequest!==request||drag)return
  if(response.status===404&&frameURL)clearFrame('Aguardando novo quadro')
  if(!response.ok)return
  const blob=await response.blob()
  nextURL=URL.createObjectURL(blob)
  await decodeFrame(nextURL,signal)
  if(frameRequest!==request||drag)return
  const modified=Date.parse(response.headers.get('Last-Modified'))
  const now=Date.now()
  const validUntil=(Number.isFinite(modified)?Math.min(modified,now):now)+frameMaxAge
  if(now>=validUntil)return
  const previous=frameURL
  frameURL=nextURL
  frameUntil=validUntil
  nextURL=undefined
  frameTag=response.headers.get('ETag')
  video.src=frameURL
  video.hidden=false
  noFrame.hidden=true
  $('#crop').disabled=!crop||!canCrop()
  box(crop||z.Settings.Crop)
  if(previous)URL.revokeObjectURL(previous)
  else renderSignal()
 }catch{
  // A próxima consulta mantém a prévia ativa após uma falha transitória.
 }finally{
  if(nextURL)URL.revokeObjectURL(nextURL)
  if(frameRequest===request)frameRequest=undefined
 }
}
function resetPreview(){
 abortFrameRequest()
 clearFrame('Aguardando imagem da transmissão')
 crop=undefined
 if(tab=='leitor')image()
}
function canCrop(){return z?.Settings.Running&&z.Status.reader===z.Settings.Channel&&!video.hidden&&Date.now()<frameUntil}
function box(c){
 if(!canCrop()||!c?.[2]){$('#box').hidden=true;return}
 $('#box').hidden=false
 ;['left','top','width','height'].forEach((k,i)=>$('#box').style[k]=c[i]*100+'%')
}
function xy(e){let b=frame.getBoundingClientRect();return [(e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height].map(n=>Math.max(0,Math.min(1,n)))}
function finishCrop(cancelled,refresh=true){
 if(!drag)return
 const {pointer,previous}=drag
 drag=null
 if(frame.hasPointerCapture(pointer))frame.releasePointerCapture(pointer)
 if(cancelled){
  crop=previous
  box(crop||z?.Settings.Crop)
 }
 $('#crop').disabled=!crop
 if(refresh&&tab=='leitor')image()
}
frame.onpointerdown=e=>{
 if(!canCrop()||drag||e.button!==0)return
 e.preventDefault()
 frame.setPointerCapture(e.pointerId)
 drag={pointer:e.pointerId,start:xy(e),previous:crop}
}
frame.onpointermove=e=>{
 if(e.pointerId!==drag?.pointer)return
 const [x,y]=drag.start,[a,b]=xy(e)
 crop=[Math.min(x,a),Math.min(y,b),Math.abs(a-x),Math.abs(b-y)]
 box(crop)
}
frame.onpointerup=e=>{if(e.pointerId===drag?.pointer)finishCrop(false)}
frame.onpointercancel=frame.onlostpointercapture=e=>{if(e.pointerId===drag?.pointer)finishCrop(true)}
window.addEventListener('blur',()=>finishCrop(true))
$('#crop').onclick=()=>{if(canCrop()&&crop)send('crop',{CaptureID:z.CaptureID,PreviewID:z.PreviewID,Settings:{Crop:crop}},'Recorte atualizado')}
$('#resetcrop').onclick=()=>{
 if(!z)return
 crop=[0,0,0,0]
 box(crop)
 send('crop',{CaptureID:z.CaptureID,PreviewID:z.PreviewID,Settings:{Crop:crop}},'Quadro completo')
}
// O endereço pode abrir direto no leitor. Inicialize os controles antes de pedir o primeiro quadro.
history.scrollRestoration = 'manual'
window.onhashchange=()=>go(location.hash.slice(1))
go(location.hash.slice(1))
poll()
setInterval(image,750)
