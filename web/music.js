import {$} from './core.js'

const player=$('#music-preview'), file=$('#music-file'), volume=$('#music-volume'), enabled=$('#music-enabled')
const reload=$('#music-reload'), status=$('#music-state'), info=$('#music-info')
const upload=$('#music-upload button'), save=$('#music-save'), remove=$('#music-remove'), listen=$('#music-listen')
let track, latest, busy=false, cancelProbe, selection='', fileIssue='', issue='', savedInfo=''

function changed(){
 return !!track&&(track.Enabled!==enabled.checked||track.Volume!==+volume.value)
}
function conflict(){
 return track&&(latest.ID!==track.ID||latest.Volume!==track.Volume||latest.Enabled!==track.Enabled)
}
function expected(){
 const {ID,Enabled,Volume}=track
 return {ID,Enabled,Volume}
}

function setControls(){
 const dirty=changed(), stale=conflict(), locked=busy||!track||stale
 enabled.disabled=volume.disabled=listen.disabled=locked||!track?.ID
 save.disabled=locked||!track?.ID||!dirty
 remove.disabled=locked||!track?.ID||dirty
 file.disabled=locked
 upload.disabled=locked||!selection||dirty
 reload.hidden=!stale&&!dirty&&!file.files.length
 reload.disabled=busy
 $('#music-volume-label').textContent=volume.value+'%'
 $('#music-filename').textContent=file.files[0]?.name||'Escolher arquivo'
 info.textContent=selection?'Arquivo escolhido · '+selection:savedInfo
 let kind='ready',message=''
 if(busy){kind='checking';message='Aguardando a central…'}
 else if(stale){
  kind='conflict'
  message=track.ID!==latest.ID?'A faixa mudou em outra janela.':
   'Outra janela alterou o áudio. Volume atual de '+latest.Volume+'%, reprodução '+(latest.Enabled?'ativada.':'desativada.')
  message+=' Carregue os ajustes atuais antes de continuar.'
 }else if(issue||fileIssue){kind='error';message=issue||fileIssue}
 else if(cancelProbe){kind='checking';message='Verificando o arquivo neste computador…'}
 else if(dirty){
  kind='changed'
  message=selection?'Salve os ajustes antes de substituir a faixa.':'Alterações não salvas.'
 }else if(selection){kind='changed';message='Arquivo pronto para adicionar.'}
 status.dataset.state=kind
 if(status.textContent!==message)status.textContent=message
}

function resetPreview(){
 player.hidden=true
 if(player.hasAttribute('src')){
  player.pause()
  player.removeAttribute('src')
  player.load()
 }
}

function audioInfo(type,seconds){
 if(!Number.isFinite(seconds))return type
 return type+' · '+seconds.toLocaleString('pt-BR',{maximumFractionDigits:2})+' s'
}

function loadLatest(){
 if(track?.ID!==latest.ID){
  resetPreview()
  savedInfo=latest.ID?(latest.ContentType==='audio/mpeg'?'MP3':'WAV'):''
 }
 track=latest
 $('#music-track').textContent=track.ID?track.Name:'Nenhuma faixa adicionada'
 enabled.checked=track.Enabled
 volume.value=track.Volume
 player.volume=+volume.value/100
 issue=''
}

export function renderMusic(data){
 if(!data.Music)return
 latest=data.Music
 // Não reatribua os controles de um rascunho a outra faixa durante a consulta periódica.
 if(!track||(!busy&&!changed()&&!file.files.length&&conflict()))loadLatest()
 if(track.ID!==latest.ID)resetPreview()
 setControls()
}

function clearSelection(){
 cancelProbe?.()
 selection=fileIssue=''
 file.value=''
}

function checkFile(){
 cancelProbe?.()
 selection=fileIssue=issue=''
 const chosen=file.files[0]
 if(!chosen)return setControls()
 if(!chosen.size)fileIssue='O arquivo está vazio.'
 else if(chosen.size>48*1024*1024)fileIssue='O arquivo excede 48 MB.'
 else if(!/\.(wav|mp3)$/i.test(chosen.name))fileIssue='Escolha uma faixa MP3 ou WAV.'
 if(fileIssue)return setControls()

 // Confira o início do áudio em memória, sem tocar nem enviar o arquivo.
 const probe=new Audio(), url=URL.createObjectURL(chosen)
 const timer=setTimeout(()=>finish('Tempo esgotado ao verificar a faixa. Selecione o arquivo novamente.'),10000)
 cancelProbe=()=>{
  clearTimeout(timer)
  cancelProbe=probe.onloadeddata=probe.onerror=null
  probe.removeAttribute('src')
  probe.load()
  URL.revokeObjectURL(url)
 }
 function finish(error){
  if(!error){
   const type=chosen.name.split('.').pop().toUpperCase()
   selection=audioInfo(type,probe.duration)
  }
  fileIssue=error
  cancelProbe()
  setControls()
 }
 const invalid='Não foi possível ler o áudio. Escolha um MP3 ou WAV válido.'
 probe.onerror=()=>finish(invalid)
 probe.onloadeddata=()=>finish(Number.isFinite(probe.duration)&&probe.duration>0?'':invalid)
 probe.muted=true
 probe.preload='auto'
 probe.src=url
 setControls()
}

export function attachMusic(send,request,toast){
 async function lock(action,clear=false){
  if(busy||conflict()||!track)return
  busy=true
  setControls()
  try{
   if(await action()){
    loadLatest()
    if(clear){
     if(track.ID)savedInfo=selection
     clearSelection()
    }
   }else issue='A central não confirmou a alteração. Confira os dados antes de repetir.'
  }finally{busy=false;setControls()}
 }
 reload.onclick=()=>{clearSelection();loadLatest();setControls()}
 volume.oninput=()=>{issue='';player.volume=+volume.value/100;setControls()}
 enabled.onchange=()=>{issue='';setControls()}
 file.onchange=checkFile
 $('#music-upload').onsubmit=e=>{
  e.preventDefault()
  const chosen=file.files[0]
  if(upload.disabled||!chosen)return
  const params=new URLSearchParams({nome:chosen.name,esperado:track.ID})
  lock(()=>request(async()=>{
   const t=await fetch('/api/musica?'+params,{
    method:'POST',headers:{'Content-Type':'application/octet-stream'},body:chosen,signal:AbortSignal.timeout(90000)})
   if(!t.ok)throw Error((await t.text()).trim())
   return t.json()
  },'Faixa adicionada. Ative a música para tocar no OBS.'),true)
 }
 $('#music-options').onsubmit=e=>{
  e.preventDefault()
  if(!save.disabled)lock(()=>send('music',{Music:{Enabled:enabled.checked,Volume:+volume.value},ExpectedMusic:expected()},'Áudio salvo'))
 }
 remove.onclick=()=>lock(()=>send('remove-music',{ExpectedMusic:expected()},'Faixa removida do perfil'),true)

 function previewFailed(){
  if(!player.hasAttribute('src'))return
  resetPreview()
  issue='Não foi possível tocar esta faixa. Confira o arquivo de áudio.'
  setControls()
  toast(issue)
 }
 player.onerror=previewFailed
 player.onloadedmetadata=()=>{
  if(!player.hasAttribute('src'))return
  savedInfo=audioInfo(track.ContentType==='audio/mpeg'?'MP3':'WAV',player.duration)
  setControls()
 }
 listen.onclick=()=>{
  if(listen.disabled)return
  issue=''
  setControls()
  if(!player.hasAttribute('src'))player.src='/media/musica?faixa='+encodeURIComponent(track.ID)
  player.hidden=false
  player.volume=+volume.value/100
  player.play().catch(error=>{if(error.name!=='AbortError')previewFailed()})
 }
 setControls()
}

export function pauseLocalMusic(){player.pause()}
