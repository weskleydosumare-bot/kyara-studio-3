import {$,esc,html} from './core.js'

const frame=$('#frame'), video=$('#video'), box=$('#box'), noFrame=$('#noframe')
const fields=$('.crop-fields'), inputs=[...fields.querySelectorAll('input')]
const apply=$('#crop'), reset=$('#resetcrop'), cancel=$('#crop-cancel'), retry=$('#retry')
const chromePlayback=$('#reader-chrome')
const full=[0,0,0,0], frameMaxAge=10000
let current,active=false,offline=false,busy=false,restarting=false,savingChrome=false
let frameRequest,frameURL,frameTag,frameUntil=0,dimensions,refreshSignal
let draft,expected,drag,warning=''

export function hasReaderFrame(){
 return !!frameURL&&!offline&&Date.now()<frameUntil
}

const saved=()=>current?.Settings.Crop||full
const same=(a,b)=>a.every((v,i)=>v===b[i])
const stale=()=>expected&&!same(expected,saved())
const preferred=()=>current.Status.reader===current.Settings.Channel
const canSelect=()=>!!current&&active&&hasReaderFrame()&&current.Settings.Running&&preferred()&&!busy&&!stale()
const percent=v=>Math.round(v*1000)/10
const editable=c=>c[2]?c:[0,0,1,1]

function problem(area){
 const [x,y,w,h]=area
 if(!area.every(Number.isFinite))return 'Preencha os quatro valores em porcentagem.'
 if(w<.03||h<.03)return 'Selecione pelo menos 3% da largura e da altura.'
 if(x<0||y<0||x+w>1.00001||y+h>1.00001)return 'A seleção ultrapassa o quadro. Ajuste a posição ou o tamanho.'
 return ''
}

function draw(area){
 const valid=!problem(area)
 box.hidden=!hasReaderFrame()||!preferred()||!valid||!area[2]
 if(!box.hidden){
  box.classList.toggle('draft',!!draft)
  for(const [index,prop] of ['left','top','width','height'].entries())box.style[prop]=area[index]*100+'%'
 }
 const size=area[2]&&valid&&dimensions&&preferred()
 $('#crop-size').textContent=size?Math.round(area[2]*dimensions[0])+' × '+Math.round(area[3]*dimensions[1])+' px':''
}

function updateControls(){
 if(!current)return
 const changed=stale(), ready=canSelect(), area=draft||saved(), invalid=draft&&problem(draft)
 const alternative=current.Status.reader&&!preferred()
 const dirty=!!draft&&!same(draft,editable(saved()))
 fields.disabled=!ready
 frame.classList.toggle('selecting',!!ready)
 apply.disabled=!ready||!!drag||!dirty||!!invalid
 reset.disabled=offline||busy||!!drag||!!alternative||!!changed||!saved()[2]
 cancel.hidden=!draft&&!warning&&!changed
 cancel.disabled=busy||!!drag||offline
 cancel.textContent=changed?'Carregar recorte atual':'Descartar edição'
 const manual=current.Status.startup==='Ensaio local'
 chromePlayback.disabled=offline||manual||savingChrome
 if(!savingChrome)chromePlayback.checked=!!current.Settings.BrowserPlayback
 retry.disabled=offline||manual||restarting||current.Status.engine.startsWith('Instalando')
 retry.textContent=manual?'Motor desativado no ensaio local':restarting?'Aguarde…':current.Status.engine.startsWith('Falha')?'Reparar motor':'Reiniciar leitor'
 if(!draft||drag)editable(area).forEach((v,i)=>{inputs[i].value=percent(v)})
 draw(area)
 const note=$('#crop-state')
 let kind='warn',msg
 if(offline)msg='Central desconectada. Aguarde a reconexão para editar.'
 else if(busy)msg='Aguardando confirmação da central…'
 else if(changed)msg='O recorte mudou em outra janela. Carregue a área atual antes de editar.'
 else if(alternative)msg='Ajustes disponíveis apenas no canal preferencial.'
 else if(warning)msg=warning
 else if(!ready){
  kind='waiting'
  msg=draft?'Edição preservada. Aguarde um novo quadro para aplicar.':
   saved()[2]?'Recorte salvo. Aguarde a imagem do canal para editar.':'O leitor usa o quadro inteiro. Aguarde a imagem para editar.'
 }else if(invalid)msg=invalid
 else if(dirty)msg='Área selecionada. Aplique o recorte para atualizar o leitor.'
 else{
  kind='saved'
  msg=saved()[2]?'O leitor usa o recorte salvo para este canal.':'O leitor usa o quadro inteiro.'
 }
 note.dataset.kind=kind
 if(note.textContent!==msg)note.textContent=msg
 const fresh=hasReaderFrame()
 const text=offline?'Sem conexão':!current.Settings.Running?'Pausado':fresh?'Quadro atual':'Aguardando'
 $('#reader-badge').dataset.state=offline?'offline':fresh?'ready':'waiting'
 $('#reader-signal').textContent=text
 $('#reader-source').textContent=current.Status.reader||current.Settings.Channel
 $('#reader-resolution').textContent=dimensions?dimensions.join(' × ')+' px':''
 $('#crop-channel').hidden=!alternative
}

function discard(){
 draft=expected=undefined
 warning=''
}
function releaseDrag(cancelled){
 if(!drag)return
 const {pointer,previous,base}=drag
 drag=undefined
 if(frame.hasPointerCapture(pointer))frame.releasePointerCapture(pointer)
 if(cancelled){
  draft=previous
  expected=base
  if(draft)draft.forEach((v,i)=>{inputs[i].value=percent(v)})
 }
}
function finishCrop(cancelled){
 if(!drag)return
 if(!cancelled&&draft&&problem(draft)){
  warning=problem(draft)+(drag.previous?' Edição anterior preservada.':'')
  cancelled=true
 }
 releaseDrag(cancelled||draft===drag.previous)
 updateControls()
 image()
}
function xy(event){
 const rect=frame.getBoundingClientRect()
 return [(event.clientX-rect.left)/rect.width,(event.clientY-rect.top)/rect.height].map(v=>Math.round(Math.min(1,Math.max(0,v))*1000)/1000)
}
function bindCrop(send){
 for(const [index,input] of inputs.entries())input.oninput=()=>{
  if(!canSelect())return
  warning=''
  expected??=saved()
  // Os outros campos mostram valores arredondados, mas o recorte mantém a precisão original.
  draft??=[...editable(saved())]
  draft[index]=input.valueAsNumber/100
  updateControls()
 }
 frame.onpointerdown=e=>{
  if(!canSelect()||drag||e.button!==0)return
  e.preventDefault()
  frame.setPointerCapture(e.pointerId)
  drag={pointer:e.pointerId,start:xy(e),previous:draft,base:expected}
  expected??=saved()
  warning=''
 }
 frame.onpointermove=e=>{
  if(e.pointerId!==drag?.pointer)return
  const [x,y]=drag.start,[a,b]=xy(e)
  draft=[Math.min(x,a),Math.min(y,b),Math.abs(a-x),Math.abs(b-y)].map(v=>Math.round(v*1000)/1000)
  updateControls()
 }
 frame.onpointerup=e=>{if(e.pointerId===drag?.pointer)finishCrop(false)}
 frame.onpointercancel=frame.onlostpointercapture=e=>{if(e.pointerId===drag?.pointer)finishCrop(true)}
 window.addEventListener('blur',()=>finishCrop(true))
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&drag)finishCrop(true)})
 cancel.onclick=()=>{discard();updateControls()}
 async function submit(restoring){
  if(busy||offline||drag||stale()||(restoring?reset.disabled:apply.disabled||!canSelect()))return
  const {CaptureID,PreviewID}=current
  const payload={CaptureID,PreviewID,ExpectedCrop:expected||saved(),Settings:{Crop:restoring?full:draft}}
  busy=true
  updateControls()
  try{
   const ok=await send('crop',payload,restoring?'Quadro completo':'Recorte atualizado')
   if(CaptureID!==current.CaptureID||PreviewID!==current.PreviewID)return
   if(ok)discard()
   else warning='A central não confirmou a alteração. Confira o recorte antes de repetir.'
  }finally{
   busy=false
   updateControls()
  }
 }
 apply.onclick=()=>submit(false)
 reset.onclick=()=>submit(true)
}

function clearFrame(message){
 releaseDrag(true)
 video.hidden=true
 video.removeAttribute('src')
 if(frameURL)URL.revokeObjectURL(frameURL)
 frameURL=frameTag=dimensions=undefined
 frameUntil=0
 frame.style.removeProperty('--aspect')
 noFrame.textContent=message
 noFrame.hidden=false
 box.hidden=true
}
function stopFrame(message){
 frameRequest?.abort()
 frameRequest=undefined
 clearFrame(message)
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
  return [candidate.naturalWidth,candidate.naturalHeight]
 }finally{
  signal.removeEventListener('abort',abortDecode)
 }
}
async function image(){
 // A imagem pode voltar antes da próxima resposta de /api/state.
 if(!active||offline||!current?.Settings.Running)return
 const z=current
 if(frameURL&&Date.now()>=frameUntil){
  clearFrame('Imagem atrasada · aguardando novo quadro')
  updateControls()
  refreshSignal()
 }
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
  if(response.status===404&&frameURL){
   clearFrame('Aguardando novo quadro')
   updateControls()
   refreshSignal()
  }
  if(!response.ok)return
  const blob=await response.blob()
  nextURL=URL.createObjectURL(blob)
  const size=await decodeFrame(nextURL,signal)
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
  dimensions=size
  frame.style.setProperty('--aspect',size[0]/size[1])
  video.src=frameURL
  video.hidden=false
  noFrame.hidden=true
  updateControls()
  if(previous)URL.revokeObjectURL(previous)
  else refreshSignal()
 }catch{
  // A próxima consulta mantém a prévia ativa após uma falha transitória.
 }finally{
  if(nextURL)URL.revokeObjectURL(nextURL)
  if(frameRequest===request)frameRequest=undefined
 }
}
const primaryLabels={engine:'Motor',youtube:'Canal',ocr:'Imagem',ocrReserve:'OCR de reserva',ocrCheck:'Última conferência do OCR',voice:'Voz',obs:'OBS Studio'}
const otherLabels={startup:'Início no Windows',agenda:'Agenda',rio:'Rio · portais',look:'LOOK Goiás',archive:'Gravações',history:'Histórico de atrasos',program:'Cena Programa',programAt:'Última mudança observada',proof:'Captura do Programa'}

export function readerHealth(channel){
 if(!current)return
 const rows=labels=>Object.entries(labels).map(([key,label])=>{
  const value=key==='youtube'?channel:offline?'Sem atualização':current.Status[key]||'Em espera'
  const warn=/Falha|Verifique|Prévia indisponível|Central desconectada|Consulta ao YouTube restrita/.test(value)
  return `<div class="listitem">${label}<small class="${warn?'warn':''}">${esc(value)}</small></div>`
 }).join('')
 html($('#health'),rows(primaryLabels))
 html($('#health-extra'),rows(otherLabels))
 $('#reader-checked').textContent='Última consulta · '+(current.Checked?new Date(current.Checked).toLocaleTimeString('pt-BR',{timeZone:'America/Sao_Paulo'})+' BRT':'pendente')
 $('#reader-last').textContent=current.Last||'Aguardando o primeiro resultado.'
}

export function enterReader(show){
 if(active===show)return
 active=show
 if(!show)stopFrame('Aguardando imagem da transmissão')
 if(current)renderReader(current,offline)
}

export function renderReader(data,disconnected){
 const old=current, resume=offline&&!disconnected
 current=data
 offline=disconnected
 const changed=old&&data&&(data.BootID!==old.BootID||data.CaptureID!==old.CaptureID||
  data.PreviewID!==old.PreviewID||data.Status.reader!==old.Status.reader||
  data.Settings.Running!==old.Settings.Running||data.Settings.Channel!==old.Settings.Channel)
 if(!data||offline||!data.Settings.Running){
  stopFrame(offline?'Central desconectada':'Leitor pausado')
 }else if(changed||resume||!old){
  stopFrame('Aguardando imagem da transmissão')
 }
 if(changed)discard()
 if(active&&current&&!offline&&!frameURL)image()
 if(active||changed||resume||disconnected)updateControls()
}

export function attachReader(send,signal){
 refreshSignal=signal
 bindCrop(send)
 retry.onclick=async()=>{
  if(!current||retry.disabled)return
  restarting=true
  updateControls()
  try{await send('retry',{},'Reinício solicitado')}
  finally{restarting=false;updateControls()}
 }
 chromePlayback.onchange=async()=>{
  if(!current||chromePlayback.disabled)return
  savingChrome=true
  updateControls()
  try{await send('browser-playback',{BrowserPlayback:chromePlayback.checked},'Preferência do Chrome salva')}
  finally{savingChrome=false;updateControls()}
 }
 setInterval(image,750)
}
