import {$,animals,esc,pad,animalImage,bingoSound,waitingTrack,waitingVideo,originalMedia} from './core.js'

const summary=$('#media-summary'), refresh=$('#media-refresh')
const gallery=$('#media-profile-gallery'), files=$('#media-files')
let current, signature, controller

// O teste não dá play. Libere os decodificadores também se a aba mudar durante a leitura.
function probe(element,url,signal){
 return new Promise(resolve=>{
  const image=element.tagName==='IMG'
  function finish(ok){
   clearTimeout(timer)
   signal.removeEventListener('abort',cancel)
   element.onload=element.onloadeddata=element.onerror=null
   let info=''
   if(ok&&!image){
    if(element.videoWidth)info=element.videoWidth+' × '+element.videoHeight+' px'
    if(Number.isFinite(element.duration)){
     const seconds=element.duration.toLocaleString('pt-BR',{maximumFractionDigits:2})
     info+=(info?' · ':'')+seconds+' s'
    }
   }
   if(!image){
    element.removeAttribute('src')
    element.load()
   }else if(!ok)element.removeAttribute('src')
   resolve({ok,info})
  }
  const cancel=()=>finish(false)
  const timer=setTimeout(cancel,10000)
  signal.addEventListener('abort',cancel,{once:true})
  element.onerror=cancel
  if(image)element.onload=()=>finish(element.naturalWidth>0)
  else{
   element.muted=true
   element.preload='auto'
   element.onloadeddata=()=>finish(element.tagName==='AUDIO'||element.videoWidth>0)
  }
  element.src=url
 })
}

function inventory(data){
 const visual=data.Visual||{}
 const track=waitingTrack(visual,data.Music)
 const wait=waitingVideo(data)
 const results=originalMedia(visual,'resultados.mp4')
 const alert=bingoSound(visual)
 return [
  {kind:'video',label:'Vídeo da espera',url:wait,
   detail:wait.endsWith('.webm')?'kiara.webm · perfil local':wait?'espera.mp4 · APK':'Sem vídeo no perfil'},
  {kind:'video',label:'Vídeo dos resultados',url:results,
   detail:results?'resultados.mp4 · APK':'Sem vídeo selecionado'},
  {kind:'audio',label:'Som da espera',url:track?.url,
   detail:track?track.name+' · '+(track.enabled?track.volume+'%':'Desativado'):'Sem faixa selecionada'},
  {kind:'audio',label:'Alerta de BINGO',url:alert,
   detail:(alert==='/bingo.wav'?'Padrão da Kyara':'Áudio do APK')+' · '+(data.Settings.Alert?'Ativado':'Desativado')}
 ]
}

async function check(data){
 controller?.abort()
 controller=new AbortController()
 const {signal}=controller
 refresh.disabled=true
 summary.dataset.state='checking'
 summary.textContent='Verificando mídias…'
 const visual=data.Visual||{}
 const pictures=animals.slice(1).map((name,i)=>({name,url:animalImage(i+1,visual)}))
 const imported=pictures.filter(p=>p.url.startsWith('/media/original/')).length
 $('#media-origin').textContent=imported
  ? imported+' do APK · '+(pictures.length-imported)+' da Kyara'
  : 'Imagens padrão da Kyara'
 $('#media-total').textContent=''
 gallery.replaceChildren()
 const checks=pictures.map(({name,url},i)=>{
  const item=document.createElement('div')
  const image=new Image()
  image.className='face'
  image.alt=name
  image.setAttribute('aria-hidden','true')
  const label=document.createElement('span')
  label.textContent=name
  const index=document.createElement('small')
  index.textContent=pad(i+1)
  item.append(index,image,label)
  gallery.append(item)
  return probe(image,url,signal).then(({ok})=>{
   item.dataset.state=ok?'ready':'failed'
   if(ok)item.title=name+' · '+image.naturalWidth+' × '+image.naturalHeight+' px'
   else label.textContent=name+' · Falha'
   return ok
  })
 })
 files.replaceChildren()
 const soundsAndVideos=[]
 for(const {kind,label,url,detail} of inventory(data)){
  const row=document.createElement('div')
  row.className='media-file'
  const icon=kind==='video'?'M3 5h13v14H3zM16 10l5-3v10l-5-3':'M4 9h4l5-4v14l-5-4H4zM16 8q4 4 0 8M19 5q6 7 0 14'
  row.innerHTML=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="${icon}"/></svg>
   <div><b>${label}</b><small>${esc(detail)}</small></div><span>${url?'Lendo':'Opcional'}</span>`
  files.append(row)
  if(!url)continue
  soundsAndVideos.push(probe(document.createElement(kind),url,signal).then(({ok,info})=>{
   row.dataset.state=ok?'ready':'failed'
   row.querySelector('span').textContent=ok?'Lido':'Falha'
   const note=document.createElement('small')
   note.textContent=ok?info:'Confira o arquivo e o formato no perfil.'
   row.querySelector('div').append(note)
   return ok
  }))
 }
 const picturesOK=(await Promise.all(checks)).filter(Boolean).length
 if(signal.aborted)return
 $('#media-total').textContent=picturesOK+' / '+pictures.length
 const otherOK=(await Promise.all(soundsAndVideos)).filter(Boolean).length
 if(signal.aborted)return
 const total=checks.length+soundsAndVideos.length, count=picturesOK+otherOK
 summary.dataset.state=count===total?'ready':'failed'
 summary.textContent=count===total?`${count} arquivos lidos sem erros`:`${count} de ${total} arquivos lidos. Confira as falhas abaixo.`
 refresh.disabled=false
}

export function showMediaCheck(data){
 current=data
 if(!data){
  controller?.abort()
  signature=null
  return
 }
 const next=JSON.stringify([data.Visual,data.VideoReady,data.Music,data.Settings.Alert])
 if(signature===next)return
 signature=next
 check(data)
}

refresh.onclick=()=>{if(current)check(current)}
